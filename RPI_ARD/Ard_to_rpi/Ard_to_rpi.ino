#include <ArduinoJson.h>
#include <Servo.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <Adafruit_BNO055.h>
#include <utility/imumaths.h>
#include "MS5837.h"

Adafruit_BNO055 bno = Adafruit_BNO055(55, 0x28, &Wire);
Adafruit_BME280 bme;
MS5837 ms5837;

Servo esc[6];
const int PIN[6] = {3, 4, 2, 5, 7, 9};
Servo kol;

bool bno_ok = false, bme_ok = false, ms_ok = false;

float hedef[6];                 // Pi'nin istediği değerler (-100..100)
float uyg[6];                   // ESC'ye uygulanan (rampadan geçmiş) değerler
const float MAX_HIZ = 200.0;    // rampa hızı, yüzde/saniye
const int GAZ_SINIRI = 60;      // Pi hata yapsa da aşılamayan üst sınır (mixer.py ile aynı)

unsigned long sonRampa = 0;
unsigned long sonPaket = 0;     // son motor komutunun geldiği an
unsigned long sonTel = 0;
unsigned long sonDerinlik = 0;
float derinlik = 0;
bool derinlik_ok = false;       // son okuma başarılı mı

char tampon[128];
int konum = 0;
bool tasma = false;             // satır tampona sığmadıysa tamamı atılır
bool engine_arm = false;

void setup() {
  Serial.begin(115200);
  Wire.begin();

  for (int i = 0; i < 6; i++) {
    esc[i].attach(PIN[i]);
    esc[i].writeMicroseconds(1500);   // dur
  }
  kol.attach(6);

  // Sonuçlar telemetride gider; seri hatta düz metin yazılmaz
  bno_ok = bno.begin();
  if (bno_ok) bno.setExtCrystalUse(true);
  bme_ok = bme.begin(0x77);
  ms_ok = ms5837.init();
  if (ms_ok) {
    ms5837.setModel(MS5837::MS5837_30BA);   // init'ten sonra
    ms5837.setFluidDensity(997);            // tatlı su
  }

  delay(3000);                        // ESC'ler sinyali tanısın

  // I2C hattı takılırsa (su, kopuk kablo) Wire sonsuza kadar bekler; loop durur,
  // failsafe çalışmaz ve ESC'ler son gazda kalır. 10 ms sonra vazgeçsin.
  Wire.setWireTimeout(10000, true);
  sonRampa = millis();
}

void loop() {
  seriOku();

  // Bağlantı koptuysa durdur ve DISARM
  if (millis() - sonPaket > 500) {
    for (int i = 0; i < 6; i++) hedef[i] = 0;
    engine_arm = false;
  }

  if (engine_arm) {
    rampaUygula();
  } else {
    for (int i = 0; i < 6; i++) uyg[i] = 0;   // rampasız, anında dur
    sonRampa = millis();
  }

  for (int i = 0; i < 6; i++) {
    esc[i].writeMicroseconds(map((int)round(uyg[i]), -100, 100, 1100, 1900));
  }

  if (ms_ok && millis() - sonDerinlik >= 200) {
    sonDerinlik = millis();
    Wire.clearWireTimeoutFlag();
    ms5837.read();
    float yeni = ms5837.depth();
    // Kopuk sensör anlamsız sayı üretir; akla yatmayan değeri okunamadı say
    derinlik_ok = !Wire.getWireTimeoutFlag() && yeni > -3 && yeni < 60;
    if (derinlik_ok) derinlik = yeni;
  }

  if (millis() - sonTel >= 50) {
    sonTel = millis();
    telemetriGonder();
  }
}

void telemetriGonder() {
  JsonDocument doc;
  doc["t"] = "tel";

  // Sensör yoksa veya okunamıyorsa null gider
  doc["s"] = nullptr;
  doc["p"] = nullptr;
  doc["n"] = nullptr;
  if (bme_ok) {
    float sicaklik = bme.readTemperature();
    float basinc = bme.readPressure() / 100.0F;
    float nem = bme.readHumidity();
    if (!isnan(sicaklik)) doc["s"] = sicaklik;
    if (!isnan(basinc))   doc["p"] = basinc;
    if (!isnan(nem))      doc["n"] = nem;
  }

  doc["x"] = nullptr;
  doc["y"] = nullptr;
  doc["z"] = nullptr;
  if (bno_ok) {
    sensors_event_t yon;
    bno.getEvent(&yon, Adafruit_BNO055::VECTOR_EULER);
    // Sensör kopar ya da resetlenirse üç açı da tam 0 okunur. Bunu "kuzeye bakıyor"
    // diye göndermek yön kilidini yanıltır; null kalsın.
    if (yon.orientation.x != 0 || yon.orientation.y != 0 || yon.orientation.z != 0) {
      doc["x"] = yon.orientation.x;
      doc["y"] = yon.orientation.y;
      doc["z"] = yon.orientation.z;
    }
  }

  if (derinlik_ok) doc["d"] = derinlik;
  else       doc["d"] = nullptr;

  doc["k"] = kol.read();
  doc["a"] = engine_arm;
  doc["up"] = millis();

  JsonArray o = doc["o"].to<JsonArray>();
  for (int i = 0; i < 6; i++) o.add((int)round(uyg[i]));

  serializeJson(doc, Serial);
  Serial.println();
}

void seriOku() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      tampon[konum] = '\0';
      konum = 0;
      if (!tasma) paketiIsle();
      tasma = false;
    } else if (c != '\r') {
      if (konum < (int)sizeof(tampon) - 1) tampon[konum++] = c;
      else tasma = true;
    }
  }
}

void paketiIsle() {
  JsonDocument doc;
  if (deserializeJson(doc, tampon)) return;   // bozuk paket

  if (doc["m"].is<JsonArray>()) {             // motorlar
    for (int i = 0; i < 6; i++) hedef[i] = constrain((int)doc["m"][i], -GAZ_SINIRI, GAZ_SINIRI);
    sonPaket = millis();
  }

  if (doc["k"].is<int>()) {                   // kol servosu
    kol.write(constrain((int)doc["k"], 0, 180));
  }

  if (doc["a"].is<int>()) {                   // ARM / DISARM
    if ((int)doc["a"] == 0) {
      engine_arm = false;
      for (int i = 0; i < 6; i++) hedef[i] = 0;
    } else {
      bool notr = true;
      for (int i = 0; i < 6; i++) if (abs(hedef[i]) > 5) notr = false;
      if (notr && millis() - sonPaket < 500) engine_arm = true;
    }
  }
}

void rampaUygula() {
  unsigned long simdi = millis();
  float dt = (simdi - sonRampa) / 1000.0;
  sonRampa = simdi;
  if (dt > 0.1) dt = 0.1;               // takılma sonrası sıçramayı önle
  float adim = MAX_HIZ * dt;

  for (int i = 0; i < 6; i++) {
    float fark = hedef[i] - uyg[i];
    if (fark > adim)       uyg[i] += adim;
    else if (fark < -adim) uyg[i] -= adim;
    else                   uyg[i] = hedef[i];
  }
}
