# Kiến trúc DeskSense

Pi là trung tâm (nguồn sự thật duy nhất), ESP32 chỉ thu thập dữ liệu, lời nhắc hiển thị trên Web dashboard
([ADR 0006](adr/0006-pi-as-center-esp32-sensor-only.md)).

```
┌──────── ESP32 (sensor node) ────────┐         ┌──────────────────────── Raspberry Pi 4 (hub) ────────────────────────┐
│  SCD41 (CO₂, T, RH) ─┐              │         │                                                                      │
│  PMS5003 (PM₂.₅) ────┼─► validate ──┼──MQTT──►│  Mosquitto ─► EnvAggregator ─┐                                       │
│  BH1750 (lux) ───────┘   + smooth   │ telemetry│                              ├─► rules.evaluate ─► Arbiter ─┐         │
│                                     │ status  │  Webcam ─► vision ─► Presence FSM                            │         │
│  (không UI, không nhận lời nhắc)    │◄─cmd────│                                                              ▼         │
└─────────────────────────────────────┘ (tùy chọn)│  SQLite (events, reminders, responses) ◄──── FastAPI: /api/* + SSE    │
                                                │                                                │   + web tĩnh         │
                                                └────────────────────────────────────────────────┼──────────────────────┘
                                                                                                 ▼
                                                     ┌────────── Web dashboard (trình duyệt / PWA / kiosk) ──────────┐
                                                     │ Presence · CO₂ · PM₂.₅ · lux · biểu đồ · thiết bị              │
                                                     │ Lời nhắc: lý do + [Đã làm] [Nhắc sau] [Bỏ qua]  ──POST──► hub  │
                                                     └────────────────────────────────────────────────────────────────┘
```

## Luồng dữ liệu
1. **Sensors** (ESP32): đọc, kiểm tra hợp lệ, làm mượt, publish `telemetry` mỗi 30 s và `status` (LWT).
2. **EnvAggregator** (Pi): gộp telemetry, phát hiện dữ liệu cũ / node offline.
3. **Vision** (Pi): frame từ webcam ở 1–2 fps, pose estimation cục bộ, phân loại
   `sitting | standing | away | unknown`. Frame **không bao giờ** được lưu hoặc gửi ra ngoài.
4. **Presence FSM**: làm mượt (hysteresis/debounce), tính `seated_minutes`.
5. **Rules engine** (`hub/src/desksense/engine/rules.py`): thuần, không I/O → danh sách gợi ý kèm lý do.
6. **Arbiter**: giữ trạng thái lời nhắc (tối đa 1 đang hoạt động), cooldown / snooze / quiet hours, thu hồi khi ngữ cảnh đổi.
7. **API + SSE** (FastAPI trong hub): đẩy presence, môi trường, lời nhắc mới/thu hồi tới dashboard; nhận phản hồi
   qua `POST /api/reminders/{id}/response` → arbiter + SQLite ([ADR 0007](adr/0007-sqlite-alembic-persistence.md), [database.md](database.md)). Xem [ADR 0004](adr/0004-web-ui-vinext-static-export.md).
8. **Dashboard**: hiển thị trạng thái + lời nhắc với 3 lựa chọn; âm báo / thông báo trình duyệt / kiosk.

## Nguyên tắc
- **Pi là nguồn sự thật duy nhất**: mọi trạng thái nằm ở hub; ESP32 và trình duyệt chỉ là client.
- **Privacy by design**: xử lý ảnh cục bộ, chỉ phát ra nhãn trạng thái.
- **Không đoán khi thiếu dữ liệu**: `unknown` / dữ liệu cảm biến cũ ⇒ không nhắc.
- **Lõi thuần + adapter I/O** (hexagonal): domain/engine không phụ thuộc MQTT/OpenCV/FastAPI ⇒ test dễ, replay được.
- **Hợp đồng giao tiếp có version**: MQTT [mqtt-topics.md](mqtt-topics.md), HTTP qua OpenAPI.
