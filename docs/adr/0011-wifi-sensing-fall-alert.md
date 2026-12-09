# 11. Phát hiện ngã bằng WiFi sensing (kiểu WiFall) và cảnh báo người thân

- Trạng thái: Accepted · Ngày: 2026-12-09
- Liên quan: [ADR 0002](0002-on-device-vision-only.md), [ADR 0010](0010-3d-room-and-virtual-sensor.md)

## Bối cảnh
Muốn demo kịch bản an toàn: người trong phòng bị ngã thì người thân được báo. Camera không phủ
hết phòng và không nên quay mọi góc; sóng WiFi (CSI) xuyên được vật cản, không tạo hình ảnh và
ESP32 đọc được CSI. Chưa có phần cứng CSI nên làm trước bằng cảm biến ảo.

## Quyết định
- **Tín hiệu**: nút WiFi sensing publish `…/csi` 2 lần/giây, mỗi lần 5 mẫu `motion` (phương sai
  biên độ CSI). Cảm biến ảo (`desksense.sim.wifi.CsiModel`) sinh tín hiệu cho ngồi gõ phím, đi
  lại, phòng trống, rơi đồ và kịch bản ngã: đứng dậy → đi về phía cửa → vấp ngã → nằm yên.
- **Detector** (`desksense.fall.detector`, thuần, theo ý tưởng WiFall – Wang et al. 2014): ngã =
  mẫu ≥ 5 (bất thường), trung bình 1 s trước đó < 40 % đỉnh (tăng đột ngột, kể cả khi đang đi),
  sau 1 s lắng thì trung bình 4 s < 0,35 (nằm yên). Bất thường không đạt điều kiện được báo là
  "rejected" kèm lý do (rơi đồ: va chạm mạnh nhưng vẫn cử động). Chỉ nhận CSI từ thiết bị đúng
  nguồn đang chọn (thật/giả lập), như số đo môi trường.
- **Luồng cảnh báo** (`desksense.fall.alert`): `checking` (hỏi "Bạn có ổn không?", đếm ngược
  `DESKSENSE_FALL_CHECK_SECONDS` = 30 s) → `alerting` (báo mọi người trong
  `DESKSENSE_FALL_CONTACTS`, nhắc lại mỗi 60 s, tối đa 3 lượt) → `acknowledged` (một người thân
  "Đang đến") → `resolved` (`ok` người dùng tự xác nhận / `helped` người thân đã giúp). Trong lúc
  cảnh báo mở, mọi lời nhắc thường bị tắt. Cảnh báo lưu vào `hub_state` ("fall") nên khởi động
  lại hub không làm mất cảnh báo chưa xử lý.
- **Kênh báo người thân: mô phỏng trong app.** Tin nhắn nằm trong `alert.notifications`; dashboard
  và trang 3D hiện "điện thoại người thân" với nút Đang đến / Đã giúp. Kênh thật (SMS, Zalo,
  Telegram…) sẽ gắn vào `FallMonitor._notify`.
- **API**: `state.wifi`, `state.fall`, `state.fall_contacts`; SSE `csi`; `GET /api/csi`,
  `GET /api/falls`, `POST /api/falls/{id}/respond {"action": "ok"|"acknowledge"|"resolve"}`.
- **Demo**: chip "Ra cửa rồi ngã" / "Rơi đồ" trên trang 3D; autopilot thỉnh thoảng tạo hai sự kiện
  này, người ảo đôi khi tự bấm "Tôi ổn", còn lại người thân ảo xác nhận rồi xử lý.

## Hệ quả
- Demo trọn luồng không cần phần cứng; khi có ESP32 CSI thật chỉ cần publish cùng topic `csi`
  (ngưỡng cần hiệu chỉnh lại trên dữ liệu thật).
- Ngưỡng cố định, chưa có bộ phân loại học máy; độ tin cậy chỉ là ước lượng từ độ cao đỉnh và độ yên.
- Mosquitto ACL thêm quyền `write desksense/v1/%u/csi`.
