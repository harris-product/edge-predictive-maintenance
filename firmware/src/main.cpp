// ESP32 + MPU6050 vibration monitor.
//
// 1. Samples the accelerometer's z axis at 1 kHz into 1024-sample windows.
// 2. Learns a baseline from the first kBaselineWindows windows (machine running normally)
//    and stores it in flash, so it survives reboots. Windows where the machine was stopped
//    are left out; if fewer than 10 running windows remain, it tries again with the next
//    kBaselineWindows windows.
// 3. Scores each new window and publishes features, score and alarm state over MQTT.
//    An alarm holds until the score has been back below a lower clear threshold for a few
//    windows, so a fault hovering near the threshold doesn't flap between alarm and ok.
//    Windows far quieter than the baseline are reported as "idle" (machine off), not scored.
//    A flat-lined signal or failed I2C reads are reported as "sensor_fault": never scored,
//    never learned from, and the MPU6050 is re-initialised in case it reset asleep.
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
// More failed reads than this in a window (1%) = sensor fault. A few glitches are tolerated:
// those samples just repeat the previous reading.
constexpr unsigned kMaxI2cErrors = 10;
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

// Register setup only, so it can be re-run after a sensor fault without restarting the bus.
void mpuConfigure() {
  mpuWrite(0x6B, 0x00);  // wake up
  mpuWrite(0x1A, 0x01);  // DLPF 184 Hz: keeps 1 kHz output rate, limits aliasing
  mpuWrite(0x19, 0x00);  // sample rate divider: 1 kHz
  mpuWrite(0x1C, 0x08);  // accel range +/-4 g
}

void mpuInit() {
  Wire.begin();
  Wire.setClock(400000);
  mpuConfigure();
}

// Returns false if the sensor didn't answer; *g is then left unchanged.
bool readAccelZ(float* g) {
  Wire.beginTransmission(kMpuAddr);
  Wire.write(0x3F);  // ACCEL_ZOUT_H
  Wire.endTransmission(false);  // repeated start; some cores report non-zero here on success
  if (Wire.requestFrom(kMpuAddr, static_cast<uint8_t>(2)) != 2) return false;
  const uint8_t hi = Wire.read();
  const uint8_t lo = Wire.read();
  *g = static_cast<int16_t>((hi << 8) | lo) / 8192.0f;  // LSB per g at +/-4 g
  return true;
}

// Fills window_buf; returns the number of failed reads (those samples repeat the last good one).
unsigned sampleWindow() {
  unsigned errors = 0;
  float last = 0.0f;
  uint32_t next = micros();
  for (std::size_t i = 0; i < kWindow; ++i) {
    while (static_cast<int32_t>(micros() - next) < 0) {
    }
    if (!readAccelZ(&last)) ++errors;
    window_buf[i] = last;
    next += kSamplePeriodUs;
  }
  return errors;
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

void publish(const Features f, float score, int driver, bool alarm, bool sensor_fault,
             unsigned i2c_errors) {
  const char* state = sensor_fault          ? "sensor_fault"
                      : !detector.trained() ? "learning"
                      : detector.idle(f)    ? "idle"
                      : alarm               ? "alarm"
                                            : "ok";
  char msg[384];
  int n = snprintf(msg, sizeof(msg), "{\"state\":\"%s\"", state);
  if (i2c_errors) n += snprintf(msg + n, sizeof(msg) - n, ",\"i2c_errors\":%u", i2c_errors);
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
  // ~1 s; networking happens between windows so sampling stays even
  const unsigned i2c_errors = sampleWindow();
  Features f;
  extract(window_buf, kWindow, kFsHz, f);

  float score = 0;
  int driver = 0;
  bool alarm = false;
  const bool sensor_fault = i2c_errors > kMaxI2cErrors || detector.sensor_fault(f);
  if (sensor_fault) {
    // No data: don't learn from it or score it; break any run of high windows, clear any alarm.
    // Wake the sensor in case it browned out and restarted asleep (it then reads 0).
    detector.reset_streak();
    mpuConfigure();
  } else if (!detector.trained()) {
    baseline.emplace_back(f, f + kNumFeatures);
    if (baseline.size() >= kBaselineWindows) {
      if (detector.fit(baseline)) saveBaseline();
      baseline.clear();
      baseline.shrink_to_fit();
    }
  } else {
    alarm = detector.update(f, &score, &driver);
  }

  ensureConnected();
  mqtt.loop();
  publish(f, score, driver, alarm, sensor_fault, i2c_errors);
}
