#pragma once

// Non-secret, compile-time configuration. Secrets go in secrets.h (git-ignored).

#define DS_DEVICE_ID "desk-01"
#define DS_FW_VERSION "0.1.0"

// Sampling / publishing
#define DS_SENSOR_SAMPLE_MS 5000   // SCD4x periodic mode updates every ~5 s
#ifndef DS_TELEMETRY_PUBLISH_MS
#define DS_TELEMETRY_PUBLISH_MS 30000
#endif
#define DS_MQTT_KEEPALIVE_S 30      // keep short: tunnel/NAT may drop idle WebSockets

// I2C pins (ESP32 DevKit defaults)
#define DS_PIN_I2C_SDA 21
#define DS_PIN_I2C_SCL 22

// PM sensor UART
#define DS_PIN_PM_RX 16
#define DS_PIN_PM_TX 17

// Hobby kit currently on the breadboard (env:kit): DHT11, 3-pin light module (DO only),
// MQ gas module (AO). D13/D14 are ADC2, so only digital signals go there.
#define DS_PIN_KIT_DHT 14       // DHT11 OUT
#define DS_PIN_KIT_LIGHT_DO 13  // light module DO: HIGH = bright (measured on this module)
#define DS_PIN_KIT_MQ_AO 33     // MQ AO (ADC1); via 10k/20k divider when the MQ runs on 5V
#ifndef DS_KIT_HAS_MQ
#define DS_KIT_HAS_MQ 1         // MQ AO on D33 verified 2026-12-12 (smooth ~0.25-0.4 V, independent of D13)
#endif

// Status LED (Wi-Fi / MQTT / sensor fault indication only)
#define DS_PIN_STATUS_LED 2
