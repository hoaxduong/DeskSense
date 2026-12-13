// DeskSense ESP32 sensor node.
// Responsibilities (see README checklist "Firmware", ADR 0006):
//   1. Read CO2 / PM2.5 / lux, validate, smooth.
//   2. Publish telemetry + status (LWT) over MQTT (docs/mqtt-topics.md).
//   3. (Optional) handle hub commands: calibrate, reboot, set interval.
// No UI, no reminders: the Pi hub owns all state.
// Keep loop() non-blocking: use millis()-based scheduling, never long delay().
//
// Current stage: Wi-Fi + MQTT transport with FAKE sensor values (DS_FAKE_SENSORS),
// to test the link to the broker before the sensor drivers are written.

#include <Arduino.h>
#include <WiFi.h>
#include <Wire.h>
#include <mqtt_client.h>  // ESP-MQTT (bundled with arduino-esp32), supports mqtt:// and wss://
#include <time.h>

#include "config.h"
#include "secrets.h"

#ifndef DS_FAKE_SENSORS
#define DS_FAKE_SENSORS 1
#endif

#ifndef DS_WOKWI
#define DS_WOKWI 0
#endif

#ifndef DS_KIT_SENSORS
#define DS_KIT_SENSORS 0
#endif
#if DS_KIT_SENSORS
#include <DHT.h>
#endif

#if DS_WOKWI
// Wokwi: open guest Wi-Fi; the broker on this PC is reached through the private gateway.
// MQTT user/password still come from secrets.h.
#undef DS_WIFI_SSID
#undef DS_WIFI_PASSWORD
#undef DS_MQTT_URI
#define DS_WIFI_SSID "Wokwi-GUEST"
#define DS_WIFI_PASSWORD ""
#define DS_MQTT_URI "mqtt://host.wokwi.internal:1883"
#include <DHT.h>
// Pins, matching diagram.json
#define DS_PIN_DHT 4
#define DS_PIN_GAS 34    // MQ gas sensor AOUT (ADC1)
#define DS_PIN_LDR 35    // photoresistor module AO (ADC1)
#define DS_PIN_PM_POT 32 // slide potentiometer standing in for PM2.5 (ADC1)
#endif

