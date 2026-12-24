# BASİLİX ROV Kontrol Sistemi

TEKNOFEST 2027 İnsansız Su Altı Sistemleri Yarışması (Temel Kategori) için araç yazılımı.
Repo: https://github.com/mkeremeroglu/Basilix-Rov-Kontrol-Sistemi
Dil: Türkçe (kod yorumları, değişken adları ve konuşma). Python (PyQt6, pyserial, OpenCV) ve Arduino C++.

## Çalışma tarzı (kullanıcıyla)

- Kullanıcı öğrenerek ilerliyor: yeni kodu çoğunlukla satır satır, "neden böyle" açıklamasıyla ister.
- "Kod yazma" derse sadece mantığı ve yapıyı anlat. Yeni modül yazmadan önce mantığı ve yapıyı konuşmak bu projede iyi çalıştı.
- Kullanıcı Windows (PowerShell) kullanıyor. Komut verirken `unzip` yerine `Expand-Archive` gibi PowerShell karşılığını yaz.
- Test edilmemiş şeyi "çalışıyor" diye sunma. Donanımda hiçbir şey henüz denenmedi (aşağıya bak).

## Donanım

| Parça | Detay |
|---|---|
| Araç bilgisayarı | Raspberry Pi 5 (önce Pi Zero 2W düşünülmüştü, vazgeçildi) |
| Mikrodenetleyici | Arduino, Pi'ye USB seri (115200 baud). Kart: **Mega 2560 mini** (8 KB RAM). Kod Mega için derlendi: 848 bayt RAM; ama sensör kütüphaneleri yerine boş kalıplarla, gerçek kullanım daha yüksek çıkar |
| Motorlar | 6 adet Mitras (Degz) itici, 40 A ESC, çift yönlü varsayımı: 1100-1500-1900 µs (ESC tipi doğrulanmadı) |
| ESC pinleri | M1..M6 = Arduino pin 3, 4, 2, 5, 7, 9 |
| Robot kol | Şimdilik tek servo, pin 6 (`kol`). İleride 6 eksen planlı |
| IMU | BNO055 (Adafruit), I2C 0x28 |
| Ortam | BME280, kodda I2C 0x77 |
| Derinlik | MS5837 (**Blue Robotics** kütüphanesi; Rob Tillaart'ın aynı adlı kütüphanesiyle derlenmez), I2C 0x76 sabit, 30BA modeli, tatlı su yoğunluğu 997 |
| Kamera | Mucif USB düşük ışık kamerası, H.264 1080p, UVC, Pi'ye USB |
| Işık | Donanım sorunu yüzünden koddan çıkarıldı (pin 8 kullanılmıyor) |

**Motor yerleşimi** (üstten görünüş, kırmızı üçgen ön):

```
   M2 ↗        ↖ M1          M1 ön sağ, M2 ön sol,   M3 arka sağ, M4 arka sol: 45° açılı yatay
   M6 ⊙          ⊙ M5        M5 sağ dikey, M6 sol dikey
   M4 ↖        ↗ M3
```

Dikey motorlar yan yana olduğu için **pitch kontrol edilemez** (5 eksen kontrol var). Pitch yüzdürme ve ağırlık dengesiyle çözülecek.
Güç hattı planı: yüzeyden ~36 V, araçta buck ile ~25 V. Yarışmada 50 V üstü yasak. Tether 50 m. Kablo olarak 2x10 mm² H07RN-F düşünülüyor. Tether'a ayrıca Ethernet (Cat5e/6) kablosu gerekiyor. Pi 5 için 5 V / 5 A besleme önerildi. Parçalar Türkiye'den temin edilmeli.

## Mimari

```
Yüzey bilgisayarı (RPI_KON)            Pi 5 (RPI_ARD/Rpi_to_ard)              Arduino
---------------------------            -------------------------              -------
rov_arayuz.py  pencere, mantık         ag_arac.py  UDP, ARM, görev, mod       ESC'ler, kol servosu
joystick.py    Xbox kumanda            arduino_kopru.py  PID, kilitler ─USB─► Ard_to_rpi.ino
ag_yuzey.py  ◄──── UDP 5005 ────►      mixer.py  eksen → 6 motor              sensörler, rampa, failsafe
cam_watch.py ◄──RTSP 8554── MediaMTX ◄── ffmpeg (cam_conn.py) ◄── USB kamera
```

Bölüşüm: yüzey "ne istiyorum" der (eksen komutları, olaylar), Pi "nasıl yapılır" bilir (mixing, PID, görev, sınırlar), Arduino "uygula ve koru" der (rampa, failsafe, ARM).

## Repo yapısı

```
RPI_ARD/Ard_to_rpi/Ard_to_rpi.ino      Arduino kodu
RPI_ARD/Rpi_to_ard/ag_arac.py          Pi ana programı: UDP, ARM, görev yürütme (--sahte: donanımsız)
RPI_ARD/Rpi_to_ard/arduino_kopru.py    Pi ↔ Arduino köprüsü, PID, kilitler
RPI_ARD/Rpi_to_ard/mixer.py            Eksen → motor karıştırıcı (saf fonksiyon)
RPI_ARD/Rpi_to_ard/sahte_arduino.py    Sahte seri port (ARM, failsafe, rampa taklidi)
RPI_ARD/Rpi_to_ard/cam_conn.py         Kamera yayını (ffmpeg → MediaMTX)
RPI_ARD/Rpi_to_ard/main.py             Terminal test programı
RPI_ARD/servis/                        Pi'de otomatik başlatma: kur.sh, mediamtx.yml
RPI_KON/rov_arayuz.py + .ui            Arayüz (gerçek mod; --demo: araçsız, ağsız)
RPI_KON/gostergeler.py                 Çizim widget'ları (.ui'da promoted)
RPI_KON/gorev_editor.py                Blok editörü (.ui'da promoted)
RPI_KON/gorev.py                       Görev blokları, doğrulama, yürütücü. Pi de buradan alır: repo Pi'ye bütün kopyalanmalı
RPI_KON/ag_yuzey.py, joystick.py       Yüzey ağ katmanı, kumanda
RPI_KON/cam_watch.py, joy_exp.py       RTSP okuyucu, kumanda ham değer betiği
```

Donanımsız deneme: bir terminalde `py RPI_ARD/Rpi_to_ard/ag_arac.py --sahte`, diğerinde `py RPI_KON/rov_arayuz.py`, Bağlan'da IP `127.0.0.1`.

## Ağ protokolü (UDP 5005, paket başına bir JSON)

- Yüzey → Pi 20 Hz: `{"tip":"kom","oturum","no","eksen":{..},"komutlar":[[no,ad,değer],..]}`. Komut adları: `arm, disarm, acil, derinlik, yon, gorev, gorev_durdur, derinlik_sifirla, kol`.
- Pi → yüzey 20 Hz: `{"tip":"tel","oturum","arac","no","onay","tel":{köprü telemetrisi + gorev, arm_red, notr_bekle, kilit, kol_acik, d_sifir}}`.
- Komutlar `onay` gelene kadar her pakette tekrar gider, Pi numarasına göre bir kez uygular. ARM, görev, kilit istekleri 1 sn'de düşer; durdurma ve bırakma düşmez.
- Pi 0,5 sn paket almazsa DISARM eder ve görevi iptal eder. Etkin yüzey varken ikinci yüzey komuta alamaz.
- `ag_arac.py` tek döngülü ve beklemesizdir. Orada `kopru.arm()` **kullanma** (1 sn bekler, bu sırada gelen acil durdurma gecikir); `disarm()` + `arm_iste()` kullan.
- `ag_yuzey.py` bilerek arayüzün iş parçacığında: arayüz donarsa araç durur.

## Seri protokol (satır sonu `\n`, her satır bir JSON nesnesi)

**Pi → Arduino**, 20 Hz sürekli (aynı zamanda kalp atışı):

```json
{"m":[0,50,50,0,-30,-30],"k":90}
{"a":1}        ARM isteği     {"a":0}   DISARM (sayı gönder; true/false Arduino'da is<int>() ile kabul edilmez)
```

- `m`: 6 motor, tamsayı -100..100. `k`: kol açısı 0..180 (sadece ayarlandıysa gönderilir). Alanlar bağımsız, eksik alan eski değeri korur.

**Arduino → Pi**, 20 Hz telemetri (`"t":"tel"`):

| Alan | Anlam |
|---|---|
| `x`, `y`, `z` | BNO055 euler: heading, roll, pitch (montaj yönüne göre işaretler doğrulanmalı) |
| `d` | derinlik (m, ham; sıfırlama Pi'de) |
| `s`, `p`, `n` | gövde içi sıcaklık, basınç (hPa), nem |
| `k` | kol açısı |
| `a` | ARM durumu (bool) |
| `o` | 6 motorun **gerçekte uygulanan** (rampadan geçmiş) değeri |
| `up` | Arduino çalışma süresi (ms) |

Sensör yoksa/okunamazsa değer `null` gider. Seri hatta asla düz metin yazma (JSON hattını bozar).

## Arduino davranışları (Ard_to_rpi.ino)

- Bloklamayan seri okuma, 128 baytlık tampon, taşan satır tamamen atılır.
- **Failsafe:** 500 ms motor komutu gelmezse hedefler sıfırlanır ve ARM düşer (bağlantı dönünce yeniden ARM gerekir).
- **ARM** sadece hedefler nötrken (|değer| ≤ 5) ve taze paket varken kabul edilir. DISARM her zaman çalışır.
- **Rampa:** `hedef[]` → `uyg[]`, 200 yüzde/sn, `dt` en fazla 0,1 sn. DISARM ve failsafe'de rampasız, anında 1500 µs.
- ESC'ye her döngüde yazılır (Servo kütüphanesi son sinyali tekrarlar; DISARM'da 1500 yazılmazsa motor döner).
- I2C takılırsa 10 ms'de vazgeçilir (`setWireTimeout`); yoksa loop durur ve failsafe çalışmazdı. Üç açı da tam 0 ise veya derinlik akla yatmıyorsa `null` gider.
- Derinlik 200 ms'de bir okunur (`ms5837.read()` yaklaşık 40 ms bloklayabilir). Başlatma sonuçları bayraklarda (`bno_ok`, `bme_ok`, `ms_ok`).
- Açılışta ESC'ler için 3 sn bekleme var.

## Pi tarafı

### Birim kararı
İç birim -1..+1 (kumanda, mixer, PID çıkışları). **Sadece `arduino_kopru.py` Arduino'ya gitmeden önce ×100 yapıp yuvarlar.** Arduino protokolü yüzde (-100..100) kalır.

### `arduino_kopru.py`
- `ArduinoKopru`: iki thread (okuyucu, kontrol), üç ayrı kilit (`ser_kilidi`, `_durum_kilidi`, `_hedef_kilidi`). Port kopunca çökmez, saniyede bir yeniden bağlanır.
- `hareket_ayarla(surge, sway, heave, roll, pitch, yaw)` normal sürüş. `motor_ayarla([6 değer])` mixer'ı atlayan test modu (`hareket_ayarla` çağrılınca normale döner).
- `arm()` önce kilitleri/komutları sıfırlar, nötrü gönderir, telemetride `a: true` görene kadar bekler. `disarm()` her şeyi sıfırlar ve `{"a":0}` yollar.
- `telemetri()` kopya döner, `yas` (paket yaşı, sn) ekler ve derinlikten ofseti düşer. `derinlik_sifirla()` ofseti ayarlar (aracı yüzeyde, sensör suya değerken çağır, kilitlemeden önce; arayüzde "Yüzeyde sıfırla", sadece DISARM iken).
- **Otonomi:** `derinlik_kilitle(hedef=None)`, `heading_kilitle(hedef=None)`, `derinlik_birak()`, `heading_birak()`, `otonomi_durumu()`. Hedef verilmezse mevcut değer tutulur.
  - Düzeltmeler sadece ARM açık ve telemetri < 0,5 sn tazeyken uygulanır, aksi hâlde PID sıfırlanır. Aynı telemetri örneği (`up`) iki kez işlenmez.
  - Düzeltmeler **eksen seviyesinde** (yaw ve heave) operatör komutuna eklenir, sonra mixer'a girer.
  - Yön hatası: `(hedef - x + 180) % 360 - 180`. Derinlik hatası: `d - hedef` (pozitif = derinde, yukarı it).
  - Kazançlar başlangıç tahminidir: derinlik `kp=0.6, ki=0.1, kd=0, sınır 0.5`; yön `kp=0.008, ki=0.0002, kd=0.003, sınır 0.4`. Derinlik için `kd=0` çünkü derinlik 200 ms'de bir güncelleniyor (testere dişi türev).

### `mixer.py`
`karistir(surge, sway, heave, roll, pitch, yaw)` → 6 motor (-1..1). Adımlar: katsayı toplamı → en büyük değer `GAZ_SINIRI`'nı (0,6) aşarsa hepsini aynı oranda küçült → `YON` çarpanı → ölü bölge (0,03).

İşaret konvansiyonu: surge ileri +, sway sağ +, heave yukarı +, roll sağ taraf aşağı +, yaw saat yönü +, pitch burun yukarı +.

| Motor | surge | sway | heave | roll | pitch | yaw |
|---|---|---|---|---|---|---|
| M1 ön sağ | + | − | 0 | 0 | 0 | − |
| M2 ön sol | + | + | 0 | 0 | 0 | + |
| M3 arka sağ | + | + | 0 | 0 | 0 | − |
| M4 arka sol | + | − | 0 | 0 | 0 | + |
| M5 sağ dikey | 0 | 0 | + | − | 0 | 0 |
| M6 sol dikey | 0 | 0 | + | + | 0 | 0 |

Tabloyu motorların fiziksel itme çizgisi için **varsaydık**. Görselden köşegen yönleri net okunamadı. Test: ileri komutunda araç geri gidiyorsa `YON`, sağa yan komutunda sola gidiyorsa sway sütununun işaretleri çevrilir. Doyma durumunda dönme komutlarına öncelik vermek ileride düşünülecek.

### Robot kol
Tek servo, tek tuşla aç/kapa (kumandada A, ekranda `kol_btn`), sadece ARM açıkken. DISARM'da son konumunu korur. Açılar `ag_arac.py` içinde `KOL_KAPALI` 60 ve `KOL_ACIK` 120: tahmin, mekaniğe göre ayarlanacak.

## Kamera (RTSP)

- Kamera H.264'ü kendisi üretir. Pi'de **yeniden kodlama yok**: `ffmpeg -c:v copy` ile MediaMTX'e (Pi'de, port 8554) yayınlanır. Adres: `rtsp://<Pi IP>:8554/rov`.
- MediaMTX hazır bir RTSP sunucusu (GitHub `bluenviron/mediamtx`, `linux_arm64`), kendi kodumuz yok. `cam_conn.py` ffmpeg'i çalıştırır, kamera/ffmpeg düşerse yeniden başlatır, H.264 yoksa MJPEG'e düşer. systemd servislerini `RPI_ARD/servis/kur.sh` kurar.
- Yüzeyde `cam_watch.py`: ayrı thread her zaman en yeni kareyi tutar (gecikme birikmesin). Arayüz adresi Bağlan penceresinden alır.
- Kamera yolu için `/dev/v4l/by-id/...`, Arduino için `/dev/serial/by-id/...` kullan.

