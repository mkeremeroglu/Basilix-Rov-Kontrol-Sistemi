"""Pi tarafı ağ katmanı: yüzeyden UDP ile komut alır, telemetri yollar, görevi yürütür.

Çalıştırma (Pi'de):          python3 ag_arac.py
Donanımsız deneme (PC'de):   python ag_arac.py --sahte

Paketler tek JSON nesnesidir.
Yüzey -> Pi, 20 Hz (aynı zamanda kalp atışı):
    {"tip":"kom", "oturum":"..", "no":12, "eksen":{"surge":0.0, ...},
     "komutlar":[[7,"arm",null], [8,"derinlik",1.5]]}
Pi -> yüzey, 20 Hz:
    {"tip":"tel", "oturum":"..", "arac":"..", "no":40, "onay":8, "tel":{...}}

Komutlar numaralıdır. Yüzey, "onay" o numaraya ulaşana kadar her pakette tekrar
yollar; burada onaydan küçük ya da eşit numara atlanır. Böylece paket kaybolsa da
komut ulaşır, iki kez gelse de bir kez uygulanır.

Her şey tek döngüde ve beklemesiz çalışır: ARM sürerken gelen ACİL DURDUR
sıra beklemez ve bekleyen ARM'ı iptal eder.
"""
import argparse
import json
import signal
import socket
import sys
import time
import uuid
from pathlib import Path

# gorev.py yüzeyle ortak; tek kopya kalsın diye RPI_KON'dan alınır
sys.path.append(str(Path(__file__).resolve().parents[2] / "RPI_KON"))
import gorev
from arduino_kopru import EKSENLER, ArduinoKopru

PORT = 5005
PERIYOT = 0.05            # telemetri ve kontrol, 20 Hz
ZAMAN_ASIMI = 0.5         # yüzeyden bu kadar süre paket gelmezse dur ve DISARM (sn)
TEL_TAZE = 0.5            # Arduino telemetrisi bundan eskiyse ARM bilgisine güvenme (sn)
NOTR_BEKLEME = 0.15       # ARM'dan önce Arduino'nun sıfır komutu alması için (sn)
ARM_BEKLEME = 1.0         # ARM onayı bu sürede gelmezse "reddedildi" (sn)
ARM_RED_GOSTER = 3.0      # ret bilgisinin telemetride kalma süresi (sn)
NOTR = 0.05               # bunun altındaki eksen "çubuk bırakılmış" sayılır
KOL_KAPALI = 60           # servo açısı (derece). TAHMİN: mekaniğe göre ayarla, servo
KOL_ACIK = 120            # sona dayanıp zorlanırsa ısınır ve yanabilir
SIFIR_SINIRI = 1.0        # ham derinlik bundan büyükse yüzeyde değildir (m)


def _sayi(deger, en_az, en_cok):
    """Ağdan gelen sayıyı denetler: sayı değilse, NaN ise ya da aralık dışıysa None."""
    if isinstance(deger, bool) or not isinstance(deger, (int, float)):
        return None
    return float(deger) if en_az <= deger <= en_cok else None


def _degisti(yeni, eski):
    """Ondalık yuvarlama farkını değişiklik sayma."""
    if yeni is None or eski is None:
        return yeni is not eski
    return abs(yeni - eski) > 0.01


