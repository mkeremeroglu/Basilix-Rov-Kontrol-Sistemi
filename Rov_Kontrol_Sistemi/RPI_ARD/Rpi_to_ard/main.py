import threading
import serial
import time

ser = serial.Serial("USB nin bağlı olduğu portun IDsi", 115200)

hedef = [0] * 8
hedef_kilidi = threading.Lock()

def motor_ayarla(indeks, yuzde):
    with hedef_kilidi:
        hedef[indeks] = max(-100, min(100, yuzde))

def kontrol_dongusu():
    while True:
        with hedef_kilidi:
            paket = {"m": list(hedef)}
        ser.write((json.dumps(paket, separators=(",", ":")) + "\n").encode())
        time.sleep(0.05)   # 20 Hz

threading.Thread(target=kontrol_dongusu, daemon=True).start()