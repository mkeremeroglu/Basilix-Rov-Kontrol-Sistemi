"""Yüzey tarafı ağ katmanı: Pi'ye UDP ile komut yollar, telemetri alır.

Paket biçimi ag_arac.py'nin başında anlatılıyor.

Bilerek arayüzün kendi iş parçacığında çalışır: arayüz donarsa paketler de kesilir
ve Pi aracı durdurur. Ayrı iş parçacığında olsaydı, donmuş bir ekranın arkasından
araca "her şey yolunda" demeye devam ederdi.
"""
import json
import socket
import time
import uuid

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal

PERIYOT_MS = 50
KOMUT_OMRU = 1.0          # onaylanmayan ARM/görev/kilit isteği bundan sonra atılır (sn)
DURDURMA_TEKRARI = 3      # durdurma komutunda peş peşe yollanan paket sayısı
DURDURMALAR = ("acil", "disarm")


class YuzeyAgi(QObject):
    telemetri = pyqtSignal(dict)
    komut_dustu = pyqtSignal(str)     # onay gelmediği için vazgeçilen komutun adı

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sok = None
        self.adres = None
        self.eksen = {}
        self._bekleyen = []           # [numara, ad, değer, son an ya da None]
        self._gonderme = QTimer(self, interval=PERIYOT_MS)
        self._gonderme.setTimerType(Qt.TimerType.PreciseTimer)
        self._gonderme.timeout.connect(self._periyodik)
        self._okuma = QTimer(self, interval=10)
        self._okuma.timeout.connect(self._oku)

    # ---------- bağlantı ----------
    def baglan(self, ayar):
        self.kes()
        self.sok = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sok.setblocking(False)
        self.adres = (ayar["ip"], ayar["port"])
        self.oturum = uuid.uuid4().hex[:8]
        self._no = self._komut_no = self._son_tel = 0
        self._arac = None
        self._bekleyen = []
        self._gonderme.start()
        self._okuma.start()

    def kes(self):
        if self.sok is None:
            return
        self.komut("disarm")
        self._gonderme.stop()
        self._okuma.stop()
        self.sok.close()
        self.sok = self.adres = None
        self._bekleyen = []

    # ---------- gönderme ----------
    def eksen_ayarla(self, eksenler):
        """-1..1 eksen sözlüğü; kumanda yoksa None (hepsi sıfır gider)."""
        self.eksen = dict(eksenler or {})

    def komut(self, ad, deger=None):
        if self.sok is None:
            return
        durdurma = ad in DURDURMALAR
        if durdurma:
            self._bekleyen = []       # henüz ulaşmamış ARM ya da görev artık geçersiz
        # Durdurma ve bırakma ulaşana kadar denenir. Diğerlerinin ömrü var: bağlantı
        # 10 sn sonra dönünce eski bir ARM isteği kendiliğinden uygulanmasın.
        birakma = ad in ("derinlik", "yon") and deger is None
        kalici = durdurma or birakma or ad == "gorev_durdur"
        self._komut_no += 1
        self._bekleyen.append([self._komut_no, ad, deger,
                               None if kalici else time.monotonic() + KOMUT_OMRU])
        for _ in range(DURDURMA_TEKRARI if durdurma else 1):
            self._yolla()

    def _periyodik(self):
        simdi = time.monotonic()
        dusen = [k for k in self._bekleyen if k[3] is not None and simdi > k[3]]
        self._bekleyen = [k for k in self._bekleyen if k not in dusen]
        self._yolla()
        for k in dusen:
            self.komut_dustu.emit(k[1])

    def _yolla(self):
        self._no += 1
        paket = {"tip": "kom", "oturum": self.oturum, "no": self._no, "eksen": self.eksen,
                 "komutlar": [k[:3] for k in self._bekleyen]}
        try:
            self.sok.sendto(json.dumps(paket, separators=(",", ":")).encode(), self.adres)
        except OSError:
            pass                      # ağ kablosu çekili olabilir; 50 ms sonra yine denenir

    # ---------- alma ----------
    def _oku(self):
        son = None
        for _ in range(100):          # yoğun trafikte arayüz kilitlenmesin
            try:
                veri, adres = self.sok.recvfrom(65535)
            except BlockingIOError:
                break
            except OSError:           # Windows: karşı port kapalıysa buraya düşer
                continue
            if adres[0] == self.adres[0]:
                son = self._ayikla(veri) or son
        if son is not None:           # birikmişse sadece en yenisini göster
            self.telemetri.emit(son)

    def _ayikla(self, veri):
        try:
            p = json.loads(veri)
            if p["tip"] != "tel" or p["oturum"] != self.oturum:
                return None
            arac, no, onay, tel = p["arac"], int(p["no"]), int(p["onay"]), dict(p["tel"])
        except (ValueError, KeyError, TypeError):
            return None
        if arac != self._arac:        # Pi programı yeniden başladı, sayaç baştan
            self._arac, self._son_tel = arac, 0
        if no <= self._son_tel:
            return None
        self._son_tel = no
        self._bekleyen = [k for k in self._bekleyen if k[0] > onay]
        return tel