class AracAgi:
    def __init__(self, kopru, port=PORT, adres="0.0.0.0"):
        self.kopru = kopru
        self.sok = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sok.bind((adres, port))
        self.arac = uuid.uuid4().hex[:8]   # Pi programı yeniden başlarsa yüzey anlasın
        self.calisiyor = False

        self.oturum = None        # komutayı elinde tutan yüzey programı
        self.yuzey = None         # onun adresi
        self.son_paket = 0.0
        self.son_no = 0
        self.onay = 0
        self.kesik = True         # yüzey bağlantısı yok

        self.eksen = {}
        self.yurutucu = None
        self._gorev_hedef = (None, None)
        self._armliydi = False
        self._durduruluyor = False
        self._arm_gonder = None   # ARM isteğinin Arduino'ya gideceği an
        self._arm_son = None      # ARM onayı için son an
        self._arm_red = None
        self._tel_no = 0
        self._notr_bekle = True   # çubuklar bir kez bırakılana kadar eksen uygulanmaz
        self.derinlik_sifirlandi = False
        self.kol_acik = None      # None: henüz komut verilmedi
        self._askida = set()      # pilot çubuğu ittiği için bekletilen kilitler
        self._kilit_no = {"derinlik": 0, "yon": 0}   # çubukla hedef her değiştiğinde artar

    # ---------- döngü ----------
    def calis(self):
        self.calisiyor = True
        sonraki = time.monotonic()
        while self.calisiyor:
            bekle = sonraki - time.monotonic()
            if bekle > 0:
                self.sok.settimeout(bekle)
                try:
                    veri, adres = self.sok.recvfrom(65535)
                except OSError:            # zaman aşımı ya da geçici ağ hatası
                    continue
                self.paket(veri, adres, time.monotonic())
            else:
                # Gecikme olduysa kaçan adımları arka arkaya koşturma
                sonraki = max(sonraki + PERIYOT, time.monotonic())
                self.adim(time.monotonic())

    # ---------- yüzeyden gelen ----------
    def paket(self, veri, adres, simdi):
        try:
            p = json.loads(veri)
        except (ValueError, RecursionError):
            return
        if not isinstance(p, dict) or p.get("tip") != "kom":
            return
        oturum, no = p.get("oturum"), p.get("no")
        if not isinstance(oturum, str) or type(no) is not int:
            return
        if oturum != self.oturum:
            # Etkin bir yüzey varken ikincisi komutayı alamaz
            if self.oturum is not None and simdi - self.son_paket < ZAMAN_ASIMI:
                return
            if not self.kesik:
                self._durdur("Yüzey bağlantısı değişti")
            self.oturum, self.son_no, self.onay = oturum, 0, 0
            print(f"Yüzey bağlandı: {adres[0]}:{adres[1]}")
        elif no <= self.son_no:
            return                         # tekrar ya da yolda gecikmiş eski paket
        self.son_no, self.yuzey, self.son_paket = no, adres, simdi
        self.kesik = False

        eksen = p.get("eksen")
        eksen = eksen if isinstance(eksen, dict) else {}
        self.eksen = {ad: _sayi(eksen.get(ad), -1, 1) or 0.0 for ad in EKSENLER}

        komutlar = p.get("komutlar")
        for k in komutlar if isinstance(komutlar, list) else []:
            if isinstance(k, list) and len(k) == 3 and type(k[0]) is int and k[0] > self.onay:
                self.onay = k[0]
                self._komut(k[1], k[2], simdi)

    def _komut(self, ad, deger, simdi):
        if ad in ("acil", "disarm"):
            self._durdur("Acil durdurma" if ad == "acil" else "DISARM edildi")
        elif ad == "arm":
            self._arm_baslat(simdi)
        elif ad == "gorev_durdur":
            if self.yurutucu:
                self.yurutucu.durdur()
        elif ad == "derinlik_sifirla":
            # Sadece DISARM iken: kilit açıkken sıfır kayarsa araç aniden yer değiştirir
            if not self._armli() and self._arm_son is None:
                self.derinlik_sifirlandi = (self.kopru.derinlik_sifirla(SIFIR_SINIRI)
                                            or self.derinlik_sifirlandi)
        elif not self._armli():
            return                         # aşağıdakiler sadece ARM açıkken anlamlı
        elif ad == "kol":
            if isinstance(deger, bool):
                self.kol_acik = deger
                self.kopru.kol_ayarla(KOL_ACIK if deger else KOL_KAPALI)
        elif ad == "gorev":
            try:
                yurutucu = gorev.GorevYurutucu(deger)
            except ValueError as e:
                print("Görev reddedildi:", e)
                return
            self.kopru.derinlik_birak()
            self.kopru.heading_birak()
            self._askida.clear()
            self.yurutucu, self._gorev_hedef = yurutucu, (None, None)
        elif self._gorevde():
            return                         # görev sürerken elle kilit yok
        elif ad == "derinlik":
            self._askida.discard(ad)       # yoksa bırakılan kilit çubukla geri gelir
            self._kilit(deger, 0, gorev.EN_COK_KILIT, self.kopru.derinlik_kilitle,
                        self.kopru.derinlik_birak)
        elif ad == "yon":
            self._askida.discard(ad)
            self._kilit(deger, 0, 360, self.kopru.heading_kilitle, self.kopru.heading_birak)

    @staticmethod
    def _kilit(deger, en_az, en_cok, kilitle, birak):
        if deger is None:
            birak()
        elif _sayi(deger, en_az, en_cok) is not None:
            kilitle(deger)

    # ---------- ARM ve durdurma ----------
    def _armli(self):
        tel = self.kopru.telemetri()
        return tel.get("a") is True and tel["yas"] is not None and tel["yas"] < TEL_TAZE

    def _gorevde(self):
        return self.yurutucu is not None and self.yurutucu.durum == "calisiyor"

    def _durdur(self, sebep):
        self.kopru.disarm()                # önce durdur, sonra durumu topla
        self._durduruluyor = True          # adim(), Arduino onaylayana kadar tekrarlar
        self._arm_gonder = self._arm_son = None
        self.eksen = {}
        self._askida.clear()
        if self._gorevde():
            self.yurutucu.iptal(sebep)

    def _arm_baslat(self, simdi):
        if self._armli() or self._arm_son is not None:
            return
        self.kopru.disarm()                # hedefler ve kilitler sıfırdan başlasın
        self._durduruluyor = False
        self._arm_red = None
        self._arm_gonder = simdi + NOTR_BEKLEME
        self._arm_son = self._arm_gonder + ARM_BEKLEME

    def _arm_ilerlet(self, armli, simdi):
        if self._arm_son is None:
            return
        if self._arm_gonder is not None:
            if simdi >= self._arm_gonder:
                self._arm_gonder = None
                self.kopru.arm_iste()
        elif armli:
            self._arm_son = None
        elif simdi > self._arm_son:
            # Geç kalan bir ARM sonradan sürpriz yapmasın
            self._durdur("ARM reddedildi")
            self._arm_red = simdi

    # ---------- 20 Hz ----------
    def adim(self, simdi):
        if not self.kesik and simdi - self.son_paket > ZAMAN_ASIMI:
            self.kesik = True
            print("Yüzey bağlantısı kesildi, DISARM")
            self._durdur("Yüzey bağlantısı kesildi")

        tel = self.kopru.telemetri()
        armli = self._armli()
        if self._armliydi and not armli and not self._durduruluyor:
            self._durdur("ARM düştü")
        self._armliydi = armli
        if self._durduruluyor:
            if tel.get("a") is False and tel["yas"] is not None and tel["yas"] < TEL_TAZE:
                self._durduruluyor = False
            else:
                self.kopru.disarm()
        self._arm_ilerlet(armli, simdi)

        if not armli or self._durduruluyor or self._arm_son is not None:
            self.kopru.hareket_ayarla()
            self._notr_bekle = True
        elif self._gorevde():
            self._gorev_adim(tel, simdi)
            self._notr_bekle = True
        else:
            # ARM olurken ya da görev biterken çubuk itiliyse araç fırlamasın
            if all(abs(v) < NOTR for v in self.eksen.values()):
                self._notr_bekle = False
            eksen = {} if self._notr_bekle else self.eksen
            self._cubuk_kilit("derinlik", eksen.get("heave", 0.0), "derinlik_hedef",
                              self.kopru.derinlik_kilitle, self.kopru.derinlik_birak)
            self._cubuk_kilit("yon", eksen.get("yaw", 0.0), "heading_hedef",
                              self.kopru.heading_kilitle, self.kopru.heading_birak)
            self.kopru.hareket_ayarla(**eksen)
        self._telemetri_yolla(tel, simdi)

    def _cubuk_kilit(self, ad, cubuk, hedef_adi, kilitle, birak):
        """Kilit açıkken pilot çubuğu iterse kilit bekler; bırakınca araç
        bulunduğu yeni değere kilitlenir. Böylece PID ile pilot çekişmez."""
        if abs(cubuk) >= NOTR:
            if self.kopru.otonomi_durumu()[hedef_adi] is not None:
                birak()
                self._askida.add(ad)
        elif ad in self._askida and kilitle() is not None:   # sensör yoksa sonraki adımda dene
            self._askida.discard(ad)
            self._kilit_no[ad] += 1

    def _gorev_adim(self, tel, simdi):
        k = self.yurutucu.adim(tel, simdi)
        self.kopru.hareket_ayarla(surge=k["surge"])
        # Kilidi sadece hedef gerçekten değişince yenile; her seferinde PID sıfırlanıyor
        d_eski, x_eski = self._gorev_hedef
        if _degisti(k["derinlik"], d_eski):
            d_eski = k["derinlik"]
            self._kilit(k["derinlik"], 0, gorev.EN_COK_KILIT, self.kopru.derinlik_kilitle,
                        self.kopru.derinlik_birak)
        if _degisti(k["yon"], x_eski):
            x_eski = k["yon"]
            self._kilit(k["yon"], 0, 360, self.kopru.heading_kilitle, self.kopru.heading_birak)
        self._gorev_hedef = (d_eski, x_eski)

    def _telemetri_yolla(self, tel, simdi):
        if self.yuzey is None:
            return
        tel["gorev"] = self.yurutucu.ozet() if self.yurutucu else None
        tel["arm_red"] = self._arm_red is not None and simdi - self._arm_red < ARM_RED_GOSTER
        tel["notr_bekle"] = self._notr_bekle
        oto = self.kopru.otonomi_durumu()
        tel["kilit"] = {"derinlik": [self._kilit_no["derinlik"], oto["derinlik_hedef"]],
                        "yon": [self._kilit_no["yon"], oto["heading_hedef"]]}
        tel["kol_acik"] = self.kol_acik
        tel["d_sifir"] = self.derinlik_sifirlandi
        self._tel_no += 1
        paket = {"tip": "tel", "oturum": self.oturum, "arac": self.arac,
                 "no": self._tel_no, "onay": self.onay, "tel": tel}
        try:
            self.sok.sendto(json.dumps(paket, separators=(",", ":")).encode(), self.yuzey)
        except OSError:
            pass                           # kablo çekili olabilir; sonraki adımda yine dene


def main():
    a = argparse.ArgumentParser(description="BASİLİX Pi ağ katmanı")
    a.add_argument("--port", type=int, default=PORT, help="UDP portu")
    a.add_argument("--arduino", help="seri port (boşsa kendisi bulur)")
    a.add_argument("--sahte", action="store_true", help="Arduino yerine sahte araç kullan")
    secenek = a.parse_args()
    if secenek.sahte:
        import sahte_arduino
        sahte_arduino.kur()
        print("SAHTE ARDUINO ile çalışıyor, gerçek motor sürülmez")
    kopru = ArduinoKopru(secenek.arduino)
    ag = AracAgi(kopru, secenek.port)
    # systemd durdururken de aşağıdaki finally çalışsın
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    kopru.baslat()
    print(f"UDP {secenek.port} dinleniyor. Çıkmak için Ctrl+C")
    try:
        ag.calis()
    except KeyboardInterrupt:
        pass
    finally:
        kopru.durdur()                     # DISARM eder


if __name__ == "__main__":
    main()
