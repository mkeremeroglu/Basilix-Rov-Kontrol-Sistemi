"""Blokla görev kurma alanı: soldaki paletten sürükle, ortada sırala."""
from PyQt6.QtCore import QLocale, QMimeData, QPoint, QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QApplication, QDoubleSpinBox, QHBoxLayout, QLabel,
                             QPushButton, QSpinBox, QVBoxLayout, QWidget)

import gorev

MIME = "application/x-basilix-blok"
ADIM = 50          # iki blok arası dikey mesafe
DIS = 8            # alttaki çıkıntının boyu

RENK = {"dal": "#1d66b0", "in": "#1d66b0", "cik": "#1d66b0", "git": "#2c7d2a",
        "sag": "#7a45a8", "sol": "#7a45a8", "bekle": "#6b6b6b"}
# Metinler olduğu gibi yazılır, tek elemanlı demetler sayı kutusu olur
METIN = {
    "dal": (("metre",), "metre derinliğe dal"),
    "in": (("metre",), "metre daha in"),
    "git": (("saniye",), "saniye", ("yon",), "başa  %", ("hiz",), "hızda git"),
    "sag": ("Sağa", ("derece",), "dön"),
    "sol": ("Sola", ("derece",), "dön"),
    "bekle": (("saniye",), "saniye bekle"),
    "cik": ("Yüzeye çık",),
}


class _TekerleksizKutu:
    """Sayfayı kaydırırken bloktaki sayı değişmesin."""

    def wheelEvent(self, olay):
        olay.ignore()


class TamSayi(_TekerleksizKutu, QSpinBox):
    pass


class Ondalik(_TekerleksizKutu, QDoubleSpinBox):
    def __init__(self):
        super().__init__()
        yerel = QLocale.c()
        yerel.setNumberOptions(QLocale.NumberOption.RejectGroupSeparator)
        self.setLocale(yerel)

    def keyPressEvent(self, olay):
        if olay.text() == ",":            # Türkçe ondalık virgülü
            self.lineEdit().insert(".")
        else:
            super().keyPressEvent(olay)


