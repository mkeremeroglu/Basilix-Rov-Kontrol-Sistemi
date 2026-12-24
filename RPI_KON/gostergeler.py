"""Arayüzün özel çizim widget'ları (yüzey bilgisayarı).

rov_arayuz.ui bu sınıfları "promoted widget" olarak kullanır.
Hepsinde aynı kural var: değer None ise ibre/sayı çizilmez, "--" yazılır.
Eski ya da olmayan veriyi gerçekmiş gibi göstermek pilotu yanıltır.

Renk anlamları: yeşil = ölçülen değer, turuncu = operatörün isteği (hedef, kumanda),
kırmızı = sadece alarm.
"""
import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter,
                         QPainterPath, QPen, QPolygonF)
from PyQt6.QtWidgets import QWidget

YESIL = QColor("#5dff3b")
TURUNCU = QColor("#ffa733")
KIRMIZI = QColor("#ff3b30")
BEYAZ = QColor("#f2f2f2")
SOLUK = QColor("#8d8d8d")
SIYAH = QColor("#050505")
CERCEVE = QColor("#6a6a6a")

ORTA = Qt.AlignmentFlag.AlignCenter


def _yazi(p, boyut, kalin=False):
    f = QFont("Bahnschrift")
    f.setPixelSize(max(9, int(boyut)))
    f.setBold(kalin)
    p.setFont(f)


def _metin(p, x, y, metin, renk, en=120, boy=30):
    """Metni (x, y) noktasını ortalayarak yazar."""
    p.setPen(renk)
    p.drawText(QRectF(x - en / 2, y - boy / 2, en, boy), ORTA, metin)


class Gosterge(QWidget):
    """Ortak taban: siyah, çerçeveli zemin ve kenar yumuşatma."""

    def paintEvent(self, _olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(CERCEVE, 1))
        p.setBrush(SIYAH)
        p.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        self.ciz(p, self.width(), self.height())
        p.end()

    def ciz(self, p, w, h):
        raise NotImplementedError


class Video(Gosterge):
    """Kamera görüntüsü ve üstünde şerit pusula."""

    GORUNEN = 60          # şeritte görünen toplam açı (derece)
    DONMA_SURESI = 1.0    # bu kadar süre yeni kare gelmezse görüntü "dondu" sayılır

    def __init__(self, parent=None):
        super().__init__(parent)
        self._resim = None
        self._kare_zamani = 0.0
        self.araniyor = False         # kameraya bağlanılmaya çalışılıyor
        self._yon = None
        self._hedef = None

    def kare_goster(self, bgr_kare):
        """OpenCV karesi (BGR, uint8) alır."""
        h, w = bgr_kare.shape[:2]
        # copy(): QImage belleği kopyalamaz, numpy dizisi silinirse çökme olur
        self._resim = QImage(bgr_kare.data, w, h, bgr_kare.strides[0],
                             QImage.Format.Format_BGR888).copy()
        self._kare_zamani = time.monotonic()
        self.update()

    def kamera_canli(self):
        return (self._resim is not None
                and time.monotonic() - self._kare_zamani < self.DONMA_SURESI)

    def ayarla(self, yon, hedef=None):
        self._yon, self._hedef = yon, hedef
        self.update()

    def ciz(self, p, w, h):
        if self._resim is not None:
            olcek = min(w / self._resim.width(), h / self._resim.height())
            rw, rh = self._resim.width() * olcek, self._resim.height() * olcek
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF((w - rw) / 2, (h - rh) / 2, rw, rh), self._resim)
        if not self.kamera_canli():
            _yazi(p, 24, True)
            dondu = self._resim is not None
            p.fillRect(QRectF(w / 2 - 150, h / 2 - 24, 300, 48), QColor(0, 0, 0, 190))
            _metin(p, w / 2, h / 2, "GÖRÜNTÜ DONDU" if dondu else
                   "KAMERA ARANIYOR" if self.araniyor else "KAMERA YOK",
                   KIRMIZI if dondu else SOLUK, 300, 40)
        self._pusula(p, w)

    def _pusula(self, p, w):
        genislik = min(w * 0.7, 640)
        x0, orta = (w - genislik) / 2, w / 2
        cizgi_y = 52
        # Parlak su görüntüsünde de okunsun diye yarı saydam koyu zemin
        p.fillRect(QRectF(x0 - 12, 6, genislik + 24, 96), QColor(0, 0, 0, 120))
        p.setPen(QPen(YESIL, 2))
        p.drawLine(QPointF(x0, cizgi_y), QPointF(x0 + genislik, cizgi_y))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF([QPointF(orta, cizgi_y + 4), QPointF(orta - 9, cizgi_y + 19),
                                 QPointF(orta + 9, cizgi_y + 19)]))
        _yazi(p, 22, True)
        if self._yon is None:
            _metin(p, orta, cizgi_y + 34, "--", SOLUK)
            return
        _metin(p, orta, cizgi_y + 34, f"{round(self._yon) % 360:03d}°", YESIL)

        px = genislik / self.GORUNEN
        p.save()
        p.setClipRect(QRectF(x0, 0, genislik, 110))
        # Yönün iki yanındaki 5'in katı açıları gez; %360 sayesinde 350 -> 0 geçişi kesintisiz
        ilk = math.floor((self._yon - self.GORUNEN / 2) / 5) * 5
        for aci in range(ilk, ilk + self.GORUNEN + 15, 5):
            x = orta + (aci - self._yon) * px
            buyuk = aci % 10 == 0
            p.setPen(QPen(YESIL, 2))
            p.drawLine(QPointF(x, cizgi_y), QPointF(x, cizgi_y - (16 if buyuk else 9)))
            if buyuk:
                _yazi(p, 19, True)
                _metin(p, x, cizgi_y - 28, str(aci % 360), YESIL, 50, 24)
        p.restore()

        if self._hedef is not None:
            # En kısa yönden fark; şeridin dışındaysa işaret kenarda bekler
            fark = (self._hedef - self._yon + 180) % 360 - 180
            fark = max(-self.GORUNEN / 2, min(self.GORUNEN / 2, fark))
            x = orta + fark * px
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(TURUNCU)
            p.drawPolygon(QPolygonF([QPointF(x, cizgi_y - 1), QPointF(x - 7, cizgi_y - 13),
                                     QPointF(x + 7, cizgi_y - 13)]))


