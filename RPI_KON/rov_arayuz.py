"""BASİLİX ROV yüzey arayüzü (PyQt6).

Yerleşim ve stil rov_arayuz.ui içinde, çizimler gostergeler.py içinde,
davranış (hangi buton ne zaman açık, alarmlar, kilitler) burada.

Pencere ağ bilmez. Dışarıyla iki yönlü konuşur:
  içeri : guncelle(telemetri), kumanda_goster(eksenler), video.kare_goster(kare)
  dışarı: aşağıdaki sinyaller
Ağ katmanı (ag_yuzey.py) dosyanın sonunda bunlara bağlanır.

Otonom seyirde pencere sadece blok listesini gönderir. Görevi yürüten taraf (Pi)
telemetriye GorevYurutucu.ozet() çıktısını "gorev" alanı olarak ekler.

Gerçek araç ve kumanda:  python rov_arayuz.py
Demo (araçsız, ağsız):   python rov_arayuz.py --demo
"""
import ipaddress
import math
import sys
import time
from pathlib import Path

from PyQt6 import uic
from PyQt6.QtCore import QEvent, QLocale, QSettings, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                             QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox)

import gorev

KLASOR = Path(__file__).resolve().parent

BAGLANTI_SURESI = 1.0     # telemetri bundan eskiyse bağlantı yok sayılır (sn)
ARM_BASMA_MS = 1000       # yanlışlıkla ARM olmasın diye basılı tutma süresi

# Alarm eşikleri: (uyarı, alarm). BAŞLANGIÇ TAHMİNİ, donanımda ayarlanacak.
SICAKLIK_ESIK = (50, 60)  # °C
NEM_ESIK = (70, 85)       # %

# Bağlantı penceresinin ilk değerleri; kullanıcı değiştirince hatırlanır
VARSAYILAN_IP = "192.168.1.50"
VARSAYILAN_PORT = 5005        # komut/telemetri (UDP), ag_arac.py ile aynı olmalı
VARSAYILAN_KAMERA_PORT = 8554 # MediaMTX


