"""Server-authoritative game engine for Tank Shoot 2D."""

from __future__ import annotations

import random
import time
import uuid
from typing import Optional

import tank_pb2
from maps import (
    ENEMY_SPAWNS,
    FLAG_POS,
    FORTRESS_TILES,
    GRID_SIZE,
    MAP_HEIGHT,
    MAP_WIDTH,
    PLAYER_SPAWNS,
    SOLID_TILES,
    STAGES,
    TILE_BRICK,
    TILE_BUSH,
    TILE_EMPTY,
    TILE_FLAG,
    TILE_FLAG_DEAD,
    TILE_STEEL,
    TILE_SIZE,
    get_stage,
)

TANK_SIZE = 32
HALF_TANK = TANK_SIZE / 2.0
BULLET_RADIUS = 4
TICK_RATE = 30
MAX_PLAYERS = 4

DIR_VECTORS = {
    "UP": (0.0, -1.0),
    "DOWN": (0.0, 1.0),
    "LEFT": (-1.0, 0.0),
    "RIGHT": (1.0, 0.0),
}
DIRECTIONS = ("UP", "DOWN", "LEFT", "RIGHT")

ENEMY_STATS = {
    "basic": {"hp": 1, "speed": 2.2, "bullet_speed": 7.5, "fire_interval": 2.0, "score": 100},
    "fast": {"hp": 1, "speed": 3.4, "bullet_speed": 8.5, "fire_interval": 1.4, "score": 200},
    "heavy": {"hp": 3, "speed": 1.6, "bullet_speed": 7.5, "fire_interval": 1.7, "score": 300},
}

POWERUP_KINDS = ("SHIELD", "RAPID", "HEAL", "FREEZE")


def _tile_to_tank_xy(col: int, row: int) -> tuple[float, float]:
    offset = (TILE_SIZE - TANK_SIZE) / 2.0
    return float(col * TILE_SIZE + offset), float(row * TILE_SIZE + offset)


