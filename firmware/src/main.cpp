// DeskSense ESP32 node — skeleton.
// Responsibilities (see README checklist "Firmware"):
//   1. Read CO2 / PM2.5 / lux, validate, publish telemetry over MQTT.
//   2. Receive reminders from the hub, show reason + 3 actions on the robot.
//   3. Publish the user's choice (done / snooze / dismiss).
// Keep loop() non-blocking: use millis()-based scheduling, never long delay().

#include <Arduino.h>

#include "config.h"

namespace {
uint32_t lastSampleMs = 0;
}  // namespace

void setup() {
    Serial.begin(115200);
    Serial.printf("DeskSense node %s fw %s booting\n", DS_DEVICE_ID, DS_FW_VERSION);
    // TODO: init I2C/UART sensors, Wi-Fi, MQTT (LWT = offline), buttons, display.
}

void loop() {
    const uint32_t now = millis();
    if (now - lastSampleMs >= DS_SENSOR_SAMPLE_MS) {
        lastSampleMs = now;
        // TODO: sample sensors, smooth, publish telemetry.
    }
    // TODO: mqtt loop, button debounce, UI state machine.
}