class BaglantiPenceresi(QDialog):
    """Aracın adresini gösterir ve değiştirir."""

    def __init__(self, ayar, durum, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ROV bağlantısı")
        self.setMinimumWidth(400)
        self.ip = QLineEdit(ayar["ip"])
        self.port = self._port_kutusu(ayar["port"])
        self.kamera_port = self._port_kutusu(ayar["kamera_port"])
        self.kamera_lbl = QLabel()
        self.hata_lbl = QLabel()
        self.hata_lbl.setStyleSheet("color:#ff8a80; font-weight:bold;")
        self.tamam_btn = QPushButton("Bağlan")
        vazgec = QPushButton("Vazgeç")
        self.tamam_btn.setDefault(True)
        self.tamam_btn.clicked.connect(self.accept)
        vazgec.clicked.connect(self.reject)
        butonlar = QHBoxLayout()
        butonlar.addWidget(vazgec)
        butonlar.addWidget(self.tamam_btn)

        form = QFormLayout(self)
        form.setVerticalSpacing(10)
        form.addRow("Durum", QLabel(durum))
        form.addRow("IP adresi", self.ip)
        form.addRow("Port (UDP)", self.port)
        form.addRow("Kamera portu (RTSP)", self.kamera_port)
        form.addRow("Kamera adresi", self.kamera_lbl)
        form.addRow(self.hata_lbl)
        form.addRow(butonlar)
        self.ip.textChanged.connect(self._denetle)
        self.kamera_port.valueChanged.connect(self._denetle)
        self._denetle()

    @staticmethod
    def _port_kutusu(deger):
        k = QSpinBox()
        k.setRange(1, 65535)
        k.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        k.setValue(deger)
        return k

    def ayar(self):
        return {"ip": self.ip.text().strip(), "port": self.port.value(),
                "kamera_port": self.kamera_port.value()}

    def _denetle(self):
        try:
            ipaddress.IPv4Address(self.ip.text().strip())
            gecerli = True
        except ValueError:
            gecerli = False
        self.tamam_btn.setEnabled(gecerli)
        self.hata_lbl.setText("" if gecerli else "Geçerli bir IP yaz, örnek: 192.168.1.50")
        self.kamera_lbl.setText(kamera_adresi(self.ayar()) if gecerli else "--")


def kamera_adresi(ayar):
    return f"rtsp://{ayar['ip']}:{ayar['kamera_port']}/rov"


class Pencere(QMainWindow):
    arm_istegi = pyqtSignal()
    disarm_istegi = pyqtSignal()
    acil_durdur = pyqtSignal()
    derinlik_kilidi = pyqtSignal(object)   # hedef (m) ya da None = bırak
    yon_kilidi = pyqtSignal(object)        # hedef (derece) ya da None = bırak
    baglan_istegi = pyqtSignal(dict)       # {"ip", "port", "kamera_port"}
    gorev_baslat = pyqtSignal(list)        # blok listesi (bkz. gorev.py)
    gorev_durdur = pyqtSignal()
    derinlik_sifirla = pyqtSignal()
    kol_istegi = pyqtSignal(bool)          # True = aç, False = kapat

    def __init__(self, ayar_deposu=None):
        super().__init__()
        self._depo = ayar_deposu or QSettings("BASILIX", "ROV")
        uic.loadUi(KLASOR / "rov_arayuz.ui", self)
        self.roll_kadran.kur("Roll", 45)
        self.pitch_kadran.kur("Pitch", 45)

        self._tel = {}
        self._tel_zamani = None            # Arduino verisinin ölçüldüğü an
        self._paket_zamani = None          # Pi'den son paketin geldiği an
        self._araniyor = False
        self._eksenler = None
        self._armli = False
        self._derinlik_elle = False        # hedefi operatör mü yazdı?
        self._yon_elle = False
        self._sure_basi = None
        self._gorev = {}                   # araçtan gelen görev özeti
        self._gorev_calisiyor = False
        self._kilit_no = {}                # çubukla değişen hedefleri izlemek için
        self._gorev_hata = None            # görev geçersizse sebebi

        self._arm_sayac = QTimer(self, singleShot=True, interval=ARM_BASMA_MS)
        self._arm_sayac.timeout.connect(self._arm_iste)
        self.arm_btn.pressed.connect(self._arm_sayac.start)
        self.arm_btn.released.connect(self._arm_sayac.stop)
        self.disarm_btn.clicked.connect(self._disarm)
        self.dur_btn.clicked.connect(self._acil)
        QShortcut(QKeySequence("Esc"), self, activated=self._acil)

        self.derinlik_btn.clicked.connect(self._derinlik_tikla)
        self.yon_btn.clicked.connect(self._yon_tikla)
        self.derinlik_sp.valueChanged.connect(self._derinlik_sp_degisti)
        self.yon_sp.valueChanged.connect(self._yon_sp_degisti)
        self.derinlik_al_btn.clicked.connect(self._derinlik_al)
        self.yon_al_btn.clicked.connect(self._yon_al)
        # Ondalık ayracı hep nokta olsun. Binlik ayraç reddedilir: yoksa
        # "1,5" yazınca 15 metre anlaşılabilir.
        yerel = QLocale.c()
        yerel.setNumberOptions(QLocale.NumberOption.RejectGroupSeparator)
        self.derinlik_sp.setLocale(yerel)
        for sp in (self.derinlik_sp, self.yon_sp):
            sp.installEventFilter(self)
            sp.lineEdit().installEventFilter(self)

        self.sekme_pilot_btn.clicked.connect(lambda: self.sayfalar.setCurrentIndex(0))
        self.sekme_otonom_btn.clicked.connect(lambda: self.sayfalar.setCurrentIndex(1))
        self.palet.secildi.connect(self._blok_ekle)
        self.gorev_alani.degisti.connect(self._gorev_degisti)
        self.gorev_baslat_btn.clicked.connect(self._gorev_baslat)
        self.gorev_durdur_btn.clicked.connect(self.gorev_durdur)
        self.gorev_kaydet_btn.clicked.connect(self._gorev_kaydet)
        self.gorev_ac_btn.clicked.connect(self._gorev_ac)
        self.gorev_temizle_btn.clicked.connect(self._gorev_temizle)
        self._gorev_degisti()

        self.derinlik_sifirla_btn.clicked.connect(self.derinlik_sifirla)
        self.kol_btn.clicked.connect(self._kol_tikla)
        self.baglan_btn.clicked.connect(self._baglan)
        self.sure_btn.toggled.connect(self._sure_degisti)

        # Veri gelmese de ekran tazelenmeli; yoksa bağlantı kopunca
        # son değerler canlıymış gibi ekranda kalır.
        self._zamanlayici = QTimer(self, interval=100)
        self._zamanlayici.timeout.connect(self._yenile)
        self._zamanlayici.start()
        self._yenile()

    # ---------- dışarıdan gelen veri ----------
    def guncelle(self, telemetri):
        """arduino_kopru.telemetri() biçiminde sözlük alır."""
        self._tel = dict(telemetri)
        self._paket_zamani = time.monotonic()
        yas = telemetri.get("yas")         # None: Arduino'dan hiç veri gelmedi
        self._tel_zamani = None if yas is None else self._paket_zamani - yas
        self._yenile()

    def komut_ulasmadi(self, _ad):
        """Araç komutu onaylamadı; ekranda kilitliymiş gibi durmasın."""
        self._kilitleri_birak()

    def kumanda_goster(self, eksenler):
        """-1..1 eksen sözlüğü; kumanda takılı değilse None."""
        self._eksenler = eksenler
        self.kumanda.ayarla(eksenler)

    def kumanda_tusu(self, ad, basildi):
        """Kumanda tuşları ekrandaki butonların aynısını yapar (aynı kurallar geçerli)."""
        if ad == "arm":
            if basildi and self.arm_btn.isEnabled():
                self._arm_sayac.start()
            elif not basildi:
                self._arm_sayac.stop()
        elif basildi:
            {"disarm": self._disarm, "acil": self._acil,
             "derinlik": self.derinlik_btn.click, "yon": self.yon_btn.click,
             "kol": self.kol_btn.click}[ad]()

    # ---------- ekran ----------
    def _yas(self):
        return None if self._tel_zamani is None else time.monotonic() - self._tel_zamani

    def _yenile(self):
        yas = self._yas()
        bagli = yas is not None and yas < BAGLANTI_SURESI
        t = self._tel if bagli else {}     # bağlantı yoksa bütün değerler "--" olur

        armli = t.get("a") is True
        if self._armli and not armli:      # ARM düştü ya da bağlantı koptu
            self._kilitleri_birak()
        self._armli = armli

        d, x = t.get("d"), t.get("x")
        self._gorev_izle(t.get("gorev") or {}, armli)
        kilit = t.get("kilit") or {}
        self._cubuk_hedefi(kilit.get("derinlik"), "derinlik", self.derinlik_btn, self.derinlik_sp)
        self._cubuk_hedefi(kilit.get("yon"), "yon", self.yon_btn, self.yon_sp)
        calisiyor = self._gorev_calisiyor
        if armli and d is None and self.derinlik_btn.isChecked():
            self._derinlik_birak()
        if armli and x is None and self.yon_btn.isChecked():
            self._yon_birak()

        pi_var = (self._paket_zamani is not None
                  and time.monotonic() - self._paket_zamani < BAGLANTI_SURESI)
        self._durum(self.baglanti_lbl, "BAĞLI" if bagli else "ARDUINO YOK" if pi_var
                    else "ARANIYOR" if self._araniyor else "BAĞLANTI YOK",
                    "iyi" if bagli else "alarm")
        if bagli and not armli and t.get("arm_red"):
            self._durum(self.arm_lbl, "ARM REDDEDİLDİ", "alarm")
        else:
            self._durum(self.arm_lbl,
                        "ARM BİLİNMİYOR" if not bagli else "ARMED" if armli else "DISARMED",
                        "uyari" if armli else "iyi" if bagli else "bos")
        kilitler = [ad for ad, b in (("DERİNLİK", self.derinlik_btn), ("YÖN", self.yon_btn))
                    if b.isChecked()]
        if not bagli:
            self._durum(self.mod_lbl, "MOD BİLİNMİYOR", "bos")
        elif calisiyor:
            g = self._gorev
            self._durum(self.mod_lbl, f"OTONOM {g['adim'] + 1}/{g['toplam']}", "uyari")
        elif armli and t.get("notr_bekle") and self._eksenler is not None:
            self._durum(self.mod_lbl, "ÇUBUKLARI BIRAK", "uyari")
        else:
            self._durum(self.mod_lbl, "OTO " + " + ".join(kilitler) if kilitler else "MANUEL",
                        "uyari" if kilitler else "bos")

        # DISARM ve ACİL DURDUR hiçbir zaman kapatılmaz
        self.arm_btn.setEnabled(bagli and not armli)
        self.derinlik_btn.setEnabled(armli and d is not None and not calisiyor)
        self.yon_btn.setEnabled(armli and x is not None and not calisiyor)

        self.kol_btn.setEnabled(armli)
        self.kol_btn.setText("Kolu kapat" if t.get("kol_acik") else "Kolu aç")

        # Sıfırlama sadece yüzeyde anlamlı; Pi aynı kuralı ayrıca denetler
        self.derinlik_sifirla_btn.setEnabled(bagli and not armli and d is not None)
        self.derinlik_sifirla_btn.setText("Sıfırlandı ✓" if t.get("d_sifir") else "Yüzeyde sıfırla")

        # Hedef kutusu, operatör bir şey yazmadıkça ölçülen değeri izler.
        # Böylece kilide basınca araç bulunduğu yerde kalır, 0'a gitmez.
        self._izle(self.derinlik_sp, d, self._derinlik_elle or self.derinlik_btn.isChecked())
        self._izle(self.yon_sp, None if x is None else round(x) % 360,
                   self._yon_elle or self.yon_btn.isChecked())

        if calisiyor:                      # hedefleri görev belirliyor
            d_hedef, x_hedef = self._gorev.get("derinlik"), self._gorev.get("yon")
        else:
            d_hedef = self.derinlik_sp.value() if self.derinlik_btn.isChecked() else None
            x_hedef = self.yon_sp.value() if self.yon_btn.isChecked() else None
            # Pilot çubuğu iterken kilit askıda; hedef işaretini gösterme
            if kilit and kilit["derinlik"][1] is None:
                d_hedef = None
            if kilit and kilit["yon"][1] is None:
                x_hedef = None
        self.video.ayarla(x, x_hedef)
        self.derinlik_gosterge.ayarla(d, d_hedef)
        self._gorev_ekrani(bagli, armli, d is not None and x is not None)
        self.ufuk.ayarla(t.get("y"), t.get("z"))
        self.roll_kadran.ayarla(t.get("y"))
        self.pitch_kadran.ayarla(t.get("z"))
        self.motorlar.ayarla(t.get("o"))

        self._yaz(self.d_deger, d, "{:.2f} m")
        self._yaz(self.x_deger, None if x is None else round(x) % 360, "{:03d}°")
        self._yaz(self.s_deger, t.get("s"), "{:.1f} °C")
        self._yaz(self.p_deger, t.get("p"), "{:.0f} hPa")
        self._yaz(self.n_deger, t.get("n"), "%{:.0f}")
        self._yaz(self.k_deger, t.get("k"), "{:.0f}°")
        self._yaz(self.yas_deger, yas, "{:.1f} sn")
        if self._sure_basi is not None:
            sn = int(time.monotonic() - self._sure_basi)
            self.sure_label.setText(f"{sn // 60:02d}:{sn % 60:02d}")
        self._alarmlar(bagli, t)

    def _cubuk_hedefi(self, bilgi, ad, btn, sp):
        """Pilot çubukla yer değiştirince araç yeni hedefe kilitlenir; kutu da onu
        göstersin. Her pakette değil, sadece sayaç değişince yaz: yoksa operatörün
        yeni yazdığı hedefi yoldaki eski paket geri alır."""
        if bilgi is None:
            return
        no, hedef = bilgi
        onceki, self._kilit_no[ad] = self._kilit_no.get(ad), no
        if onceki is not None and no != onceki and hedef is not None and btn.isChecked():
            self._sp_yaz(sp, round(hedef) % 360 if ad == "yon" else hedef)

    def _alarmlar(self, bagli, t):
        def var(deger):
            return "bos" if not bagli else "alarm" if deger is None else "iyi"

        def esik(deger, sinirlar):
            if deger is None:
                return "bos"
            return "alarm" if deger >= sinirlar[1] else "uyari" if deger >= sinirlar[0] else "iyi"

        for etiket, durum in (
                (self.al_baglanti, "iyi" if bagli else "alarm"),
                (self.al_kamera, "iyi" if self.video.kamera_canli() else "alarm"),
                (self.al_kumanda, "alarm" if self._eksenler is None else "iyi"),
                (self.al_imu, var(t.get("x"))),
                (self.al_derinlik, var(t.get("d"))),
                (self.al_ortam, var(t.get("s"))),
                (self.al_sicaklik, esik(t.get("s"), SICAKLIK_ESIK)),
                (self.al_nem, esik(t.get("n"), NEM_ESIK))):
            self._durum(etiket, None, durum)

    @staticmethod
    def _yaz(etiket, deger, bicim):
        etiket.setText("--" if deger is None else bicim.format(deger))

    @staticmethod
    def _durum(etiket, metin, durum):
        """Renk .ui'daki stil sayfasından gelir: QLabel[durum="alarm"] gibi."""
        if metin is not None:
            etiket.setText(metin)
        if etiket.property("durum") != durum:
            etiket.setProperty("durum", durum)
            etiket.style().unpolish(etiket)   # stil yeniden hesaplansın
            etiket.style().polish(etiket)

    @staticmethod
    def _izle(sp, deger, sabit):
        if sabit or deger is None or sp.hasFocus():
            return
        sp.blockSignals(True)              # bu değişiklik operatörden değil
        sp.setValue(deger)
        sp.blockSignals(False)

    # ---------- bağlantı ----------
    def baglanti_ayari(self):
        def sayi(ad, varsayilan):
            try:
                return int(self._depo.value(ad, varsayilan))
            except (TypeError, ValueError):
                return varsayilan
        return {"ip": str(self._depo.value("ip", VARSAYILAN_IP)),
                "port": sayi("port", VARSAYILAN_PORT),
                "kamera_port": sayi("kamera_port", VARSAYILAN_KAMERA_PORT)}

    def _baglan(self):
        kutu = BaglantiPenceresi(self.baglanti_ayari(), self.baglanti_lbl.text(), self)
        if not kutu.exec():
            return
        ayar = kutu.ayar()
        for ad, deger in ayar.items():
            self._depo.setValue(ad, deger)
        if self.receivers(self.baglan_istegi) == 0:
            QMessageBox.information(self, "ROV bağlantısı",
                                    "Adres kaydedildi. Demo modunda araca bağlanılmaz.")
            return
        self._araniyor = True
        self.baglan_istegi.emit(ayar)

    # ---------- otonom seyir ----------
    def _gorev_izle(self, g, armli):
        """Görevin durumunu sadece araçtan gelen özet belirler."""
        onceki, self._gorev = self._gorev_calisiyor, g
        self._gorev_calisiyor = g.get("durum") == "calisiyor"
        if onceki and g and not self._gorev_calisiyor and armli:
            # Görev bitti: araç son hedefte bekliyor. Kilitleri devral ki
            # pilot görsün ve isterse bıraksın.
            if g.get("derinlik") is not None:
                self._sp_yaz(self.derinlik_sp, g["derinlik"])
                self.derinlik_btn.setChecked(True)
                self.derinlik_kilidi.emit(self.derinlik_sp.value())
            if g.get("yon") is not None:
                self._sp_yaz(self.yon_sp, round(g["yon"]) % 360)
                self.yon_btn.setChecked(True)
                self.yon_kilidi.emit(self.yon_sp.value())

    def _gorev_ekrani(self, bagli, armli, sensor):
        g, calisiyor = self._gorev, self._gorev_calisiyor
        engel = (self._gorev_hata or (None if bagli else "Araç bağlı değil")
                 or (None if armli else "Önce ARM et")
                 or (None if sensor else "Yön ya da derinlik sensörü yok"))
        self.gorev_baslat_btn.setEnabled(engel is None and not calisiyor)
        for b in (self.gorev_ac_btn, self.gorev_temizle_btn, self.palet):
            b.setEnabled(not calisiyor)
        durum = g.get("durum")
        # Sonuç, görev düzenlenene kadar ekranda ve bloklarda kalır
        goster = durum is not None and (calisiyor or not self._gorev_duzenlendi)
        self.gorev_alani.ilerleme(calisiyor, g["adim"] if goster else None, durum == "bitti")

        bilgi = []
        if goster:
            ad = {"calisiyor": f"ÇALIŞIYOR {g['adim'] + 1}/{g['toplam']}", "bitti": "TAMAMLANDI",
                  "durduruldu": "DURDURULDU", "hata": "İPTAL EDİLDİ"}[durum]
            self._durum(self.gorev_durum_lbl, ad,
                        {"calisiyor": "uyari", "bitti": "iyi"}.get(durum, "alarm"))
            if g.get("sebep"):
                bilgi.append(g["sebep"])
        else:
            self._durum(self.gorev_durum_lbl, "HAZIR DEĞİL" if engel else "HAZIR",
                        "bos" if engel else "iyi")
        if not calisiyor:
            if engel:
                bilgi.append(engel)
            bloklar = self.gorev_alani.kartlar
            if bloklar and bloklar[-1].blok["tip"] != "cik":
                bilgi.append("Not: Görev yüzeye çıkmadan bitiyor. Araç son derinlikte bekler.")
            if bagli and self._tel.get("d_sifir") is False:
                bilgi.append("Not: Derinlik henüz yüzeyde sıfırlanmadı.")
        metin = "\n\n".join(bilgi)
        if self.gorev_bilgi_lbl.text() != metin:
            self.gorev_bilgi_lbl.setText(metin)

    def _gorev_degisti(self):
        self._gorev_duzenlendi = True
        try:
            gorev.dogrula(self.gorev_alani.bloklar())
            self._gorev_hata = None
        except ValueError as e:
            self._gorev_hata = str(e)

    def _blok_ekle(self, tip):
        self.gorev_alani.ekle(tip)
        # Yerleşim bitince en alta kaydır, eklenen blok görünsün
        cubuk = self.gorev_kaydir.verticalScrollBar()
        QTimer.singleShot(0, lambda: cubuk.setValue(cubuk.maximum()))

    def _gorev_baslat(self):
        self._kilitleri_birak()
        self._gorev_duzenlendi = False
        self.gorev_baslat.emit(self.gorev_alani.bloklar())
        self.sekme_pilot_btn.click()       # görev boyunca pilot kamerayı görsün

    def _gorev_kaydet(self):
        yol, _ = QFileDialog.getSaveFileName(self, "Görevi kaydet", "gorev.json", "Görev (*.json)")
        if yol:
            try:
                gorev.kaydet(yol, self.gorev_alani.bloklar())
            except OSError as e:
                QMessageBox.warning(self, "Kaydedilemedi", str(e))

    def _gorev_ac(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Görev aç", "", "Görev (*.json)")
        if yol:
            try:
                self.gorev_alani.yukle(gorev.yukle(yol))
            except (OSError, ValueError) as e:   # bozuk JSON da ValueError'dır
                QMessageBox.warning(self, "Açılamadı", str(e))

    def _gorev_temizle(self):
        if self.gorev_alani.kartlar and QMessageBox.question(
                self, "Tümünü sil", "Görevdeki bütün bloklar silinsin mi?"
        ) == QMessageBox.StandardButton.Yes:
            self.gorev_alani.yukle([])

    # ---------- komutlar ----------
    def _arm_iste(self):
        self._kilitleri_birak()            # köprüdeki arm() da kilitleri sıfırlıyor
        self.arm_istegi.emit()

    def _disarm(self):
        self.disarm_istegi.emit()          # önce durdur, sonra ekranı düzelt
        self._kilitleri_birak()

    def _acil(self):
        self.acil_durdur.emit()
        self._arm_sayac.stop()
        self._kilitleri_birak()

    def _kol_tikla(self):
        # "Tersine çevir" değil, istenen durumu yolla: paket kaybolsa da
        # ekran ile kol ters düşmez
        self.kol_istegi.emit(not self._tel.get("kol_acik"))

    def _derinlik_tikla(self, acik):
        if not acik:
            self._derinlik_birak()
            return
        if not self._derinlik_elle:
            self._sp_yaz(self.derinlik_sp, self._tel["d"])
        self.derinlik_kilidi.emit(self.derinlik_sp.value())

    def _yon_tikla(self, acik):
        if not acik:
            self._yon_birak()
            return
        if not self._yon_elle:
            self._sp_yaz(self.yon_sp, round(self._tel["x"]) % 360)
        self.yon_kilidi.emit(self.yon_sp.value())

    def _derinlik_sp_degisti(self, deger):
        self._derinlik_elle = True
        if self.derinlik_btn.isChecked():
            self.derinlik_kilidi.emit(deger)

    def _yon_sp_degisti(self, deger):
        self._yon_elle = True
        if self.yon_btn.isChecked():
            self.yon_kilidi.emit(deger)

    def _derinlik_al(self):
        """Hedefi şu anki derinliğe getir."""
        self._derinlik_elle = False
        self.derinlik_sp.clearFocus()
        if self.derinlik_btn.isChecked() and self._tel.get("d") is not None:
            self._sp_yaz(self.derinlik_sp, self._tel["d"])
            self.derinlik_kilidi.emit(self.derinlik_sp.value())

    def _yon_al(self):
        self._yon_elle = False
        self.yon_sp.clearFocus()
        if self.yon_btn.isChecked() and self._tel.get("x") is not None:
            self._sp_yaz(self.yon_sp, round(self._tel["x"]) % 360)
            self.yon_kilidi.emit(self.yon_sp.value())

    @staticmethod
    def _sp_yaz(sp, deger):
        sp.blockSignals(True)
        sp.setValue(deger)
        sp.blockSignals(False)

    def _derinlik_birak(self):
        self._derinlik_elle = False
        self.derinlik_btn.setChecked(False)
        self.derinlik_kilidi.emit(None)

    def _yon_birak(self):
        self._yon_elle = False
        self.yon_btn.setChecked(False)
        self.yon_kilidi.emit(None)

    def _kilitleri_birak(self):
        if self.derinlik_btn.isChecked():
            self._derinlik_birak()
        if self.yon_btn.isChecked():
            self._yon_birak()

    def _sure_degisti(self, acik):
        self._sure_basi = time.monotonic() if acik else None
        self.sure_btn.setText("Süreyi durdur" if acik else "Süreyi başlat")

    def eventFilter(self, nesne, olay):
        # Fare tekerleği hedefi değiştirmesin: kilit açıkken araç istemeden dalabilir
        if olay.type() == QEvent.Type.Wheel:
            return True
        # Türkçe klavyede virgülle yazılan ondalığı noktaya çevir
        if (olay.type() == QEvent.Type.KeyPress and olay.text() == ","
                and nesne in (self.derinlik_sp, self.derinlik_sp.lineEdit())):
            self.derinlik_sp.lineEdit().insert(".")
            return True
        return super().eventFilter(nesne, olay)


class Demo:
    """Sahte araç: arayüzü donanımsız denemek için."""

    def __init__(self, pencere):
        import numpy as np
        self.np, self.p = np, pencere
        self.arm = False
        self.d, self.x = 1.2, 55.0
        self.d_hedef = self.x_hedef = None
        self.yurutucu = None
        self.kol = False
        self.t0 = time.monotonic()
        pencere.setWindowTitle(pencere.windowTitle() + "  [DEMO]")
        pencere.ad_label.setText("BASİLİX  DEMO")
        pencere.arm_istegi.connect(lambda: setattr(self, "arm", True))
        pencere.disarm_istegi.connect(self.dur)
        pencere.acil_durdur.connect(self.dur)
        pencere.derinlik_kilidi.connect(lambda h: setattr(self, "d_hedef", h))
        pencere.yon_kilidi.connect(lambda h: setattr(self, "x_hedef", h))
        pencere.gorev_baslat.connect(self.gorev_baslat)
        pencere.kol_istegi.connect(lambda acik: setattr(self, "kol", acik))
        pencere.gorev_durdur.connect(lambda: self.yurutucu and self.yurutucu.durdur())
        self.sayac = QTimer(pencere, interval=50)
        self.sayac.timeout.connect(self.adim)
        self.sayac.start()

    def dur(self):
        self.arm = False

    def gorev_baslat(self, bloklar):
        self.yurutucu = gorev.GorevYurutucu(bloklar)

    def adim(self):
        t = time.monotonic() - self.t0
        e = {"surge": 0.5 * math.sin(t / 3), "sway": 0.3 * math.sin(t / 5),
             "heave": 0.25 * math.sin(t / 4), "yaw": 0.4 * math.sin(t / 6)}
        o = [0] * 6
        if self.yurutucu:
            suruyordu = self.yurutucu.durum == "calisiyor"
            k = self.yurutucu.adim({"d": self.d, "x": self.x, "a": self.arm, "yas": 0.0},
                                   time.monotonic())
            if suruyordu:
                # Görev sürerken kumanda dinlenmez
                e = {"surge": k["surge"], "sway": 0.0, "heave": 0.0, "yaw": 0.0}
                self.d_hedef, self.x_hedef = k["derinlik"], k["yon"]
        if self.arm:
            heave, yaw = e["heave"], e["yaw"]
            if self.d_hedef is not None:
                heave = max(-0.5, min(0.5, self.d - self.d_hedef))
            if self.x_hedef is not None:
                fark = (self.x_hedef - self.x + 180) % 360 - 180
                yaw = max(-0.4, min(0.4, fark / 40))
            self.d = max(0.0, self.d - heave * 0.03)
            self.x = (self.x + yaw * 2.5) % 360
            s, y = e["surge"], e["sway"]
            o = [round(100 * max(-0.6, min(0.6, v))) for v in
                 (s - y - yaw, s + y + yaw, s + y - yaw, s - y + yaw, heave, heave)]
        self.p.kumanda_goster(e)
        self.p.video.kare_goster(self.kare(t))
        self.p.guncelle({"x": self.x, "y": 9 * math.sin(t / 2), "z": 5 * math.sin(t / 2.7),
                         "d": self.d, "s": 31.4, "p": 1009.0, "n": 42.0, "k": 120 if self.kol else 60,
                         "kol_acik": self.kol,
                         "a": self.arm, "o": o, "yas": 0.0,
                         "gorev": self.yurutucu.ozet() if self.yurutucu else None})

    def kare(self, t):
        np = self.np
        y, x = np.mgrid[0:270, 0:480]
        isik = 1 + 0.12 * np.sin(x / 40 + t) * np.sin(y / 30 + t / 2)
        parlak = (1.1 - y / 400) * isik
        return np.clip(np.dstack([parlak * 120, parlak * 95, parlak * 25]), 0, 255).astype(np.uint8)


class KameraBagi:
    """Bağlan'a basılınca RTSP yayınını açar, yeni kareleri videoya verir.

    Okuma ve kod çözme cam_watch'ın kendi iş parçacığında; burada sadece en yeni
    kare alınır. Komut bağlantısından bağımsızdır: kamera gitse de kumanda sürer.
    """

    def __init__(self, pencere):
        from cam_watch import RTSPOkuyucu   # cv2 yavaş yüklenir, demo beklemesin
        self._sinif = RTSPOkuyucu
        self._video = pencere.video
        self._okuyucu = None
        self._son = 0.0
        self._sayac = QTimer(pencere, interval=15)
        self._sayac.timeout.connect(self._al)
        pencere.baglan_istegi.connect(self.baglan)
        QApplication.instance().aboutToQuit.connect(self.kes)

    def baglan(self, ayar):
        self.kes()
        self._okuyucu = self._sinif(kamera_adresi(ayar))
        self._okuyucu.baslat()
        self._son = 0.0
        self._video.araniyor = True
        self._sayac.start()

    def kes(self):
        self._sayac.stop()
        if self._okuyucu is not None:
            self._okuyucu.durdur()
            self._okuyucu = None

    def _al(self):
        kare, zaman = self._okuyucu.son_kare()
        if kare is not None and zaman != self._son:   # aynı kareyi yeniden çizme
            self._son = zaman
            self._video.kare_goster(kare)


def ag_bagla(pencere):
    """Pencerenin sinyallerini ağ katmanına bağlar."""
    from ag_yuzey import YuzeyAgi
    ag = YuzeyAgi(pencere)
    ag.telemetri.connect(pencere.guncelle)
    ag.komut_dustu.connect(pencere.komut_ulasmadi)
    pencere.baglan_istegi.connect(ag.baglan)
    pencere.arm_istegi.connect(lambda: ag.komut("arm"))
    pencere.disarm_istegi.connect(lambda: ag.komut("disarm"))
    pencere.acil_durdur.connect(lambda: ag.komut("acil"))
    pencere.derinlik_kilidi.connect(lambda hedef: ag.komut("derinlik", hedef))
    pencere.yon_kilidi.connect(lambda hedef: ag.komut("yon", hedef))
    pencere.gorev_baslat.connect(lambda bloklar: ag.komut("gorev", bloklar))
    pencere.gorev_durdur.connect(lambda: ag.komut("gorev_durdur"))
    pencere.kol_istegi.connect(lambda acik: ag.komut("kol", acik))
    pencere.derinlik_sifirla.connect(lambda: ag.komut("derinlik_sifirla"))
    QApplication.instance().aboutToQuit.connect(ag.kes)   # çıkarken DISARM
    return ag


def kumanda_bagla(pencere, ag):
    """Kumandayı hem ekrana hem araca bağlar."""
    from joystick import Joystick
    kol = Joystick(pencere)
    kol.eksen.connect(pencere.kumanda_goster)
    kol.eksen.connect(ag.eksen_ayarla)
    kol.tus.connect(pencere.kumanda_tusu)
    return kol


if __name__ == "__main__":
    app = QApplication(sys.argv)
    pencere = Pencere()
    if "--demo" in sys.argv:
        demo = Demo(pencere)
    else:
        ag = ag_bagla(pencere)
        kamera = KameraBagi(pencere)
        kol = kumanda_bagla(pencere, ag)
    pencere.show()
    sys.exit(app.exec())