class TankGameEngine:
    """Pure Python deterministic/authoritative engine for multi-client Tank Shoot 2D."""

    def __init__(self, autostart: bool = False, rng: Optional[random.Random] = None) -> None:
        self.autostart = autostart
        self.rng = rng or random.Random()

        self.phase: str = "PLAYING" if autostart else "LOBBY"
        self.stage: int = 1
        self.stage_name: str = ""
        self.grid: list[list[int]] = []
        self.flag_alive: bool = True

        self.players: dict[str, dict] = {}
        self.enemies: dict[str, dict] = {}
        self.enemy_queue: list[str] = []
        self.enemy_spawn_cooldown: float = 1.0

        self.bullets: list[dict] = []
        self.powerups: list[dict] = []
        self.explosions: list[dict] = []

        self.freeze_timer: float = 0.0
        self.stage_timer: float = 0.0
        self.server_tick: int = 0
        self.kills_since_powerup: int = 0
        self.status_message: str = (
            "Stage 1: City Outskirts — Defend the City Flag!"
            if autostart
            else "Lobby ready — Press ENTER to start Stage 1!"
        )

        self.load_stage(1, reset_players=False)

    @property
    def max_active_enemies(self) -> int:
        return min(6, 3 + max(1, len(self.players)))

    def load_stage(self, stage_num: int, reset_players: bool = False) -> None:
        stage_data = get_stage(stage_num)
        self.stage = stage_data["stage"]
        self.stage_name = stage_data["name"]
        self.grid = stage_data["grid"]
        self.enemy_queue = stage_data["enemy_queue"]
        self.flag_alive = True

        self.enemies.clear()
        self.bullets.clear()
        self.powerups.clear()
        self.explosions.clear()
        self.freeze_timer = 0.0
        self.stage_timer = 0.0
        self.enemy_spawn_cooldown = 0.8

        for p in self.players.values():
            sx, sy = _tile_to_tank_xy(*PLAYER_SPAWNS[p["spawn_index"]])
            p["x"] = sx
            p["y"] = sy
            p["direction"] = "UP"
            p["hp"] = p["max_hp"]
            p["alive"] = True
            p["respawn_timer"] = 0.0
            p["shield_timer"] = 2.5
            p["rapid_timer"] = 0.0
            p["shoot_cooldown"] = 0.0
            if reset_players:
                p["lives"] = 3
                p["score"] = 0
            else:
                p["lives"] = max(2, p["lives"])

    def add_player(self, name: str) -> Optional[dict]:
        if len(self.players) >= MAX_PLAYERS:
            return None

        used_indices = {p["spawn_index"] for p in self.players.values()}
        spawn_index = next(i for i in range(MAX_PLAYERS) if i not in used_indices)
        sx, sy = _tile_to_tank_xy(*PLAYER_SPAWNS[spawn_index])

        clean_name = (name or "").strip()[:16] or f"Player{spawn_index + 1}"
        pid = uuid.uuid4().hex[:8]
        player = {
            "id": pid,
            "name": clean_name,
            "x": sx,
            "y": sy,
            "direction": "UP",
            "hp": 3,
            "max_hp": 3,
            "color_id": spawn_index,
            "score": 0,
            "lives": 3,
            "alive": True,
            "respawn_timer": 0.0,
            "shield_timer": 2.5,
            "rapid_timer": 0.0,
            "shoot_cooldown": 0.0,
            "last_seen": time.monotonic(),
            "spawn_index": spawn_index,
        }
        self.players[pid] = player

        if self.autostart and self.phase == "LOBBY":
            self.phase = "PLAYING"

        if self.phase == "LOBBY":
            self.status_message = f"{clean_name} joined! Press ENTER to start ({len(self.players)}/{MAX_PLAYERS})"
        else:
            self.status_message = f"{clean_name} joined the battle!"
        return player

    def remove_player(self, player_id: str) -> bool:
        removed = self.players.pop(player_id, None)
        if removed is None:
            return False
        self.status_message = f"{removed['name']} left the match."
        return True

    def touch_player(self, player_id: str) -> None:
        if player_id in self.players:
            self.players[player_id]["last_seen"] = time.monotonic()

    def prune_inactive_players(
        self, timeout_sec: float = 20.0, active_stream_ids: Optional[set[str]] = None
    ) -> list[str]:
        now = time.monotonic()
        active_ids = active_stream_ids or set()
        stale = [
            pid
            for pid, p in self.players.items()
            if pid not in active_ids and (now - p["last_seen"]) > timeout_sec
        ]
        for pid in stale:
            self.remove_player(pid)
        return stale

    def handle_action(self, player_id: str, action: str) -> tuple[bool, str]:
        if player_id not in self.players:
            return False, "Unknown player_id"

        player = self.players[player_id]
        player["last_seen"] = time.monotonic()
        act = (action or "").strip().upper()

        if act == "START":
            if self.phase == "LOBBY":
                self.phase = "PLAYING"
                self.status_message = f"Stage {self.stage}: {self.stage_name} — Defend the City Flag!"
                return True, "Match started"
            return False, f"Cannot start from phase {self.phase}"

        if act == "RESTART":
            self.load_stage(1, reset_players=True)
            self.phase = "PLAYING"
            self.status_message = f"Match restarted! Stage 1: {self.stage_name}"
            return True, "Match restarted"

        if act == "NEXT_STAGE":
            if self.phase == "STAGE_CLEAR" and self.stage < len(STAGES):
                self._advance_to_next_stage()
                return True, f"Advanced to Stage {self.stage}"
            return False, "Not waiting on stage clear"

        if act in {"STAGE_1", "STAGE_2", "STAGE_3"}:
            target_stage = int(act.split("_")[1])
            self.load_stage(target_stage, reset_players=False)
            for p in self.players.values():
                p["lives"] = 3
                p["hp"] = p["max_hp"]
                p["alive"] = True
                p["respawn_timer"] = 0.0
            self.phase = "PLAYING"
            self.status_message = f"Stage {self.stage}: {self.stage_name} — Defend the City Flag!"
            return True, f"Loaded Stage {self.stage}"

        if self.phase not in {"LOBBY", "PLAYING"}:
            return False, f"Actions disabled in phase {self.phase}"

        if not player["alive"] or player["hp"] <= 0:
            return False, "Player is respawning or out of lives"

        if act in DIR_VECTORS:
            player["direction"] = act
            moved = self._move_tank(player, act, speed=5.0, ignore_id=player_id)
            return True, "Moved" if moved else "Blocked"

        if act == "SHOOT":
            if player["shoot_cooldown"] > 0:
                return False, "Weapon cooling down"
            max_bullets = 4 if player["rapid_timer"] > 0 else 2
            active_own = sum(1 for b in self.bullets if b["owner_id"] == player_id)
            if active_own >= max_bullets:
                return False, "Max active bullets reached"

            self._spawn_bullet(
                owner_id=player_id,
                from_enemy=False,
                tank=player,
                speed=10.0,
            )
            player["shoot_cooldown"] = 0.15 if player["rapid_timer"] > 0 else 0.32
            return True, "Fired"

        return False, f"Unknown action: {action}"

    def _spawn_bullet(self, owner_id: str, from_enemy: bool, tank: dict, speed: float) -> None:
        dx, dy = DIR_VECTORS[tank["direction"]]
        cx = tank["x"] + HALF_TANK
        cy = tank["y"] + HALF_TANK
        self.bullets.append(
            {
                "id": uuid.uuid4().hex[:8],
                "owner_id": owner_id,
                "from_enemy": from_enemy,
                "x": cx + dx * (HALF_TANK + 2.0),
                "y": cy + dy * (HALF_TANK + 2.0),
                "direction": tank["direction"],
                "speed": speed,
            }
        )

    def _collides_solid_tile(self, x: float, y: float) -> bool:
        if x < 0 or y < 0 or x + TANK_SIZE > MAP_WIDTH or y + TANK_SIZE > MAP_HEIGHT:
            return True
        margin = 0.01
        corners = (
            (x, y),
            (x + TANK_SIZE - margin, y),
            (x, y + TANK_SIZE - margin),
            (x + TANK_SIZE - margin, y + TANK_SIZE - margin),
        )
        for cx, cy in corners:
            gx, gy = int(cx // TILE_SIZE), int(cy // TILE_SIZE)
            if not (0 <= gx < GRID_SIZE and 0 <= gy < GRID_SIZE):
                return True
            if self.grid[gy][gx] in SOLID_TILES:
                return True
        return False

    def _rects_overlap(self, x1: float, y1: float, s1: float, x2: float, y2: float, s2: float) -> bool:
        return x1 < x2 + s2 and x1 + s1 > x2 and y1 < y2 + s2 and y1 + s1 > y2

    def _collides_other_tank(self, x: float, y: float, ignore_id: str) -> bool:
        for pid, p in self.players.items():
            if pid != ignore_id and p["alive"] and p["hp"] > 0:
                if self._rects_overlap(x, y, TANK_SIZE, p["x"], p["y"], TANK_SIZE):
                    return True
        for eid, e in self.enemies.items():
            if eid != ignore_id and e["hp"] > 0:
                if self._rects_overlap(x, y, TANK_SIZE, e["x"], e["y"], TANK_SIZE):
                    return True
        return False

    def _can_occupy(self, x: float, y: float, cur_x: float, cur_y: float, ignore_id: str) -> bool:
        if self._collides_solid_tile(x, y):
            return False
        if not self._collides_other_tank(cur_x, cur_y, ignore_id):
            if self._collides_other_tank(x, y, ignore_id):
                return False
        return True

    def _move_tank(self, tank: dict, direction: str, speed: float, ignore_id: str) -> bool:
        dx, dy = DIR_VECTORS[direction]
        cur_x, cur_y = tank["x"], tank["y"]
        nx = cur_x + dx * speed
        ny = cur_y + dy * speed

        if self._can_occupy(nx, ny, cur_x, cur_y, ignore_id):
            tank["x"], tank["y"] = nx, ny
            return True

        # Corner-nudge assist so tanks glide cleanly into 1-tile alleys
        nudge = min(4.0, speed)
        if dx != 0:
            aligned_y = round(cur_y / TILE_SIZE) * TILE_SIZE + (TILE_SIZE - TANK_SIZE) / 2.0
            diff = aligned_y - cur_y
            if 0 < abs(diff) <= 12.0:
                step_y = cur_y + (nudge if diff > 0 else -nudge)
                if self._can_occupy(nx, step_y, cur_x, cur_y, ignore_id):
                    tank["x"], tank["y"] = nx, step_y
                    return True
        elif dy != 0:
            aligned_x = round(cur_x / TILE_SIZE) * TILE_SIZE + (TILE_SIZE - TANK_SIZE) / 2.0
            diff = aligned_x - cur_x
            if 0 < abs(diff) <= 12.0:
                step_x = cur_x + (nudge if diff > 0 else -nudge)
                if self._can_occupy(step_x, ny, cur_x, cur_y, ignore_id):
                    tank["x"], tank["y"] = step_x, ny
                    return True

        return False

    def _add_explosion(self, x: float, y: float, kind: str) -> None:
        durations = {"spark": 0.2, "brick": 0.28, "tank": 0.45, "flag": 0.9}
        self.explosions.append(
            {
                "id": uuid.uuid4().hex[:8],
                "x": x,
                "y": y,
                "kind": kind,
                "age": 0.0,
                "duration": durations.get(kind, 0.35),
            }
        )

    def _maybe_drop_powerup(self, x: float, y: float) -> None:
        self.kills_since_powerup += 1
        if self.kills_since_powerup >= 3 or self.rng.random() < 0.30:
            self.kills_since_powerup = 0
            kind = self.rng.choice(POWERUP_KINDS)
            self.powerups.append(
                {
                    "id": uuid.uuid4().hex[:8],
                    "kind": kind,
                    "x": x,
                    "y": y,
                    "ttl": 14.0,
                }
            )

    def _apply_powerup(self, player: dict, kind: str) -> None:
        if kind == "SHIELD":
            player["shield_timer"] = 8.0
            self.status_message = f"{player['name']} picked up SHIELD!"
        elif kind == "RAPID":
            player["rapid_timer"] = 10.0
            self.status_message = f"{player['name']} picked up RAPID FIRE!"
        elif kind == "HEAL":
            player["hp"] = min(player["max_hp"], player["hp"] + 1)
            if self.flag_alive:
                for col, row in FORTRESS_TILES:
                    if self.grid[row][col] == TILE_EMPTY:
                        self.grid[row][col] = TILE_BRICK
            self.status_message = f"{player['name']} repaired tank & Flag Fortress!"
        elif kind == "FREEZE":
            self.freeze_timer = 6.0
            self.status_message = f"{player['name']} froze all enemies for 6s!"

    def _spawn_enemy(self) -> None:
        if not self.enemy_queue or len(self.enemies) >= self.max_active_enemies:
            return
        candidates = list(ENEMY_SPAWNS)
        self.rng.shuffle(candidates)
        for col, row in candidates:
            sx, sy = _tile_to_tank_xy(col, row)
            if not self._collides_solid_tile(sx, sy) and not self._collides_other_tank(sx, sy, ignore_id=""):
                etype = self.enemy_queue.pop(0)
                stats = ENEMY_STATS[etype]
                eid = f"e_{uuid.uuid4().hex[:6]}"
                self.enemies[eid] = {
                    "id": eid,
                    "x": sx,
                    "y": sy,
                    "direction": "DOWN",
                    "hp": stats["hp"],
                    "max_hp": stats["hp"],
                    "tank_type": etype,
                    "speed": stats["speed"],
                    "bullet_speed": stats["bullet_speed"],
                    "fire_interval": stats["fire_interval"],
                    "fire_cooldown": self.rng.uniform(0.6, stats["fire_interval"]),
                    "ai_timer": self.rng.uniform(0.8, 2.2),
                    "shield_timer": 1.0,
                    "score": stats["score"],
                }
                self.enemy_spawn_cooldown = 1.6
                return

    def _pick_enemy_direction(self, enemy: dict) -> str:
        flag_x = FLAG_POS[0] * TILE_SIZE + (TILE_SIZE - TANK_SIZE) / 2.0
        weights = {"DOWN": 3, "LEFT": 2, "RIGHT": 2, "UP": 1}
        if enemy["x"] < flag_x - TILE_SIZE:
            weights["RIGHT"] += 2
        elif enemy["x"] > flag_x + TILE_SIZE:
            weights["LEFT"] += 2
        choices = [d for d, w in weights.items() for _ in range(w)]
        return self.rng.choice(choices)

    def _step_enemies(self, dt: float) -> None:
        scale = dt * TICK_RATE
        for eid, e in list(self.enemies.items()):
            e["shield_timer"] = max(0.0, e["shield_timer"] - dt)
            if self.freeze_timer > 0:
                continue

            e["ai_timer"] -= dt
            e["fire_cooldown"] -= dt

            moved = self._move_tank(e, e["direction"], speed=e["speed"] * scale, ignore_id=eid)
            if not moved or e["ai_timer"] <= 0:
                e["direction"] = self._pick_enemy_direction(e)
                e["ai_timer"] = self.rng.uniform(0.9, 2.3)

            if e["fire_cooldown"] <= 0:
                active_enemy_bullets = sum(1 for b in self.bullets if b["owner_id"] == eid)
                if active_enemy_bullets == 0:
                    self._spawn_bullet(
                        owner_id=eid,
                        from_enemy=True,
                        tank=e,
                        speed=e["bullet_speed"],
                    )
                e["fire_cooldown"] = e["fire_interval"] + self.rng.uniform(-0.2, 0.5)

    def _step_bullets(self, dt: float) -> None:
        scale = dt * TICK_RATE
        dead_indices: set[int] = set()

        # Advance bullets
        for b in self.bullets:
            dx, dy = DIR_VECTORS[b["direction"]]
            b["x"] += dx * b["speed"] * scale
            b["y"] += dy * b["speed"] * scale

        # Opposing bullet-vs-bullet cancellation
        for i in range(len(self.bullets)):
            if i in dead_indices:
                continue
            b1 = self.bullets[i]
            for j in range(i + 1, len(self.bullets)):
                if j in dead_indices:
                    continue
                b2 = self.bullets[j]
                if b1["from_enemy"] != b2["from_enemy"]:
                    if abs(b1["x"] - b2["x"]) <= 10.0 and abs(b1["y"] - b2["y"]) <= 10.0:
                        dead_indices.add(i)
                        dead_indices.add(j)
                        self._add_explosion((b1["x"] + b2["x"]) / 2.0, (b1["y"] + b2["y"]) / 2.0, "spark")
                        break

        surviving: list[dict] = []
        for idx, b in enumerate(self.bullets):
            if idx in dead_indices:
                continue

            bx, by = b["x"], b["y"]
            if not (0 <= bx < MAP_WIDTH and 0 <= by < MAP_HEIGHT):
                continue

            gx, gy = int(bx // TILE_SIZE), int(by // TILE_SIZE)
            if not (0 <= gx < GRID_SIZE and 0 <= gy < GRID_SIZE):
                continue

            tile = self.grid[gy][gx]
            if tile == TILE_BRICK:
                self.grid[gy][gx] = TILE_EMPTY
                self._add_explosion(gx * TILE_SIZE + TILE_SIZE / 2.0, gy * TILE_SIZE + TILE_SIZE / 2.0, "brick")
                continue
            if tile == TILE_STEEL:
                self._add_explosion(bx, by, "spark")
                continue
            if tile == TILE_FLAG:
                if b["from_enemy"]:
                    self.grid[gy][gx] = TILE_FLAG_DEAD
                    self.flag_alive = False
                    self.phase = "GAME_OVER"
                    self.status_message = "CITY FLAG DESTROYED!"
                    self._add_explosion(
                        gx * TILE_SIZE + TILE_SIZE / 2.0, gy * TILE_SIZE + TILE_SIZE / 2.0, "flag"
                    )
                else:
                    self._add_explosion(bx, by, "spark")
                    self.status_message = "Watch your fire! Protect the City Flag!"
                continue

            hit_something = False
            if not b["from_enemy"]:
                for eid in list(self.enemies.keys()):
                    e = self.enemies[eid]
                    if e["x"] <= bx <= e["x"] + TANK_SIZE and e["y"] <= by <= e["y"] + TANK_SIZE:
                        hit_something = True
                        if e["shield_timer"] <= 0:
                            e["hp"] -= 1
                            if e["hp"] <= 0:
                                ex, ey = e["x"] + HALF_TANK, e["y"] + HALF_TANK
                                score_gain = e["score"]
                                del self.enemies[eid]
                                if b["owner_id"] in self.players:
                                    self.players[b["owner_id"]]["score"] += score_gain
                                self._add_explosion(ex, ey, "tank")
                                self._maybe_drop_powerup(e["x"] + 2.0, e["y"] + 2.0)
                            else:
                                self._add_explosion(bx, by, "spark")
                        else:
                            self._add_explosion(bx, by, "spark")
                        break
            else:
                for pid, p in self.players.items():
                    if p["alive"] and p["hp"] > 0:
                        if p["x"] <= bx <= p["x"] + TANK_SIZE and p["y"] <= by <= p["y"] + TANK_SIZE:
                            hit_something = True
                            if p["shield_timer"] <= 0:
                                p["hp"] -= 1
                                if p["hp"] <= 0:
                                    p["alive"] = False
                                    p["lives"] = max(0, p["lives"] - 1)
                                    self._add_explosion(p["x"] + HALF_TANK, p["y"] + HALF_TANK, "tank")
                                    if p["lives"] > 0:
                                        p["respawn_timer"] = 3.0
                                        self.status_message = f"{p['name']} destroyed! Respawning..."
                                    else:
                                        self.status_message = f"{p['name']} is out of lives!"
                                else:
                                    self._add_explosion(bx, by, "spark")
                            else:
                                self._add_explosion(bx, by, "spark")
                            break

            if not hit_something:
                surviving.append(b)

        self.bullets = surviving

    def _step_players(self, dt: float) -> None:
        for p in self.players.values():
            p["shield_timer"] = max(0.0, p["shield_timer"] - dt)
            p["rapid_timer"] = max(0.0, p["rapid_timer"] - dt)
            p["shoot_cooldown"] = max(0.0, p["shoot_cooldown"] - dt)

            if not p["alive"] and p["lives"] > 0:
                p["respawn_timer"] = max(0.0, p["respawn_timer"] - dt)
                if p["respawn_timer"] <= 0:
                    sx, sy = _tile_to_tank_xy(*PLAYER_SPAWNS[p["spawn_index"]])
                    p["x"], p["y"] = sx, sy
                    p["direction"] = "UP"
                    p["hp"] = p["max_hp"]
                    p["alive"] = True
                    p["shield_timer"] = 3.0

    def _step_powerups(self, dt: float) -> None:
        remaining: list[dict] = []
        for pu in self.powerups:
            pu["ttl"] -= dt
            if pu["ttl"] <= 0:
                continue
            picked = False
            for p in self.players.values():
                if p["alive"] and p["hp"] > 0:
                    if self._rects_overlap(p["x"], p["y"], TANK_SIZE, pu["x"], pu["y"], 28.0):
                        self._apply_powerup(p, pu["kind"])
                        picked = True
                        break
            if not picked:
                remaining.append(pu)
        self.powerups = remaining

    def _step_explosions(self, dt: float) -> None:
        active: list[dict] = []
        for exp in self.explosions:
            exp["age"] += dt
            if exp["age"] < exp["duration"]:
                active.append(exp)
        self.explosions = active

    def _advance_to_next_stage(self) -> None:
        self.load_stage(self.stage + 1, reset_players=False)
        self.phase = "PLAYING"
        self.status_message = f"Stage {self.stage}: {self.stage_name} — Defend the City Flag!"

    def step(self, dt: float = 1.0 / TICK_RATE) -> None:
        self.server_tick += 1
        self._step_explosions(dt)

        if self.phase == "STAGE_CLEAR":
            self.stage_timer = max(0.0, self.stage_timer - dt)
            if self.stage_timer <= 0:
                self._advance_to_next_stage()
            return

        if self.phase not in {"LOBBY", "PLAYING"}:
            return

        self.freeze_timer = max(0.0, self.freeze_timer - dt)
        self._step_players(dt)
        self._step_powerups(dt)
        self._step_bullets(dt)

        if self.phase != "PLAYING":
            return

        self.enemy_spawn_cooldown = max(0.0, self.enemy_spawn_cooldown - dt)
        if self.enemy_spawn_cooldown <= 0:
            self._spawn_enemy()

        self._step_enemies(dt)

        if self.players and all((not p["alive"]) and p["lives"] <= 0 for p in self.players.values()):
            self.phase = "GAME_OVER"
            self.status_message = "ALL DEFENDERS DEFEATED!"
            return

        if not self.enemy_queue and not self.enemies and self.flag_alive:
            if self.stage < len(STAGES):
                self.phase = "STAGE_CLEAR"
                self.stage_timer = 3.5
                self.status_message = f"STAGE {self.stage} CLEAR! Preparing Stage {self.stage + 1}..."
            else:
                self.phase = "VICTORY"
                self.status_message = "VICTORY! You saved the City Flag!"

    def to_proto(self) -> tank_pb2.GameState:
        tanks_pb = [
            tank_pb2.Tank(
                id=p["id"],
                name=p["name"],
                x=float(p["x"]),
                y=float(p["y"]),
                direction=p["direction"],
                hp=int(p["hp"]),
                max_hp=int(p["max_hp"]),
                color_id=int(p["color_id"]),
                is_enemy=False,
                tank_type="player",
                score=int(p["score"]),
                lives=int(p["lives"]),
                shield_active=p["shield_timer"] > 0,
                rapid_fire=p["rapid_timer"] > 0,
                alive=bool(p["alive"]),
                respawn_timer=float(p["respawn_timer"]),
            )
            for p in self.players.values()
        ]
        for e in self.enemies.values():
            tanks_pb.append(
                tank_pb2.Tank(
                    id=e["id"],
                    name=e["tank_type"].upper(),
                    x=float(e["x"]),
                    y=float(e["y"]),
                    direction=e["direction"],
                    hp=int(e["hp"]),
                    max_hp=int(e["max_hp"]),
                    color_id=0,
                    is_enemy=True,
                    tank_type=e["tank_type"],
                    score=0,
                    lives=1,
                    shield_active=e["shield_timer"] > 0,
                    rapid_fire=False,
                    alive=True,
                    respawn_timer=0.0,
                )
            )

        bullets_pb = [
            tank_pb2.Bullet(
                id=b["id"],
                owner_id=b["owner_id"],
                from_enemy=bool(b["from_enemy"]),
                x=float(b["x"]),
                y=float(b["y"]),
                direction=b["direction"],
            )
            for b in self.bullets
        ]

        powerups_pb = [
            tank_pb2.PowerUp(
                id=pu["id"],
                kind=pu["kind"],
                x=float(pu["x"]),
                y=float(pu["y"]),
                ttl=float(pu["ttl"]),
            )
            for pu in self.powerups
        ]

        explosions_pb = [
            tank_pb2.Explosion(
                id=exp["id"],
                x=float(exp["x"]),
                y=float(exp["y"]),
                kind=exp["kind"],
                age=float(exp["age"]),
            )
            for exp in self.explosions
        ]

        flat_map = "".join(str(cell) for row in self.grid for cell in row)
        return tank_pb2.GameState(
            tanks=tanks_pb,
            bullets=bullets_pb,
            powerups=powerups_pb,
            explosions=explosions_pb,
            map_grid=flat_map,
            phase=self.phase,
            game_over=(self.phase == "GAME_OVER"),
            stage=self.stage,
            total_stages=len(STAGES),
            enemies_remaining=len(self.enemy_queue) + len(self.enemies),
            flag_alive=self.flag_alive,
            freeze_timer=float(self.freeze_timer),
            server_tick=int(self.server_tick),
            stage_timer=float(self.stage_timer),
            status_message=self.status_message,
        )
