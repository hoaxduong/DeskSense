#pragma once

// Non-secret, compile-time configuration. Secrets go in secrets.h (git-ignored).

#define DS_DEVICE_ID "desk-01"
#define DS_FW_VERSION "0.1.0"

// Sampling / publishing
#define DS_SENSOR_SAMPLE_MS 5000   // SCD4x periodic mode updates every ~5 s
#define DS_TELEMETRY_PUBLISH_MS 30000
#define DS_MQTT_KEEPALIVE_S 30      // keep short: tunnel/NAT may drop idle WebSockets

// I2C pins (ESP32 DevKit defaults)
#define DS_PIN_I2C_SDA 21
#define DS_PIN_I2C_SCL 22

// PM sensor UART
#define DS_PIN_PM_RX 16
#define DS_PIN_PM_TX 17

// Robot buttons: Done / Snooze / Dismiss
#define DS_PIN_BTN_DONE 32
#define DS_PIN_BTN_SNOOZE 33
#define DS_PIN_BTN_DISMISS 25
#define DS_PIN_BUZZER 26
