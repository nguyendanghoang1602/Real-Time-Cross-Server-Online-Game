"""Pygame 2D renderer, Connect screen, and HUD for Tank Shoot 2D."""

from __future__ import annotations

import math
import time
from typing import Optional

import pygame

from maps import (
    GRID_SIZE,
    STAGES,
    TILE_BRICK,
    TILE_BUSH,
    TILE_FLAG,
    TILE_FLAG_DEAD,
    TILE_SIZE,
    TILE_STEEL,
    TILE_WATER,
)

PLAYFIELD_SIZE = GRID_SIZE * TILE_SIZE  # 600
SIDEBAR_WIDTH = 260
WINDOW_WIDTH = PLAYFIELD_SIZE + SIDEBAR_WIDTH  # 860
WINDOW_HEIGHT = PLAYFIELD_SIZE  # 600

PLAYER_COLORS = [
    (245, 196, 48),   # Gold
    (52, 211, 153),   # Emerald
    (56, 189, 248),   # Sky Blue
    (244, 114, 182),  # Pink
]

ENEMY_COLORS = {
    "basic": (175, 182, 194),
    "fast": (249, 115, 22),
    "heavy": (220, 38, 38),
}

POWERUP_STYLES = {
    "SHIELD": ((56, 189, 248), "S"),
    "RAPID": ((251, 146, 60), "R"),
    "HEAL": ((74, 222, 128), "+"),
    "FREEZE": ((147, 197, 253), "F"),
}