class Ufuk(Gosterge):
    """Yapay ufuk: roll yayı ve pitch merdiveni."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._roll = self._pitch = None

    def ayarla(self, roll, pitch):
        self._roll, self._pitch = roll, pitch
        self.update()

    def ciz(self, p, w, h):
        if self._roll is None or self._pitch is None:
            _yazi(p, 16, True)
            _metin(p, w / 2, h / 2, "VERİ YOK", SOLUK)
            return
        p.setClipRect(QRectF(1, 1, w - 2, h - 2))
        px = h / 60                      # 1 derece pitch kaç piksel
        buyuk = 2 * (w + h)
        p.save()
        p.translate(w / 2, h / 2)
        # Araç sağa yatınca ufuk sola döner (pilot aracın içindeymiş gibi)
        p.rotate(-self._roll)
        p.save()
        p.translate(0, self._pitch * px)
        p.fillRect(QRectF(-buyuk, -buyuk, 2 * buyuk, buyuk), QColor("#1d5fa8"))
        p.fillRect(QRectF(-buyuk, 0, 2 * buyuk, buyuk), QColor("#8a5230"))
        p.setPen(QPen(BEYAZ, 2))
        p.drawLine(QPointF(-buyuk, 0), QPointF(buyuk, 0))
        _yazi(p, 11)
        for derece in range(-90, 91, 10):
            # Roll yayının altına taşan basamakları çizme
            if derece == 0 or abs(derece - self._pitch) > 18:
                continue
            y = -derece * px
            p.setPen(QPen(BEYAZ, 1.5))
            p.drawLine(QPointF(-22, y), QPointF(22, y))
            _metin(p, 36, y, str(abs(derece)), BEYAZ, 30, 16)
            _metin(p, -36, y, str(abs(derece)), BEYAZ, 30, 16)
        p.restore()
        r = h / 2 - 8
        p.setPen(QPen(BEYAZ, 2))
        for aci in (-45, -30, -20, -10, 0, 10, 20, 30, 45):
            a = math.radians(aci)
            boy = 9 if aci % 30 == 0 else 5
            p.drawLine(QPointF(r * math.sin(a), -r * math.cos(a)),
                       QPointF((r - boy) * math.sin(a), -(r - boy) * math.cos(a)))
        p.restore()
        # Sabit parçalar: araç sembolü ve roll işareti
        cx, cy = w / 2, h / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TURUNCU)
        p.drawPolygon(QPolygonF([QPointF(cx, 19), QPointF(cx - 6, 30), QPointF(cx + 6, 30)]))
        p.drawRect(QRectF(cx - 70, cy - 2, 42, 4))
        p.drawRect(QRectF(cx + 28, cy - 2, 42, 4))
        p.drawEllipse(QPointF(cx, cy), 3, 3)


class Kadran(Gosterge):
    """İbreli yay kadran (roll ve pitch için)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._deger = None
        self._ad = ""
        self._sinir = 30

    def kur(self, ad, sinir):
        self._ad, self._sinir = ad, sinir

    def ayarla(self, deger):
        self._deger = deger
        self.update()

    def ciz(self, p, w, h):
        cx, cy = w / 2, h * 0.80
        r = min(w / 2 - 14, h * 0.60)
        yay = 65                         # yayın her iki yana açıklığı (derece)

        def nokta(oran, yaricap):
            a = math.radians(oran * yay)
            return QPointF(cx + yaricap * math.sin(a), cy - yaricap * math.cos(a))

        _yazi(p, 10)
        for i in range(-3, 4):
            p.setPen(QPen(BEYAZ, 1.5))
            p.drawLine(nokta(i / 3, r), nokta(i / 3, r - 7))
            if i % 3 == 0:
                n = nokta(i / 3, r + 8)
                _metin(p, n.x(), n.y(), str(round(i / 3 * self._sinir)), SOLUK, 30, 14)
        _yazi(p, 12)
        p.setPen(SOLUK)
        p.drawText(QRectF(6, h - 21, w / 2, 18), Qt.AlignmentFlag.AlignLeft, self._ad)
        _yazi(p, 15, True)
        p.setPen(SOLUK if self._deger is None else YESIL)
        p.drawText(QRectF(w / 2, h - 23, w / 2 - 6, 20), Qt.AlignmentFlag.AlignRight,
                   "--" if self._deger is None else f"{self._deger:+.1f}°")
        if self._deger is not None:
            oran = max(-1.0, min(1.0, self._deger / self._sinir))
            p.setPen(QPen(YESIL, 3))
            p.drawLine(nokta(oran, 6), nokta(oran, r - 9))


