"""Pi <-> Arduino haberleşmesi, ARM yönetimi, oto derinlik ve oto kerteriz."""
import glob
import json
import threading
import time

import serial

from mixer import karistir

EKSENLER = ("surge", "sway", "heave", "roll", "pitch", "yaw")


def _sikistir(x, sinir):
    return max(-sinir, min(sinir, x))


class PID:
    def __init__(self, kp, ki, kd, sinir):
        self.kp, self.ki, self.kd, self.sinir = kp, ki, kd, sinir
        self.sifirla()

    def sifirla(self):
        self.integral = 0.0
        self.onceki_hata = None
        self.onceki_zaman = None

    def hesapla(self, hata, simdi):
        dt, turev = 0.0, 0.0
        if self.onceki_zaman is not None:
            dt = simdi - self.onceki_zaman
            if dt > 0:
                turev = (hata - self.onceki_hata) / dt
        ham = self.kp * hata + self.ki * self.integral + self.kd * turev
        if abs(ham) < self.sinir:                  # anti-windup
            self.integral += hata * dt
        cikis = self.kp * hata + self.ki * self.integral + self.kd * turev
        self.onceki_hata, self.onceki_zaman = hata, simdi
        return _sikistir(cikis, self.sinir)


class ArduinoKopru:
    PERIYOT = 0.05   # 20 Hz

    def __init__(self, port=None, baud=115200):
        self.port = port
        self.baud = baud
        self.ser = None
        self.ser_kilidi = threading.Lock()

        self._durum = {}
        self._son_telemetri = 0.0
        self._durum_kilidi = threading.Lock()

        self._eksen = dict.fromkeys(EKSENLER, 0.0)   # -1..+1
        self._dogrudan = None        # test modu: 6 motor değeri (-100..100)
        self._kol = None
        self._hedef_kilidi = threading.Lock()

        self._derinlik_ofset = 0.0
        self._calisiyor = False

        self._derinlik_hedef = None
        self._heading_hedef = None
        self._pid_derinlik = PID(kp=0.6, ki=0.1, kd=0.0, sinir=0.5)
        self._pid_heading = PID(kp=0.008, ki=0.0002, kd=0.003, sinir=0.4)
        self._son_yaw = 0.0
        self._son_heave = 0.0
        self._son_up = None

    # ---------- bağlantı ----------
    def _port_bul(self):
        if self.port:
            return self.port
        by_id = glob.glob("/dev/serial/by-id/*")
        return by_id[0] if by_id else "/dev/ttyACM0"

    def _baglan(self):
        try:
            ser = serial.Serial(self._port_bul(), self.baud, timeout=1)
            time.sleep(2)            # Arduino resetlenir
            ser.reset_input_buffer()
        except (serial.SerialException, OSError):
            return False
        with self.ser_kilidi:
            self.ser = ser
        return True

    def _kopar(self):
        with self.ser_kilidi:
            if self.ser is not None:
                try:
                    self.ser.close()
                except Exception:
                    pass
                self.ser = None

    def _gonder(self, paket):
        veri = (json.dumps(paket, separators=(",", ":")) + "\n").encode()
        with self.ser_kilidi:
            if self.ser is None:
                return False
            try:
                self.ser.write(veri)
                return True
            except (serial.SerialException, OSError):
                pass
        self._kopar()
        return False

    # ---------- arka plan ----------
    def _okuyucu(self):
        while self._calisiyor:
            with self.ser_kilidi:
                ser = self.ser
            if ser is None:
                if not self._baglan():
                    time.sleep(1)
                continue
            try:
                satir = ser.readline().decode(errors="ignore").strip()
            except (serial.SerialException, OSError, TypeError):
                self._kopar()        # TypeError: port okunurken kapatıldı
                continue
            try:
                veri = json.loads(satir)
            except json.JSONDecodeError:
                continue
            if isinstance(veri, dict) and veri.get("t") == "tel":
                with self._durum_kilidi:
                    self._durum = veri
                    self._son_telemetri = time.monotonic()

    def _otonomi_duzeltme(self, tel):
        """(yaw, heave) düzeltmesini -1..+1 biriminde döndürür."""
        yas = tel.get("yas")
        canli = tel.get("a") is True and yas is not None and yas < 0.5
        simdi = time.monotonic()
        with self._hedef_kilidi:
            if not canli:
                self._pid_derinlik.sifirla()
                self._pid_heading.sifirla()
                self._son_yaw = self._son_heave = 0.0
                self._son_up = None
                return 0.0, 0.0
            if tel.get("up") == self._son_up:        # aynı telemetri örneği
                return self._son_yaw, self._son_heave
            self._son_up = tel.get("up")

            yaw = heave = 0.0
            d, x = tel.get("d"), tel.get("x")
            if self._derinlik_hedef is not None:
                if d is None:
                    self._pid_derinlik.sifirla()
                else:
                    heave = self._pid_derinlik.hesapla(d - self._derinlik_hedef, simdi)
            if self._heading_hedef is not None:
                if x is None:
                    self._pid_heading.sifirla()
                else:
                    hata = (self._heading_hedef - x + 180) % 360 - 180
                    yaw = self._pid_heading.hesapla(hata, simdi)
            self._son_yaw, self._son_heave = yaw, heave
            return yaw, heave

    def _motor_hesapla(self):
        yaw, heave = self._otonomi_duzeltme(self.telemetri())
        with self._hedef_kilidi:
            if self._dogrudan is not None:
                return list(self._dogrudan)
            eksen = dict(self._eksen)
        eksen["yaw"] = _sikistir(eksen["yaw"] + yaw, 1.0)
        eksen["heave"] = _sikistir(eksen["heave"] + heave, 1.0)
        return [int(round(v * 100)) for v in karistir(**eksen)]

    def _kontrol(self):
        while self._calisiyor:
            paket = {"m": self._motor_hesapla()}
            with self._hedef_kilidi:
                if self._kol is not None:
                    paket["k"] = self._kol
            self._gonder(paket)
            time.sleep(self.PERIYOT)

    # ---------- komutlar ----------
    def baslat(self):
        self._calisiyor = True
        threading.Thread(target=self._okuyucu, daemon=True).start()
        threading.Thread(target=self._kontrol, daemon=True).start()

    def durdur(self):
        self.disarm()
        time.sleep(0.2)
        self._calisiyor = False
        self._kopar()

    def hareket_ayarla(self, surge=0.0, sway=0.0, heave=0.0, roll=0.0, pitch=0.0, yaw=0.0):
        """Normal sürüş: eksen değerleri -1..+1."""
        with self._hedef_kilidi:
            self._dogrudan = None
            self._eksen = dict(zip(EKSENLER, (surge, sway, heave, roll, pitch, yaw)))

    def motor_ayarla(self, degerler):
        """Test modu: mixer atlanır, 6 motor değeri -100..100."""
        if len(degerler) != 6:
            raise ValueError("6 motor değeri gerekli")
        temiz = [int(round(_sikistir(v, 100))) for v in degerler]
        with self._hedef_kilidi:
            self._dogrudan = temiz

    def kol_ayarla(self, aci):
        with self._hedef_kilidi:
            self._kol = max(0, min(180, int(aci)))

    def _sifirla_komutlar(self):
        self.derinlik_birak()
        self.heading_birak()
        self.hareket_ayarla()

    def arm(self, bekleme=1.0):
        self._sifirla_komutlar()
        time.sleep(0.15)             # Arduino sıfır komutlarını alsın
        self._gonder({"a": 1})
        bitis = time.monotonic() + bekleme
        while time.monotonic() < bitis:
            if self.telemetri().get("a") is True:
                return True
            time.sleep(0.05)
        return False

    def arm_iste(self):
        """Beklemeden ARM ister. Önce disarm() ile sıfırlanmış olmalı; sonuç telemetride."""
        self._gonder({"a": 1})

    def disarm(self):
        self._sifirla_komutlar()
        self._gonder({"a": 0})

    # ---------- otonomi ----------
    def derinlik_kilitle(self, hedef=None):
        if hedef is None:
            hedef = self.telemetri().get("d")
            if hedef is None:
                return None
        with self._hedef_kilidi:
            self._derinlik_hedef = float(hedef)
            self._pid_derinlik.sifirla()
            self._son_up = None
        return float(hedef)

    def heading_kilitle(self, hedef=None):
        if hedef is None:
            hedef = self.telemetri().get("x")
            if hedef is None:
                return None
        hedef = float(hedef) % 360
        with self._hedef_kilidi:
            self._heading_hedef = hedef
            self._pid_heading.sifirla()
            self._son_up = None
        return hedef

    def derinlik_birak(self):
        with self._hedef_kilidi:
            self._derinlik_hedef = None
            self._pid_derinlik.sifirla()
            self._son_heave = 0.0

    def heading_birak(self):
        with self._hedef_kilidi:
            self._heading_hedef = None
            self._pid_heading.sifirla()
            self._son_yaw = 0.0

    def otonomi_durumu(self):
        with self._hedef_kilidi:
            return {"derinlik_hedef": self._derinlik_hedef,
                    "heading_hedef": self._heading_hedef,
                    "yaw": self._son_yaw, "heave": self._son_heave}

    # ---------- telemetri ----------
    def derinlik_sifirla(self, en_cok=None):
        """Şimdiki ham derinliği sıfır kabul eder. en_cok verilirse, ham değer
        bundan büyükken reddeder (araç yüzeyde değil demektir)."""
        with self._durum_kilidi:
            d = self._durum.get("d")
        if d is None or (en_cok is not None and abs(d) > en_cok):
            return False
        self._derinlik_ofset = d
        return True

    def telemetri(self):
        with self._durum_kilidi:
            veri = dict(self._durum)
            alinma = self._son_telemetri
        veri["yas"] = (time.monotonic() - alinma) if alinma else None
        if veri.get("d") is not None:
            veri["d"] -= self._derinlik_ofset
        return veri

    def baglanti_var(self):
        yas = self.telemetri()["yas"]
        return yas is not None and yas < 1.0
