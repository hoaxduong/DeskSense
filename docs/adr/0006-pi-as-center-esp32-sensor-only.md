# 6. Pi là trung tâm, lời nhắc hiển thị trên Web dashboard, ESP32 chỉ thu thập dữ liệu

- Trạng thái: Accepted · Ngày: 2026-12-06
- Thay thế phần "robot UI trên ESP32" trong thiết kế ban đầu; bổ sung [ADR 0004](0004-web-ui-vinext-static-export.md), [ADR 0005](0005-remote-esp32-mqtt-over-wss-named-tunnel.md)

## Bối cảnh
Thiết kế ban đầu đặt UI lời nhắc (màn hình, 3 nút, buzzer) trên ESP32 và dashboard web chỉ là phụ.
Điều đó chia trạng thái làm hai nơi (hub và robot), cần đồng bộ hai chiều qua MQTT, firmware phức tạp
(UI state machine, debounce, TTL), và mỗi thay đổi UX phải nạp lại firmware.

## Quyết định
- **Raspberry Pi (hub) là nguồn sự thật duy nhất** cho: presence, trạng thái môi trường đã tổng hợp,
  lời nhắc đang hoạt động, phản hồi, cài đặt, tình trạng thiết bị.
- **Web dashboard là kênh hiển thị lời nhắc chính**: lý do + 3 lựa chọn **Đã làm / Nhắc sau / Bỏ qua**,
  realtime qua SSE, phản hồi qua HTTP POST. Bổ sung tùy chọn: âm báo trong trang, Notification API của
  trình duyệt / PWA, màn hình gắn với Pi chạy dashboard ở chế độ kiosk.
- **ESP32 chỉ là sensor node**: đọc → kiểm tra hợp lệ → làm mượt → publish `telemetry` + `status` (LWT).
  Không có UI, không nhận lời nhắc. Hướng hub → ESP32 chỉ còn `cmd` (tùy chọn: hiệu chuẩn, reboot, đổi chu kỳ đo).
- Topic MQTT `reminder`, `reminder/clear`, `response` bị **loại bỏ**; lời nhắc/phản hồi chỉ đi qua HTTP/SSE của hub.

## Hệ quả
- (+) Một nơi giữ trạng thái → không lệch đồng bộ; logic, UX và thống kê đều ở Pi, sửa không cần nạp firmware.
- (+) Firmware đơn giản, ít RAM → ESP32 / ESP32-C3 thường là đủ; nhiều node cảm biến dễ mở rộng.
- (+) BOM rẻ hơn (bỏ màn hình, nút, buzzer, servo trên ESP32).
- (−) Lời nhắc chỉ thấy khi dashboard đang mở (tab/PWA/kiosk) → cần thông báo trình duyệt hoặc màn hình kiosk
  để không bị bỏ lỡ; dashboard phải xử lý mất kết nối rõ ràng.
- (−) Pi gánh thêm việc phục vụ web — vẫn nhẹ vì frontend là file tĩnh (ADR 0004).
