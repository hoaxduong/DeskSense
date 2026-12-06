# 3. MQTT (Mosquitto trên Pi) làm kênh giao tiếp ESP32 ↔ hub

- Trạng thái: Accepted · Ngày: 2026-12-06

## Bối cảnh
Cần kênh nhẹ, hai chiều, chịu được mất kết nối Wi-Fi.

## Quyết định
MQTT 3.1.1 qua Mosquitto chạy trên Pi; contract trong `docs/mqtt-topics.md`; LWT cho trạng thái online.

## Hệ quả
Thêm một service cần vận hành (broker); cần auth + ACL; dễ mở rộng thêm node / Home Assistant sau này.