## Yüzey kumandası (Xbox)

`joystick.py`, SDL controller eşlemesiyle okur. Sol çubuk surge/sway, sağ çubuk yatay yaw, RT − LT heave, Start 1 sn basılı ARM, Back DISARM, B acil durdur, X/Y derinlik/yön kilidi, A robot kol aç/kapa. Dairesel ölü bölge 0,12, expo 0,4. Roll (LB/RB) eklenmedi. Kumanda kopunca eksenler sıfırlanır, ARM sürer. ARM'dan ve görevden sonra Pi, çubuklar bir kez bırakılana kadar eksen uygulamaz (`notr_bekle`). Kilit açıkken çubuk (yaw veya heave) itilirse o kilit askıya alınır, bırakıldığı anda **yeni değere** kilitlenir (kullanıcının kararı; `ag_arac.py` `_cubuk_kilit`).

## Arayüz (yüzey, PyQt6)

- Endüstriyel koyu gri tema, kamera merkezde. Renk anlamı: yeşil ölçülen, turuncu operatör isteği veya uyarı, kırmızı alarm/durdurma. Şerit pusula tam derece yazar.
- `Pencere` ağ bilmez: `guncelle()`, `kumanda_goster()`, `video.kare_goster()` girişleri ve sinyaller. `ag_bagla`, `kumanda_bagla`, `KameraBagi` bunları bağlar.
- ARMED ve görev durumu sadece araçtan gelen bilgiyle gösterilir. Eski veri `--` olur. DISARM ve ACİL DURDUR her sekmede açıktır.
- SP kutuları operatör yazmadıkça ölçülen değeri izler; kilit bulunduğu yerde başlar.
- **Otonom Seyir** sekmesi: `dal` (yüzeyden mutlak), `in` (hedef derinliğe ekler), `git` (önce yönelir, sonra süre; mesafe ölçmez), `sag`/`sol` (1-360°, hep seçilen taraftan), `bekle`, `cik`. Tolerans ve zaman aşımları `gorev.py` başında, hepsi tahmin.

