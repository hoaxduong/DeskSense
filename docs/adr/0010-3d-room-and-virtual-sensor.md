# 10. Phòng 3D (digital twin) và cảm biến ảo qua MQTT

- Trạng thái: Accepted · Ngày: 2026-12-09
- Liên quan: [ADR 0003](0003-mqtt-between-esp32-and-hub.md), [ADR 0004](0004-web-ui-vinext-static-export.md), [ADR 0006](0006-pi-as-center-esp32-sensor-only.md)

## Bối cảnh
Người dùng muốn một trang trực quan, "fancy": thấy căn phòng, người đang ngồi và các thiết bị
phản ứng với chất lượng không khí, đồng thời demo được các tình huống (phòng bí, khói bụi, trời
tối) mà không cần chờ điều kiện thật.

## Quyết định
- **Trang `/room/`**: React Three Fiber + drei + postprocessing. three.js chỉ nằm trong một chunk
  tải lười của trang này, dashboard chính không tải thêm byte nào. Cảnh chạy theo đúng snapshot SSE
  của hub: tư thế người (ngồi/đứng/rời bàn, uống nước, vươn vai), mật độ hạt bụi theo PM2.5, sương
  mù theo CO₂, độ phơi sáng theo lux, kim đồng hồ theo giờ thật, màn hình hiển thị số đo, lời nhắc
  hiện thành bong bóng có nút Đã làm/Nhắc sau/Bỏ qua.
- **Mô hình 3D từ NVIDIA SimReady** (`huggingface.co/datasets/nvidia/simready-assets`, CC BY 4.0).
  `tools/simready/` tải từng asset, chuyển OpenUSD → glTF (vật liệu UsdPreviewSurface; texture ORM
  của SimReady khớp đúng bố cục occlusion/roughness/metallic của glTF), giảm đa giác, thu texture về
  JPEG 512 px. 9 model ≈ 6 MB nằm trong `web/public/models/` kèm `CREDITS.md` (ghi công bắt buộc).
  SimReady không có máy lọc không khí, đèn bàn hay người: các vật này dựng bằng code.
- **Cảm biến ảo** `python -m desksense.sim`: một tiến trình đóng vai ESP32 (`sim-room`), nói đúng
  hợp đồng MQTT v1 và có mô hình cân bằng khối lượng cho phòng 30 m³ (CO₂ theo số người và số lần
  trao đổi khí/giờ, PM2.5 theo không khí ngoài trời và CADR máy lọc, lux theo giờ + đèn). Status có
  thêm `"sim": true` và `"actuators"`. Lệnh đi qua topic `…/cmd` sẵn có: `set`, `sim_scenario`.
- **Hub**: `POST /api/devices/{id}/cmd` gửi `set` chỉ cho những actuator mà chính thiết bị đã khai
  báo trong status (cảm biến thường không khai báo nên không bao giờ nhận lệnh). Khi có lời nhắc
  thông gió / bật máy lọc / bật đèn và có thiết bị phù hợp đang tắt, lời nhắc kèm `suggestion`; dashboard
  hiện nút "Bật máy lọc ngay" (bật thiết bị + ghi nhận Đã làm). Bấm "Đã làm" thường trong phòng ảo
  nghĩa là người đã tự làm, nên phòng ảo cũng đổi theo.
- **Dashboard** có thẻ "Thiết bị kết nối" cho mọi người dùng: trạng thái kết nối, công tắc bật/tắt;
  chi tiết fw/RSSI/cảm biến ở chế độ nâng cao.

- **Nguồn dữ liệu** (`PUT /api/sensor-source`, công tắc "Chế độ giả lập" trên dashboard và trang
  3D, lưu trong DB, mặc định `DESKSENSE_SENSOR_SOURCE=real`): `real` chỉ dùng số đo của thiết bị
  thật, `sim` chỉ dùng phòng ảo. Lời nhắc, biểu đồ và gợi ý thiết bị đều theo nguồn đang chọn.
  Ở chế độ `sim` (demo) bộ nhắc không chặn: không có khoảng nghỉ 2 phút giữa các lời nhắc, cùng loại
  được nhắc lại sau 15 giây dù Đã làm, Nhắc sau hay Bỏ qua.

- **Tình huống demo của hub** (`POST /api/demo`, chỉ ở chế độ `sim`): `sit_long` / `thirsty` tua bộ
  đếm ngồi liên tục / lần uống nước gần nhất qua ngưỡng, `reset` đặt lại, `drink` / `stretch` đóng
  vai camera nhận ra hành động (xác nhận lời nhắc, nhân vật 3D làm động tác).

- **Sự kiện ngẫu nhiên** (`PUT /api/demo/auto`, mặc định bật, chỉ chạy ở chế độ `sim`): cứ 45–90 s
  hub chọn ngẫu nhiên một sự kiện (phòng bí, khói bụi, trời tối, nắng nóng, ngồi lâu, khát nước,
  đứng dậy, ra ngoài…). Lời nhắc để quá 30 s thì "người ảo" tự xử lý (bật thiết bị được gợi ý, uống
  nước, vươn vai), nên demo tự chạy không cần bấm. `state.demo_event` là sự kiện gần nhất.

- **Điều hoà**: cảm biến ảo có actuator `ac` và tình huống `hot`; nhiệt độ trôi theo ngoài trời
  (nhanh hơn khi mở cửa sổ) và được điều hoà kéo về 25 °C. Luật `cool_on` nhắc khi ≥ 30 °C.

## Hệ quả
- Demo được toàn bộ luồng mà không cần phần cứng; cùng một giao diện hiển thị dữ liệu thật.
- Cảm biến ảo chạy song song với ESP32 thật được; công tắc nguồn quyết định số đo nào được dùng.
- Cảm biến ảo cần một tài khoản Mosquitto riêng (`sim-room`, theo ACL username == device_id).
- Thời gian chờ của lời nhắc (Đã làm → 30 phút) vẫn áp dụng trong giả lập.
