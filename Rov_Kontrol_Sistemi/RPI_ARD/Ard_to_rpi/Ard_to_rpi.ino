#include <ArduinoJson.h>
#include <Servo.h>

Servo esc[8];
const int PIN[8] = {3, 4, 2, 5, 7, 9, 11, 13};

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