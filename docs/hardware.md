# Phần cứng (đề xuất — chốt trong ADR trước khi mua)

| Thành phần | Đề xuất | Giao tiếp | Ghi chú |
|---|---|---|---|
| Hub | Raspberry Pi 4 (≥4 GB) + tản nhiệt/quạt | — | Vision chạy liên tục → cần làm mát |
| Camera | Webcam USB UVC 720p | USB | Góc rộng, đặt thấy được thân trên |
| MCU | ESP32 / ESP32-S3 | Wi-Fi | S3 nếu robot dùng màn hình TFT |
| CO₂ | Sensirion **SCD41** (NDIR thật) | I²C | Tránh MQ-135 / CCS811 (eCO₂ ước lượng, không chính xác) |
| PM₂.₅ | Plantower **PMS5003** hoặc Sensirion **SPS30** | UART / I²C | Cần luồng khí, đặt xa quạt Pi |
| Ánh sáng | **BH1750** hoặc **VEML7700** | I²C | Đặt ngang mặt bàn, không bị che |
| Nhiệt độ/ẩm | Có sẵn trong SCD41 | — | Dùng để bù/hiển thị |
| Robot UI | TFT (vd. GC9A01 tròn) / OLED + 3 nút + buzzer (+ servo tùy chọn) | SPI / GPIO | 3 nút = Đã làm / Nhắc sau / Bỏ qua |
| Nguồn | Adapter 5 V 3 A chính hãng cho Pi; 5 V riêng cho ESP32 + PMS5003 | — | PMS5003 kéo dòng ~100 mA khi quạt chạy |

## Chân nối mặc định
Xem `firmware/include/config.h`.
