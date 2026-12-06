# Kiến trúc DeskSense

```
┌──────────────── Raspberry Pi 4 (hub) ─────────────────┐        ┌──────── ESP32 (node + robot) ────────┐
│                                                       │        │                                      │
│  Webcam ─► vision (pose, local only) ─► Presence FSM  │        │  SCD4x (CO₂) ─┐                       │
│                                          │            │        │  PMS5003 (PM₂.₅) ─┼─► smoothing ─► MQTT │
│  MQTT ◄── telemetry ◄─────────────────────┼────────────┼────────┤  BH1750 (lux) ─┘                      │
│   │                                      ▼            │        │                                      │
│   └─► EnvAggregator ─► rules.evaluate ─► Arbiter ─────┼──MQTT─►│  Robot UI: lý do + 3 nút             │
│                                          ▲            │        │  [Đã làm] [Nhắc sau] [Bỏ qua]        │
│  SQLite (events, responses) ◄────────────┴────────────┼◄─MQTT──┤                                      │
│  Mosquitto broker                                     │        └──────────────────────────────────────┘
└───────────────────────────────────────────────────────┘
```

## Luồng dữ liệu
1. **Vision** (Pi): lấy frame từ webcam ở FPS thấp (1–2 fps), chạy pose estimation cục bộ,
   phân loại `sitting | standing | away | unknown`. Frame **không bao giờ** được lưu hoặc gửi ra ngoài.
2. **Presence FSM**: làm mượt (hysteresis/debounce) để tránh nhấp nháy trạng thái, tính `seated_minutes`.
3. **Sensors** (ESP32): đọc, kiểm tra hợp lệ, làm mượt, publish telemetry mỗi 30 s.
4. **Rules engine** (`hub/src/desksense/engine/rules.py`): thuần, không I/O → danh sách gợi ý kèm lý do.
5. **Arbiter**: chọn tối đa 1 lời nhắc, áp dụng cooldown / snooze / quiet hours / chống spam.
6. **Robot**: hiển thị lý do + 3 lựa chọn, gửi phản hồi về hub → lưu và điều chỉnh lần sau.
7. **Web UI**: FastAPI trong hub phục vụ frontend tĩnh (vinext static export) + `/api/*` + SSE realtime;
   phản hồi lời nhắc từ web và từ robot đi chung một luồng. Xem [ADR 0004](adr/0004-web-ui-vinext-static-export.md).

## Nguyên tắc
- **Privacy by design**: xử lý ảnh cục bộ, chỉ phát ra nhãn trạng thái.
- **Không đoán khi thiếu dữ liệu**: `unknown` / dữ liệu cảm biến cũ ⇒ không nhắc.
- **Lõi thuần + adapter I/O** (hexagonal): domain/engine không phụ thuộc MQTT/OpenCV ⇒ test dễ, replay được.
- **Hợp đồng giao tiếp có version**: xem [mqtt-topics.md](mqtt-topics.md).
