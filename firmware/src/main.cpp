// ESP32 + MPU6050 vibration monitor.
//
// 1. Samples the accelerometer's z axis at 1 kHz into 1024-sample windows.
// 2. Learns a baseline from the first kBaselineWindows windows (machine running normally)
//    and stores it in flash, so it survives reboots.
// 3. Scores each new window and publishes features, score and alarm state over MQTT.
//    Windows far quieter than the baseline are reported as "idle" (machine off), not scored.
//
// Hold the BOOT button during power-up to forget the baseline and relearn.
//
// STATUS: the maths in features.h is tested on the host against the Python reference.
// This sketch has not yet been flashed to a board; see docs/deployment-log.md.

#include <Arduino.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <Wire.h>

#include "features.h"
#include "secrets.h"  // WIFI_SSID, WIFI_PASS, MQTT_HOST, MQTT_PORT (copy secrets.example.h)

using namespace vibemon;

constexpr uint8_t kMpuAddr = 0x68;
constexpr int kBootPin = 0;
constexpr int kBaselineWindows = 60;  // ~1 minute of normal running
constexpr uint32_t kSamplePeriodUs = static_cast<uint32_t>(1e6 / kFsHz);
const char* kTopic = "vibemon/motor1";

WiFiClient net;
PubSubClient mqtt(net);
Preferences prefs;
Detector detector;
std::vector<std::vector<float>> baseline;
static float window_buf[kWindow];

void mpuWrite(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(kMpuAddr);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

void mpuInit() {
  Wire.begin();
  Wire.setClock(400000);
  mpuWrite(0x6B, 0x00);  // wake up
  mpuWrite(0x1A, 0x01);  // DLPF 184 Hz: keeps 1 kHz output rate, limits aliasing
  mpuWrite(0x19, 0x00);  // sample rate divider: 1 kHz
  mpuWrite(0x1C, 0x08);  // accel range +/-4 g
}

float readAccelZ() {
  Wire.beginTransmission(kMpuAddr);
  Wire.write(0x3F);  // ACCEL_ZOUT_H
  Wire.endTransmission(false);
  Wire.requestFrom(kMpuAddr, static_cast<uint8_t>(2));
  const int16_t raw = (Wire.read() << 8) | Wire.read();
  return raw / 8192.0f;  // LSB per g at +/-4 g
}

void sampleWindow() {
  uint32_t next = micros();
  for (std::size_t i = 0; i < kWindow; ++i) {
    while (static_cast<int32_t>(micros() - next) < 0) {
    }
    window_buf[i] = readAccelZ();
    next += kSamplePeriodUs;
  }
}

void ensureConnected() {
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; ++i) delay(250);
  }
  if (WiFi.status() == WL_CONNECTED && !mqtt.connected()) {
    mqtt.connect("vibemon-motor1");
  }
}

void saveBaseline() {
  prefs.putBytes("median", detector.medians(), sizeof(float) * kNumFeatures);
  prefs.putBytes("scale", detector.scales(), sizeof(float) * kNumFeatures);
}

bool loadBaseline() {
  float med[kNumFeatures], scl[kNumFeatures];
  if (prefs.getBytes("median", med, sizeof(med)) != sizeof(med)) return false;
  if (prefs.getBytes("scale", scl, sizeof(scl)) != sizeof(scl)) return false;
  detector.load(med, scl);
  return true;
}

void publish(const Features f, float score, int driver, bool alarm) {
  const char* state = !detector.trained() ? "learning"
                      : detector.idle(f)  ? "idle"
                      : alarm             ? "alarm"
                                          : "ok";
  char msg[384];
  int n = snprintf(msg, sizeof(msg), "{\"state\":\"%s\"", state);
  for (std::size_t i = 0; i < kNumFeatures; ++i) {
    n += snprintf(msg + n, sizeof(msg) - n, ",\"%s\":%.5g", kFeatureNames[i], f[i]);
  }
  if (detector.trained()) {
    n += snprintf(msg + n, sizeof(msg) - n, ",\"score\":%.2f,\"driver\":\"%s\"", score,
                  kFeatureNames[driver]);
  } else {
    n += snprintf(msg + n, sizeof(msg) - n, ",\"baseline_windows\":%u",
                  static_cast<unsigned>(baseline.size()));
  }
  snprintf(msg + n, sizeof(msg) - n, "}");
  mqtt.publish(kTopic, msg);
  Serial.println(msg);
}

void setup() {
  Serial.begin(115200);
  pinMode(kBootPin, INPUT_PULLUP);
  prefs.begin("vibemon", false);
  if (digitalRead(kBootPin) == LOW) {
    prefs.clear();
    Serial.println("Baseline cleared; relearning");
  }
  if (loadBaseline()) Serial.println("Baseline loaded from flash");
  mpuInit();
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
}

void loop() {
  sampleWindow();  // ~1 s; networking happens between windows so sampling stays even
  Features f;
  extract(window_buf, kWindow, kFsHz, f);

  float score = 0;
  int driver = 0;
  bool alarm = false;
  if (!detector.trained()) {
    baseline.emplace_back(f, f + kNumFeatures);
    if (baseline.size() >= kBaselineWindows) {
      detector.fit(baseline);
      saveBaseline();
      baseline.clear();
      baseline.shrink_to_fit();
    }
  } else {
    alarm = detector.update(f, &score, &driver);
  }

  ensureConnected();
  mqtt.loop();
  publish(f, score, driver, alarm);
}
