"""Yüzey bilgisayarında kamera izleme."""
import os

# Düşük gecikme: cv2'den önce ayarlanmalı
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay"

import threading
import time

import cv2

RTSP_ADRES = "rtsp://192.168.1.50:8554/rov"   # Pi'nin IP adresi


# OpenCV varsayılan olarak 30 sn bekler; kopan yayına o kadar geç dönmeyelim
ZAMAN_ASIMLARI = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                  cv2.CAP_PROP_READ_TIMEOUT_MSEC, 2000]


class RTSPOkuyucu:
    """Arka planda okur, her zaman en yeni kareyi tutar."""

    def __init__(self, adres):
        self.adres = adres
        self._kare = None
        self._zaman = 0.0
        self._kilit = threading.Lock()
        self._calisiyor = False

    def baslat(self):
        self._calisiyor = True
        threading.Thread(target=self._dongu, daemon=True).start()

    def durdur(self):
        self._calisiyor = False

    def _dongu(self):
        while self._calisiyor:
            cap = cv2.VideoCapture(self.adres, cv2.CAP_FFMPEG, ZAMAN_ASIMLARI)
            while self._calisiyor and cap.isOpened():
                ok, kare = cap.read()
                if not ok:
                    break
                with self._kilit:
                    self._kare, self._zaman = kare, time.monotonic()
            cap.release()
            time.sleep(1)

    def son_kare(self):
        with self._kilit:
            return self._kare, self._zaman


if __name__ == "__main__":
    okuyucu = RTSPOkuyucu(RTSP_ADRES)
    okuyucu.baslat()
    try:
        while True:
            kare, zaman = okuyucu.son_kare()
            if kare is not None and time.monotonic() - zaman < 1.0:
                cv2.imshow("ROV Kamera", kare)
            if cv2.waitKey(15) & 0xFF == ord("q"):
                break
    finally:
        okuyucu.durdur()
        cv2.destroyAllWindows()