class ConnectScreen:
    """Clean tactical lobby/connection screen before entering the match."""

    def __init__(self, screen: pygame.Surface, default_host: str, default_port: int, default_name: str) -> None:
        self.screen = screen
        self.server_text = f"{default_host}:{default_port}"
        self.name_text = default_name or "Player1"
        self.active_field = "name" if default_name == "" else "server"
        self.error_message = ""
        self.font_title = pygame.font.SysFont("consolas", 32, bold=True)
        self.font_sub = pygame.font.SysFont("consolas", 16)
        self.font_label = pygame.font.SysFont("consolas", 15, bold=True)
        self.font_input = pygame.font.SysFont("consolas", 18)

    def run(self) -> Optional[tuple[str, int, str]]:
        clock = pygame.time.Clock()
        server_rect = pygame.Rect(230, 220, 400, 42)
        name_rect = pygame.Rect(230, 305, 400, 42)
        btn_rect = pygame.Rect(310, 385, 240, 48)

        while True:
            clock.tick(30)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return None
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if server_rect.collidepoint(event.pos):
                        self.active_field = "server"
                    elif name_rect.collidepoint(event.pos):
                        self.active_field = "name"
                    elif btn_rect.collidepoint(event.pos):
                        parsed = self._parse_inputs()
                        if parsed is not None:
                            return parsed
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return None
                    if event.key == pygame.K_TAB:
                        self.active_field = "name" if self.active_field == "server" else "server"
                    elif event.key == pygame.K_RETURN:
                        parsed = self._parse_inputs()
                        if parsed is not None:
                            return parsed
                    elif event.key == pygame.K_BACKSPACE:
                        if self.active_field == "server":
                            self.server_text = self.server_text[:-1]
                        else:
                            self.name_text = self.name_text[:-1]
                    elif event.unicode and event.unicode.isprintable():
                        if self.active_field == "server" and len(self.server_text) < 40:
                            self.server_text += event.unicode
                        elif self.active_field == "name" and len(self.name_text) < 16:
                            self.name_text += event.unicode

            self._draw(server_rect, name_rect, btn_rect)
            pygame.display.flip()

    def _parse_inputs(self) -> Optional[tuple[str, int, str]]:
        raw = self.server_text.strip()
        if ":" in raw:
            host, port_str = raw.rsplit(":", 1)
        else:
            host, port_str = raw, "50051"
        host = host.strip() or "localhost"
        try:
            port = int(port_str.strip())
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            self.error_message = "Invalid port number (must be 1..65535)."
            return None
        name = self.name_text.strip() or "Player"
        return host, port, name

    def _draw(self, server_rect: pygame.Rect, name_rect: pygame.Rect, btn_rect: pygame.Rect) -> None:
        self.screen.fill((14, 18, 28))
        card = pygame.Rect(160, 80, 540, 440)
        pygame.draw.rect(self.screen, (24, 30, 46), card, border_radius=12)
        pygame.draw.rect(self.screen, (70, 92, 130), card, width=2, border_radius=12)

        title = self.font_title.render("TANK SHOOT 2D", True, (245, 196, 48))
        sub = self.font_sub.render("Battle to Save City Flag  |  gRPC Multiplayer", True, (170, 185, 210))
        self.screen.blit(title, title.get_rect(center=(WINDOW_WIDTH // 2, 130)))
        self.screen.blit(sub, sub.get_rect(center=(WINDOW_WIDTH // 2, 162)))

        lbl1 = self.font_label.render("SERVER ADDRESS (host:port)", True, (180, 195, 220))
        self.screen.blit(lbl1, (server_rect.x, server_rect.y - 22))
        self._draw_input(server_rect, self.server_text, self.active_field == "server")

        lbl2 = self.font_label.render("PLAYER CALLSIGN", True, (180, 195, 220))
        self.screen.blit(lbl2, (name_rect.x, name_rect.y - 22))
        self._draw_input(name_rect, self.name_text, self.active_field == "name")

        pygame.draw.rect(self.screen, (230, 168, 30), btn_rect, border_radius=8)
        btn_txt = self.font_label.render("JOIN BATTLE (ENTER)", True, (18, 22, 30))
        self.screen.blit(btn_txt, btn_txt.get_rect(center=btn_rect.center))

        hint = self.font_sub.render("TAB: switch field  |  ESC: quit", True, (130, 145, 170))
        self.screen.blit(hint, hint.get_rect(center=(WINDOW_WIDTH // 2, 465)))

        if self.error_message:
            err = self.font_sub.render(self.error_message, True, (248, 113, 113))
            self.screen.blit(err, err.get_rect(center=(WINDOW_WIDTH // 2, 498)))

    def _draw_input(self, rect: pygame.Rect, text: str, focused: bool) -> None:
        bg = (16, 22, 34)
        border = (245, 196, 48) if focused else (70, 86, 115)
        pygame.draw.rect(self.screen, bg, rect, border_radius=6)
        pygame.draw.rect(self.screen, border, rect, width=2, border_radius=6)
        cursor = "_" if focused and int(time.monotonic() * 2) % 2 == 0 else ""
        surf = self.font_input.render(text + cursor, True, (240, 245, 255))
        self.screen.blit(surf, (rect.x + 12, rect.y + 10))


class GameRenderer:
    """Renders the 15x15 battlefield, entities, overlays, and live gRPC telemetry HUD."""

    def __init__(self, screen: pygame.Surface, server_label: str) -> None:
        self.screen = screen
        self.server_label = server_label
        self.font_h1 = pygame.font.SysFont("consolas", 20, bold=True)
        self.font_h2 = pygame.font.SysFont("consolas", 15, bold=True)
        self.font_sm = pygame.font.SysFont("consolas", 13)
        self.font_xs = pygame.font.SysFont("consolas", 11)
        self.font_big = pygame.font.SysFont("consolas", 36, bold=True)

    def render(
        self,
        state,
        my_player_id: str,
        rtt_ms: float,
        fps: float,
        muted: bool,
    ) -> None:
        now = time.monotonic()
        self.screen.fill((16, 20, 28))

        if state is None:
            msg = self.font_h1.render("Connecting to gRPC game stream...", True, (220, 230, 245))
            self.screen.blit(msg, msg.get_rect(center=(WINDOW_WIDTH // 2, WINDOW_HEIGHT // 2)))
            pygame.display.flip()
            return

        self._draw_grid_bg()
        bush_cells: list[tuple[int, int]] = []
        self._draw_map_base(state.map_grid, now, bush_cells)
        self._draw_powerups(state.powerups, now)
        self._draw_tanks(state.tanks, my_player_id, now)
        self._draw_bullets(state.bullets)
        self._draw_bushes(bush_cells)
        self._draw_explosions(state.explosions)

        if state.freeze_timer > 0:
            pygame.draw.rect(self.screen, (125, 211, 252), (0, 0, PLAYFIELD_SIZE, PLAYFIELD_SIZE), width=4)

        self._draw_overlays(state, now)
        self._draw_sidebar(state, my_player_id, rtt_ms, fps, muted)
        pygame.display.flip()

    def _draw_grid_bg(self) -> None:
        pygame.draw.rect(self.screen, (18, 22, 30), (0, 0, PLAYFIELD_SIZE, PLAYFIELD_SIZE))
        for i in range(1, GRID_SIZE):
            pos = i * TILE_SIZE
            pygame.draw.line(self.screen, (26, 32, 44), (pos, 0), (pos, PLAYFIELD_SIZE), 1)
            pygame.draw.line(self.screen, (26, 32, 44), (0, pos), (PLAYFIELD_SIZE, pos), 1)

    def _draw_map_base(self, map_grid: str, now: float, bush_cells: list[tuple[int, int]]) -> None:
        for idx, ch in enumerate(map_grid):
            gx = idx % GRID_SIZE
            gy = idx // GRID_SIZE
            x = gx * TILE_SIZE
            y = gy * TILE_SIZE
            rect = pygame.Rect(x, y, TILE_SIZE, TILE_SIZE)
            tile = int(ch) if ch.isdigit() else 0

            if tile == TILE_BRICK:
                pygame.draw.rect(self.screen, (176, 76, 44), rect)
                pygame.draw.line(self.screen, (95, 38, 20), (x, y + 13), (x + TILE_SIZE, y + 13), 2)
                pygame.draw.line(self.screen, (95, 38, 20), (x, y + 27), (x + TILE_SIZE, y + 27), 2)
                pygame.draw.line(self.screen, (95, 38, 20), (x + 20, y), (x + 20, y + 13), 2)
                pygame.draw.line(self.screen, (95, 38, 20), (x + 10, y + 13), (x + 10, y + 27), 2)
                pygame.draw.line(self.screen, (95, 38, 20), (x + 28, y + 27), (x + 28, y + TILE_SIZE), 2)
                pygame.draw.rect(self.screen, (110, 46, 26), rect, 1)
            elif tile == TILE_STEEL:
                pygame.draw.rect(self.screen, (148, 163, 184), rect)
                inner = rect.inflate(-10, -10)
                pygame.draw.rect(self.screen, (203, 213, 225), inner)
                pygame.draw.rect(self.screen, (71, 85, 105), rect, 2)
                for rx, ry in ((x + 5, y + 5), (x + 34, y + 5), (x + 5, y + 34), (x + 34, y + 34)):
                    pygame.draw.circle(self.screen, (71, 85, 105), (rx, ry), 2)
            elif tile == TILE_WATER:
                pygame.draw.rect(self.screen, (28, 78, 148), rect)
                wave_shift = int(math.sin(now * 3.5 + gx + gy) * 3)
                pygame.draw.line(
                    self.screen, (96, 165, 250), (x + 6, y + 14 + wave_shift), (x + 20, y + 14 + wave_shift), 2
                )
                pygame.draw.line(
                    self.screen, (96, 165, 250), (x + 18, y + 28 - wave_shift), (x + 34, y + 28 - wave_shift), 2
                )
            elif tile == TILE_FLAG:
                pygame.draw.rect(self.screen, (45, 30, 28), rect)
                pygame.draw.rect(self.screen, (245, 158, 11), rect, 2)
                # Pole + Flag banner + Star emblem
                pygame.draw.line(self.screen, (226, 232, 240), (x + 11, y + 6), (x + 11, y + 34), 3)
                banner = [(x + 13, y + 7), (x + 33, y + 14), (x + 13, y + 22)]
                pygame.draw.polygon(self.screen, (220, 38, 38), banner)
                pygame.draw.circle(self.screen, (250, 204, 21), (x + 20, y + 14), 3)
                pygame.draw.rect(self.screen, (245, 196, 48), (x + 7, y + 32, 10, 4))
            elif tile == TILE_FLAG_DEAD:
                pygame.draw.rect(self.screen, (42, 42, 48), rect)
                pygame.draw.line(self.screen, (100, 100, 110), (x + 8, y + 32), (x + 30, y + 16), 3)
                pygame.draw.line(self.screen, (185, 28, 28), (x + 9, y + 9), (x + 31, y + 31), 3)
                pygame.draw.line(self.screen, (185, 28, 28), (x + 31, y + 9), (x + 9, y + 31), 3)
            elif tile == TILE_BUSH:
                bush_cells.append((x, y))

    def _draw_bushes(self, bush_cells: list[tuple[int, int]]) -> None:
        if not bush_cells:
            return
        bush_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(bush_surf, (22, 101, 52, 175), (2, 2, TILE_SIZE - 4, TILE_SIZE - 4), border_radius=6)
        for cx, cy, r in ((12, 14, 7), (26, 12, 8), (18, 26, 8), (30, 26, 6)):
            pygame.draw.circle(bush_surf, (34, 197, 94, 185), (cx, cy), r)
        for x, y in bush_cells:
            self.screen.blit(bush_surf, (x, y))

    def _draw_powerups(self, powerups, now: float) -> None:
        pulse = 1.0 + 0.12 * math.sin(now * 6.0)
        for pu in powerups:
            color, letter = POWERUP_STYLES.get(pu.kind, ((255, 255, 255), "?"))
            cx = int(pu.x + 14)
            cy = int(pu.y + 14)
            radius = int(13 * pulse)
            pygame.draw.circle(self.screen, (20, 25, 36), (cx, cy), radius + 2)
            pygame.draw.circle(self.screen, color, (cx, cy), radius, 3)
            txt = self.font_h2.render(letter, True, color)
            self.screen.blit(txt, txt.get_rect(center=(cx, cy)))

    def _draw_tanks(self, tanks, my_player_id: str, now: float) -> None:
        size = 32
        for t in tanks:
            if not t.alive:
                continue
            if t.is_enemy:
                body_color = ENEMY_COLORS.get(t.tank_type, (180, 180, 190))
            else:
                body_color = PLAYER_COLORS[t.color_id % len(PLAYER_COLORS)]

            x, y = int(t.x), int(t.y)
            dark = tuple(max(0, int(c * 0.55)) for c in body_color)
            light = tuple(min(255, int(c * 1.15)) for c in body_color)

            # Treads
            if t.direction in ("UP", "DOWN"):
                pygame.draw.rect(self.screen, dark, (x, y + 1, 6, size - 2), border_radius=2)
                pygame.draw.rect(self.screen, dark, (x + size - 6, y + 1, 6, size - 2), border_radius=2)
                pygame.draw.rect(self.screen, body_color, (x + 5, y + 3, size - 10, size - 6), border_radius=4)
            else:
                pygame.draw.rect(self.screen, dark, (x + 1, y, size - 2, 6), border_radius=2)
                pygame.draw.rect(self.screen, dark, (x + 1, y + size - 6, size - 2, 6), border_radius=2)
                pygame.draw.rect(self.screen, body_color, (x + 3, y + 5, size - 6, size - 10), border_radius=4)

            # Turret + Barrel
            cx, cy = x + size // 2, y + size // 2
            pygame.draw.circle(self.screen, light, (cx, cy), 8)
            pygame.draw.circle(self.screen, dark, (cx, cy), 8, 2)

            if t.direction == "UP":
                end = (cx, y - 6)
            elif t.direction == "DOWN":
                end = (cx, y + size + 6)
            elif t.direction == "LEFT":
                end = (x - 6, cy)
            else:
                end = (x + size + 6, cy)
            pygame.draw.line(self.screen, (240, 244, 248), (cx, cy), end, 4)

            if t.rapid_fire:
                pygame.draw.circle(self.screen, (251, 146, 60), (cx, cy), 3)

            if t.shield_active:
                ring_r = 21 + int(2 * math.sin(now * 10))
                pygame.draw.circle(self.screen, (56, 189, 248), (cx, cy), ring_r, 2)

            # Health bar if multi-HP or damaged
            if t.max_hp > 1 and t.hp < t.max_hp or (t.is_enemy and t.tank_type == "heavy"):
                ratio = max(0.0, min(1.0, t.hp / max(1, t.max_hp)))
                pygame.draw.rect(self.screen, (30, 30, 36), (x, y - 7, size, 4))
                hp_col = (74, 222, 128) if ratio > 0.5 else (250, 204, 21) if ratio > 0.25 else (248, 113, 113)
                pygame.draw.rect(self.screen, hp_col, (x, y - 7, int(size * ratio), 4))

            if not t.is_enemy:
                label = f"YOU" if t.id == my_player_id else t.name[:8]
                lbl_col = (250, 204, 21) if t.id == my_player_id else (226, 232, 240)
                tag = self.font_xs.render(label, True, lbl_col)
                self.screen.blit(tag, tag.get_rect(center=(cx, y - 12 if t.hp < t.max_hp else y - 9)))

    def _draw_bullets(self, bullets) -> None:
        for b in bullets:
            bx, by = int(b.x), int(b.y)
            outer = (248, 113, 113) if b.from_enemy else (250, 204, 21)
            pygame.draw.circle(self.screen, outer, (bx, by), 5)
            pygame.draw.circle(self.screen, (255, 255, 255), (bx, by), 2)

    def _draw_explosions(self, explosions) -> None:
        for exp in explosions:
            cx, cy = int(exp.x), int(exp.y)
            if exp.kind == "flag":
                r = int(12 + exp.age * 55)
                pygame.draw.circle(self.screen, (239, 68, 68), (cx, cy), r, 4)
                pygame.draw.circle(self.screen, (250, 204, 21), (cx, cy), max(4, r // 2))
            elif exp.kind == "tank":
                r = int(8 + exp.age * 45)
                pygame.draw.circle(self.screen, (249, 115, 22), (cx, cy), r, 3)
                pygame.draw.circle(self.screen, (254, 240, 138), (cx, cy), max(3, r // 2))
            elif exp.kind == "brick":
                r = int(6 + exp.age * 28)
                pygame.draw.circle(self.screen, (234, 88, 12), (cx, cy), r, 2)
            else:
                r = int(4 + exp.age * 22)
                pygame.draw.circle(self.screen, (226, 232, 240), (cx, cy), r, 2)

    def _draw_overlays(self, state, now: float) -> None:
        if state.phase == "LOBBY":
            banner = pygame.Surface((PLAYFIELD_SIZE - 24, 44), pygame.SRCALPHA)
            banner.fill((15, 23, 42, 220))
            self.screen.blit(banner, (12, 10))
            pygame.draw.rect(self.screen, (245, 196, 48), (12, 10, PLAYFIELD_SIZE - 24, 44), 2, border_radius=6)
            txt = self.font_h2.render("LOBBY: Press ENTER to Start  |  F1/F2/F3 Pick Stage", True, (245, 196, 48))
            self.screen.blit(txt, txt.get_rect(center=(PLAYFIELD_SIZE // 2, 32)))
            return

        if state.phase not in {"STAGE_CLEAR", "GAME_OVER", "VICTORY"}:
            return

        box = pygame.Rect(80, 160, 440, 270)
        overlay = pygame.Surface((box.width, box.height), pygame.SRCALPHA)
        overlay.fill((15, 23, 42, 235))
        self.screen.blit(overlay, box.topleft)

        if state.phase == "STAGE_CLEAR":
            border = (74, 222, 128)
            heading = f"STAGE {state.stage} CLEAR!"
            prompt = f"Next stage in {max(0.0, state.stage_timer):.1f}s (or press ENTER)"
        elif state.phase == "VICTORY":
            border = (245, 196, 48)
            heading = "VICTORY!"
            prompt = "Press R to Play Again  |  F1-F3 Jump Stage"
        else:
            border = (248, 113, 113)
            heading = "GAME OVER"
            prompt = "Press R to Restart  |  ESC to Quit"

        pygame.draw.rect(self.screen, border, box, 3, border_radius=10)
        h_surf = self.font_big.render(heading, True, border)
        self.screen.blit(h_surf, h_surf.get_rect(center=(box.centerx, box.y + 46)))

        sub_surf = self.font_sm.render(state.status_message[:46], True, (226, 232, 240))
        self.screen.blit(sub_surf, sub_surf.get_rect(center=(box.centerx, box.y + 84)))

        players = [t for t in state.tanks if not t.is_enemy]
        players.sort(key=lambda t: t.score, reverse=True)
        y_row = box.y + 118
        for p in players[:4]:
            col = PLAYER_COLORS[p.color_id % len(PLAYER_COLORS)]
            line = self.font_h2.render(f"{p.name:<12}  {p.score:>5} pts", True, col)
            self.screen.blit(line, line.get_rect(center=(box.centerx, y_row)))
            y_row += 26

        p_surf = self.font_sm.render(prompt, True, (203, 213, 225))
        self.screen.blit(p_surf, p_surf.get_rect(center=(box.centerx, box.bottom - 28)))

    def _draw_sidebar(self, state, my_player_id: str, rtt_ms: float, fps: float, muted: bool) -> None:
        x0 = PLAYFIELD_SIZE
        pygame.draw.rect(self.screen, (22, 28, 40), (x0, 0, SIDEBAR_WIDTH, WINDOW_HEIGHT))
        pygame.draw.line(self.screen, (60, 75, 102), (x0, 0), (x0, WINDOW_HEIGHT), 2)

        y = 12
        title = self.font_h1.render("TANK SHOOT 2D", True, (245, 196, 48))
        self.screen.blit(title, (x0 + 14, y))
        y += 26

        stage_idx = max(0, min(len(STAGES) - 1, state.stage - 1))
        stage_name = STAGES[stage_idx]["name"]
        st_lbl = self.font_sm.render(f"Stage {state.stage}/{state.total_stages}: {stage_name}", True, (186, 200, 222))
        self.screen.blit(st_lbl, (x0 + 14, y))
        y += 22

        # Flag status pill
        flag_col = (34, 197, 94) if state.flag_alive else (239, 68, 68)
        flag_txt = "CITY FLAG: INTACT" if state.flag_alive else "CITY FLAG: DESTROYED"
        pygame.draw.rect(self.screen, (15, 20, 30), (x0 + 14, y, SIDEBAR_WIDTH - 28, 24), border_radius=5)
        pygame.draw.rect(self.screen, flag_col, (x0 + 14, y, SIDEBAR_WIDTH - 28, 24), 1, border_radius=5)
        f_surf = self.font_xs.render(flag_txt, True, flag_col)
        self.screen.blit(f_surf, f_surf.get_rect(center=(x0 + SIDEBAR_WIDTH // 2, y + 12)))
        y += 32

        # Enemies remaining
        en_lbl = self.font_h2.render(f"ENEMIES LEFT: {state.enemies_remaining}", True, (226, 232, 240))
        self.screen.blit(en_lbl, (x0 + 14, y))
        y += 20
        for i in range(min(16, state.enemies_remaining)):
            ix = x0 + 16 + (i % 8) * 28
            iy = y + (i // 8) * 16
            pygame.draw.rect(self.screen, (220, 80, 60), (ix, iy, 18, 11), border_radius=2)
            pygame.draw.rect(self.screen, (250, 204, 21), (ix + 6, iy + 8, 6, 4))
        y += 38

        # Players scoreboard
        pl_hdr = self.font_h2.render("PLAYERS", True, (245, 196, 48))
        self.screen.blit(pl_hdr, (x0 + 14, y))
        y += 20

        players = [t for t in state.tanks if not t.is_enemy]
        for p in players[:4]:
            col = PLAYER_COLORS[p.color_id % len(PLAYER_COLORS)]
            card = pygame.Rect(x0 + 12, y, SIDEBAR_WIDTH - 24, 42)
            pygame.draw.rect(self.screen, (16, 21, 32), card, border_radius=5)
            border_c = col if p.id == my_player_id else (50, 64, 88)
            pygame.draw.rect(self.screen, border_c, card, 1, border_radius=5)

            pygame.draw.rect(self.screen, col, (card.x + 6, card.y + 7, 10, 10), border_radius=2)
            me_tag = " (YOU)" if p.id == my_player_id else ""
            name_s = self.font_xs.render(f"{p.name[:9]}{me_tag}", True, (240, 245, 255))
            self.screen.blit(name_s, (card.x + 21, card.y + 5))

            score_s = self.font_xs.render(f"{p.score} pts", True, (250, 204, 21))
            self.screen.blit(score_s, (card.right - score_s.get_width() - 8, card.y + 5))

            if p.alive:
                hp_text = f"HP:{p.hp}/{p.max_hp}  Lives:{p.lives}"
            elif p.lives > 0:
                hp_text = f"Respawn {p.respawn_timer:.1f}s (L:{p.lives})"
            else:
                hp_text = "OUT OF LIVES"
            st_s = self.font_xs.render(hp_text, True, (160, 175, 200))
            self.screen.blit(st_s, (card.x + 8, card.y + 23))
            y += 46

        # Live gRPC Telemetry card
        y = max(y + 4, 392)
        tel = pygame.Rect(x0 + 12, y, SIDEBAR_WIDTH - 24, 96)
        pygame.draw.rect(self.screen, (15, 20, 30), tel, border_radius=6)
        pygame.draw.rect(self.screen, (56, 189, 248), tel, 1, border_radius=6)

        lines = [
            ("gRPC TELEMETRY", (56, 189, 248), self.font_xs),
            (f"RPC: StreamState + SendAction", (203, 213, 225), self.font_xs),
            (f"Host: {self.server_label[:24]}", (203, 213, 225), self.font_xs),
            (f"RTT: {rtt_ms:.1f} ms | Tick: {state.server_tick}", (74, 222, 128), self.font_xs),
            (f"FPS: {fps:.0f} | SFX: {'MUTED' if muted else 'ON'}", (180, 195, 215), self.font_xs),
        ]
        ly = tel.y + 7
        for text, col, fnt in lines:
            surf = fnt.render(text, True, col)
            self.screen.blit(surf, (tel.x + 8, ly))
            ly += 17

        # Controls footer
        ctrl_y = 496
        controls = [
            "WASD / Arrows : Move",
            "SPACE : Fire   M : Mute",
            "ENTER : Start / Next",
            "R : Restart  F1-F3 : Stage",
        ]
        for line in controls:
            cs = self.font_xs.render(line, True, (135, 150, 175))
            self.screen.blit(cs, (x0 + 14, ctrl_y))
            ctrl_y += 15