namespace {

constexpr uint32_t kStatusPublishMs = 60000;
constexpr uint32_t kWifiRetryMs = 10000;

esp_mqtt_client_handle_t mqtt = nullptr;
volatile bool mqttConnected = false;

uint32_t lastSampleMs = 0;
uint32_t lastTelemetryMs = 0;
uint32_t lastStatusMs = 0;
uint32_t lastWifiAttemptMs = 0;
bool wifiWasConnected = false;

char topicTelemetry[64];
char topicStatus[64];
char topicCmd[64];

struct Sample {
    float co2Ppm = NAN;
    float pm25 = NAN;
    float lux = NAN;
    float tempC = NAN;
    float rh = NAN;
};
Sample current;

// ---- sensors -----------------------------------------------------------------

#if DS_FAKE_SENSORS
float drift(float value, float step, float lo, float hi) {
    value += (static_cast<float>(random(-1000, 1001)) / 1000.0f) * step;
    return constrain(value, lo, hi);
}

void sampleSensors() {
    static Sample s{700.0f, 10.0f, 400.0f, 27.0f, 60.0f};
    s.co2Ppm = drift(s.co2Ppm, 25.0f, 420.0f, 2000.0f);
    s.pm25 = drift(s.pm25, 2.0f, 1.0f, 80.0f);
    s.lux = drift(s.lux, 30.0f, 50.0f, 800.0f);
    s.tempC = drift(s.tempC, 0.2f, 20.0f, 34.0f);
    s.rh = drift(s.rh, 1.0f, 30.0f, 85.0f);
    current = s;
}
#elif DS_WOKWI
DHT dht(DS_PIN_DHT, DHT22);

float adcVolts(int pin) { return analogReadMilliVolts(pin) / 1000.0f; }

void sampleSensors() {
    Sample s;
    s.tempC = dht.readTemperature();  // NAN on read error
    s.rh = dht.readHumidity();
    // MQ gas sensor: a rough CO2-equivalent estimate (an MQ sensor is not NDIR CO2).
    s.co2Ppm = 400.0f + adcVolts(DS_PIN_GAS) / 3.3f * 4600.0f;
    // LDR module (Wokwi photoresistor): voltage divider with 10k, gamma 0.7, RL10 50k.
    const float v = constrain(adcVolts(DS_PIN_LDR), 0.01f, 3.29f);
    const float r = 10000.0f * v / (3.3f - v);
    s.lux = powf(50e3f * powf(10.0f, 0.7f) / r, 1.0f / 0.7f);
    // Slide potentiometer: 0..3.3 V -> 0..200 ug/m3.
    s.pm25 = adcVolts(DS_PIN_PM_POT) / 3.3f * 200.0f;
    current = s;
}
#elif DS_KIT_SENSORS
DHT dht(DS_PIN_KIT_DHT, DHT11);

void sampleSensors() {
    Sample s;
    s.tempC = dht.readTemperature();  // NAN on read error
    s.rh = dht.readHumidity();
    s.lux = current.lux;  // updated every second by updateLight() in loop()
#if DS_KIT_HAS_MQ
    // MQ module: a rough CO2-equivalent estimate (an MQ sensor is not NDIR CO2).
    const uint32_t mqMv = analogReadMilliVolts(DS_PIN_KIT_MQ_AO);
    s.co2Ppm = 400.0f + mqMv / 3300.0f * 4600.0f;
#endif
    current = s;  // pm25 stays NAN: no PM sensor in the kit
}
#else
void sampleSensors() {
    // TODO: read SCD41 / PMS5003 / BH1750, validate, smooth; leave NAN on error.
}
#endif

// ---- wiring check (boot) -------------------------------------------------------

const char* i2cName(uint8_t addr) {
    switch (addr) {
        case 0x62: return "SCD4x (CO2)";
        case 0x23: case 0x5C: return "BH1750 (lux)";
        case 0x10: return "VEML7700 (lux)";
        case 0x69: return "SPS30 (PM2.5)";
        case 0x44: case 0x45: return "SHT3x/SHT4x (temp/RH)";
        case 0x76: case 0x77: return "BME280/BMP280";
        case 0x3C: case 0x3D: return "OLED SSD1306";
        default: return "unknown";
    }
}

void scanI2c() {
    Wire.begin(DS_PIN_I2C_SDA, DS_PIN_I2C_SCL);
    Serial.printf("[scan] I2C on SDA=%d SCL=%d\n", DS_PIN_I2C_SDA, DS_PIN_I2C_SCL);
    int found = 0;
    for (uint8_t addr = 1; addr < 127; ++addr) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() == 0) {
            Serial.printf("[scan]   0x%02X  %s\n", addr, i2cName(addr));
            ++found;
        }
    }
    if (found == 0) Serial.println("[scan]   no I2C device (check SDA/SCL, 3.3V, GND)");
}

// PMS5003 streams 32-byte frames starting 0x42 0x4D about once a second.
void checkPms() {
    Serial2.begin(9600, SERIAL_8N1, DS_PIN_PM_RX, DS_PIN_PM_TX);
    const uint32_t start = millis();
    size_t bytes = 0;
    int prev = -1;
    bool frame = false;
    while (millis() - start < 3000 && !frame) {
        while (Serial2.available()) {
            const int b = Serial2.read();
            ++bytes;
            if (prev == 0x42 && b == 0x4D) frame = true;
            prev = b;
        }
        delay(5);
    }
    if (frame) {
        Serial.printf("[scan] PMS5003 on UART RX=%d: frames OK\n", DS_PIN_PM_RX);
    } else if (bytes > 0) {
        Serial.printf("[scan] UART RX=%d: %u bytes but no PMS frame (baud/wiring?)\n", DS_PIN_PM_RX,
                      static_cast<unsigned>(bytes));
    } else {
        Serial.printf("[scan] no PMS5003 data on RX=%d (needs 5V; sensor TX -> GPIO%d)\n", DS_PIN_PM_RX,
                      DS_PIN_PM_RX);
    }
}

