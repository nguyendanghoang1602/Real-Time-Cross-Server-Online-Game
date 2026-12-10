# Tank Shoot 2D — Battle to Save City Flag (gRPC Multiplayer)

Dự án môn Hệ thống Phân tán (**Single-server, Multi-client, RPC-based Communications**), lấy cảm hứng từ *Tank Shoot 2D: Battle to Save City Flag*.

Kiến trúc **Server-Authoritative over gRPC (Protocol Buffers)**: một máy chủ trung tâm điều khiển toàn bộ vật lý, bản đồ, AI xe tăng địch, đạn, power-up và điều kiện thắng/thua ở tốc độ `30 Hz`, đồng bộ trạng thái real-time tới tối đa **4 client** qua **Server-Streaming RPC**.

---

## Kiến trúc & Hợp đồng gRPC (`tank_rpc/tank.proto`)

| RPC Method | Kiểu gRPC | Chức năng |
|---|---|---|
| `JoinGame(JoinRequest)` | Unary | Đăng ký người chơi (tối đa 4), cấp `player_id`, màu và vị trí xuất phát |
| `LeaveGame(LeaveRequest)` | Unary | Rời trận đấu an toàn khi đóng client |
| `SendAction(ActionRequest)` | Unary | Gửi lệnh điều khiển (`UP/DOWN/LEFT/RIGHT/SHOOT/START/RESTART/STAGE_1..3`) |
| `GetState(Empty)` | Unary | Lấy snapshot `GameState` tức thời |
| `StreamState(StreamRequest)` | Server Streaming | Đẩy `GameState` liên tục mỗi tick (30 Hz) về từng client |
| `Ping(PingRequest)` | Unary | Đo độ trễ `RTT (ms)` và đồng bộ `server_tick` hiển thị trên HUD |

---

## Tính năng chính

- **Bảo vệ City Flag (Base)**: Cờ thành phố đặt ở đáy bản đồ, có tường gạch bảo vệ. Nếu đạn địch phá hủy cờ hoặc toàn bộ người chơi hết mạng -> `GAME OVER`.
- **3 Màn chơi (Stages)**:
  1. **Stage 1 — City Outskirts**: Mê cung gạch & trụ thép cơ bản (8 địch).
  2. **Stage 2 — River Crossing**: Hào nước ngăn cách với 3 cầu vượt & bụi cây ẩn nấp (12 địch).
  3. **Stage 3 — Iron Fortress**: Pháo đài thép đối xứng & làn giao tranh hẹp (16 địch).
- **3 loại xe tăng địch AI**: `basic` (1 HP), `fast` (nhanh, bắn rát), `heavy` (3 HP, thanh máu).
- **4 loại Power-Up**:
  - `S` (**Shield**): Bất tử tạm thời 8s.
  - `R` (**Rapid Fire**): Giảm hồi chiêu bắn & tăng giới hạn đạn.
  - `+` (**Heal & Repair**): Hồi +1 HP và khôi phục tường gạch bảo vệ City Flag.
  - `F` (**Freeze**): Đóng băng toàn bộ xe tăng địch trong 6s.
- **HUD & Telemetry trực quan**: Điểm số từng người chơi, mạng, HP, số địch còn lại, trạng thái cờ và bảng **gRPC Telemetry** (`RTT ms`, `Server Tick`, `FPS`, địa chỉ server).

---

## Demo nhanh (1-Click cho giảng viên)

Chạy script PowerShell dưới đây để tự động bật **1 gRPC Server + 2 cửa sổ Client** đặt cạnh nhau:

```powershell
.\demo.ps1
```

Tuỳ chọn số lượng người chơi (1–4) hoặc vào thẳng trận đấu:

```powershell
.\demo.ps1 --players 3 --autostart
```

---

## Demo nhiều máy qua mạng LAN

1. **Trên máy Server** (lưu ý mở firewall TCP port `50051` nếu cần):
   ```powershell
   .\.venv\Scripts\python.exe tank_rpc\server.py --port 50051
   ```
   Server sẽ tự in ra địa chỉ LAN IPv4 (ví dụ `192.168.1.10:50051`).

2. **Trên các máy Client**:
   ```powershell
   .\.venv\Scripts\python.exe tank_rpc\client.py --host 192.168.1.10 --port 50051
   ```
   Hoặc chạy không tham số để nhập `host:port` và tên trên màn hình kết nối.

---

## Điều khiển trong game

| Phím | Chức năng |
|---|---|
| `W / A / S / D` hoặc `Phím mũi tên` | Di chuyển xe tăng |
| `SPACE` | Bắn đạn (nhấn hoặc giữ) |
| `ENTER` | Bắt đầu trận (`LOBBY`) / Chuyển màn (`STAGE_CLEAR`) |
| `F1` / `F2` / `F3` | Chuyển nhanh sang Stage 1 / 2 / 3 (tiện demo) |
| `R` | Chơi lại từ Stage 1 (`RESTART`) |
| `M` | Bật / Tắt âm thanh SFX |
| `ESC` | Thoát game |

---

## Chạy kiểm thử tự động (Tests)

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests\test_tank_rpc.py
```