class DerinlikGostergesi(Gosterge):
    """Dikey derinlik cetveli. Ölçek derinliğe göre kendiliğinden büyür."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._d = self._hedef = None

    def ayarla(self, derinlik, hedef=None):
        self._d, self._hedef = derinlik, hedef
        self.update()

    def ciz(self, p, w, h):
        en_derin = max(self._d or 0, self._hedef or 0)
        olcek = next((o for o in (2, 5, 10, 20, 50) if en_derin <= o * 0.95), 100)
        ust, alt, x = 14, h - 14, w * 0.46

        def y(m):
            return ust + (alt - ust) * max(0.0, min(1.0, m / olcek))

        if self._d is not None:
            su = QLinearGradient(0, ust, 0, alt)
            su.setColorAt(0, QColor("#2f8fd0"))
            su.setColorAt(1, QColor("#0c2f55"))
            p.fillRect(QRectF(x, ust, 14, y(self._d) - ust), su)
        p.setPen(QPen(CERCEVE, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(x, ust, 14, alt - ust))
        _yazi(p, 11)
        for i in range(5):
            m = olcek * i / 4
            p.setPen(QPen(BEYAZ, 1.5))
            p.drawLine(QPointF(x - 7, y(m)), QPointF(x, y(m)))
            p.setPen(BEYAZ)
            p.drawText(QRectF(0, y(m) - 8, x - 10, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{m:g}")
        p.setPen(Qt.PenStyle.NoPen)
        for deger, renk in ((self._hedef, TURUNCU), (self._d, YESIL)):
            if deger is not None:
                yy = y(deger)
                p.setBrush(renk)
                p.drawPolygon(QPolygonF([QPointF(x + 15, yy), QPointF(x + 28, yy - 7),
                                         QPointF(x + 28, yy + 7)]))


class Motorlar(Gosterge):
    """Üstten araç görünümü. Oklar itme yönünü, halka gücü gösterir."""

    # ad, x, y (araç merkezine göre), pozitif itme yönü (0 = ileri, saat yönü +).
    # Dikey motorlarda yön None. mixer.py'deki tablo ile aynı varsayım.
    YERLER = (("M1", 1, -1, -45), ("M2", -1, -1, 45), ("M3", 1, 1, 45),
              ("M4", -1, 1, -45), ("M5", 1, 0, None), ("M6", -1, 0, None))

    def __init__(self, parent=None):
        super().__init__(parent)
        self._o = None

    def ayarla(self, degerler):
        """6 değer, yüzde (-100..100); telemetrideki "o" alanı."""
        self._o = degerler if degerler is not None and len(degerler) == 6 else None
        self.update()

    def ciz(self, p, w, h):
        cx, cy = w / 2, h / 2
        r = min(h / 9.2, w / 11)
        dx, dy = w * 0.27, h * 0.30
        govde = QPainterPath()
        govde.addRoundedRect(QRectF(cx - dx * 0.55, cy - dy * 1.15, dx * 1.1, dy * 2.3), 8, 8)
        p.setPen(QPen(CERCEVE, 1.5))
        p.setBrush(QColor("#1c1c1c"))
        p.drawPath(govde)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(KIRMIZI)              # ön işareti
        p.drawPolygon(QPolygonF([QPointF(cx, cy - dy * 1.02), QPointF(cx - 8, cy - dy * 1.02 + 14),
                                 QPointF(cx + 8, cy - dy * 1.02 + 14)]))
        _yazi(p, 11)
        _metin(p, cx, cy - dy * 1.02 + 23, "ÖN", SOLUK)

        for i, (ad, sx, sy, yon) in enumerate(self.YERLER):
            deger = None if self._o is None else self._o[i]
            x, y = cx + sx * dx, cy + sy * dy
            p.setBrush(SIYAH)
            p.setPen(QPen(QColor("#3c3c3c"), 5))
            p.drawEllipse(QPointF(x, y), r, r)
            if deger:
                p.setPen(QPen(YESIL if deger > 0 else TURUNCU, 5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                # Qt yay birimi 1/16 derece; saat 12'den başlar
                p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), 90 * 16,
                          int(-deger / 100 * 360 * 16))
            self._ok(p, x, y, r, yon, deger)
            # Yazılar halkanın dış yanında: ok ile üst üste binmesin
            tx = x + sx * (r + 20)
            _yazi(p, 11)
            _metin(p, tx, y - 8, ad, SOLUK, 40, 16)
            _yazi(p, 13, True)
            _metin(p, tx, y + 7, "--" if deger is None else str(round(deger)),
                   SOLUK if deger is None else BEYAZ, 40, 18)

    @staticmethod
    def _ok(p, x, y, r, yon, deger):
        renk = SOLUK if not deger else (YESIL if deger > 0 else TURUNCU)
        p.save()
        p.translate(x, y)
        p.setPen(QPen(renk, 2))
        p.setBrush(renk)
        if yon is None:
            # Dikey motor: nokta = yukarı iter (bize doğru), çarpı = aşağı iter
            k = r * 0.35
            if deger and deger < 0:
                p.drawLine(QPointF(-k, -k), QPointF(k, k))
                p.drawLine(QPointF(-k, k), QPointF(k, -k))
            else:
                p.drawEllipse(QPointF(0, 0), k * 0.7, k * 0.7)
        else:
            p.rotate(yon + (180 if deger and deger < 0 else 0))
            b = r * 0.6
            p.drawLine(QPointF(0, b), QPointF(0, -b * 0.4))
            p.drawPolygon(QPolygonF([QPointF(0, -b), QPointF(-b * 0.45, -b * 0.25),
                                     QPointF(b * 0.45, -b * 0.25)]))
        p.restore()


class Kumanda(Gosterge):
    """Kumanda eksenleri: ortadan iki yana dolan çubuklar (-1..1)."""

    EKSENLER = (("İleri", "surge"), ("Yan", "sway"), ("Dikey", "heave"), ("Dönüş", "yaw"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self._e = None

    def ayarla(self, eksenler):
        """{"surge": .., "sway": .., "heave": .., "yaw": ..} ya da kumanda yoksa None."""
        self._e = eksenler
        self.update()

    def ciz(self, p, w, h):
        satir = (h - 8) / len(self.EKSENLER)
        x0, x1 = 56, w - 50
        orta, yarim = (x0 + x1) / 2, (x1 - x0) / 2
        for i, (ad, anahtar) in enumerate(self.EKSENLER):
            y = 4 + satir * (i + 0.5)
            deger = None if self._e is None else self._e.get(anahtar, 0.0)
            _yazi(p, 12)
            p.setPen(BEYAZ)
            p.drawText(QRectF(8, y - 9, x0 - 10, 18), Qt.AlignmentFlag.AlignVCenter, ad)
            p.fillRect(QRectF(x0, y - 5, x1 - x0, 10), QColor("#2a2a2a"))
            if deger is not None:
                deger = max(-1.0, min(1.0, deger))
                p.fillRect(QRectF(orta, y - 5, yarim * deger, 10).normalized(), TURUNCU)
            p.fillRect(QRectF(orta - 1, y - 8, 2, 16), BEYAZ)
            _metin(p, w - 25, y, "--" if deger is None else f"{deger:+.2f}",
                   SOLUK if deger is None else TURUNCU, 46, 18)
