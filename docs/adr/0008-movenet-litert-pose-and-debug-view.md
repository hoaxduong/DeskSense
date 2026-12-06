# 8. Pose estimation bằng MoveNet Lightning trên LiteRT; màn hình debug có ảnh trực tiếp

- Trạng thái: Accepted (tạm thời, xem lại sau khi đo trên Pi) · Ngày: 2026-12-06
- Liên quan: [ADR 0002](0002-on-device-vision-only.md) (xử lý ảnh hoàn toàn cục bộ)

## Bối cảnh
Hub chạy Raspberry Pi 4 (4 GB), Debian 13 Trixie, **Python 3.13 aarch64**, webcam USB Logitech C270
(640×480). Vision chỉ cần khoảng 1 fps. Ứng viên trong roadmap: MediaPipe Pose, MoveNet (TFLite), YOLO-pose.

- **MediaPipe**: không có wheel cho cp313 / Linux aarch64 trên PyPI ⇒ loại.
- **YOLO-pose** (ultralytics): kéo theo PyTorch, nặng cho Pi 4, chưa cần.
- **MoveNet SinglePose Lightning int8**: 2,9 MB, đầu vào 192×192, nhanh trên CPU ARM;
  `ai-edge-litert` (bản kế nhiệm `tflite-runtime`) có wheel cp313 aarch64.

## Quyết định
- Dùng **MoveNet SinglePose Lightning int8** qua **`ai-edge-litert`**, camera qua **OpenCV/V4L2**.
  Cả hai nằm trong extra `vision` (`uv sync --extra vision`), nên laptop và CI không cần camera.
- Model tải bằng `make vision-model`, **ghim theo SHA-256**, không commit vào repo (`hub/models/`).
- Ảnh được đóng khung vuông (letterbox, không méo) trước khi đưa vào model. Điểm pose là trung bình
  5 keypoint tốt nhất, vì camera ở bàn thường không thấy chân.
- Trạng thái camera, debug và hiệu chỉnh nằm ở **trang riêng `/vision/`**, không liên kết từ dashboard
  (người dùng thường không cần biết).
- **Màn hình debug không có hình ảnh** (giữ đúng ADR 0002). Nó chỉ hiện số liệu:
  nhãn từng khung hình, lý do, trạng thái sau bộ lọc, độ sáng, FPS, thời gian suy luận, nhiệt độ CPU.
  **Toạ độ khung xương** chỉ được gửi khi người dùng tự bật debug. Debug tự tắt sau 10 phút
  (`DESKSENSE_VISION_DEBUG_MINUTES`); nút Debug chuyển đỏ khi đang bật. Dashboard chỉ phục vụ trong LAN,
  tunnel chỉ mở MQTT.
- Có nút **tạm dừng camera**. Khi dừng, camera được đóng thật và presence chuyển về `unknown`.
  Mức vai lúc ngồi (hiệu chỉnh) và trạng thái tạm dừng được lưu vào `hub_state`.

## Hệ quả
- SinglePose **không phát hiện được người thứ hai**: quy tắc "nhiều người ⇒ unknown" chưa có hiệu lực.
  Nếu cần thì chuyển sang MoveNet MultiPose (chậm hơn).
- Quyết định này cần đo lại trên Pi (FPS, % CPU, nhiệt độ). Màn hình debug hiển thị sẵn các số này.
- Cập nhật cùng ngày: người dùng cần xem ảnh để chỉnh camera. Khi bật debug, dashboard hiện
  **ảnh trực tiếp** (`GET /api/vision/frame.jpg`) với khung xương vẽ đè lên. Ảnh chỉ nằm trong RAM,
  không lưu ở đâu, header `no-store`, tự tắt sau 10 phút. Chi tiết trong phần sửa đổi của ADR 0002.