// ---- JSON helpers ------------------------------------------------------------

// Appends `"key":value` (or null when NAN) to buf.
void appendNumber(String& buf, const char* key, float value, int decimals) {
    buf += '"';
    buf += key;
    buf += "\":";
    if (isnan(value)) {
        buf += "null";
    } else {
        buf += String(value, decimals);
    }
}

bool isoNow(char* out, size_t len) {
    time_t now = time(nullptr);
    if (now < 1700000000) return false;  // NTP not synced yet
    struct tm t;
    gmtime_r(&now, &t);
    strftime(out, len, "%Y-%m-%dT%H:%M:%SZ", &t);
    return true;
}

// ---- MQTT --------------------------------------------------------------------

void publishStatus() {
    if (!mqttConnected) return;
    const char* sensorState = DS_FAKE_SENSORS ? "ok" : "warming_up";
    String json = "{\"schema\":1,\"state\":\"online\",\"fw\":\"" DS_FW_VERSION "\",\"uptime_s\":";
    json += millis() / 1000;
    json += ",\"rssi\":";
    json += WiFi.RSSI();
#if DS_KIT_SENSORS
    (void)sensorState;
    json += ",\"sensors\":{\"dht11\":\"";
    json += isnan(current.tempC) ? "error" : "ok";
    json += "\",\"light_do\":\"ok\"";
    if (DS_KIT_HAS_MQ) json += ",\"mq\":\"ok\"";
    json += "}}";
#elif DS_WOKWI
    (void)sensorState;
    json += ",\"sensors\":{\"dht22\":\"";
    json += isnan(current.tempC) ? "error" : "ok";
    json += "\",\"mq_gas\":\"ok\",\"ldr\":\"ok\",\"pm_pot\":\"ok\"}}";
#else
    json += ",\"sensors\":{\"scd41\":\"";
    json += sensorState;
    json += "\",\"pms5003\":\"";
    json += sensorState;
    json += "\",\"bh1750\":\"";
    json += sensorState;
    json += "\"}}";
#endif
    esp_mqtt_client_publish(mqtt, topicStatus, json.c_str(), 0, 1, 1);
    Serial.printf("[mqtt] status  %s\n", json.c_str());
}

void publishTelemetry() {
    if (!mqttConnected) return;
    String json = "{\"schema\":1,";
    char ts[32];
    if (isoNow(ts, sizeof ts)) {
        json += "\"ts\":\"";
        json += ts;
        json += "\",";
    }
    appendNumber(json, "co2_ppm", current.co2Ppm, 0);
    json += ',';
    appendNumber(json, "pm25_ugm3", current.pm25, 1);
    json += ',';
    appendNumber(json, "lux", current.lux, 0);
    json += ',';
    appendNumber(json, "temp_c", current.tempC, 1);
    json += ',';
    appendNumber(json, "rh", current.rh, 0);
    json += '}';
    esp_mqtt_client_publish(mqtt, topicTelemetry, json.c_str(), 0, 0, 0);
    Serial.printf("[mqtt] telemetry %s\n", json.c_str());
}

