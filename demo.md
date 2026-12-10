# Hướng dẫn chạy Demo — Tank Shoot 2D (Battle to Save City Flag)

Tài liệu hướng dẫn từng bước từ đầu đến cuối để chạy và thuyết trình demo dự án **Tank Shoot 2D — Battle to Save City Flag** (Single-server, Multi-client, RPC-based Communications over gRPC).

---

## 1. Chuẩn bị trước khi demo (mất ~30 giây)

Mở **PowerShell** tại thư mục dự án:

```powershell
cd C:\Users\ritoy\Desktop\DS
```

> **Lưu ý quan trọng trên máy này**: Luôn dùng `.\.venv\Scripts\python.exe` (không gõ `python` trần, vì `python` mặc định trên PATH có thể trỏ vào môi trường khác không có `grpcio`/`pygame`).

Kiểm tra nhanh mọi thứ hoạt động ổn định bằng bộ test tự động:

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests\test_tank_rpc.py
```

Thấy **`8 passed`** là môi trường, gRPC server, streaming và client đều sẵn sàng.

---

## 2. Cách chạy Demo (chọn 1 trong 2 kịch bản)

### Cách A — Demo trên 1 máy tính (Nhanh nhất, an toàn nhất khi chiếu máy chiếu)

Chạy lệnh 1-click để tự động bật **1 gRPC Server + 2 cửa sổ Client đặt cạnh nhau**:

```powershell
.\demo.ps1
```

*(Nếu PowerShell báo lỗi ExecutionPolicy chặn file `.ps1`, chạy trực tiếp lệnh tương đương này)*:

```powershell
.\.venv\Scripts\python.exe run_demo.py --players 2
```

- Muốn demo **3 hoặc 4 client** cùng chơi:
  ```powershell
  .\.venv\Scripts\python.exe run_demo.py --players 3
  ```
- Muốn vào thẳng trận đấu (bỏ qua màn hình `LOBBY`):
  ```powershell
  .\.venv\Scripts\python.exe run_demo.py --players 2 --autostart
  ```
- Muốn tắt toàn bộ (Server + các Client): đóng hết cửa sổ game hoặc bấm `Ctrl + C` ở cửa sổ PowerShell.

---

### Cách B — Demo nhiều máy qua mạng LAN / Wi-Fi (Ấn tượng nhất cho môn Hệ thống Phân tán)

Yêu cầu các máy dùng chung 1 mạng Wi-Fi (hoặc chung hotspot điện thoại — khuyên dùng hotspot điện thoại vì Wi-Fi trường hay chặn giao tiếp giữa các máy).

1. **Trên máy Server** (mở PowerShell tại `C:\Users\ritoy\Desktop\DS`):
   ```powershell
   .\.venv\Scripts\python.exe tank_rpc\server.py --port 50051
   ```
   Terminal sẽ in ra màn hình tương tự:
   ```text
   ============================================================
     TANK SHOOT 2D - gRPC MULTIPLAYER SERVER
     Local address : localhost:50051
     LAN address   : 192.168.x.x:50051
     Tick rate     : 30 Hz | Max players: 4 | Autostart: False
   ============================================================
   ```
   Ghi lại địa chỉ **LAN address** (ví dụ `192.168.1.15:50051`).

2. **Trên các máy Client** (có thể mở thêm cả 1 client trên chính máy Server nếu muốn):
   - **Cách 1 (dùng giao diện nhập IP trực quan trước mặt giảng viên)**:
     ```powershell
     .\.venv\Scripts\python.exe tank_rpc\client.py
     ```
     Màn hình `ConnectScreen` hiện ra -> nhập `192.168.1.15:50051` vào ô **SERVER ADDRESS**, bấm `TAB` -> nhập tên người chơi (ví dụ `Hoang`, `Hieu`) -> bấm `ENTER` để vào trận.
   - **Cách 2 (kết nối thẳng bằng dòng lệnh)**:
     ```powershell
     .\.venv\Scripts\python.exe tank_rpc\client.py --host 192.168.1.15 --port 50051 --name Player2 --autoconnect
     ```

---

## 3. Kịch bản Demo từng bước trước giảng viên (3–5 phút)

Trình diễn theo đúng trình tự 6 bước sau để chứng minh trọn vẹn yêu cầu đề bài (**Single-server**, **Multi-client**, **RPC-based**, **Tank Shoot 2D: Battle to Save City Flag**):

### Bước 1: Chỉ ra kiến trúc RPC trên Terminal & HUD
- Mở [tank_rpc/tank.proto](tank_rpc/tank.proto) giới thiệu nhanh 6 RPC chính:
  - `JoinGame` / `LeaveGame` (Unary RPC)
  - `SendAction` (Unary RPC gửi thao tác lên server)
  - `StreamState` (Server-Streaming RPC đẩy `GameState` 30 Hz từ 1 server về nhiều client)
  - `GetState` (Unary snapshot) & `Ping` (đo RTT)
- Khi chạy `.\demo.ps1`, chỉ vào cửa sổ Terminal của **Server** đang log rõ từng player join từ các port/IP khác nhau, và chỉ vào khung **gRPC TELEMETRY** góc dưới bên phải mỗi cửa sổ Client (`RTT: ... ms`, `Tick: ...`, `FPS`).

### Bước 2: Chứng minh đồng bộ Multi-Client ở trạng thái `LOBBY`
- Lúc mới vào, game ở trạng thái **LOBBY** (chưa có địch nên bạn thoải mái giải thích).
- Click vào cửa sổ **Player 1**, di chuyển bằng `W/A/S/D` và bắn `SPACE` vào tường gạch -> chỉ cho giảng viên thấy **cửa sổ Player 2 lập tức cập nhật** vị trí xe tăng Player 1, đạn bay và gạch bị phá đồng bộ theo `server_tick`.
- Click sang cửa sổ **Player 2**, di chuyển tương tự -> Player 1 cũng thấy ngay.

### Bước 3: Bắt đầu trận đấu bảo vệ City Flag (Stage 1)
- Nhấn **`ENTER`** (ở bất kỳ client nào) để gửi RPC `START` chuyển sang `PLAYING`.
- Chỉ các thành phần của game tham khảo *Tank Shoot 2D: Battle to Save City Flag*:
  - **City Flag** ở giữa đáy bản đồ, có 5 ô tường gạch bảo vệ và thanh trạng thái `CITY FLAG: INTACT` ở sidebar.
  - **Xe tăng địch AI** sinh ra từ 3 điểm phía trên, tự di chuyển về phía cờ và bắn trả.
  - **Co-op**: Bắn thử qua đồng đội -> friendly-fire tắt nên đồng đội không mất máu; bắn đạn địch -> 2 viên đạn tự triệt tiêu nhau.
  - Tiêu diệt vài xe địch để cho thấy điểm số tăng ở bảng **PLAYERS** và **Power-up** rơi ra (`S` Shield, `R` Rapid Fire, `+` Heal & sửa gạch quanh cờ, `F` Freeze đóng băng địch).

### Bước 4: Demo nhanh 3 Màn chơi khác nhau (`F1`, `F2`, `F3`)
- Thay vì phải đánh hết toàn bộ 8–16 địch mới sang màn, dùng phím tắt demo trực tiếp:
  - Nhấn **`F2`** -> nhảy sang **Stage 2: River Crossing** (địa hình **sông nước** xe tăng không qua được nhưng đạn bay qua được, và **bụi cây** che phủ lên trên xe tăng).
  - Nhấn **`F3`** -> nhảy sang **Stage 3: Iron Fortress** (tường **thép** không phá được, nhiều xe tăng **Heavy 3 HP** có thanh máu trên đầu).

### Bước 5: Demo xử lý `GAME OVER` & `RESTART` qua RPC
- Để địch bắn phá tường gạch và bắn trúng **City Flag** -> tất cả các client đồng thời chuyển sang màn hình **`GAME OVER` (`CITY FLAG DESTROYED!`)** và hiện bảng tổng kết điểm.
- Nhấn **`R`** ở một client -> server reset toàn bộ bản đồ, cờ và người chơi về Stage 1, tất cả client cùng chơi lại mà không cần khởi động lại server.

### Bước 6: Demo ngắt kết nối an toàn (`LeaveGame`)
- Bấm **`ESC`** hoặc đóng cửa sổ **Player 2**.
- Chỉ vào Terminal của Server in log `- Player ... left match`, và **Player 1 vẫn chơi bình thường không bị đứng hay crash**.

---

## 4. Bảng phím điều khiển trong game

| Phím | Chức năng |
|---|---|
| `W / A / S / D` hoặc `Phím mũi tên` | Di chuyển xe tăng |
| `SPACE` | Bắn đạn (nhấn hoặc giữ) |
| `ENTER` | Bắt đầu trận (`LOBBY`) / Qua màn ngay (`STAGE_CLEAR`) |
| `F1` / `F2` / `F3` | Chuyển nhanh Stage 1 / Stage 2 / Stage 3 |
| `R` | Chơi lại từ Stage 1 (`RESTART`) |
| `M` | Tắt / Bật âm thanh SFX |
| `ESC` | Thoát client an toàn (`LeaveGame`) |

---

## 5. Xử lý nhanh nếu gặp sự cố lúc demo

- **Lỗi `Port 50051` đang bị chiếm**: Chạy sang port khác, ví dụ:
  ```powershell
  .\.venv\Scripts\python.exe run_demo.py --port 50052
  ```
- **Máy Client LAN không kết nối được tới máy Server**:
  - Kiểm tra cả 2 máy có chung Wi-Fi/hotspot không.
  - Trên máy Server, mở Windows Firewall cho TCP port `50051` (chạy PowerShell quyền Administrator):
    ```powershell
    New-NetFirewallRule -DisplayName "TankRPC 50051" -Direction Inbound -Protocol TCP -LocalPort 50051 -Action Allow
    ```
- **Màn hình laptop nhỏ, 2 cửa sổ hơi tràn cạnh phải**: Bạn có thể kéo/di chuyển từng cửa sổ tự do bằng chuột, hoặc chạy `server.py` và mở 2 `client.py` riêng với `--window-pos 0,40` và `--window-pos 500,40`.
