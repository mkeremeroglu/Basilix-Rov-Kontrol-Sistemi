# Basilix Rov Kontrol Sistemi

Kayseri Fen Lisesi Göktim Rov takımının 2027 Teknofest Mavi Vatan Su Altı Sistemleri Yarışması için yazdığı ROV Kontrol Sistemi

## Özellikler
- Oto Derinlik: Aracın, sensörlerinden aldığı bilgiyle motorlarını kendi
  kendine ayarlayarak istenen derinlikte sabit kalmasını sağlayan
  fonksiyondur.
- Oto Kerteriz (Yön Sabitleme): Aracın, sensörlerinden aldığı bilgiyle
  istenen yöne bakmaya devam etmesini sağlayan fonksiyondur.

## Elektronik Tasarım
- Su üstü kontrol istasyonu CAT6 internet kablosuyla ROV'un içindeki Raspberry pi ile UDP protokolü ile haberleşir, Sensör bilgilerini alır ve komut bilgilerini gönderir
- Raspberry Pi USB Serial üzerinden arduinoyla haberleşir
- Raspberry pi kamera verisini işler ve yüzeye yollar
- Arduino sensörlerden gelen verileri Raspberry Pi'a iletir, Raspberry Pi'dan gelen komut bilgileri dahilinde motorları sürer
