"""Donanımsız deneme için sahte seri port: Ard_to_rpi.ino'nun ARM, failsafe ve
rampa davranışını taklit eder, motor değerlerinden kabaca derinlik ve yön üretir.

Buradaki hareket gerçek aracın hareketi değildir; PID kazancı ayarlamak için kullanma.
"""
import json
import threading
import time

import arduino_kopru


class SahteSeri:
    def __init__(self, port=None, baud=None, timeout=None):
        self.kilit = threading.Lock()
        self.hedef, self.uyg = [0] * 6, [0.0] * 6
        self.arm = False
        self.kol = 90             # Servo kütüphanesinin açılış konumu
        self.d, self.x = 0.0, 55.0
        self.d_okunan = 0.0
        self.t0 = self.son = time.monotonic()
        self.son_paket = self.son_d = 0.0
        self.acik = True

    def reset_input_buffer(self):
        pass

    def close(self):
        self.acik = False

    def write(self, veri):
        p = json.loads(veri)
        with self.kilit:
            self._ilerlet()
            if "m" in p:
                self.hedef = [max(-100, min(100, v)) for v in p["m"]]
                self.son_paket = time.monotonic()
            self.kol = p.get("k", self.kol)
            if p.get("a") == 0:
                self.arm, self.hedef = False, [0] * 6
            elif p.get("a") == 1:
                taze = time.monotonic() - self.son_paket < 0.5
                self.arm = self.arm or (taze and all(abs(h) <= 5 for h in self.hedef))

    def readline(self):
        time.sleep(0.05)
        if not self.acik:
            raise OSError("port kapalı")
        with self.kilit:
            self._ilerlet()
            tel = {"t": "tel", "s": 31.0, "p": 1009.0, "n": 42.0, "x": self.x, "y": 0.5,
                   "z": -0.8, "d": round(self.d_okunan, 3), "k": self.kol, "a": self.arm,
                   "up": int((self.son - self.t0) * 1000), "o": [round(v) for v in self.uyg]}
        return (json.dumps(tel) + "\n").encode()

    def _ilerlet(self):
        simdi = time.monotonic()
        dt, self.son = min(0.1, simdi - self.son), simdi
        if simdi - self.son_paket > 0.5:
            self.arm, self.hedef = False, [0] * 6
        if self.arm:
            adim = 200 * dt
            self.uyg = [u + max(-adim, min(adim, h - u)) for u, h in zip(self.uyg, self.hedef)]
        else:
            self.uyg = [0.0] * 6
        m = self.uyg
        self.x = (self.x + (-m[0] + m[1] - m[2] + m[3]) / 400 * 90 * dt) % 360
        self.d = max(0.0, self.d - (m[4] + m[5]) / 200 * 0.8 * dt)
        if simdi - self.son_d >= 0.2:      # gerçekte de 200 ms'de bir okunuyor
            self.son_d, self.d_okunan = simdi, self.d


def kur():
    """Köprünün seri portunu sahtesiyle değiştirir."""
    arduino_kopru.serial.Serial = SahteSeri