## Doğrulanmayanlar (bunları "bitti" sayma)

1. **Arduino kodu donanımda denenmedi.** Mega için boş sensör kalıplarıyla derlendi; gerçek kütüphanelerle (Blue Robotics MS5837, Adafruit BNO055, BME280, Unified Sensor) henüz derlenmedi.
2. Python tarafı yalnızca sahte Arduino ile denendi (paket kaybı ve kopma dahil). Kumanda sahte nesneyle, kamera yerel MJPEG RTSP yayınıyla denendi; gerçek kumanda, H.264, MediaMTX ve `servis/kur.sh` denenmedi.
3. **Motor dönüş yönleri, `YON` çarpanları ve mixer işaretleri** pervanesiz testte doğrulanmalı.
4. **BNO055 eksen işaretleri** (roll/pitch) montaja bağlı, doğrulanmadı. Heading saat yönünde artar varsayıldı.
5. **I2C adresleri:** BME280 kodda 0x77, MS5837 0x76. Modülün gerçek adresini tara. (Daha önce her ikisinin de 0x76 olabileceği, çakışırsa BME280'in SDO pinini 3,3 V'a bağlamak gerektiği konuşuldu.)
6. ESC çift yönlü mü, 1100-1900 µs aralığı doğru mu: ürün sayfasından doğrulanmadı.
7. PID kazançları tahmindir, havuzda ayarlanacak. Her kilidin işaret testi (yaw ve heave yönü) yapılmadı.

