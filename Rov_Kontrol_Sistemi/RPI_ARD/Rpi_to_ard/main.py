import glob
import json
import threading
import time

import serial


class ArduinoKopru:
    PERIYOT = 0.05   # komutlar 20 Hz

    def __init__(self, port=None, baud=115200):
        self.port = port
        self.baud = baud

        self.ser = None
        self.ser_kilidi = threading.Lock()

        self._durum = {}
        self._son_telemetri = 0.0
        self._durum_kilidi = threading.Lock()

        self._motor = [0] * 6
        self._kol = None
        self._hedef_kilidi = threading.Lock()

        self._derinlik_ofset = 0.0
        self._calisiyor = False

    # ---------- port ve bağlantı ----------

    def _port_bul(self):
        if self.port:
            return self.port
        by_id = glob.glob("/dev/serial/by-id/*")
        return by_id[0] if by_id else "/dev/ttyACM0"

    def _baglan(self):
        try:
            ser = serial.Serial(self._port_bul(), self.baud, timeout=1)
        except (serial.SerialException, OSError):
            return False
        time.sleep(2)               # Arduino resetlenir, açılmasını bekle
        ser.reset_input_buffer()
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
            ser = self.ser
            if ser is None:
                return False
            try:
                ser.write(veri)
                return True
            except (serial.SerialException, OSError):
                pass
        self._kopar()               # kilidin dışında çağrılıyor
        return False

    # ---------- arka plan thread'leri ----------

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
            except (serial.SerialException, OSError):
                self._kopar()
                continue

            if not satir:
                continue
            try:
                veri = json.loads(satir)
            except json.JSONDecodeError:
                continue

            if isinstance(veri, dict) and veri.get("t") == "tel":
                with self._durum_kilidi:
                    self._durum = veri
                    self._son_telemetri = time.monotonic()

    def _kontrol(self):
        while self._calisiyor:
            with self._hedef_kilidi:
                paket = {"m": list(self._motor)}
                if self._kol is not None:
                    paket["k"] = self._kol
            self._gonder(paket)
            time.sleep(self.PERIYOT)

    # ---------- dışarıya açık fonksiyonlar ----------

    def baslat(self):
        self._calisiyor = True
        threading.Thread(target=self._okuyucu, daemon=True).start()
        threading.Thread(target=self._kontrol, daemon=True).start()

    def durdur(self):
        self.disarm()
        time.sleep(0.2)
        self._calisiyor = False
        self._kopar()

    def motor_ayarla(self, degerler):
        if len(degerler) != 6:
            raise ValueError("6 motor değeri gerekli")
        temiz = [max(-100, min(100, int(round(v)))) for v in degerler]
        with self._hedef_kilidi:
            self._motor = temiz

    def kol_ayarla(self, aci):
        with self._hedef_kilidi:
            self._kol = max(0, min(180, int(aci)))

    def arm(self, bekleme=1.0):
        self.motor_ayarla([0] * 6)
        time.sleep(0.15)            # Arduino sıfır komutlarını alsın
        self._gonder({"a": 1})
        bitis = time.monotonic() + bekleme
        while time.monotonic() < bitis:
            if self.telemetri().get("a") is True:
                return True
            time.sleep(0.05)
        return False

    def disarm(self):
        self.motor_ayarla([0] * 6)
        self._gonder({"a": 0})

    def derinlik_sifirla(self):
        with self._durum_kilidi:
            d = self._durum.get("d")
        if d is not None:
            self._derinlik_ofset = d

    def telemetri(self):
        with self._durum_kilidi:
            veri = dict(self._durum)
            alinma = self._son_telemetri
        veri["yas"] = (time.monotonic() - alinma) if alinma else None
        if veri.get("d") is not None:
            veri["d"] = veri["d"] - self._derinlik_ofset
        return veri

    def baglanti_var(self):
        yas = self.telemetri()["yas"]
        return yas is not None and yas < 1.0


if __name__ == "__main__":
    kopru = ArduinoKopru()
    kopru.baslat()
    print("Komutlar: arm | disarm | m a b c d e f | k aci | d0 | t | q")
    try:
        while True:
            parca = input("> ").split()
            if not parca:
                continue
            komut = parca[0]
            if komut == "arm":
                print("ARM oldu" if kopru.arm() else "ARM reddedildi")
            elif komut == "disarm":
                kopru.disarm()
            elif komut == "m" and len(parca) == 7:
                kopru.motor_ayarla([float(x) for x in parca[1:]])
            elif komut == "k" and len(parca) == 2:
                kopru.kol_ayarla(int(parca[1]))
            elif komut == "d0":
                kopru.derinlik_sifirla()
            elif komut == "t":
                print(kopru.telemetri())
            elif komut == "q":
                break
            else:
                print("Anlaşılmadı")
    finally:
        kopru.durdur()
