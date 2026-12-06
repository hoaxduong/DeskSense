# MQTT contract (v1)

MQTT chỉ dùng giữa **ESP32 sensor node ↔ hub**. Lời nhắc và phản hồi **không** đi qua MQTT — chúng đi qua
HTTP/SSE của hub tới Web dashboard ([ADR 0006](adr/0006-pi-as-center-esp32-sensor-only.md)).

Prefix: `desksense/v1/{device_id}/…` · Payload: JSON UTF-8 · Thời gian: ISO-8601 UTC.
Mọi payload có trường `"schema": 1`.

## Transport

| Client | URI | Ghi chú |
|---|---|---|
| Hub (trên Pi) | `mqtt://localhost:1883` | |
| ESP32 cùng LAN | `mqtt://desksense-hub.local:1883` | Ưu tiên khi có thể |
| ESP32 khác mạng | `wss://mqtt.<domain>:443/` | Qua Named Cloudflare Tunnel → Mosquitto `:9001` websockets ([ADR 0005](adr/0005-remote-esp32-mqtt-over-wss-named-tunnel.md)) |

Topic và payload giống hệt nhau trên mọi transport. Keepalive 30 s; client tự reconnect (backoff + jitter).

## Topics

| Topic | Hướng | QoS | Retain | Mô tả |
|---|---|---|---|---|
| `…/telemetry` | ESP32 → hub | 0 | no | Số đo môi trường (đã làm mượt) |
| `…/status` | ESP32 → hub | 1 | yes | `online`/`offline` (LWT), fw version, trạng thái từng cảm biến |
| `…/cmd` | hub → ESP32 | 1 | no | *(Tùy chọn)* `calibrate_co2`, `reboot`, `set_interval` |

## Ví dụ

```json
// telemetry — null nếu cảm biến lỗi/đang warm-up
{"schema":1,"ts":"2026-12-06T09:00:00Z","co2_ppm":1180,"pm25_ugm3":12.4,"lux":240,"temp_c":27.1,"rh":61}

// status (retained; LWT gửi {"schema":1,"state":"offline"})
{"schema":1,"state":"online","fw":"0.1.0","uptime_s":3600,"rssi":-61,
 "sensors":{"scd41":"ok","pms5003":"warming_up","bh1750":"ok"}}

// cmd
{"schema":1,"id":"c1","op":"calibrate_co2","args":{"target_ppm":420}}
```
