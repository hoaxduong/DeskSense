# 7. Lưu trữ bằng SQLite + SQLAlchemy Core + Alembic, ghi xuyên từ hub

- Trạng thái: Accepted · Ngày: 2026-12-06
- Liên quan: [ADR 0006](0006-pi-as-center-esp32-sensor-only.md) (hub là nguồn sự thật duy nhất)

## Bối cảnh
Hub giữ mọi thứ trong RAM: mỗi lần deploy/restart mất lịch sử lời nhắc, cooldown (lời nhắc vừa “Nhắc sau”
hiện lại ngay), presence, biểu đồ. Cần lưu bền, có migration schema đàng hoàng, chạy trên Pi 4 + thẻ SD,
một tiến trình, tải ghi rất nhỏ (~1 bản ghi telemetry / 10–30 s / thiết bị).

## Quyết định
- **SQLite** (file đơn, không cần server, đủ cho một Pi), chế độ **WAL** + `synchronous=NORMAL`
  (commit không fsync ⇒ nhanh và ít mòn thẻ SD; mất điện chỉ có thể mất vài commit cuối, DB không hỏng),
  `foreign_keys=ON`, `busy_timeout`.
- **SQLAlchemy 2 Core** (không ORM): schema khai báo một chỗ (`db/schema.py`), câu lệnh có kiểu, không
  phải map ORM cho vài bảng đơn giản. Domain vẫn thuần (dataclass), `db/store.py` là adapter duy nhất biết SQL.
- **Alembic** cho migration: chuẩn phổ biến, autogenerate từ `schema.py`, batch mode cho SQLite, file
  đánh số `v0001_…`. Test bắt buộc: upgrade/downgrade/upgrade và **không drift** giữa schema và migrations.
- Hub **tự migrate khi khởi động**, trong một transaction (tự xử lý `BEGIN` vì pysqlite không bọc DDL),
  **backup trước** nếu DB đã có dữ liệu và đang ở revision cũ. Không có bước migrate thủ công khi deploy.
- **Ghi xuyên, đồng bộ trên event loop**: bộ nhớ vẫn là nguồn chính khi chạy; DB chỉ đọc lúc khởi động.
  Một writer ⇒ không tranh chấp; lỗi ghi được log, không làm sập hub.
- Thời gian lưu dạng INTEGER mili-giây UTC; enum lưu dạng chuỗi (thêm loại mới không cần migration).
- Backup online bằng SQLite backup API: systemd timer hằng ngày (giữ 14) + trước mỗi migration.

## Hệ quả
- (+) Restart/deploy giữ nguyên lịch sử, cooldown, presence (nếu tắt < 5 phút), biểu đồ 24 h.
- (+) Có dữ liệu cho thống kê (tỉ lệ Đã làm/Nhắc sau/Bỏ qua, thời gian ngồi) — checklist mục 6.
- (−) Thêm phụ thuộc SQLAlchemy + Alembic (~5 MB, thuần Python/wheels aarch64 có sẵn).
- (−) Ghi đồng bộ trên event loop: nếu sau này tải ghi tăng mạnh (vision ghi theo frame…), chuyển sang
  hàng đợi + thread ghi riêng, hoặc gộp batch. Hiện tại < 1 ms/ghi nên không cần.
- Phương án đã loại: `sqlite3` thuần + migration SQL tự viết (ít phụ thuộc nhưng phải tự làm autogenerate/
  kiểm tra drift/batch); ORM đầy đủ (thừa với vài bảng); TSDB riêng (InfluxDB…) — nặng cho Pi, thêm dịch vụ.