void onMqttEvent(void*, esp_event_base_t, int32_t eventId, void* eventData) {
    auto* event = static_cast<esp_mqtt_event_handle_t>(eventData);
    switch (static_cast<esp_mqtt_event_id_t>(eventId)) {
        case MQTT_EVENT_CONNECTED:
            mqttConnected = true;
            Serial.println("[mqtt] connected");
            esp_mqtt_client_subscribe(mqtt, topicCmd, 1);
            lastStatusMs = 0;  // publish status + telemetry right away
            lastTelemetryMs = 0;
            break;
        case MQTT_EVENT_DISCONNECTED:
            mqttConnected = false;
            Serial.println("[mqtt] disconnected (auto-reconnect)");
            break;
        case MQTT_EVENT_DATA:
            // TODO: handle cmd (calibrate_co2, reboot, set_interval); idempotent by "id".
            Serial.printf("[mqtt] cmd %.*s\n", event->data_len, event->data);
            break;
        case MQTT_EVENT_ERROR:
            Serial.println("[mqtt] error (check broker address, user/password, firewall)");
            break;
        default:
            break;
    }
}

void startMqtt() {
    static const char* lwt = "{\"schema\":1,\"state\":\"offline\"}";
    esp_mqtt_client_config_t cfg = {};
#if ESP_IDF_VERSION_MAJOR >= 5
    cfg.broker.address.uri = DS_MQTT_URI;
    cfg.credentials.username = DS_MQTT_USERNAME;
    cfg.credentials.client_id = DS_DEVICE_ID;
    cfg.credentials.authentication.password = DS_MQTT_PASSWORD;
    cfg.session.keepalive = DS_MQTT_KEEPALIVE_S;
    cfg.session.last_will.topic = topicStatus;
    cfg.session.last_will.msg = lwt;
    cfg.session.last_will.qos = 1;
    cfg.session.last_will.retain = 1;
#else
    cfg.uri = DS_MQTT_URI;
    cfg.username = DS_MQTT_USERNAME;
    cfg.client_id = DS_DEVICE_ID;
    cfg.password = DS_MQTT_PASSWORD;
    cfg.keepalive = DS_MQTT_KEEPALIVE_S;
    cfg.lwt_topic = topicStatus;
    cfg.lwt_msg = lwt;
    cfg.lwt_qos = 1;
    cfg.lwt_retain = 1;
#endif
    mqtt = esp_mqtt_client_init(&cfg);
    esp_mqtt_client_register_event(mqtt, MQTT_EVENT_ANY, onMqttEvent, nullptr);
    esp_mqtt_client_start(mqtt);
    Serial.printf("[mqtt] connecting to %s as %s\n", DS_MQTT_URI, DS_MQTT_USERNAME);
}

// ---- Wi-Fi -------------------------------------------------------------------

void maintainWifi(uint32_t now) {
    const bool connected = WiFi.status() == WL_CONNECTED;
    if (connected && !wifiWasConnected) {
        Serial.printf("[wifi] connected to %s, ip %s, rssi %d\n", DS_WIFI_SSID,
                      WiFi.localIP().toString().c_str(), WiFi.RSSI());
        configTime(0, 0, "pool.ntp.org", "time.google.com");
        if (mqtt == nullptr) startMqtt();
    }
    if (!connected && wifiWasConnected) Serial.println("[wifi] lost connection");
    wifiWasConnected = connected;

    if (!connected && now - lastWifiAttemptMs >= kWifiRetryMs) {
        lastWifiAttemptMs = now;
        Serial.printf("[wifi] connecting to %s ...\n", DS_WIFI_SSID);
        WiFi.disconnect();
#if DS_WOKWI
        WiFi.begin(DS_WIFI_SSID, DS_WIFI_PASSWORD, 6);  // Wokwi-GUEST is on channel 6
#else
        WiFi.begin(DS_WIFI_SSID, DS_WIFI_PASSWORD);
#endif
    }
}

