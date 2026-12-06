# 9. Nhận diện uống nước, vươn vai, vận động tại chỗ để tự xác nhận lời nhắc

- Trạng thái: Accepted · Ngày: 2026-12-06
- Liên quan: [ADR 0002](0002-on-device-vision-only.md), [ADR 0008](0008-movenet-litert-pose-and-debug-view.md)

## Bối cảnh
Người dùng phải tự bấm "Đã làm" sau khi uống nước hoặc vận động. Camera đã có sẵn khung xương
(MoveNet), nên có thể tự nhận ra các hành động này và xác nhận thay người dùng.

## Quyết định
- **Tín hiệu theo từng khung hình** (`vision/actions.py`), tính theo đơn vị bề rộng vai nên không
  phụ thuộc khoảng cách tới camera: tay ở miệng, cốc/chai ở miệng, giơ tay qua đầu, mức chuyển động.
- **Sự kiện theo thời gian:**
  - Uống nước: có thứ ở miệng (cổ tay, bàn tay, cốc) trong 1,5–20 giây. Ngắn hơn là chạm mặt,
    dài hơn là chống cằm hoặc gọi điện. Thấy cốc/chai ở miệng: 0,9. Bàn tay che miệng trong
    lúc mặt bị che: 0,85. Chỉ có tay gần mặt vẫn thấy rõ: 0,5.
  - Vươn vai: giơ tay qua đầu (cổ tay trên mũi, hoặc hai khuỷu tay trên vai) 3 giây. Vận động tại chỗ: chuyển động mạnh 15 trên 30 giây.
  - Mỗi loại có thời gian chờ (2–5 phút) để một hành động chỉ sinh một sự kiện.
- **Nhận diện bàn tay** bằng MediaPipe palm detection lite (2 MB), chạy trực tiếp trên LiteRT
  (không cần gói mediapipe, vốn không có wheel cho Python 3.13 aarch64), ~65 ms mỗi khung trên Pi 4.
  Đo thực tế: khi uống sát camera, cốc che mặt nên MoveNet mất cổ tay và mặt, còn cốc quay đáy về
  camera thì EfficientDet không nhận ra; bàn tay ở miệng thì được nhận ở 0,72–0,85.
- **Nhận diện cốc/chai** bằng EfficientDet-Lite0 (COCO, 4,5 MB, LiteRT), **chỉ chạy khi đã có thứ ở
  miệng** hoặc ngay sau khi mặt bị che, nên bình thường không tốn CPU.
- **Nhớ vị trí miệng và cỡ vai** của khung rõ gần nhất trong 10 giây, để vẫn phân tích được khi
  mặt bị che. Trong lúc đang uống hoặc giơ tay, **bộ lọc giữ nguyên trạng thái** ngồi/đứng.
  Ngửa cốc (khuỷu tay giơ cao) không tính là vươn vai.
- **Lấy mẫu nhanh:** khi có dấu hiệu (tay ở miệng, giơ tay, chuyển động) camera tăng từ 1 lên
  4 fps trong 5 giây, để không bỏ lỡ một ngụm nước kéo dài 2 giây.
- **Chính sách của hub:**
  - Uống nước có độ tin cậy từ 0,8 trở lên (tức là thấy cốc/chai): xác nhận "Đã làm" cho lời nhắc
    uống nước đang hiện. Nếu không có lời nhắc thì đặt lại mốc lần uống gần nhất.
    Uống nước chỉ dựa vào tư thế thì chỉ ghi nhận trên `/vision/`, không tính.
  - Vươn vai hoặc vận động: xác nhận lời nhắc vận động đang hiện. Không có lời nhắc thì chỉ vận
    động tại chỗ (15 giây) mới tính là một lần nghỉ; một lần vươn vai thì không.
  - Dashboard hiện thông báo ngắn khi camera ghi nhận một hành động.
- Không lưu ảnh hay video; sự kiện chỉ gồm loại, thời điểm, độ tin cậy và lý do.

## Hệ quả
- Các ngưỡng là giá trị khởi đầu, cần chỉnh theo dữ liệu thật trên `/vision/`. Mọi tín hiệu phụ
  thuộc việc camera thấy rõ mặt, vai và cổ tay.
- Uống bằng ống hút hoặc bình che kín tay có thể không thấy cốc: khi đó chỉ được ghi nhận.
- Chưa lưu lịch sử hành động vào cơ sở dữ liệu (chỉ 20 sự kiện gần nhất trong RAM).

## Bổ sung cùng ngày: bộ lọc trạng thái và camera đặt chéo
- Bộ lọc presence chuyển sang **bỏ phiếu đa số**: đổi trạng thái khi ≥ 60% số khung trong thời gian
  chờ cùng một nhãn (thay vì phải liên tục), ngưỡng độ tin cậy mỗi khung 0,3.
- Phân loại chấp nhận **một vai** (ước lượng cỡ bằng khoảng cách hai mắt).
- Camera đặt chéo: nút Hiệu chỉnh lưu cả **bề rộng vai lúc ngồi** (khoảng cách thật giữa hai vai),
  dùng làm thước đo cố định thay vì đo theo từng khung.
- Đã thử MoveNet Thunder: vai tốt hơn một chút (0,45 so với 0,35) nhưng chậm gấp 3 lần; giữ Lightning.
