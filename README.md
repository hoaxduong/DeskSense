# DeskSense

Hệ thống để bàn đưa ra **lời nhắc theo ngữ cảnh**. Camera xử lý **cục bộ** trên Raspberry Pi để nhận biết
bạn đang ngồi, đứng, đã rời bàn hay **không đủ dữ liệu**. Kết hợp với CO₂, PM₂.₅ và ánh sáng do ESP32 thu thập,
hệ thống gợi ý nghỉ vận động, uống nước, bật đèn, thông gió hoặc bật máy lọc khi phù hợp. Mỗi lời nhắc hiển thị
trên **Web dashboard** kèm **lý do** và ba lựa chọn: **Đã làm / Nhắc sau / Bỏ qua**.

**Pi là trung tâm** (giữ mọi trạng thái), **ESP32 chỉ thu thập dữ liệu** — xem [ADR 0006](docs/adr/0006-pi-as-center-esp32-sensor-only.md).

## Kiến trúc tóm tắt

| Thành phần | Phần cứng | Vai trò |
|---|---|---|
| `hub/` | Raspberry Pi 4 + webcam | **Trung tâm**: vision cục bộ, rules engine + arbiter, trạng thái lời nhắc, MQTT broker, API/SSE, lưu trữ |
| `firmware/` | ESP32 + cảm biến | **Chỉ thu thập**: đọc CO₂/PM₂.₅/lux, làm mượt, publish MQTT |
| `web/` | Trình duyệt (LAN) | **Kênh hiển thị lời nhắc** + 3 lựa chọn, trạng thái realtime, lịch sử, cài đặt — vinext static export, hub phục vụ ([ADR 0004](docs/adr/0004-web-ui-vinext-static-export.md)) |
| `deploy/` | — | Mosquitto, systemd unit |
| `docs/` | — | [Kiến trúc](docs/architecture.md), [MQTT contract](docs/mqtt-topics.md), [Phần cứng](docs/hardware.md), [Cơ sở dữ liệu](docs/database.md), [ADR](docs/adr/) |

Chi tiết: [docs/architecture.md](docs/architecture.md).

## Cấu trúc repo

```
DeskSense/
├── hub/                      # Python 3.11, uv, ruff, mypy --strict, pytest
│   ├── src/desksense/
│   │   ├── domain/models.py  # Presence, Reminder, UserResponse… (thuần, không I/O)
│   │   ├── engine/rules.py   # Context -> gợi ý kèm lý do (đã có + test)
│   │   ├── vision/           # camera + pose -> presence (lõi xong; chưa có adapter camera/model)
│   │   ├── sensors/          # MQTT ingest + EnvAggregator
│   │   ├── engine/arbiter.py # chọn lời nhắc: 1 lúc 1 cái, cooldown, snooze, khoảng nghỉ
│   │   ├── service.py        # Hub: nguồn sự thật duy nhất, phát sự kiện SSE
│   │   ├── api/              # FastAPI: /api/*, SSE /api/events, phục vụ web tĩnh
│   │   └── db/               # SQLite: schema, Alembic migrations, Store, backup (docs/database.md)
│   └── tests/
├── firmware/                 # PlatformIO, Arduino-ESP32 — sensor node
├── web/                      # vinext (static export) + shadcn/ui — dashboard
├── deploy/                   # docker-compose (Mosquitto), systemd
├── docs/                     # kiến trúc, MQTT contract, phần cứng, ADR
└── .github/workflows/        # CI cho hub, web và firmware
```

## Bắt đầu nhanh

