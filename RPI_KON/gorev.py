"""Otonom seyir görevi: blok tanımları, doğrulama ve yürütücü.

Qt, ağ ya da seri port bilmez; bu yüzden hem yüzeyde (editör, demo) hem Pi'de çalışır.
Gerçek araçta yürütücü Pi'de olmalı: telemetri orada taze, tether koparsa karar orada.

Görev, blok sözlüklerinin listesidir. Örnek:
    [{"tip": "dal", "metre": 1.0},
     {"tip": "git", "saniye": 10, "yon": 90, "hiz": 50},
     {"tip": "sag", "derece": 90},
     {"tip": "cik"}]
"git" bloğunda yon None ise araç o anki hedef yönünü korur.
"""
import json

EN_DERIN = 20.0            # hiçbir blok bundan derini hedefleyemez (m)
EN_COK_KILIT = 50.0        # elle derinlik kilidinin üst sınırı, arayüzdeki kutuyla aynı (m)
EN_COK_BLOK = 200          # görev tek UDP paketine sığsın

# tip -> {alan: (en az, en çok, varsayılan)}
ALANLAR = {
    "dal": {"metre": (0.2, EN_DERIN, 1.0)},      # yüzeyden ölçülen derinlik
    "in": {"metre": (0.1, 10.0, 0.5)},           # bulunduğu derinliğe eklenir
    "git": {"saniye": (1, 600, 10), "yon": (0, 359, None), "hiz": (5, 100, 30)},
    "sag": {"derece": (1, 360, 90)},
    "sol": {"derece": (1, 360, 90)},
    "bekle": {"saniye": (1, 600, 5)},
    "cik": {},
}
AD = {"dal": "Dal", "in": "Daha in", "git": "Git", "sag": "Sağa dön", "sol": "Sola dön",
      "bekle": "Bekle", "cik": "Yüzeye çık"}

# BAŞLANGIÇ TAHMİNİ, havuzda ayarlanacak
DERINLIK_TOLERANS = 0.15   # m
YON_TOLERANS = 5.0         # derece
OTURMA = 1.0               # hedefte bu kadar süre kalınca "ulaştı" sayılır (sn)
YUZEY = 0.2                # bundan sığ ise yüzeyde sayılır (m)
VERI_BEKLEME = 1.0         # sensör verisi bu kadar kesilirse görev iptal (sn)


def yeni_blok(tip):
    return {"tip": tip} | {alan: s[2] for alan, s in ALANLAR[tip].items()}


def dogrula(bloklar):
    """Hatalı görevde ValueError verir. Dosyadan ya da ağdan gelene güvenme."""
    if not isinstance(bloklar, list) or not bloklar:
        raise ValueError("Görev boş")
    if len(bloklar) > EN_COK_BLOK:
        raise ValueError(f"En çok {EN_COK_BLOK} blok olabilir")
    for i, blok in enumerate(bloklar, 1):
        tip = blok.get("tip") if isinstance(blok, dict) else None
        if not isinstance(tip, str) or tip not in ALANLAR:
            raise ValueError(f"{i}. blok: bilinmeyen blok")
        if set(blok) != {"tip", *ALANLAR[tip]}:
            raise ValueError(f"{i}. blok ({AD[tip]}): alanlar hatalı")
        for alan, (en_az, en_cok, _) in ALANLAR[tip].items():
            deger = blok[alan]
            if alan == "yon" and deger is None:
                continue
            # bool da int sayılır, onu özellikle dışla. NaN karşılaştırmada elenir.
            if (isinstance(deger, bool) or not isinstance(deger, (int, float))
                    or not en_az <= deger <= en_cok):
                raise ValueError(f"{i}. blok ({AD[tip]}): {alan} {en_az}-{en_cok} arasında olmalı")


def kaydet(yol, bloklar):
    with open(yol, "w", encoding="utf-8") as f:
        json.dump({"surum": 1, "bloklar": bloklar}, f, ensure_ascii=False, indent=2)


def yukle(yol):
    with open(yol, encoding="utf-8") as f:
        veri = json.load(f)
    if not isinstance(veri, dict) or veri.get("surum") != 1:
        raise ValueError("Bu bir BASİLİX görev dosyası değil")
    dogrula(veri.get("bloklar"))
    return veri["bloklar"]


def _fark(hedef, x):
    """En kısa yönden açı farkı, -180..180."""
    return (hedef - x + 180) % 360 - 180


