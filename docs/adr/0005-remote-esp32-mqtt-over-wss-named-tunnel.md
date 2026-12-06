# 5. ESP32 ngoài LAN: MQTT over WebSocket (WSS) qua Named Cloudflare Tunnel

- Trạng thái: Accepted · Ngày: 2026-12-06 · Bổ sung cho [ADR 0003](0003-mqtt-between-esp32-and-hub.md) · Điều chỉnh bởi [ADR 0006](0006-pi-as-center-esp32-sensor-only.md) (bỏ topic reminder/response)

## Bối cảnh
ESP32 có thể nằm ở mạng khác với Pi (không chung Wi-Fi). Pi không có IP public / không muốn mở port router.

Đã cân nhắc:
- **Quick Tunnel (try.cloudflare.com)**: loại — hostname ngẫu nhiên đổi mỗi lần chạy, không cam kết uptime,
  giới hạn 200 in-flight request, không hỗ trợ SSE; và không proxy TCP thuần (1883) cho client không chạy `cloudflared`.
- **Cloudflare TCP qua `cloudflared access tcp`**: loại — ESP32 không chạy được `cloudflared`.
- **Broker cloud (HiveMQ/EMQX) + bridge**: khả thi, nhưng dữ liệu cảm biến đi qua bên thứ ba.
- **Port-forward 1883**: loại — lộ broker ra Internet không có lớp bảo vệ.

## Quyết định
```
ESP32 ──wss://mqtt.<domain>:443──► Cloudflare edge ──tunnel──► cloudflared (Pi) ──► Mosquitto 127.0.0.1:9001 (websockets)
Hub   ──mqtt://localhost:1883 (không đổi)
```
- **Named Tunnel** (cần domain trên Cloudflare, gói miễn phí đủ dùng), hostname cố định `mqtt.<domain>`; `cloudflared` chạy bằng systemd trên Pi.
- Mosquitto thêm listener `protocol websockets` cổng 9001, **chỉ bind localhost** — chỉ `cloudflared` truy cập được.
- TLS kết thúc ở Cloudflare (chứng chỉ hợp lệ công khai) → ESP32 xác thực server bằng **certificate bundle** của ESP-IDF.
- Firmware dùng **ESP-MQTT** (ESP-IDF, gọi được từ Arduino-ESP32), cấu hình bằng URI:
  `mqtt://desksense-hub.local:1883` (cùng LAN) hoặc `wss://mqtt.<domain>:443/` (khác mạng). PubSubClient không hỗ trợ WebSocket → không dùng.
- Bảo mật lớp ứng dụng giữ nguyên/bắt buộc: user/password riêng từng thiết bị + **ACL** (broker giờ reachable từ Internet).
- Độ bền kết nối: MQTT keepalive ngắn (~30 s), tự reconnect với exponential backoff + jitter, QoS 1 cho `status`/`cmd`,
  buffer telemetry cục bộ khi mất kết nối. Kết nối WebSocket dài có thể bị ngắt khi Cloudflare bảo trì — coi là bình thường.

## Hệ quả
- (+) Không mở port router, hostname ổn định, TLS miễn phí, dữ liệu không qua broker bên thứ ba.
- (−) Phụ thuộc Cloudflare + cần domain; thêm một service (`cloudflared`) trên Pi; thêm độ trễ so với LAN.
- (−) Broker public qua hostname ⇒ phải có ACL, mật khẩu mạnh, rate-limit/giám sát đăng nhập thất bại.
- Cùng LAN vẫn ưu tiên `mqtt://` trực tiếp (ít phụ thuộc, độ trễ thấp nhất).
- Web UI từ xa **không** dùng Quick Tunnel (SSE không hoạt động); dùng Tailscale (ADR 0004) hoặc thêm hostname vào Named Tunnel + Cloudflare Access.
