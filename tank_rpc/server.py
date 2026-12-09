import time
import threading
import uuid
from concurrent import futures
import grpc
import tank_pb2
import tank_pb2_grpc

# Kích thước lưới 15x15 ô (mỗi ô 40x40 pixel -> cửa sổ 600x600)
GRID_SIZE = 15
TILE_SIZE = 40

# 0: Trống, 1: Tường gạch (vỡ được), 2: Tường thép, 9: Cờ (Base)
INITIAL_MAP = [
    [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],
    [0,1,1,0,2,2,0,0,0,2,2,0,1,1,0],
    [0,1,1,0,0,0,0,1,0,0,0,0,1,1,0],
    [0,0,0,0,1,1,0,1,0,1,1,0,0,0,0],
    [0,2,0,0,1,1,0,0,0,1,1,0,0,2,0],
    [0,0,0,0,0,0,0,2,0,0,0,0,0,0,0],
    [1,1,0,2,0,1,1,1,1,1,0,2,0,1,1],
    [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],
    [0,1,1,0,2,0,0,0,0,0,2,0,1,1,0],
    [0,1,1,0,2,0,1,1,1,0,2,0,1,1,0],
    [0,0,0,0,0,0,1,9,1,0,0,0,0,0,0], # Hàng có cờ (9) được bọc gạch (1)
    [0,0,0,0,0,0,1,1,1,0,0,0,0,0,0],
    [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],
    [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],
    [0,0,0,0,0,0,0,0,0,0,0,0,0,0,0],
]

class TankGameServicer(tank_pb2_grpc.TankServiceServicer):
    def __init__(self):
        self.tanks = {}     # {player_id: dict}
        self.bullets = []   # list of dicts
        self.grid = [row[:] for row in INITIAL_MAP]
        self.game_over = False
        self.lock = threading.Lock()
        
        # Chạy vòng lặp vật lý của game ở luồng nền (30 FPS)
        threading.Thread(target=self.game_loop, daemon=True).start()

    def JoinGame(self, request, context):
        with self.lock:
            pid = str(uuid.uuid4())[:8]
            # Vị trí xuất phát mặc định (góc trên trái hoặc phải tùy số người)
            spawn_x = 40.0 if len(self.tanks) % 2 == 0 else (GRID_SIZE - 2) * TILE_SIZE
            self.tanks[pid] = {
                "id": pid,
                "x": spawn_x,
                "y": 40.0,
                "direction": "DOWN",
                "hp": 3,
                "color_id": len(self.tanks) % 4
            }
            print(f"[SERVER] Player {request.name} ({pid}) joined!")
            return tank_pb2.JoinResponse(
                player_id=pid, 
                map_width=GRID_SIZE * TILE_SIZE, 
                map_height=GRID_SIZE * TILE_SIZE
            )

    def SendAction(self, request, context):
        with self.lock:
            if self.game_over or request.player_id not in self.tanks:
                return tank_pb2.ActionResponse(success=False)
            
            tank = self.tanks[request.player_id]
            if tank["hp"] <= 0:
                return tank_pb2.ActionResponse(success=False)

            act = request.action
            speed = 5.0
            if act in ["UP", "DOWN", "LEFT", "RIGHT"]:
                tank["direction"] = act
                nx, ny = tank["x"], tank["y"]
                if act == "UP": ny -= speed
                elif act == "DOWN": ny += speed
                elif act == "LEFT": nx -= speed
                elif act == "RIGHT": nx += speed
                
                # Kiểm tra biên màn hình (bạn có thể bổ sung check đụng tường tại đây)
                if 0 <= nx <= (GRID_SIZE - 1) * TILE_SIZE and 0 <= ny <= (GRID_SIZE - 1) * TILE_SIZE:
                    if not self.check_wall_collision(nx, ny, size=32):
                        tank["x"], tank["y"] = nx, ny

            elif act == "SHOOT":
                # Tạo đạn từ tâm xe tăng
                self.bullets.append({
                    "owner": request.player_id,
                    "x": tank["x"] + 16,
                    "y": tank["y"] + 16,
                    "direction": tank["direction"]
                })
            return tank_pb2.ActionResponse(success=True)

    def check_wall_collision(self, x, y, size):
        # Kiểm tra 4 góc của vật thể xem có đè lên ô != 0 không
        corners = [(x, y), (x + size, y), (x, y + size), (x + size, y + size)]
        for cx, cy in corners:
            gx, gy = int(cx // TILE_SIZE), int(cy // TILE_SIZE)
            if 0 <= gx < GRID_SIZE and 0 <= gy < GRID_SIZE:
                if self.grid[gy][gx] != 0:
                    return True
        return False

    def game_loop(self):
        bullet_speed = 10.0
        while True:
            time.sleep(1 / 30.0)
            with self.lock:
                active_bullets = []
                for b in self.bullets:
                    if b["direction"] == "UP": b["y"] -= bullet_speed
                    elif b["direction"] == "DOWN": b["y"] += bullet_speed
                    elif b["direction"] == "LEFT": b["x"] -= bullet_speed
                    elif b["direction"] == "RIGHT": b["x"] += bullet_speed

                    gx, gy = int(b["x"] // TILE_SIZE), int(b["y"] // TILE_SIZE)
                    # Ra ngoài map
                    if not (0 <= gx < GRID_SIZE and 0 <= gy < GRID_SIZE):
                        continue
                    
                    tile = self.grid[gy][gx]
                    if tile == 1: # Trúng tường gạch -> phá gạch, mất đạn
                        self.grid[gy][gx] = 0
                        continue
                    elif tile == 2: # Trúng tường thép -> mất đạn
                        continue
                    elif tile == 9: # Trúng cờ -> Game Over
                        self.grid[gy][gx] = 0
                        self.game_over = True
                        continue

                    # Check trúng xe tăng khác
                    hit_tank = False
                    for pid, t in self.tanks.items():
                        if pid != b["owner"] and t["hp"] > 0:
                            if t["x"] <= b["x"] <= t["x"] + 36 and t["y"] <= b["y"] <= t["y"] + 36:
                                t["hp"] -= 1
                                hit_tank = True
                                break
                    if not hit_tank:
                        active_bullets.append(b)
                self.bullets = active_bullets

    def GetState(self, request, context):
        with self.lock:
            tanks_pb = [
                tank_pb2.Tank(id=t["id"], x=t["x"], y=t["y"], direction=t["direction"], hp=t["hp"], color_id=t["color_id"])
                for t in self.tanks.values() if t["hp"] > 0
            ]
            bullets_pb = [
                tank_pb2.Bullet(x=b["x"], y=b["y"], direction=b["direction"])
                for b in self.bullets
            ]
            flat_map = "".join(str(cell) for row in self.grid for cell in row)
            return tank_pb2.GameState(
                tanks=tanks_pb,
                bullets=bullets_pb,
                map_grid=flat_map,
                game_over=self.game_over
            )

def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    tank_pb2_grpc.add_TankServiceServicer_to_server(TankGameServicer(), server)
    server.add_insecure_port('[::]:50051')
    server.start()
    print("Tank RPC Server is running on port 50051...")
    server.wait_for_termination()

if __name__ == '__main__':
    serve()