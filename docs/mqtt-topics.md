# MQTT contract (v1)

MQTT chỉ dùng giữa **ESP32 sensor node ↔ hub**. Lời nhắc và phản hồi **không** đi qua MQTT — chúng đi qua
HTTP/SSE của hub tới Web dashboard ([ADR 0006](adr/0006-pi-as-center-esp32-sensor-only.md)).

Prefix: `desksense/v1/{device_id}/…` · Payload: JSON UTF-8 · Thời gian: ISO-8601 UTC.
Mọi payload có trường `"schema": 1`.

## Transport

| Client | URI | Ghi chú |
|---|---|---|
| Hub (trên Pi) | `mqtt://localhost:1883` | |
| ESP32 cùng LAN | `mqtt://desksense.local:1883` | Ưu tiên khi có thể |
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

## Cảm biến ảo (`desksense.sim`)

Một tiến trình giả lập căn phòng, dùng đúng các topic trên với `device_id` mặc định `sim-room`
([ADR 0010](adr/0010-3d-room-and-virtual-sensor.md)). Status có thêm hai trường:

```json
{"schema":1,"state":"online","fw":"sim-0.1.0","sim":true,"scenario":"reset",
 "actuators":{"window":false,"purifier":false,"lamp":false},"sensors":{"scd41":"ok"}}
```

Lệnh (`…/cmd`, hub gửi qua `POST /api/devices/<id>/cmd`):

```json
{"schema":1,"id":"c2","op":"set","args":{"window":true,"purifier":false,"lamp":true}}
{"schema":1,"id":"c3","op":"sim_scenario","args":{"name":"stuffy"}}   // reset | stuffy | smoky | dark
```

Cảm biến ảo còn đóng vai nút **WiFi sensing** ([ADR 0011](adr/0011-wifi-sensing-fall-alert.md)):

```json
// desksense/v1/<id>/csi  (QoS 0, mỗi 0,5 s): mẫu mới nhất ở cuối, lấy lúc gửi
{"schema":1,"rate_hz":10,"motion":[0.52,0.61,0.48,0.55,0.50]}
// cmd
{"schema":1,"id":"c4","op":"sim_scenario","args":{"name":"fall"}}     // fall | drop | get_up
```

`motion` = phương sai biên độ CSI qua các subcarrier (≈ 0,05 phòng trống, 0,15 nằm yên, 0,4–1
gõ phím, 2–3 đi lại, ≥ 5 va chạm). Trong kịch bản `fall`, status có thêm
`"person": "stand_up" | "walk" | "falling" | "fallen"` và `"person_at"` (UTC, lúc pha bắt đầu)
để phòng 3D diễn cùng nhịp; ngoài kịch bản cả hai là `null`. Hub gửi `get_up` khi cảnh báo
kết thúc. ACL cần thêm `pattern write desksense/v1/%u/csi`.

## Thiết bị điều khiển được (`actuators`)

Bất kỳ thiết bị nào (relay, ổ cắm thông minh, phòng ảo) cũng có thể khai báo các thiết bị nó
bật/tắt được trong status retained: `"actuators": {"purifier": false}`. Tên chuẩn: `window`,
`purifier`, `lamp`, `ac` (điều hoà). Hub chỉ gửi `set` cho đúng các khóa thiết bị đã khai báo (thiết bị không khai
báo thì không bao giờ nhận lệnh); `sim_scenario` chỉ cho thiết bị `sim: true`. Sau khi bật/tắt,
thiết bị publish lại status để dashboard thấy trạng thái thật.

Khi lời nhắc `ventilate` / `purifier_on` / `light_on` / `cool_on` (≥ 30 °C) đang hiện và có thiết bị online với actuator
tương ứng đang tắt, `active_reminder.suggestion = {"device_id","actuator"}` (thiết bị thật được ưu
tiên hơn thiết bị giả lập). Trả lời `{"action":"done","use_suggestion":true}` sẽ gửi `set` bật nó.
Chế độ **tự bật thiết bị** (`PUT /api/auto-devices {"on":true}`, lưu qua khởi động lại) bỏ bước hỏi:
lời nhắc có gợi ý được hub tự bật thiết bị rồi đánh dấu Đã làm; `state.auto_action` cho biết lần
gần nhất. Lời nhắc không có thiết bị phù hợp vẫn hiện như thường.

Chạy: `make sim-run` (biến môi trường `DESKSENSE_SIM_*`: `MQTT_HOST`, `MQTT_PORT`,
`MQTT_PASSWORD`, `HUB_URL`, `SPEED` để tua nhanh thời gian mô phỏng, `INTERVAL_S`).
