"""Terminalden test. Önce pervaneleri sökün."""
from arduino_kopru import ArduinoKopru

YARDIM = """arm | disarm | t (telemetri) | o (otonomi) | d0 | q
h surge sway heave yaw      (-1..1)
m m1 m2 m3 m4 m5 m6         (-100..100, mixer atlanır)
k aci | dk [metre] | hk [derece] | db | hb"""


def main():
    kopru = ArduinoKopru()
    kopru.baslat()
    print(YARDIM)
    try:
        while True:
            parca = input("> ").split()
            if not parca:
                continue
            komut = parca[0]
            try:
                sayi = [float(x) for x in parca[1:]]
                if komut == "arm":
                    print("ARM oldu" if kopru.arm() else "ARM reddedildi")
                elif komut == "disarm":
                    kopru.disarm()
                elif komut == "h" and len(sayi) == 4:
                    s, w, h, y = sayi
                    kopru.hareket_ayarla(surge=s, sway=w, heave=h, yaw=y)
                elif komut == "m" and len(sayi) == 6:
                    kopru.motor_ayarla(sayi)
                elif komut == "k" and len(sayi) == 1:
                    kopru.kol_ayarla(sayi[0])
                elif komut == "dk":
                    print("Derinlik hedefi:", kopru.derinlik_kilitle(*sayi[:1]))
                elif komut == "hk":
                    print("Yön hedefi:", kopru.heading_kilitle(*sayi[:1]))
                elif komut == "db":
                    kopru.derinlik_birak()
                elif komut == "hb":
                    kopru.heading_birak()
                elif komut == "d0":
                    kopru.derinlik_sifirla()
                elif komut == "t":
                    print(kopru.telemetri())
                elif komut == "o":
                    print(kopru.otonomi_durumu())
                elif komut == "q":
                    break
                else:
                    print(YARDIM)
            except ValueError as hata:
                print("Hatalı değer:", hata)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        kopru.durdur()


if __name__ == "__main__":
    main()