#if DS_KIT_SENSORS
// The 3-pin light module's DO chatters when the room light sits near its threshold (and
// mains-powered lamps flicker), so a single read is a coin toss. Sample it every loop
// (~100 Hz) and use the bright fraction over 1 s: lux = 100 (dark) .. 500 (bright), a coarse
// stand-in around the hub's 300 lux threshold. Publish right away when bright/dark flips.
void updateLight(uint32_t now) {
    static uint32_t windowStart = 0, highCount = 0, total = 0;
    static int lastBright = -1;
    if (windowStart == 0) windowStart = now;
    highCount += digitalRead(DS_PIN_KIT_LIGHT_DO) == HIGH;
    ++total;
    if (now - windowStart < 1000) return;
    const float brightFraction = static_cast<float>(highCount) / static_cast<float>(total);
    windowStart = now;
    highCount = total = 0;
    // Under a flickering room lamp the DO is high only ~50% of the time even when uncovered,
    // so 50% already counts as fully bright.
    current.lux = 100.0f + 400.0f * min(1.0f, brightFraction / 0.5f);
    // Hysteresis so a value near the threshold does not flip bright/dark every second.
    int bright = lastBright;
    if (lastBright != 1 && brightFraction >= 0.30f) bright = 1;
    if (lastBright != 0 && brightFraction <= 0.15f) bright = 0;
    if (bright == -1) bright = brightFraction >= 0.225f;
    if (bright != lastBright) {
        if (lastBright != -1) {
            Serial.printf("[light] %s (%.0f%% bright)\n", bright ? "bright" : "dark",
                          brightFraction * 100.0f);
            if (mqttConnected) {
                lastTelemetryMs = now;
                publishTelemetry();
            }
        }
        lastBright = bright;
    }
}
#endif

}  // namespace

void setup() {
    Serial.begin(115200);
    delay(200);
    Serial.printf("\nDeskSense node %s fw %s booting%s\n", DS_DEVICE_ID, DS_FW_VERSION,
                  DS_WOKWI ? " (Wokwi)"
                           : (DS_KIT_SENSORS ? " (kit sensors)" : (DS_FAKE_SENSORS ? " (FAKE sensors)" : "")));
    pinMode(DS_PIN_STATUS_LED, OUTPUT);
#if DS_WOKWI || DS_KIT_SENSORS
    dht.begin();
    analogSetAttenuation(ADC_11db);  // full 0..3.3 V range
#if DS_KIT_SENSORS
    pinMode(DS_PIN_KIT_LIGHT_DO, INPUT);
#endif
    delay(2000);  // DHT needs ~1-2 s after power-up
#else
    scanI2c();
    checkPms();
#endif
    sampleSensors();  // so the first telemetry is not all null

    snprintf(topicTelemetry, sizeof topicTelemetry, "desksense/v1/%s/telemetry", DS_DEVICE_ID);
    snprintf(topicStatus, sizeof topicStatus, "desksense/v1/%s/status", DS_DEVICE_ID);
    snprintf(topicCmd, sizeof topicCmd, "desksense/v1/%s/cmd", DS_DEVICE_ID);

    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    lastWifiAttemptMs = millis() - kWifiRetryMs;  // try immediately
}

void loop() {
    const uint32_t now = millis();
    maintainWifi(now);

    if (now - lastSampleMs >= DS_SENSOR_SAMPLE_MS) {
        lastSampleMs = now;
        sampleSensors();
    }
#if DS_KIT_SENSORS
    updateLight(now);
#endif
    if (now - lastTelemetryMs >= DS_TELEMETRY_PUBLISH_MS || lastTelemetryMs == 0) {
        if (mqttConnected) {
            lastTelemetryMs = now;
            publishTelemetry();
        }
    }
    if (now - lastStatusMs >= kStatusPublishMs || lastStatusMs == 0) {
        if (mqttConnected) {
            lastStatusMs = now;
            publishStatus();
        }
    }

    // LED: solid = MQTT connected, slow blink = Wi-Fi only, fast blink = no Wi-Fi.
    const uint32_t period = mqttConnected ? 0 : (wifiWasConnected ? 1000 : 200);
    digitalWrite(DS_PIN_STATUS_LED, period == 0 ? HIGH : ((now / period) % 2 ? HIGH : LOW));

    delay(10);
}
