import time
import pygame

pygame.init()
pygame.joystick.init()

if pygame.joystick.get_count() == 0:
    raise RuntimeError("Bağlı joystick bulunamadı.")

joy = pygame.joystick.Joystick(0)
joy.init()
print(f"Cihaz: {joy.get_name()} | Eksen: {joy.get_numaxes()} | Buton: {joy.get_numbuttons()}")

try:
    while True:
        pygame.event.pump()
        axes = [round(joy.get_axis(i), 2) for i in range(joy.get_numaxes())]
        buttons = [joy.get_button(i) for i in range(joy.get_numbuttons())]
        hats = [joy.get_hat(i) for i in range(joy.get_numhats())]
        print(f"axes={axes} buttons={buttons[:6]} hats={hats}", end="\r")
        time.sleep(0.05)
except KeyboardInterrupt:
    pass
finally:
    pygame.quit()
