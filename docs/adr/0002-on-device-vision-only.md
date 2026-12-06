# 2. Xử lý hình ảnh hoàn toàn cục bộ

- Trạng thái: Accepted · Ngày: 2026-12-06

## Bối cảnh
Camera đặt tại bàn làm việc ⇒ dữ liệu cực kỳ nhạy cảm.

## Quyết định
- Frame chỉ tồn tại trong RAM của Pi; không lưu đĩa, không gửi mạng.
- Đầu ra của vision chỉ là nhãn `sitting|standing|away|unknown` + confidence.
- Có công tắc tắt camera (phần cứng hoặc phần mềm) và đèn báo khi camera hoạt động.

## Hệ quả
Không thể debug bằng ảnh thực tế từ xa; cần công cụ debug cục bộ, bật thủ công, có cảnh báo.

## Sửa đổi 2026-12-06: xem ảnh trực tiếp khi debug
Người dùng cần nhìn ảnh để chỉnh góc camera ([ADR 0008](0008-movenet-litert-pose-and-debug-view.md)).
Ảnh được phép tới trình duyệt **chỉ khi** thoả cả các điều kiện sau:
- Chế độ debug do người dùng tự bật trên dashboard, tự tắt sau 10 phút; nút Debug chuyển đỏ khi đang bật.
- Chỉ trong LAN (dashboard không đi qua tunnel).
- Ảnh là JPEG nằm **trong RAM**, chỉ giữ khung mới nhất, bị xoá ngay khi tắt debug hoặc tạm dừng.
  **Không bao giờ lưu ảnh hay video**, không ghi đĩa trên Pi, không lưu ở nơi nào khác.
  Response có `Cache-Control: no-store`.
