"""
mixing.py
Eksen komutlarını (-1..+1) motor değerlerine (-1..+1) çevirir.

İşaretler:
  surge  : ileri +
  sway   : sağa +
  heave  : yukarı +
  roll   : sağ taraf aşağı +
  pitch  : burun yukarı + (bu araçta kontrol edilemez, katsayıları 0)
  yaw    : saat yönü +
"""

# Motor sırası:
#   M1 ön sağ (açılı)     M2 ön sol (açılı)
#   M3 arka sağ (açılı)   M4 arka sol (açılı)
#   M5 sağ dikey          M6 sol dikey
#
#           surge sway heave roll pitch yaw
KATSAYI = [
    ( 1,   -1,    0,    0,   0,   -1),   # M1
    ( 1,    1,    0,    0,   0,    1),   # M2
    ( 1,    1,    0,    0,   0,   -1),   # M3
    ( 1,   -1,    0,    0,   0,    1),   # M4
    ( 0,    0,    1,   -1,   0,    0),   # M5
    ( 0,    0,    1,    1,   0,    0),   # M6
]

# Ters çalışan motoru burada -1 yap (pervanesiz testten sonra ayarlanır)
YON = [1, 1, 1, 1, 1, 1]

GAZ_SINIRI = 0.6     # herhangi bir motorun alabileceği en büyük değer
OLU_BOLGE = 0.03     # bunun altındaki motor değerleri 0 yapılır


def _temizle(x):
    """Geçersiz değeri 0 yapar, geçerliyi -1..+1 aralığına sıkıştırır."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return 0.0
    if x != x:                      # NaN kontrolü
        return 0.0
    return max(-1.0, min(1.0, x))


def karistir(surge=0.0, sway=0.0, heave=0.0, roll=0.0, pitch=0.0, yaw=0.0):
    """6 eksen komutundan 6 motor değeri üretir (hepsi -1..+1)."""
    komut = [_temizle(v) for v in (surge, sway, heave, roll, pitch, yaw)]

    # 1) Her motor: eksen komutlarının katsayıyla ağırlıklı toplamı
    ham = [sum(k * c for k, c in zip(komut, satir)) for satir in KATSAYI]

    # 2) Gaz sınırını aşıyorsa hepsini aynı oranda küçült (oran korunur)
    en_buyuk = max(abs(x) for x in ham)
    if en_buyuk > GAZ_SINIRI:
        olcek = GAZ_SINIRI / en_buyuk
        ham = [x * olcek for x in ham]

    # 3) Yön düzeltmesi ve ölü bölge
    sonuc = []
    for x, yon in zip(ham, YON):
        x *= yon
        if abs(x) < OLU_BOLGE:
            x = 0.0
        sonuc.append(x)
    return sonuc


if __name__ == "__main__":
    # Masa testi: Arduino gerekmez
    testler = [
        ("surge +0.5", dict(surge=0.5)),
        ("sway  +0.5", dict(sway=0.5)),
        ("yaw   +0.5", dict(yaw=0.5)),
        ("heave +0.5", dict(heave=0.5)),
        ("roll  +0.5", dict(roll=0.5)),
        ("pitch +0.5", dict(pitch=0.5)),
        ("surge1+yaw1", dict(surge=1.0, yaw=1.0)),
    ]
    print(f"{'komut':<14}" + "".join(f"{'M' + str(i + 1):>7}" for i in range(6)))
    for ad, k in testler:
        cikis = karistir(**k)
        print(f"{ad:<14}" + "".join(f"{x:>7.2f}" for x in cikis))