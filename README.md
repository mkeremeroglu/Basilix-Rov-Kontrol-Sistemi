# BASİLİX ROV Kontrol Sistemi

Kayseri Fen Lisesi Göktim ROV takımının 2027 TEKNOFEST Mavi Vatan Su Altı Sistemleri Yarışması için geliştirdiği ROV kontrol yazılımı. Aracı su üstündeki bilgisayardan kamera görüntüsüyle sürmeyi, derinlik ve yön sabitlemeyi, bloklarla otonom görev hazırlamayı sağlar.

![Pilot ekranı](docs/pilot.png)

> **Durum:** Yazılım sahte Arduino ile bilgisayarda test edildi. Gerçek araçta henüz denenmedi. İlk denemeleri **pervaneler sökülü** yapın.

## İçindekiler

- [Özellikler](#özellikler)
- [Sistem nasıl çalışır?](#sistem-nasıl-çalışır)
- [Donanımsız hızlı deneme](#donanımsız-hızlı-deneme)
- [Kurulum](#kurulum)
- [Kullanım](#kullanım)
- [Otonom seyir](#otonom-seyir)
- [Güvenlik](#güvenlik)
- [Ayarlar](#ayarlar)
- [Sorun giderme](#sorun-giderme)
- [Dosya yapısı](#dosya-yapısı)

## Özellikler

- **Oto derinlik:** Araç istenen derinlikte kendi kendine sabit kalır.
- **Oto kerteriz (yön sabitleme):** Araç istenen yöne bakmaya devam eder. Pilot çubukla yönü veya derinliği değiştirirse, bıraktığı andaki yeni değer korunur.
- **Otonom seyir:** Dal, git, dön, bekle, yüzeye çık bloklarıyla görev hazırlanır, dosyaya kaydedilir ve çalıştırılır.
- **Canlı kamera:** Düşük gecikmeli RTSP görüntüsü ve üzerinde şerit pusula.
- **Göstergeler:** Yapay ufuk, roll/pitch, derinlik, altı motorun gücü, gövde içi sıcaklık, basınç ve nem, alarm paneli.
- **Xbox kumandası** ve tek tuşla açılıp kapanan robot kol.
- **Kademeli güvenlik:** Bağlantı koptuğunda hem Raspberry Pi hem Arduino motorları ayrı ayrı durdurur.

## Sistem nasıl çalışır?

```mermaid
flowchart LR
    K[Xbox kumandası] -->|USB| Y[Su üstü bilgisayarı]
    Y <-->|"CAT6, UDP 5005: komut ve telemetri"| P[Raspberry Pi 5]
    P -->|"CAT6, RTSP 8554: görüntü"| Y
    C[USB kamera] --> P
    P <-->|"USB seri, 115200"| A[Arduino Mega 2560]
    A --> M[6 ESC ve motor, kol servosu]
    S[BNO055, BME280, MS5837] -->|I2C| A
```

| Katman | Görevi |
|---|---|
| Su üstü bilgisayarı | Pilotun isteğini alır, verileri gösterir |
| Raspberry Pi 5 | Eksen komutlarını motorlara dağıtır, PID ile derinlik ve yönü tutar, görevi yürütür |
| Arduino Mega 2560 | Motorları sürer, sensörleri okur, bağlantı kesilirse durdurur |

### Motor yerleşimi ve pinler

Üstten görünüş, ön taraf yukarıda:

```
   M2 ↗        ↖ M1        M1-M4: 45° açılı yatay motorlar
   M6 ⊙          ⊙ M5      M5-M6: dikey motorlar
   M4 ↖        ↗ M3
```

| | M1 | M2 | M3 | M4 | M5 | M6 | Kol servosu |
|---|---|---|---|---|---|---|---|
| Arduino pini | 3 | 4 | 2 | 5 | 7 | 9 | 6 |

| Sensör | Ölçtüğü | I2C adresi |
|---|---|---|
| BNO055 | Yön, roll, pitch | 0x28 |
| BME280 | Gövde içi sıcaklık, basınç, nem | 0x77 |
| MS5837-30BA | Derinlik | 0x76 |

## Donanımsız hızlı deneme

Araç olmadan, sadece bir Windows bilgisayar ve Python 3 ile denenebilir. Komutlar proje klasöründe çalıştırılır.

```powershell
py -m pip install -r RPI_KON/requirements.txt -r RPI_ARD/Rpi_to_ard/requirements.txt
```

**Yalnızca arayüzü görmek için:**

```powershell
py RPI_KON/rov_arayuz.py --demo
```

**Ağ bağlantısıyla birlikte bütün sistemi denemek için** iki terminal açın. Birincisinde sahte aracı başlatın:

```powershell
py RPI_ARD/Rpi_to_ard/ag_arac.py --sahte
```

İkincisinde arayüzü açın, **Bağlan**'a basın ve IP adresine `127.0.0.1` yazın:

```powershell
py RPI_KON/rov_arayuz.py
```

Bu denemede kamera yayını olmadığı için "KAMERA ARANIYOR" yazması normaldir.

## Kurulum

### 1. Arduino Mega 2560

1. Arduino IDE'de **Kütüphane Yöneticisi**'nden şunları kurun:
   - `ArduinoJson` (sürüm 7)
   - `Servo`
   - `Adafruit BNO055`
   - `Adafruit BME280 Library`
   - `Adafruit Unified Sensor`
   - `BlueRobotics MS5837 Library`
2. Sadece `MS5837` adlı farklı bir kütüphane daha var. O kuruluysa kaldırın, kod onunla derlenmez.
3. Kart olarak **Arduino Mega or Mega 2560** seçin.
4. `RPI_ARD/Ard_to_rpi/Ard_to_rpi.ino` dosyasını yükleyin.

### 2. Raspberry Pi 5

1. Projenin **tamamını** Pi'ye indirin. Pi programı, görev kodunu `RPI_KON` klasöründen kullanır.

   ```bash
   git clone --branch v0.1.0 https://github.com/mkeremeroglu/Basilix-Rov-Kontrol-Sistemi.git
   cd Basilix-Rov-Kontrol-Sistemi
   ```

2. [MediaMTX sürümler sayfasından](https://github.com/bluenviron/mediamtx/releases) `linux_arm64.tar.gz` ile biten dosyayı indirin, açın ve programı yerine kopyalayın:

   ```bash
   sudo install -m 755 mediamtx /usr/local/bin/mediamtx
   ```

3. Servisleri kurun. Bu işlem gerekli paketleri yükler; araç programı ve kamera yayını bundan sonra Pi her açıldığında kendiliğinden başlar.

   ```bash
   sudo bash RPI_ARD/servis/kur.sh
   ```

4. Pi'ye sabit bir IP verin. Arayüzdeki varsayılan adres `192.168.1.50`'dir. Su üstü bilgisayarı da aynı ağda olmalıdır, örneğin `192.168.1.10`.

Servisleri kurmadan elle çalıştırmak için: `python3 RPI_ARD/Rpi_to_ard/ag_arac.py`

### 3. Su üstü bilgisayarı

```powershell
py -m pip install -r RPI_KON/requirements.txt
```

```powershell
py RPI_KON/rov_arayuz.py
```

Ekran en az 1280×720 olmalıdır.

## Kullanım

1. Araca güç verin ve Pi'nin açılmasını bekleyin.
2. Arayüzde **Bağlan**'a basıp IP ve portları kontrol edin. **BAĞLI** yazısını bekleyin.
3. Araç yüzeydeyken **Yüzeyde sıfırla**'ya basın.
4. Alarm panelini kontrol edin.
5. **ARM** butonunu 1 saniye basılı tutun. Motorlar artık dönebilir.
6. "ÇUBUKLARI BIRAK" yazarsa çubukları serbest bırakın, sonra sürmeye başlayın.
7. Bitirince **DISARM**'a basın.

### Kumanda

| Tuş | İşlev |
|---|---|
| Sol çubuk | İleri, geri, sağa, sola |
| Sağ çubuk (yatay) | Dönüş |
| RT / LT | Yukarı / aşağı |
| Start (1 sn basılı) | ARM |
| Back | DISARM |
| **B** | **Acil durdur** |
| X | Derinlik kilidi |
| Y | Yön kilidi |
| A | Robot kolu aç / kapat |

Klavyede **Esc** de acil durdurur, ama yalnızca arayüz penceresi öndeyken.

### Kilitler

- **Kilitle** butonu aracı bulunduğu derinlikte veya yönde sabitler. Kilitler ARM açıkken kullanılabilir.
- **Hedef** kutusuna değer yazıp Enter'a basarak başka bir hedef verebilirsiniz.
- **Şimdiki** butonu hedefi o anki ölçüme getirir.

### Renkler

Yeşil ölçülen değeri, turuncu pilotun isteğini veya bir uyarıyı, kırmızı alarmı gösterir. Motorlarda turuncu ters yönde itmedir. Güncel olmayan veri `--` olarak görünür.

## Otonom seyir

![Otonom seyir ekranı](docs/otonom.png)

**Otonom Seyir** sekmesinde soldaki bloklara tıklayın veya onları ortaya sürükleyin. Bloklar yukarıdan aşağıya sırayla çalışır.

| Blok | Ne yapar? |
|---|---|
| … metre derinliğe dal | Yüzeyden ölçülen derinliğe iner |
| … metre daha in | Bir önceki hedef derinliğin üzerine ekler |
| … saniye … başa %… hızda git | Önce o yöne döner, sonra belirtilen süre ilerler. "Şimdiki yön" seçilirse yön değişmez |
| Sağa / Sola … dön | 1-360° arası, seçilen taraftan döner |
| … saniye bekle | Olduğu yerde durur |
| Yüzeye çık | Yüzeye çıkar ve derinlik kilidini bırakır |

- Görevi başlatmak için araç bağlı ve ARM açık olmalıdır.
- Görev sırasında çubuklar dinlenmez. DISARM ve acil durdurma her zaman çalışır.
- **Görevi durdur** aracı olduğu yerde bekletir.
- "Git" bloğu mesafe ölçmez, süre ve güçle ilerler. Akıntı ve batarya gidilen yolu değiştirir.
- Örnek görev: [Testgorev.json](Testgorev.json). 5 metreye daldığı için havuz derinliğine göre değiştirin.

## Güvenlik

| Durum | Ne olur? |
|---|---|
| Açılış veya yeniden başlama | ARM kapalıdır |
| Su üstü bağlantısı 0,5 sn kesilirse | Pi görevi iptal eder ve DISARM eder |
| Pi-Arduino bağlantısı 0,5 sn kesilirse | Arduino motorları durdurur ve DISARM eder |
| Bağlantı geri gelirse | Araç kendiliğinden ARM olmaz |
| Kumanda koparsa | Çubuk komutları sıfırlanır, ARM açık kalır |
| Görevde sensör verisi kesilirse | Görev iptal olur |

Motor gücü hem Pi'de hem Arduino'da %60 ile sınırlıdır.

> Yazılımdaki acil durdurma tek başına yeterli değildir. Araçta donanımsal güç kesme ve sigorta bulunmalıdır.

### İlk donanım testi

1. Pervaneleri sökün.
2. ARM ve DISARM'ı deneyin.
3. ARM açıkken bağlantı kablosunu çekin, motorların durduğunu görün.
4. Her motorun yönünü kontrol edin. Ters dönen motoru `mixer.py` içindeki `YON` listesinden düzeltin.
5. Roll, pitch ve yön değerlerinin doğru tarafa arttığını kontrol edin.
6. Sonra havuzda düşük güçle deneyin.

## Ayarlar

Aşağıdaki değerler başlangıç tahminidir ve gerçek araçta ayarlanmalıdır.

| Ayar | Dosya |
|---|---|
| Motor yönleri (`YON`), gaz sınırı (`GAZ_SINIRI`) | `RPI_ARD/Rpi_to_ard/mixer.py` |
| Arduino gaz sınırı (`GAZ_SINIRI`), öbürüyle aynı olmalı | `RPI_ARD/Ard_to_rpi/Ard_to_rpi.ino` |
| PID kazançları | `RPI_ARD/Rpi_to_ard/arduino_kopru.py` |
| Kol açıları (`KOL_KAPALI`, `KOL_ACIK`) | `RPI_ARD/Rpi_to_ard/ag_arac.py` |
| En büyük görev derinliği (`EN_DERIN`), görev toleransları | `RPI_KON/gorev.py` |
| Sıcaklık ve nem alarm eşikleri | `RPI_KON/rov_arayuz.py` |
| Çubuk ölü bölgesi ve hassasiyeti | `RPI_KON/joystick.py` |
| Kamera yolu, çözünürlük, kare hızı | `RPI_ARD/Rpi_to_ard/cam_conn.py` |

Kol açılarını küçük adımlarla bulun. Servo sona dayanıp zorlanırsa ısınır ve yanabilir.

## Sorun giderme

| Belirti | Bakılacak yer |
|---|---|
| ARANIYOR veya BAĞLANTI YOK | IP ve port doğru mu, `ping` cevap veriyor mu, Pi'de `systemctl status basilix-arac` |
| ARDUINO YOK | Pi'ye ulaşılıyor ama Arduino'dan veri gelmiyor. USB kablosunu kontrol edin |
| KAMERA ARANIYOR | Pi'de `systemctl status basilix-kamera basilix-mediamtx` |
| ARM REDDEDİLDİ | Arduino ARM isteğini onaylamadı. USB bağlantısını kontrol edip yeniden deneyin |
| Yön veya derinlik sensörü alarmı | I2C kabloları ve adresleri |
| Arduino kodunda `MS5837` derleme hatası | Yanlış kütüphane kurulu, [Arduino kurulumuna](#1-arduino-mega-2560) bakın |

Araç programının kayıtları: `journalctl -u basilix-arac -f`

Motorları tek tek denemek için önce `sudo systemctl stop basilix-arac` ile servisi durdurun, sonra `python3 RPI_ARD/Rpi_to_ard/main.py` çalıştırın.

## Dosya yapısı

```
RPI_KON/                      Su üstü bilgisayarı
  rov_arayuz.py, .ui          Ana pencere
  gostergeler.py              Pusula, ufuk, motor ve derinlik çizimleri
  gorev_editor.py             Blok editörü
  gorev.py                    Görev blokları ve yürütücü (Pi de kullanır)
  ag_yuzey.py                 UDP haberleşmesi
  joystick.py                 Xbox kumandası
  cam_watch.py                RTSP görüntü okuyucu
RPI_ARD/
  Ard_to_rpi/                 Arduino kodu
  Rpi_to_ard/                 Raspberry Pi
    ag_arac.py                Ana program: UDP, ARM, görev
    arduino_kopru.py          Arduino haberleşmesi, PID
    mixer.py                  Eksen komutlarını motorlara dağıtır
    cam_conn.py               Kamera yayını
    main.py                   Terminalden motor testi
    sahte_arduino.py          Donanımsız deneme
  servis/                     Pi'de otomatik başlatma
```

Geliştirici notları ve haberleşme protokolü: [CLAUDE.md](CLAUDE.md)
