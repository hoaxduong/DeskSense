# 4. Web UI: vinext (static export) + FastAPI trên hub

- Trạng thái: Accepted · Ngày: 2026-12-06 · Mở rộng bởi [ADR 0006](0006-pi-as-center-esp32-sensor-only.md) (dashboard là kênh hiển thị lời nhắc chính)

## Bối cảnh
Cần giao diện web trong LAN để xem trạng thái realtime (presence, CO₂/PM₂.₅/lux), lịch sử
lời nhắc + phản hồi, chỉnh cài đặt (ngưỡng, quiet hours, tạm dừng camera) và tình trạng thiết bị.
Pi 4 phải dành CPU/RAM cho vision; dữ liệu không được rời khỏi Pi.

Đã cân nhắc:
- **FastAPI + Jinja2 + HTMX**: nhẹ nhất, một ngôn ngữ; UI phức tạp (biểu đồ, form) khó mở rộng hơn.
- **vinext chạy server Node trên Pi**: có SSR/server actions nhưng thêm một service Node, tốn RAM, cần reverse proxy.
- **vinext static export** (`output: "export"`): React/Next DX, build ngoài Pi, chỉ phục vụ file tĩnh.

## Quyết định
- Frontend trong `web/`: [vinext](https://github.com/cloudflare/vinext) với `output: "export"`, build ra `web/dist/client/`.
- Build ở CI / máy dev; artifact được copy lên Pi. **Pi không chạy Node.js.**
- `hub` (FastAPI) phục vụ file tĩnh tại `/`, API JSON tại `/api/*`, realtime qua **SSE** tại `/api/events`.
  Thao tác (phản hồi lời nhắc, sửa cài đặt) dùng HTTP POST.
- Không dùng server components / server actions / SSR (không khả dụng ở static export) — mọi dữ liệu động qua API.
- Một origin, một cơ chế đăng nhập (session cookie, mật khẩu băm, CSRF), chỉ mở trong LAN;
  truy cập từ xa qua Tailscale, không mở port ra Internet.
- Không stream hình camera lên web (giữ ADR 0002); chế độ debug chỉ bật thủ công, có cảnh báo.

## Hệ quả
- (+) UI phong phú, tái sử dụng API cho PWA/mobile sau này; Pi chỉ tốn tài nguyên cho FastAPI.
- (−) Thêm toolchain JS (pnpm, Vite, lockfile, CI job) và bước deploy artifact.
- (−) vinext còn mới, có thể thiếu một số API của Next.js. Rủi ro thấp vì frontend chỉ là file tĩnh
  tách biệt qua API contract: có thể chuyển sang Next.js static export hoặc Vite + React mà không đổi hub.
- API là contract chung: định nghĩa bằng OpenAPI (sinh từ FastAPI) và sinh TypeScript client/types cho `web/`.