## Yapılacaklar (öncelik sırasıyla)

1. Eksik Arduino kütüphanelerini kur, derle; ARM/DISARM/failsafe/rampa testlerini pervanesiz yap (`main.py` ile).
2. Mixer ve motor yönlerini donanımda doğrula, `YON` ayarla.
3. Pi'ye kurulum: MediaMTX, `servis/kur.sh`, sabit IP'ler. Gerçek kumanda ve kamerayla deneme.
4. PID, görev toleransları ve alarm eşiklerini havuzda ayarla. `gorev.py` `EN_DERIN` (20 m) değerini havuza göre düşür.
5. Arduino: donanımsal watchdog (Mega bootloader'ı destekliyor mu bak), kol başlangıç konumu, BNO055 kalibrasyon bilgisi, sızıntı sensörü, batarya voltaj/akım, MS5837 için bloklamayan okuma.
6. Roll dengeleme PID'i (isteğe bağlı). Eksik tahrikli pitch için pasif denge.

## Güvenlik kuralları (değiştirme)

- Açılışta ve her yeniden başlamada **ARM kapalı**. Bağlantı kopunca motorlar durur ve ARM düşer.
- Durdurma (DISARM, failsafe, E-STOP) **hiçbir zaman rampadan veya filtreden geçmez**.
- Zincirde iki failsafe: yüzey → Pi (zaman aşımı) ve Pi → Arduino (500 ms). Her halka bir öncekini yedekler.
- Gaz sınırı iki yerde olmalı: Pi'de (`GAZ_SINIRI`) ve Arduino'da (`GAZ_SINIRI` 60; ikisini birlikte değiştir).
- Yazılım E-STOP'u tek başına yeterli sayma: şartnamedeki **donanımsal kesme** (güç rölesi/şalter) ve sigorta koruması gereksinimleri kontrol edilmeli.
- Testler önce **pervanesiz**, düşük gazla; sonra havuzda küçük gazla.
- Yazılımın ürettiği hata mesajları seri hatta düz metin olarak basılmaz.
