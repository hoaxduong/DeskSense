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