class BlokKart(QWidget):
    """Tek blok. Palette örnek olarak, görev alanında düzenlenebilir olarak durur."""

    degisti = pyqtSignal()
    silinsin = pyqtSignal()
    tiklandi = pyqtSignal()

    def __init__(self, blok, palet=False, parent=None):
        super().__init__(parent)
        self.blok = dict(blok)
        self.palet = palet
        self.durum = ""                   # "", "aktif", "bitti"
        self.kilitli = False
        self._no = 0
        self._bas = None
        self.setFixedHeight(ADIM + DIS)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        satir = QHBoxLayout(self)
        satir.setContentsMargins(12, DIS, 10, DIS)
        satir.setSpacing(6)
        self._no_lbl = QLabel()
        self._no_lbl.setFixedWidth(24)
        self._no_lbl.setVisible(not palet)
        satir.addWidget(self._no_lbl)
        self.kutular = {}
        if palet:
            satir.addWidget(QLabel(self._ornek()))
        else:
            for parca in METIN[blok["tip"]]:
                satir.addWidget(QLabel(parca) if isinstance(parca, str) else self._kutu(parca[0]))
        satir.addStretch()
        if not palet:
            self.sil_btn = QPushButton("✕")
            self.sil_btn.setFixedSize(30, 28)
            self.sil_btn.setStyleSheet("padding:0;")
            self.sil_btn.setToolTip("Bloğu sil")
            self.sil_btn.setCursor(Qt.CursorShape.ArrowCursor)
            self.sil_btn.clicked.connect(self.silinsin)
            satir.addWidget(self.sil_btn)
        for etiket in self.findChildren(QLabel):
            etiket.setStyleSheet("font-size:14px; font-weight:bold; color:white;")

    def _ornek(self):
        if self.blok["tip"] == "git":
            return "… sn … başa %… git"
        return " ".join(p if isinstance(p, str) else "…" for p in METIN[self.blok["tip"]])

    def _kutu(self, alan):
        en_az, en_cok, _ = gorev.ALANLAR[self.blok["tip"]][alan]
        if alan == "metre":
            k = Ondalik()
            k.setSingleStep(0.1)
        else:
            k = TamSayi()
        if alan == "yon":
            k.setRange(-1, en_cok)        # -1 kutuda "şimdiki yön" olarak görünür
            k.setSpecialValueText("şimdiki yön")
            k.setSuffix("°")
            k.setValue(-1 if self.blok[alan] is None else round(self.blok[alan]))
            k.setFixedWidth(155)
        else:
            k.setRange(en_az, en_cok)
            if alan == "derece":
                k.setSuffix("°")
            k.setValue(self.blok[alan] if alan == "metre" else round(self.blok[alan]))
            k.setFixedWidth(88)
        k.setCursor(Qt.CursorShape.ArrowCursor)
        k.valueChanged.connect(lambda deger: self._yaz(alan, deger))
        self.kutular[alan] = k
        return k

    def _yaz(self, alan, deger):
        self.blok[alan] = None if alan == "yon" and deger < 0 else deger
        self.degisti.emit()

    def goster(self, no, durum, kilitli):
        self._no, self.durum, self.kilitli = no, durum, kilitli
        self._no_lbl.setText(str(no))
        self.sil_btn.setEnabled(not kilitli)
        for k in self.kutular.values():
            k.setEnabled(not kilitli)
        self.update()

    def paintEvent(self, _olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, r = self.width() - 1.5, float(ADIM), 5
        # Yapboz parçası: üstte girinti, altta onu dolduran çıkıntı
        yol = QPainterPath(QPointF(1.5, r))
        yol.quadTo(1.5, 1, r + 1.5, 1)
        for x, y in ((28, 1), (34, 1 + DIS), (56, 1 + DIS), (62, 1), (w - r, 1)):
            yol.lineTo(x, y)
        yol.quadTo(w, 1, w, r)
        yol.lineTo(w, h - r)
        yol.quadTo(w, h, w - r, h)
        for x, y in ((62, h), (56, h + DIS - 1), (34, h + DIS - 1), (28, h), (r + 1.5, h)):
            yol.lineTo(x, y)
        yol.quadTo(1.5, h, 1.5, h - r)
        yol.closeSubpath()
        renk = QColor(RENK[self.blok["tip"]])
        if self.durum == "bitti":
            renk = renk.darker(190)
        aktif = self.durum == "aktif"
        p.setPen(QPen(QColor("#ffa733") if aktif else renk.lighter(150), 3 if aktif else 1.2))
        p.setBrush(renk)
        p.drawPath(yol)

    # ---------- sürükleme ----------
    def mousePressEvent(self, olay):
        if olay.button() == Qt.MouseButton.LeftButton and not self.kilitli:
            self._bas = olay.position().toPoint()

    def mouseMoveEvent(self, olay):
        if self._bas is None:
            return
        if ((olay.position().toPoint() - self._bas).manhattanLength()
                < QApplication.startDragDistance()):
            return
        bas, self._bas = self._bas, None
        veri = QMimeData()
        veri.setData(MIME, self.blok["tip"].encode())
        surukle = QDrag(self)
        surukle.setMimeData(veri)
        surukle.setPixmap(self.grab())
        surukle.setHotSpot(QPoint(bas))
        surukle.exec(Qt.DropAction.CopyAction if self.palet else Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, _olay):
        if self._bas is not None:
            self._bas = None
            self.tiklandi.emit()


class Palet(QWidget):
    """Kullanılabilir bloklar. Tıkla: sona ekle. Sürükle: istediğin yere bırak."""

    secildi = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        dikey = QVBoxLayout(self)
        dikey.setContentsMargins(0, 0, 0, 0)
        dikey.setSpacing(4)
        self.kartlar = {}
        for tip in gorev.ALANLAR:
            kart = BlokKart(gorev.yeni_blok(tip), palet=True)
            kart.tiklandi.connect(lambda tip=tip: self.secildi.emit(tip))
            dikey.addWidget(kart)
            self.kartlar[tip] = kart
        dikey.addStretch()


class GorevAlani(QWidget):
    """Görevin blok listesi. Tek doğru kaynak self.kartlar sırasıdır."""

    degisti = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.kartlar = []
        self._bosluk = None               # sürüklerken açılan yerin sırası
        self._suruklenen = None
        self._kilitli = False
        self._yerlestir()

    def bloklar(self):
        return [dict(k.blok) for k in self.kartlar]

    def yukle(self, bloklar):
        for k in self.kartlar:
            k.hide()
            k.deleteLater()
        self.kartlar = []
        for blok in bloklar:
            self._kart_ekle(len(self.kartlar), blok)
        self._bitir()

    def ekle(self, tip, sira=None):
        if self._kilitli:
            return
        self._kart_ekle(len(self.kartlar) if sira is None else sira, gorev.yeni_blok(tip))
        self._bitir()

    def ilerleme(self, calisiyor, adim=None, bitti=False):
        """Yürüyen bloğu vurgular; görev çalışırken düzenlemeyi kilitler."""
        self._kilitli = calisiyor
        for i, k in enumerate(self.kartlar):
            durum = ""
            if adim is not None:
                durum = "bitti" if i < adim or bitti else "aktif" if i == adim else ""
            if (k._no, k.durum, k.kilitli) != (i + 1, durum, calisiyor):
                k.goster(i + 1, durum, calisiyor)

    def _kart_ekle(self, sira, blok):
        kart = BlokKart(blok, parent=self)
        kart.degisti.connect(self.degisti)
        kart.silinsin.connect(lambda: self._sil(kart))
        kart.show()
        self.kartlar.insert(sira, kart)

    def _sil(self, kart):
        self.kartlar.remove(kart)
        kart.hide()
        kart.deleteLater()
        self._bitir()

    def _bitir(self):
        self._yerlestir()
        self.degisti.emit()

    def _yerlestir(self):
        y, sira = 10, 0
        for kart in self.kartlar:
            kart.setVisible(kart is not self._suruklenen)
            if kart is self._suruklenen:
                continue
            if sira == self._bosluk:
                y += ADIM
            kart.setGeometry(10, y, max(100, min(660, self.width() - 20)), ADIM + DIS)
            kart.raise_()                 # girintisi öncekinin çıkıntısına otursun
            y += ADIM
            sira += 1
        for i, kart in enumerate(self.kartlar):
            kart.goster(i + 1, kart.durum, self._kilitli)
        self.setMinimumHeight(y + 2 * ADIM)   # altta bırakacak yer kalsın
        self.update()

    def resizeEvent(self, _olay):
        self._yerlestir()

    def paintEvent(self, _olay):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1b1b1b"))
        if not self.kartlar and self._bosluk is None:
            p.setPen(QColor("#9a9a9a"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                       "Soldaki bloklara tıkla ya da buraya sürükle.\n"
                       "Bloklar yukarıdan aşağıya sırayla çalışır.")
        elif self._bosluk is not None:
            p.setPen(QPen(QColor("#ffa733"), 2, Qt.PenStyle.DashLine))
            p.drawRect(12, 12 + self._bosluk * ADIM,
                       max(96, min(656, self.width() - 24)), ADIM - 4)

    # ---------- bırakma ----------
    def _sira(self, y):
        adet = len(self.kartlar) - (self._suruklenen is not None)
        return max(0, min(adet, int((y - 10) // ADIM)))

    def dragEnterEvent(self, olay):
        if self._kilitli or not olay.mimeData().hasFormat(MIME):
            return
        kaynak = olay.source()
        self._suruklenen = kaynak if kaynak in self.kartlar else None
        olay.acceptProposedAction()

    def dragMoveEvent(self, olay):
        sira = self._sira(olay.position().y())
        if sira != self._bosluk:
            self._bosluk = sira
            self._yerlestir()
        olay.acceptProposedAction()

    def dragLeaveEvent(self, _olay):
        self._bosluk = self._suruklenen = None
        self._yerlestir()

    def dropEvent(self, olay):
        sira, kart = self._sira(olay.position().y()), self._suruklenen
        self._bosluk = self._suruklenen = None
        if self._kilitli:
            self._yerlestir()
            return
        if kart is not None:
            self.kartlar.remove(kart)
            self.kartlar.insert(sira, kart)
        else:
            tip = bytes(olay.mimeData().data(MIME)).decode()
            self._kart_ekle(sira, gorev.yeni_blok(tip))
        olay.acceptProposedAction()
        self._bitir()
