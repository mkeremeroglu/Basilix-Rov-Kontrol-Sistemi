"""Xbox kumandası: okuma, ölü bölge, expo ve kopma tespiti (yüzey bilgisayarı).

    Sol çubuk   ileri/geri ve yana        Start (1 sn basılı)  ARM
    Sağ çubuk   dönüş (yatay)             Back                 DISARM
    RT / LT     yukarı / aşağı            B                    ACİL DURDUR
    X           derinlik kilidi           Y                    yön kilidi
    A           robot kol aç / kapat

Gaz sınırı ve motor yönleri burada değil, Pi'dedir (mixer.py).
"""
import math
import os

# pygame yüklenmeden önce ayarlanmalı
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ["SDL_VIDEODRIVER"] = "dummy"                  # pencereyi PyQt açıyor
os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1" # pencere arkadayken de okunsun
os.environ["SDL_JOYSTICK_THREAD"] = "1"                  # sonradan takılan kumanda görülsün

import pygame
from pygame._sdl2 import controller
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

OLU_BOLGE = 0.12
TETIK_OLU = 0.05
EXPO = 0.4            # 0: doğrusal, 1: tamamen kübik (ortada daha hassas)
ARAMA_ADIMI = 50      # takılı değilken kaç okumada bir aransın (50 x 20 ms = 1 sn)

TUSLAR = {pygame.CONTROLLER_BUTTON_START: "arm", pygame.CONTROLLER_BUTTON_BACK: "disarm",
          pygame.CONTROLLER_BUTTON_B: "acil", pygame.CONTROLLER_BUTTON_X: "derinlik",
          pygame.CONTROLLER_BUTTON_Y: "yon", pygame.CONTROLLER_BUTTON_A: "kol"}


def _expo(v):
    return (1 - EXPO) * v + EXPO * v ** 3


def _cubuk(x, y):
    """Dairesel ölü bölge: çapraz itişte eksenler ayrı ayrı kesilmez."""
    boy = math.hypot(x, y)
    if boy <= OLU_BOLGE:
        return 0.0, 0.0
    # Ölü bölgenin kenarında 0'dan başlasın, aniden sıçramasın
    yeni = _expo(min(1.0, (boy - OLU_BOLGE) / (1 - OLU_BOLGE)))
    return x / boy * yeni, y / boy * yeni


def _tetik(v):
    return _expo(max(0.0, min(1.0, (v - TETIK_OLU) / (1 - TETIK_OLU))))


def eksenler(sol_x, sol_y, sag_x, sol_tetik, sag_tetik):
    """Ham değerlerden (-1..1, tetikler 0..1) eksen komutu üretir."""
    sway, geri = _cubuk(sol_x, sol_y)
    yaw, _ = _cubuk(sag_x, 0.0)
    return {"surge": 0.0 - geri,          # çubuk ileri itilince eksi verir
            "sway": sway, "yaw": yaw,
            "heave": _tetik(sag_tetik) - _tetik(sol_tetik)}


class Joystick(QObject):
    eksen = pyqtSignal(object)        # sözlük; kumanda yoksa None
    tus = pyqtSignal(str, bool)       # TUSLAR'daki ad, basıldı mı

    def __init__(self, parent=None):
        super().__init__(parent)
        pygame.display.init()         # olay kuyruğu buna bağlı (sahte ekran)
        controller.init()
        self._kol = None
        self._basili = {}
        self._ara = 0
        self._sayac = QTimer(self, interval=20)
        self._sayac.timeout.connect(self.oku)
        self._sayac.start()

    def oku(self):
        pygame.event.pump()
        pygame.event.clear()          # kuyruk dolmasın, durumu doğrudan okuyoruz
        if self._kol is None:
            self._ara -= 1
            if self._ara > 0:
                return
            self._ara = ARAMA_ADIMI
            self._kol = self._bul()
            if self._kol is None:
                return
            # Takılırken basılı olan tuş komut sayılmasın
            self._basili = {t: bool(self._kol.get_button(t)) for t in TUSLAR}
        if not self._kol.attached():
            self._kol = None
            self.tus.emit("arm", False)
            self.eksen.emit(None)
            return

        def ham(eksen):
            return max(-1.0, min(1.0, self._kol.get_axis(eksen) / 32767))
        self.eksen.emit(eksenler(
            ham(pygame.CONTROLLER_AXIS_LEFTX), ham(pygame.CONTROLLER_AXIS_LEFTY),
            ham(pygame.CONTROLLER_AXIS_RIGHTX), ham(pygame.CONTROLLER_AXIS_TRIGGERLEFT),
            ham(pygame.CONTROLLER_AXIS_TRIGGERRIGHT)))
        for t, ad in TUSLAR.items():
            basili = bool(self._kol.get_button(t))
            if basili != self._basili[t]:
                self._basili[t] = basili
                self.tus.emit(ad, basili)

    @staticmethod
    def _bul():
        for i in range(controller.get_count()):
            if controller.is_controller(i):
                try:
                    return controller.Controller(i)
                except pygame.error:
                    continue
        return None