class GorevYurutucu:
    """Blokları sırayla uygular. adim() düzenli çağrılır (ör. 20 Hz).

    Motor bilmez; derinlik/yön hedefi ve ileri gaz üretir, gerisi PID ve mixer'ın işi.
    durum: calisiyor, bitti, durduruldu, hata
    """

    def __init__(self, bloklar):
        dogrula(bloklar)
        self.bloklar = [dict(b) for b in bloklar]
        self.durum = "calisiyor"
        self.sebep = ""
        self.i = 0
        self.surge = 0.0
        self.derinlik = None         # hedef (m); None = derinlik kilidi yok
        self.yon = None              # hedef (derece)
        self._son = None             # önceki adim zamanı
        self._son_veri = None
        self._blok_basla()

    def _blok_basla(self):
        self.surge = 0.0
        self._sure = 0.0             # blokta geçen süre
        self._oturma = 0.0           # hedefte kesintisiz kalınan süre
        self._gidis = None           # "git" bloğunda ileri gidilen süre
        self._donus = None           # dönüşte kalan açı
        self._sinir = None           # zaman aşımı

    def durdur(self, sebep="Pilot durdurdu"):
        if self.durum == "calisiyor":
            self._bitir("durduruldu", sebep)

    def iptal(self, sebep):
        """DISARM ya da kopma: hedefleri de bırakır, araç artık bir şey tutmuyor."""
        self._bitir("hata", sebep)
        self.derinlik = self.yon = None

    def _bitir(self, durum, sebep=""):
        # Derinlik ve yön hedefi kalır: araç bulunduğu yerde bekler, batmaz/savrulmaz
        self.durum, self.sebep, self.surge = durum, sebep, 0.0

    def ozet(self):
        """Telemetriye "gorev" alanı olarak eklenecek sözlük."""
        return {"durum": self.durum, "sebep": self.sebep, "adim": self.i,
                "toplam": len(self.bloklar), "derinlik": self.derinlik, "yon": self.yon}

    def adim(self, tel, simdi):
        dt = 0.0 if self._son is None else simdi - self._son
        self._son = simdi
        if self._son_veri is None:
            self._son_veri = simdi
        if self.durum == "calisiyor":
            self._ilerle(tel, simdi, dt)
        return {"surge": self.surge, "derinlik": self.derinlik, "yon": self.yon}

    def _ilerle(self, tel, simdi, dt):
        d, x, yas = tel.get("d"), tel.get("x"), tel.get("yas")
        if yas is None or yas > 0.5 or d is None or x is None:
            # Kör gitme: kısa kesintide dur ve bekle, uzarsa görevi bitir
            self.surge = 0.0
            if simdi - self._son_veri > VERI_BEKLEME:
                self._bitir("hata", "Sensör verisi kesildi")
            return
        self._son_veri = simdi
        if tel.get("a") is not True:
            self.iptal("ARM düştü")
            return
        if self.yon is None:
            self.yon = x % 360
        self._sure += dt

        blok = self.bloklar[self.i]
        if getattr(self, "_" + blok["tip"])(blok, d, x, dt):
            if self.i + 1 == len(self.bloklar):
                if blok["tip"] == "cik":
                    self.derinlik = None     # yüzeyde dikey motorlar boşuna dönmesin
                self._bitir("bitti")
            else:
                self.i += 1
                self._blok_basla()
        elif self._sinir is not None and self._sure > self._sinir:
            self._bitir("hata", f"{AD[blok['tip']]}: hedefe zamanında ulaşılamadı")

    def _oturdu(self, hedefte, dt):
        """Hedeften hızla geçip gitmeyi "ulaştı" sayma; bir süre kalmasını iste."""
        self._oturma = self._oturma + dt if hedefte else 0.0
        return self._oturma >= OTURMA

    # ---------- bloklar: tamamlanınca True döner ----------
    def _dal(self, blok, d, x, dt):
        self.derinlik = float(blok["metre"])
        if self._sinir is None:
            self._sinir = 20 + abs(self.derinlik - d) / 0.05
        return self._oturdu(abs(d - self.derinlik) < DERINLIK_TOLERANS, dt)

    def _in(self, blok, d, x, dt):
        if self._sinir is None:
            # Ölçülen değil hedef derinliğe ekle; yoksa art arda inişlerde hata birikir
            hedef = (d if self.derinlik is None else self.derinlik) + blok["metre"]
            if hedef > EN_DERIN:
                self._bitir("hata", f"Daha in: hedef {EN_DERIN:g} metreyi aşıyor")
                return False
            self.derinlik = hedef
            self._sinir = 20 + abs(hedef - d) / 0.05
        return self._oturdu(abs(d - self.derinlik) < DERINLIK_TOLERANS, dt)

    def _cik(self, blok, d, x, dt):
        self.derinlik = 0.0
        if self._sinir is None:
            self._sinir = 20 + abs(d) / 0.05
        return self._oturdu(d < YUZEY, dt)

    def _bekle(self, blok, d, x, dt):
        return self._sure >= blok["saniye"]

    def _git(self, blok, d, x, dt):
        if blok["yon"] is not None:
            self.yon = float(blok["yon"])
        if self._gidis is None:              # önce yönel, sonra git
            self._sinir = 40
            if not self._oturdu(abs(_fark(self.yon, x)) < YON_TOLERANS, dt):
                return False
            self._gidis, self._sinir = 0.0, None
        else:
            self._gidis += dt
        if self._gidis >= blok["saniye"]:
            return True
        self.surge = blok["hiz"] / 100
        return False

    def _sag(self, blok, d, x, dt):
        return self._don(blok["derece"], 1, x, dt)

    def _sol(self, blok, d, x, dt):
        return self._don(blok["derece"], -1, x, dt)

    def _don(self, derece, taraf, x, dt):
        if self._donus is None:
            # Ölçülen değil hedef yönden başla; yoksa her dönüşte hata birikir
            self._donus = derece - taraf * _fark(x, self.yon)
            self._sinir = 20 + derece / 5
        else:
            self._donus -= taraf * _fark(x, self._son_x)
        self._son_x = x
        # Yön kilidi hep kısa yoldan döner. 270° sağa dönmek için hedefi
        # aracın en fazla 90° önünde tutarak doğru tarafa sürükle.
        if self._donus <= 90:
            self.yon = (x + taraf * self._donus) % 360
        elif taraf * _fark(self.yon, x) < 45:
            self.yon = (x + taraf * 90) % 360
        return self._oturdu(abs(self._donus) < YON_TOLERANS, dt)
