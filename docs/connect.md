# Kết nối tới DeskSense MQTT

Hướng dẫn cho thành viên team kết nối thiết bị (ESP32) hoặc công cụ debug tới broker MQTT trên hub.
Contract topic/payload: [mqtt-topics.md](mqtt-topics.md).

## 1. Địa chỉ broker

| Bạn đang ở đâu | URI | Ghi chú |
|---|---|---|
| Cùng mạng LAN `192.168.50.0/24` | `mqtt://desksense.local:1883` | Hoặc `mqtt://192.168.50.158:1883`. Firewall chỉ cho LAN |
| Bất kỳ đâu (Internet) | `wss://desksense-mqtt.ptr0x.com:443/` | MQTT over WebSocket + TLS qua Cloudflare Tunnel, path `/` |

- Hỗ trợ MQTT 3.1.1 và 5.0.
- Topic và payload giống nhau trên cả hai đường.
- Cổng `1883` **không** mở ra Internet. Từ xa thì chỉ dùng `wss://…:443`.

## 2. Tài khoản

- Mỗi thiết bị hoặc người có **tài khoản riêng**. Xin admin cấp, không dùng chung tài khoản.
- Nhận mật khẩu qua kênh an toàn (password manager hoặc tin nhắn tự huỷ). **Không** gửi qua chat nhóm, **không** commit vào repo.
- Phân quyền (ACL):

| Loại tài khoản | Username | Quyền |
|---|---|---|
| Thiết bị (ESP32) | `device_id` (vd. `desk-01`) | Chỉ ghi `desksense/v1/<device_id>/telemetry` và `…/status`, chỉ đọc `…/cmd` |
| Viewer (debug) | tên người (vd. `viewer-an`) | Chỉ đọc `desksense/#` |
| Hub | `desksense-hub` | Toàn quyền. **Chỉ hub dùng, không cấp cho người** |

- `client_id` phải **duy nhất**. Hai client trùng `client_id` sẽ đá nhau ra liên tục.

## 3. Kiểm tra nhanh

### Trong LAN: dùng mosquitto-clients
```bash
# macOS: brew install mosquitto · Debian/Ubuntu: sudo apt install mosquitto-clients
mosquitto_sub -h desksense.local -p 1883 -u <user> -P '<password>' -t 'desksense/#' -v
```

### Từ xa (WSS)
`mosquitto_pub` và `mosquitto_sub` **không** hỗ trợ WebSocket. Dùng một trong hai cách:

- **MQTTX** (GUI/CLI): Host `wss://desksense-mqtt.ptr0x.com`, Port `443`, Path `/`, bật SSL/TLS, nhập username/password.
- **Python** (`paho-mqtt` 2.x):

```python
# uv run --with 'paho-mqtt>=2,<3' python wss_sub.py
import ssl, paho.mqtt.client as mqtt

c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="viewer-<tên>", transport="websockets")
c.username_pw_set("<user>", "<password>")
c.tls_set(cert_reqs=ssl.CERT_REQUIRED)
c.ws_set_options(path="/")
c.on_connect = lambda c, u, f, rc, p: (print("connect:", rc), c.subscribe("desksense/#"))
c.on_message = lambda c, u, m: print(m.topic, m.payload.decode())
c.connect("desksense-mqtt.ptr0x.com", 443, keepalive=30)
c.loop_forever()
```

## 4. ESP32 firmware

```bash
cp firmware/include/secrets.h.example firmware/include/secrets.h   # file đã được gitignore
```

```c
#define DS_MQTT_URI      "wss://desksense-mqtt.ptr0x.com:443/"   // hoặc "mqtt://desksense.local:1883" trong LAN
#define DS_MQTT_USERNAME "desk-01"                               // == device_id
#define DS_MQTT_PASSWORD "<từ admin>"
```

- Dùng **ESP-MQTT** (ESP-IDF). PubSubClient không hỗ trợ WebSocket.
- Bật xác thực TLS bằng certificate bundle của ESP-IDF. **Không** tắt verify.
- Keepalive 30 s, tự reconnect có backoff, LWT trên `…/status`. Xem [ADR 0005](adr/0005-remote-esp32-mqtt-over-wss-named-tunnel.md).

## 5. Lỗi thường gặp

| Triệu chứng | Nguyên nhân / cách xử lý |
|---|---|
| `Connection Refused: not authorised` | Sai user/password, hoặc chưa được cấp tài khoản |
| Kết nối được nhưng publish không tới hub | Publish ngoài topic của mình nên bị ACL chặn **im lặng**. Kiểm tra `desksense/v1/<username>/…` |
| Bị ngắt và kết nối lại liên tục | Trùng `client_id` với client khác |
| `curl https://desksense-mqtt.ptr0x.com` trả `502` | Bình thường: curl dùng HTTP/2 và không phải WebSocket. Test bằng MQTTX/paho, hoặc `curl --http1.1` kèm header `Upgrade: websocket` (mong đợi `101`) |
| Không resolve được `desksense.local` | Máy không hỗ trợ mDNS hoặc đang ở mạng khác. Dùng IP `192.168.50.158` (LAN) hoặc `wss://` |
| Timeout tới `:1883` từ ngoài | Đúng thiết kế: 1883 chỉ mở trong LAN |

---

## Dành cho admin: cấp và thu hồi tài khoản

Chạy trên Pi (`ssh pi@192.168.50.158`):

```bash
# Tạo thiết bị mới: username = device_id, ACL pattern tự áp dụng
PASS=$(openssl rand -base64 24 | tr -d '/+=')
sudo mosquitto_passwd -b /etc/mosquitto/passwd desk-02 "$PASS"
echo "desk-02=$PASS" | sudo tee -a /etc/desksense/mqtt-credentials >/dev/null
sudo systemctl reload mosquitto
echo "$PASS"   # gửi cho người nhận qua kênh an toàn

# Tạo viewer chỉ đọc: thêm vào /etc/mosquitto/acl rồi reload
#   user viewer-an
#   topic read desksense/#

# Thu hồi
sudo mosquitto_passwd -D /etc/mosquitto/passwd desk-02 && sudo systemctl reload mosquitto
```

SSH vào Pi chỉ chấp nhận key và chỉ từ LAN. Gửi public key cho admin để được thêm vào `~/.ssh/authorized_keys`.
