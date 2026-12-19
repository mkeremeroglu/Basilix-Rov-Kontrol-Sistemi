#include <ArduinoJson.h>
#include <Servo.h>
#include <Wire.h>
#include <SPI.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <Adafruit_BNO055.h>
#include <utility/imumaths.h>

#define SEALEVELPRESSURE_HPA (1013.25)

uint16_t BNO055_SAMPLERATE_DELAY_MS = 50;

Adafruit_BNO055 bno = Adafruit_BNO055(55, 0x28, &Wire);

Servo esc[8];
const int PIN[8] = {3, 4, 2, 5, 7, 9, 11, 13};

Servo kol;

Servo isik;

Adafruit_BME280 bme;

int motor[8] = {0};            // şu an uygulanan değerler
unsigned long sonPaket = 0;    // en son komutun geldiği an
unsigned long sonTel = 0;

char tampon[128];
int konum = 0;

void setup() {
  Serial.begin(115200);
  for (int i = 0; i < 8; i++) {
    esc[i].attach(PIN[i]);
    esc[i].writeMicroseconds(1500);   // dur
  }

  bno.begin();
  bno.setExtCrystalUse(true); 

  kol.attach(6);

  isik.attach(8);

  delay(3000);                        // ESC'ler sinyali tanısın
}

void loop() {
  seriOku();

  // Bağlantı koptuysa hepsini durdur
  if (millis() - sonPaket > 500) {
    for (int i = 0; i < 8; i++) motor[i] = 0;
  }

  // Değerleri ESC'lere uygula
  for (int i = 0; i < 8; i++) {
    esc[i].map(motor[i],-100,100,1100,1900)
  }

  // Her 50 ms'de telemetri gönder
  if (millis() - sonTel >= 50) {
    sonTel = millis();

    JsonDocument doc;
    doc["t"] = "tel";
    // doc["h"] = heading; doc["d"] = derinlik; ... sensörler burada

    if (bme.readTemperature()){
      doc["s"] = bme.readTemperature(); //Sıcaklık
    }
    else{
      doc["s"] = "SICAKLIK DEĞER OKUNAMADI"
    }
    
    if (bme.readPressure()){
      doc["p"] = bme.readPressure() / 100.0F
    }

    else{
      doc["p"] = "BASINÇ DEĞERİ OKUNAMADI"
    }

    if(bme.readHumidity()){
      doc["n"] = bme.readHumidity()
    }
    
    else{
      doc["n"] = "NEM DEĞERİ OKUNAMADI"
    }

    sensors_event_t orientationData;
    bno.getEvent(&orientationData, Adafruit_BNO055::VECTOR_EULER);

    float heading = orientationData.orientation.x;

    uint8_t sys, gyro, accel, mag;
    bno.getCalibration(&sys, &gyro, &accel, &mag);

    sensors_event_t angVelocityData;
    bno.getEvent(&angVelocityData, Adafruit_BNO055::VECTOR_GYROSCOPE);

    doc["x"] = orientationData.orientation.x;
    doc["y"] = orientationData.orientation.y;
    doc["z"] = orientationData.orientation.z;
    doc["h"] = heading;

    doc["k"] = kol.read();

    JsonArray o = doc["o"].to<JsonArray>();
    for (int i = 0; i < 8; i++) o.add(motor[i]);

    serializeJson(doc, Serial);
    Serial.println();
  }
}

void seriOku() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      tampon[konum] = '\0';
      konum = 0;

      JsonDocument doc;
      if (!deserializeJson(doc, tampon) && doc["m"].is<JsonArray>()) {
        for (int i = 0; i < 8; i++) {
          motor[i] = constrain((int)doc["m"][i], -100, 100);
        }
        sonPaket = millis();
      }
    } else if (c != '\r' && konum < (int)sizeof(tampon) - 1) {
      tampon[konum++] = c;
    }
  }
}
