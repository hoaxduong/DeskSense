# Cơ sở dữ liệu (SQLite) — schema, migrations, backup

Quyết định: [ADR 0007](adr/0007-sqlite-alembic-persistence.md). Code: `hub/src/desksense/db/`.

| Module | Vai trò |
|---|---|
| `db/schema.py` | Schema (SQLAlchemy Core) — **nguồn duy nhất** cho Alembic autogenerate |
| `db/migrations/versions/vNNNN_*.py` | Migration (Alembic), đánh số tuần tự |
| `db/engine.py` | Engine SQLite: WAL, `synchronous=NORMAL`, `foreign_keys=ON`, DDL có transaction |
| `db/migrate.py` | Chạy migration (tự backup trước khi nâng DB cũ), backup online |
| `db/store.py` | Repository: chỗ duy nhất viết SQL, map domain ⇄ row |
| `db/__main__.py` | CLI `desksense-db` |

## Vị trí file

| Môi trường | Đường dẫn | Ghi chú |
|---|---|---|
| Dev (máy bạn) | `hub/var/desksense.db` | đã gitignore |
| Pi | `/var/lib/desksense/desksense.db` | systemd `StateDirectory=desksense`, owner `desksense` |
| Backup trên Pi | `/var/lib/desksense/backups/` | `desksense-*.db` (hằng ngày, giữ 14), `pre-NNNN-*.db` (trước migration) |

Đổi đường dẫn: `DESKSENSE_DB_PATH`. Đặt rỗng ⇒ hub chạy chỉ trong RAM (test, dump OpenAPI).

## Bảng

Mọi thời điểm là **INTEGER mili-giây Unix, UTC** (cột `*_ms`). Xem trong `sqlite3`:
`datetime(ts_ms/1000, 'unixepoch', 'localtime')`.

| Bảng | Nội dung | Giữ lại |
|---|---|---|
| `devices` | ESP32: trạng thái, firmware, RSSI, cảm biến, lần cuối thấy | mãi mãi |
| `telemetry` | số đo đã kiểm tra (NULL = thiếu/sai), index `(device_id, ts_ms)` | 30 ngày (`DESKSENSE_TELEMETRY_RETENTION_DAYS`) |
| `reminders` | mọi lời nhắc + kết cục: `active/done/snoozed/dismissed/cleared` | 365 ngày |
| `presence_log` | lịch sử presence (append-only), nguồn `manual`/`vision` | 365 ngày |
| `hub_state` | JSON nhỏ cho trạng thái runtime: `arbiter` (cooldown), `hub` (presence, mốc ngồi/uống nước, heartbeat) | ghi đè |

Hub dọn dữ liệu quá hạn mỗi giờ.

## Hub dùng DB thế nào

- **Bộ nhớ là nguồn chính khi đang chạy, DB ghi xuyên (write-through)** — mỗi sự kiện một transaction ngắn
  (< 1 ms với WAL + `synchronous=NORMAL`), chỉ một writer (event loop). Lỗi ghi DB (thẻ SD đầy/hỏng)
  được log, hub vẫn chạy tiếp bằng RAM.
- **Khởi động:** chạy migration → `restore()`:
  - lịch sử lời nhắc + cooldown của arbiter (restart không làm lời nhắc vừa “Nhắc sau” hiện lại ngay);
  - lời nhắc còn `active` từ lần chạy trước ⇒ `cleared` (rule sẽ tự tạo lại nếu điều kiện vẫn đúng);
  - telemetry 24 h gần nhất (biểu đồ) + thiết bị;
  - presence, mốc bắt đầu ngồi/uống nước — **chỉ khi hub tắt < 5 phút** (deploy, crash);
    tắt lâu hơn ⇒ presence `unknown` (không đoán).

## Quy trình đổi schema

1. Sửa `hub/src/desksense/db/schema.py`.
2. `make db-revision m="add humidity alert column"` → sinh `vNNNN_add_humidity_alert_column.py`
   (autogenerate so schema với DB tạm ở head; DB thật của bạn không bị đụng).
3. **Đọc lại file sinh ra**: autogenerate không phát hiện đổi tên bảng/cột (nó sẽ thành drop + add ⇒ mất
   dữ liệu), không biết chuyển đổi dữ liệu. Viết tay `op.execute(...)` / `batch_op.alter_column(...)` khi cần.
   Viết cả `downgrade()`.
4. `make hub-test` — `tests/test_db.py` kiểm tra upgrade → downgrade → upgrade, và **schema.py khớp migrations**
   (quên tạo migration là CI đỏ).
5. Commit cả `schema.py` lẫn file migration. Deploy (`make deploy-pi`) ⇒ hub tự backup rồi migrate khi khởi động.

Quy tắc:
- **Không sửa migration đã deploy** — luôn tạo migration mới.
- SQLite không `ALTER` được hầu hết thứ ⇒ Alembic dùng *batch mode* (tạo bảng mới, copy, đổi tên). Đã bật sẵn
  (`render_as_batch=True`); khoá ngoại được tắt trong lúc migrate và kiểm tra lại (`PRAGMA foreign_key_check`) sau đó.
- Mỗi lần nâng cấp chạy trong **một transaction**: lỗi giữa chừng ⇒ DB giữ nguyên phiên bản cũ.
- Thêm giá trị enum mới (loại lời nhắc…) **không** cần migration: lưu dạng chuỗi, domain kiểm tra khi đọc.

## Lệnh

Dev (từ thư mục gốc):

```bash
make db-status     # revision hiện tại / head + số dòng mỗi bảng
make db-upgrade    # migrate DB local
make db-history
make db-revision m="..."
cd hub && uv run alembic -x db=var/desksense.db current   # lệnh alembic gốc vẫn dùng được
```

Trên Pi:

```bash
DB='sudo -u desksense /opt/desksense/hub/.venv/bin/desksense-db --db /var/lib/desksense/desksense.db'
$DB status
$DB backup                         # -> /var/lib/desksense/backups/
systemctl list-timers desksense-db-backup.timer
sudo -u desksense sqlite3 -readonly /var/lib/desksense/desksense.db \
  "select kind, status, datetime(created_ms/1000,'unixepoch','localtime') from reminders order by created_ms desc limit 10"
```

## Khôi phục từ backup

```bash
sudo systemctl stop desksense-hub
sudo -u desksense cp /var/lib/desksense/backups/desksense-YYYYMMDDTHHMMSSZ.db /var/lib/desksense/desksense.db
sudo rm -f /var/lib/desksense/desksense.db-wal /var/lib/desksense/desksense.db-shm
sudo systemctl start desksense-hub   # tự migrate nếu backup cũ hơn code
```

Hạ phiên bản code xuống dưới revision của DB: chạy `$DB downgrade NNNN` **bằng code mới** trước, rồi mới deploy code cũ.