Yêu cầu: [uv](https://docs.astral.sh/uv/), Node.js ≥ 22 + pnpm, [PlatformIO Core](https://platformio.org/install/cli), Docker (tùy chọn).

**Dashboard:** `http://desksense.local:8000` (LAN) · `https://desksense.ptr0x.com` (qua Cloudflare Tunnel). API docs: `/api/docs`.

```bash
make help          # liệt kê lệnh
make hub-sync      # cài deps dev cho hub
make hub-test      # chạy unit test
make hub-lint      # ruff + mypy
make db-status     # SQLite local (hub/var/desksense.db): revision + số dòng; xem docs/database.md
make db-revision m="..."  # tạo migration sau khi sửa hub/src/desksense/db/schema.py
make broker-up     # Mosquitto local (cần tạo deploy/mosquitto/passwd trước)

make web-install   # cài deps dashboard
make web-dev       # dashboard dev (HUB_URL=http://desksense.local:8000 để dùng hub trên Pi)
make api-types     # sinh lại web/lib/api-types.ts khi đổi API của hub
make deploy-pi     # build dashboard + rsync hub/web lên Pi + restart service

cp firmware/include/secrets.h.example firmware/include/secrets.h
make fw-build      # build firmware ESP32
```

## Quy tắc gợi ý ban đầu

Định nghĩa trong `hub/src/desksense/engine/rules.py` (`Thresholds`). Chỉ nhắc khi người dùng **đang ở bàn**;
`unknown` hoặc dữ liệu cảm biến cũ hơn 5 phút ⇒ im lặng.

| Gợi ý | Điều kiện mặc định | Ưu tiên |
|---|---|---|
| Nghỉ vận động | Ngồi liên tục ≥ 50 phút | Trung bình |
| Uống nước | ≥ 60 phút từ lần uống gần nhất | Thấp |
| Thông gió | CO₂ ≥ 1000 ppm (≥ 1500 ⇒ cao) **và** PM₂.₅ không cao | Trung bình/Cao |
| Bật máy lọc | PM₂.₅ ≥ 35 µg/m³ (thay cho thông gió) | Cao |
| Bật đèn | Ánh sáng < 300 lux | Thấp |

---

## Checklist công việc

> Đánh dấu `[x]` khi xong. Thứ tự theo giai đoạn; trong mỗi giai đoạn có thể làm song song.

### 0. Nền tảng dự án
- [x] Khởi tạo monorepo: `hub/`, `firmware/`, `deploy/`, `docs/`
- [x] Tooling Python: uv, ruff, mypy strict, pytest + coverage
- [x] PlatformIO skeleton cho ESP32
- [x] CI GitHub Actions (hub: lint/type/test; firmware: build)
- [x] `.editorconfig`, `.gitignore`, pre-commit config, Makefile
- [x] ADR 0001–0009 (ADR, vision cục bộ, MQTT, Web UI, MQTT từ xa qua tunnel, Pi trung tâm / ESP32 chỉ thu thập, SQLite + Alembic)
- [ ] Chọn LICENSE
- [ ] Bật branch protection cho `main`, yêu cầu CI xanh trước khi merge
- [ ] Commit `hub/uv.lock`; thêm Dependabot/Renovate cho pip + GitHub Actions
- [ ] Viết `CONTRIBUTING.md` (quy ước commit — Conventional Commits, quy trình PR)

### 1. Phần cứng & BOM
- [ ] Chốt BOM ([docs/hardware.md](docs/hardware.md)) → ADR: SCD41 vs khác, PMS5003 vs SPS30, BH1750 vs VEML7700
- [ ] Chọn nơi hiển thị dashboard: màn hình cảm ứng gắn Pi (kiosk) hay chỉ dùng PC/điện thoại
- [ ] Sơ đồ nối dây (Fritzing/KiCad), kiểm tra mức điện áp 3.3 V/5 V (PMS5003 cần 5 V, logic 3.3 V)
- [ ] Thiết kế nguồn: adapter riêng cho Pi, tách nguồn cho ESP32 + quạt PMS
- [ ] Vị trí đặt cảm biến: PM₂.₅ có luồng khí, xa quạt tản nhiệt Pi; cảm biến lux không bị che
- [ ] Vỏ sensor node (in 3D) có lỗ thông khí, tách nhiệt ESP32 khỏi cảm biến; giá đỡ webcam có nắp che vật lý
- [ ] Đặt webcam: góc nhìn thân trên, thử với nhiều điều kiện ánh sáng

### 2. Firmware ESP32
- [ ] Driver cảm biến: SCD41 (periodic measurement), PMS5003/SPS30, BH1750/VEML7700 — pin version trong `platformio.ini`
- [ ] Kiểm tra hợp lệ (range, NaN, CRC), làm mượt (median/EMA), đánh dấu cảm biến lỗi
- [ ] Hiệu chuẩn CO₂: bật/tắt ASC phù hợp, hoặc FRC ngoài trời ~420 ppm; warm-up PMS5003 ~30 s
- [ ] Wi-Fi: provisioning (không hard-code), reconnect với backoff
- [ ] MQTT bằng **ESP-MQTT** (không dùng PubSubClient): auth, LWT `status=offline`, publish telemetry theo [contract](docs/mqtt-topics.md)
- [ ] Transport cấu hình bằng URI: `mqtt://` (LAN) hoặc `wss://mqtt.<domain>` (từ xa, [ADR 0005](docs/adr/0005-remote-esp32-mqtt-over-wss-named-tunnel.md)); verify TLS bằng certificate bundle
- [ ] Keepalive ~30 s, reconnect exponential backoff + jitter, buffer telemetry khi mất kết nối
- [ ] Đo độ trễ & tỉ lệ rớt kết nối qua tunnel so với LAN
- [ ] Publish `status` (retained): fw version, uptime, RSSI, trạng thái từng cảm biến (`ok`/`warming_up`/`error`)
- [ ] (Tùy chọn) Xử lý topic `cmd`: hiệu chuẩn CO₂, reboot, đổi chu kỳ đo — idempotent, có `id`
- [ ] LED trạng thái: báo lỗi Wi-Fi/MQTT/cảm biến (không phải UI lời nhắc)
- [ ] Watchdog, log qua Serial với mức độ, báo fw version
- [ ] OTA update (ArduinoOTA hoặc HTTPS OTA có ký/kiểm tra)
- [ ] Unit test logic thuần (parse, smoothing) với `pio test -e native`

### 3. Hạ tầng hub (Raspberry Pi)
> Pi hiện tại: `pi@192.168.50.158`, hostname `desksense` (`desksense.local`), Raspberry Pi OS Trixie 64-bit, Python 3.13.

- [x] Raspberry Pi OS 64-bit (Trixie), SSH key-only, `PermitRootLogin no` (`/etc/ssh/sshd_config.d/99-desksense.conf`)
- [x] Cập nhật bảo mật tự động (`unattended-upgrades`)
- [x] Firewall `ufw`: chỉ cho LAN `192.168.50.0/24` vào 22, 1883, 8000, mDNS; tắt `rpcbind`
- [x] journald persistent, giới hạn 200 MB / 1 tháng (giảm hao mòn thẻ SD)
- [x] Mosquitto native: auth + ACL theo device (`deploy/mosquitto/desksense.conf`, `deploy/mosquitto/acl`), listener websockets `127.0.0.1:9001`; credentials sinh ngẫu nhiên tại `/etc/desksense/mqtt-credentials` (root 0600)
- [x] User hệ thống `desksense` (nhóm `video`), thư mục `/opt/desksense`, `/var/lib/desksense`, `/etc/desksense/hub.env`
- [x] uv + venv hub tại `/opt/desksense/hub/.venv`; systemd unit `desksense-hub` đã **enable** (chạy lúc boot; skeleton hiện chạy xong thoát `success`)
- [x] `cloudflared` Named Tunnel (token, quản lý trên dashboard Cloudflare) chạy bằng systemd
- [x] Cloudflare public hostname `desksense-mqtt.ptr0x.com` → `http://localhost:9001`; đã test MQTT over WSS end-to-end (CONNACK ~0.8 s, publish → hub ~75 ms, ACL chặn giả mạo qua tunnel)
- [ ] Theo dõi log/disconnect của tunnel (thử `protocol: http2` nếu rớt nhiều)
- [ ] Tailscale để truy cập SSH / Web UI từ xa (hiện firewall chỉ cho LAN)
- [ ] Test end-to-end: ESP32 ở mạng khác (vd. 4G hotspot) publish qua `wss://` → hub nhận
- [ ] Config typed từ env (`pydantic-settings`), validate lúc khởi động — mẫu: `hub/.env.example`
- [ ] Logging có cấu trúc (JSON), log rotation (journald)
- [ ] Triển khai bằng systemd (`deploy/systemd/desksense-hub.service`), user riêng, hardening
- [ ] Script cài đặt/cập nhật (Ansible hoặc shell idempotent) — ghi lại các bước đã làm tay ở trên; deploy code hiện bằng `rsync`
- [x] Đồng bộ thời gian (NTP) và múi giờ `Asia/Ho_Chi_Minh` cho quiet hours
- [ ] Giám sát nhiệt độ CPU Pi; giảm FPS khi quá nhiệt

### 4. Vision cục bộ (presence)
- [x] ADR chọn model: MoveNet Lightning int8 trên LiteRT ([ADR 0008](docs/adr/0008-movenet-litert-pose-and-debug-view.md)); trên Pi 4 ~35 ms/khung, 1 fps
- [x] Capture adapter (OpenCV/V4L2) 640×480 @ 1 fps, tự mở lại khi rút/cắm camera
- [x] Khung pipeline `FrameSource → PoseEstimator → classify → PresenceFilter` (`hub/src/desksense/vision/`), keypoints COCO-17
- [ ] Phân loại `sitting / standing / away` từ keypoints. So độ cao vai với đường ngồi chuẩn. Khi đầu và vai khuất, xét chuỗi hông–gối–cổ chân. Đã đo ngồi và đứng trên [HuMoLs](notebooks/01-humols-presence.ipynb), cần kiểm chứng ở góc đặt camera của DeskSense.
- [x] Trả về `unknown` khi: confidence thấp, quá tối, camera bị che/mất, nhiều người trong khung hình
- [x] Presence state machine: hysteresis/debounce (vd. cần N giây ổn định mới đổi trạng thái), tính `seated_minutes`
- [ ] Đứng dậy ≥ X phút / rời bàn ⇒ reset bộ đếm ngồi
- [x] Nhận diện uống nước (bàn tay bằng MediaPipe palm detection + cốc/chai bằng EfficientDet-Lite0), vươn vai, vận động tại chỗ ⇒ tự xác nhận lời nhắc ([ADR 0009](docs/adr/0009-camera-action-recognition.md))
- [ ] Bộ dữ liệu đánh giá (tự quay, có đồng ý, **không commit**) → đo precision/recall từng trạng thái
- [x] Privacy: frame chỉ trong RAM, không ghi đĩa/mạng; công tắc tạm dừng camera trên dashboard
- [ ] Đèn báo camera (phần cứng)
- [x] Trang kỹ thuật `/vision/` (không liên kết từ dashboard): số liệu + ảnh trực tiếp (chỉ RAM, không lưu) + khung xương, bật thủ công, có cảnh báo, tự tắt sau 10 phút; nút hiệu chỉnh vai lúc ngồi

### 5. Rules engine & arbitration
- [x] Domain model: `Presence`, `EnvReading`, `Context`, `Reminder`, `UserResponse`
- [x] Rules thuần cho 5 loại gợi ý, mỗi gợi ý có lý do; không nhắc khi `away`/`unknown`/dữ liệu cũ
- [x] Xử lý xung đột: PM₂.₅ cao ⇒ gợi ý máy lọc thay vì mở cửa thông gió
- [x] `EnvAggregator`: gộp telemetry, loại giá trị ngoài dải vật lý, phát hiện dữ liệu cũ (> 5 phút)
- [x] Arbiter (có trạng thái, chỉ sống trên Pi): tối đa 1 lời nhắc đang hoạt động, cooldown theo loại, khoảng nghỉ 2 phút giữa hai lời nhắc
- [ ] Giới hạn số lời nhắc/giờ; lời nhắc ưu tiên cao có được chen ngang lời nhắc đang hiện không?
- [x] Lưu bền lịch sử lời nhắc + cooldown vào SQLite, khôi phục sau restart (lời nhắc đang hiện lúc tắt ⇒ `cleared`); nhiều tab dashboard thấy cùng một trạng thái (SSE snapshot)
- [x] Xử lý phản hồi: **Đã làm** ⇒ reset bộ đếm (ngồi/uống nước), cooldown 30 phút; **Nhắc sau** ⇒ 10 phút; **Bỏ qua** ⇒ 60 phút
- [x] Thu hồi lời nhắc khi ngữ cảnh đổi (user rời bàn, CO₂ đã giảm, dữ liệu cũ) → trạng thái `cleared`, đẩy qua SSE
- [ ] Quiet hours / lịch làm việc / chế độ “tập trung” (Do Not Disturb)
- [ ] Hysteresis cho ngưỡng môi trường (vd. bật ở 1000 ppm, chỉ hết khi < 900) để tránh nhắc lặp
- [ ] Ngưỡng cấu hình được theo người dùng/phòng (file YAML/TOML), có validate
- [ ] Gợi ý thiết bị đã bật (đèn/máy lọc đang chạy?) — tích hợp smart plug / Home Assistant (tùy chọn)
- [ ] Đa ngôn ngữ cho `reason` (vi/en) — tách chuỗi khỏi code

### 6. Lưu trữ & phản hồi người dùng
- [x] SQLite (WAL) + SQLAlchemy Core + Alembic migrations ([ADR 0007](docs/adr/0007-sqlite-alembic-persistence.md), [docs/database.md](docs/database.md)): devices, telemetry, reminders, presence_log, hub_state
- [x] Tự migrate khi hub khởi động (một transaction, backup trước); test chống drift schema ⇄ migrations; CLI `desksense-db`
- [x] Backup online hằng ngày (systemd timer, giữ 14) + trước mỗi migration
- [x] Lưu giữ: telemetry thô 30 ngày, lời nhắc/presence 365 ngày (dọn mỗi giờ)
- [ ] Tổng hợp telemetry theo giờ (giữ 1 năm) + `GET /api/telemetry` đọc từ DB cho khoảng > 24 h
- [x] ~~Đồng bộ backup ra ngoài Pi~~ — quyết định: backup để trên Pi (`/var/lib/desksense/backups/`) là đủ
- [ ] Thống kê: tỉ lệ Đã làm/Nhắc sau/Bỏ qua theo loại gợi ý → điều chỉnh ngưỡng/tần suất
- [ ] (Tùy chọn) Tích hợp Home Assistant qua MQTT Discovery (dashboard chính: mục 7)
- [ ] Export / xoá toàn bộ dữ liệu cá nhân

### 7. Web UI (`web/` + `hub/api`) — [ADR 0004](docs/adr/0004-web-ui-vinext-static-export.md)
**Backend (FastAPI trong hub)**
- [x] Module `hub/src/desksense/api/`: app FastAPI chạy chung event loop với hub (uvicorn), MQTT ingest qua paho thread → event loop
- [x] Endpoint: `GET /api/state`, `GET /api/telemetry?minutes=`, `GET /api/reminders`, `POST /api/reminders/{id}/response`, `PUT /api/presence` (thủ công, tạm thời), `GET /api/health`
- [ ] `GET/PUT /api/settings` (ngưỡng, quiet hours) + trang Cài đặt
- [x] SSE `/api/events`: sự kiện `state` (snapshot đầy đủ — reconnect là có ngay trạng thái mới, không cần replay) + `telemetry`; heartbeat 15 s
- [x] `POST /api/reminders/{id}/response` idempotent (bấm trùng / nhiều tab chỉ ghi nhận 1 lần, lần sau trả 409)
- [x] Phục vụ `web/dist/client/` tại `/`
- [ ] Cache header dài hạn cho assets có hash (`/_next/static`)
- [x] `desksense.ptr0x.com` được bảo vệ bằng Cloudflare Access (team `ptr0x.cloudflareaccess.com`, email OTP) — đã test: chưa đăng nhập ⇒ 302 tới trang login
- [ ] Hub kiểm tra JWT `Cf-Access-Jwt-Assertion` (chữ ký + `aud`) cho request qua tunnel — lớp bảo vệ thứ hai
- [ ] Auth cho truy cập LAN (hoặc chấp nhận LAN là vùng tin cậy — ghi vào ADR)
- [x] Sinh OpenAPI schema → TypeScript types cho `web/` (`make api-types`), CI kiểm tra lệch contract

**Frontend (vinext static export)**
- [x] Khởi tạo `web/` (vinext, pnpm, TypeScript strict, shadcn/ui radix-nova, Tailwind v4), `output: "export"`, font Inter có subset tiếng Việt (self-host)
- [ ] ESLint + Prettier
- [x] Layout responsive (1 trang dashboard)
- [x] Dashboard: presence, thời gian ngồi / từ lần uống nước, thẻ CO₂/PM₂.₅/lux/nhiệt-ẩm theo mức màu, biểu đồ 3 h (shadcn chart/recharts) có đường ngưỡng
- [x] **Lời nhắc (tính năng chính)**: thẻ nổi bật với lý do + 3 nút **Đã làm / Nhắc sau / Bỏ qua**; tự ẩn khi bị thu hồi
- [x] Âm báo nhẹ (tắt được) + Notification API của trình duyệt khi tab không được focus (Notification chỉ chạy trên HTTPS/localhost → dùng `desksense.ptr0x.com`)
- [ ] Chế độ kiosk: trang toàn màn hình cho màn hình gắn Pi (chữ lớn, cảm ứng), Chromium `--kiosk` tự khởi động
- [x] Lịch sử: 20 lời nhắc gần nhất + kết quả
- [ ] Thống kê tỉ lệ Đã làm/Nhắc sau/Bỏ qua theo loại
- [ ] Cài đặt: ngưỡng, quiet hours, chế độ tập trung, tạm dừng camera — validate phía client và server
- [x] Thiết bị: ESP32 online/offline, fw, RSSI, trạng thái từng cảm biến
- [ ] Tình trạng camera, nhiệt độ CPU Pi
- [x] Trạng thái mất kết nối SSE / dữ liệu cũ hiển thị rõ ràng
- [ ] Accessibility cơ bản (tương phản, focus, không chỉ dựa vào màu) và i18n vi/en
- [ ] (Tùy chọn) PWA + Web Push để nhận lời nhắc trên điện thoại khi không mở dashboard

**Build & deploy**
- [x] CI `web.yml`: kiểm tra contract OpenAPI, typecheck, build, upload artifact `dist/client`
- [x] `make deploy-pi`: build local, rsync hub + `/opt/desksense/web`, restart service; Pi không cài Node
- [x] Dev: `make web-dev` (proxy `/api` tới hub, `HUB_URL=` để trỏ Pi)
- [ ] Script simulator telemetry (hiện giả lập bằng `mosquitto_pub` thủ công)

### 8. Kiểm thử & chất lượng
- [x] Unit test rules engine
- [x] Test arbiter với thời gian giả lập (inject clock, không `sleep`)
- [ ] Replay test: ghi lại chuỗi telemetry + presence (không ảnh) → chạy lại engine, so kết quả
- [ ] Contract test cho payload MQTT `telemetry`/`status` (JSON Schema dùng chung hub ↔ firmware)
- [ ] Integration test với Mosquitto trong Docker trên CI
- [x] API test (FastAPI TestClient): luồng telemetry → presence → lời nhắc → phản hồi → 409
- [ ] E2E web cơ bản (Playwright) với hub chạy dữ liệu giả
- [ ] Simulator ESP32 (script Python publish telemetry giả) để phát triển hub không cần phần cứng
- [ ] Hardware-in-the-loop checklist thủ công trước mỗi release
- [ ] Coverage gate trên CI (vd. ≥ 80% cho `domain/` + `engine/`)

### 9. Bảo mật & quyền riêng tư
- [ ] Threat model ngắn (camera, MQTT, OTA, SSH)
- [ ] Không có secret trong repo (secrets.h, .env đã ignore; thêm secret scanning trên CI)
- [x] MQTT ACL: mỗi ESP32 chỉ publish/subscribe topic của chính nó (đã test: anonymous bị từ chối, giả mạo device khác bị chặn)
- [ ] Giám sát/giới hạn đăng nhập MQTT thất bại; xoay vòng mật khẩu thiết bị; không bao giờ dùng Quick Tunnel cho MQTT/Web UI
- [ ] Credentials của Cloudflare Tunnel chỉ nằm trên Pi (quyền root, không commit)
- [ ] Firmware OTA có xác thực; cân nhắc Secure Boot + Flash Encryption cho ESP32
- [x] Firewall trên Pi (chỉ mở SSH + MQTT + Web UI trong LAN)
- [ ] Truy cập từ xa qua Tailscale
- [ ] Tài liệu privacy cho người dùng: thu thập gì, lưu ở đâu, tắt camera thế nào

### 10. Vận hành & phát hành
- [ ] Versioning SemVer + CHANGELOG, tag release cho hub và firmware
- [ ] Build artifact firmware (`.bin`) trên CI khi tag
- [ ] Health check: hub phát hiện ESP32 offline / cảm biến lỗi / camera lỗi và hiển thị trên dashboard
- [ ] Backup cấu hình + DB; quy trình khôi phục Pi từ thẻ SD mới
- [ ] Hướng dẫn lắp đặt end-to-end cho người dùng (docs/setup.md)

### 11. Thử nghiệm thực tế
- [ ] Pilot 1–2 tuần với chính mình: ghi nhận nhắc sai/thừa, đo độ chính xác presence
- [ ] Tinh chỉnh ngưỡng & tần suất dựa trên dữ liệu phản hồi
- [ ] Đánh giá UX lời nhắc: lý do có dễ hiểu, có gây phiền không, thời điểm có hợp lý không
