# MQTT contract (v1)

Prefix: `desksense/v1/{device_id}/…` · Payload: JSON UTF-8 · Thời gian: ISO-8601 UTC.
Mọi payload có trường `"schema": 1`.

## Transport

| Client | URI | Ghi chú |
|---|---|---|
| Hub (trên Pi) | `mqtt://localhost:1883` | |
| ESP32 cùng LAN | `mqtt://desksense-hub.local:1883` | Ưu tiên khi có thể |
| ESP32 khác mạng | `wss://mqtt.<domain>:443/` | Qua Named Cloudflare Tunnel → Mosquitto `:9001` websockets ([ADR 0005](adr/0005-remote-esp32-mqtt-over-wss-named-tunnel.md)) |

Topic và payload giống hệt nhau trên mọi transport. Keepalive 30 s; client tự reconnect (backoff + jitter).

| Topic | Hướng | QoS | Retain | Mô tả |
|---|---|---|---|---|
| `…/telemetry` | ESP32 → hub | 0 | no | Số đo môi trường |
| `…/status` | ESP32 → hub | 1 | yes | `online`/`offline` (LWT) + fw version |
| `…/reminder` | hub → ESP32 | 1 | no | Lời nhắc cần hiển thị |
| `…/reminder/clear` | hub → ESP32 | 1 | no | Thu hồi lời nhắc (user rời bàn…) |
| `…/response` | ESP32 → hub | 1 | no | Lựa chọn của user |
| `…/presence` | hub (nội bộ) | 0 | yes | Trạng thái hiện tại, phục vụ debug/dashboard |

## Ví dụ

```json
// telemetry
{"schema":1,"ts":"2026-12-06T09:00:00Z","co2_ppm":1180,"pm25_ugm3":12.4,"lux":240,"temp_c":27.1,"rh":61}

// reminder
{"schema":1,"id":"9f1c…","kind":"ventilate","priority":2,
 "reason":"CO₂ đang ở 1180 ppm (ngưỡng 1000).","actions":["done","snooze","dismiss"],"ttl_s":600}

// response
{"schema":1,"reminder_id":"9f1c…","action":"snooze","ts":"2026-12-06T09:01:12Z"}
```
