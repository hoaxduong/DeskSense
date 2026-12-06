// DeskSense ESP32 sensor node — skeleton.
// Responsibilities (see README checklist "Firmware", ADR 0006):
//   1. Read CO2 / PM2.5 / lux, validate, smooth.
//   2. Publish telemetry + status (LWT) over MQTT.
//   3. (Optional) handle hub commands: calibrate, reboot, set interval.
// No UI, no reminders: the Pi hub owns all state.
// Keep loop() non-blocking: use millis()-based scheduling, never long delay().

#include <Arduino.h>

#include "config.h"

namespace {
uint32_t lastSampleMs = 0;
}  // namespace

void setup() {
    Serial.begin(115200);
    Serial.printf("DeskSense node %s fw %s booting\n", DS_DEVICE_ID, DS_FW_VERSION);
    // TODO: init I2C/UART sensors, Wi-Fi, MQTT (LWT = offline), status LED.
}

void loop() {
    const uint32_t now = millis();
    if (now - lastSampleMs >= DS_SENSOR_SAMPLE_MS) {
        lastSampleMs = now;
        // TODO: sample sensors, smooth, publish telemetry.
    }
    // TODO: publish status periodically, handle cmd topic, update status LED.
}
