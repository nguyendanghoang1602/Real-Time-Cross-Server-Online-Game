import pygame
import grpc
import tank_pb2
import tank_pb2_grpc

TILE_SIZE = 40
GRID_SIZE = 15
COLORS = [(255, 200, 0), (0, 220, 100), (0, 180, 255), (255, 80, 80)]

def main():
    # Kết nối tới Server (đổi localhost thành IP máy chủ nếu chơi qua mạng LAN)
    channel = grpc.insecure_channel('localhost:50051')
    stub = tank_pb2_grpc.TankServiceStub(channel)

    res = stub.JoinGame(tank_pb2.JoinRequest(name="Player"))
    player_id = res.player_id
    print(f"Connected! My ID: {player_id}")

    pygame.init()
    screen = pygame.display.set_mode((res.map_width, res.map_height))
    pygame.display.set_caption(f"Tank Shoot 2D - ID: {player_id}")
    clock = pygame.time.Clock()

    running = True
    while running:
        clock.tick(30) # 30 FPS

        # 1. Bắt sự kiện bàn phím
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    stub.SendAction(tank_pb2.ActionRequest(player_id=player_id, action="SHOOT"))

        keys = pygame.key.get_pressed()
        if keys[pygame.K_UP] or keys[pygame.K_w]:
            stub.SendAction(tank_pb2.ActionRequest(player_id=player_id, action="UP"))
        elif keys[pygame.K_DOWN] or keys[pygame.K_s]:
            stub.SendAction(tank_pb2.ActionRequest(player_id=player_id, action="DOWN"))
        elif keys[pygame.K_LEFT] or keys[pygame.K_a]:
            stub.SendAction(tank_pb2.ActionRequest(player_id=player_id, action="LEFT"))
        elif keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            stub.SendAction(tank_pb2.ActionRequest(player_id=player_id, action="RIGHT"))

        # 2. Lấy trạng thái mới nhất từ Server qua RPC
        state = stub.GetState(tank_pb2.Empty())

        # 3. Vẽ lên màn hình
        screen.fill((20, 20, 20)) # Nền đen

        # Vẽ bản đồ
        for idx, char in enumerate(state.map_grid):
            gx = idx % GRID_SIZE
            gy = idx // GRID_SIZE
            rect = pygame.Rect(gx * TILE_SIZE, gy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            if char == '1':   # Tường gạch (Cam đất)
                pygame.draw.rect(screen, (180, 80, 40), rect)
                pygame.draw.rect(screen, (100, 40, 20), rect, 2)
            elif char == '2': # Tường thép (Xám trắng)
                pygame.draw.rect(screen, (180, 180, 190), rect)
            elif char == '9': # Cờ căn cứ (Đỏ rực)
                pygame.draw.rect(screen, (220, 20, 60), rect)

        # Vẽ xe tăng và nòng súng
        for t in state.tanks:
            color = COLORS[t.color_id % len(COLORS)]
            pygame.draw.rect(screen, color, (t.x, t.y, 36, 36))
            # Vẽ nòng súng để biết hướng
            cx, cy = t.x + 18, t.y + 18
            if t.direction == "UP": end = (cx, t.y - 6)
            elif t.direction == "DOWN": end = (cx, t.y + 42)
            elif t.direction == "LEFT": end = (t.x - 6, cy)
            else: end = (t.x + 42, cy)
            pygame.draw.line(screen, (255, 255, 255), (cx, cy), end, 4)

        # Vẽ đạn
        for b in state.bullets:
            pygame.draw.circle(screen, (255, 255, 255), (int(b.x), int(b.y)), 4)

        if state.game_over:
            font = pygame.font.SysFont(None, 64)
            img = font.render("GAME OVER!", True, (255, 50, 50))
            screen.blit(img, (160, 260))

        pygame.display.flip()

    pygame.quit()

if __name__ == '__main__':
    main()