"""Comprehensive gRPC + Game Engine + Headless Client tests for Tank Shoot 2D."""

from __future__ import annotations

import os
import random
import sys
import threading
import time

import grpc
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TANK_RPC_DIR = os.path.join(ROOT_DIR, "tank_rpc")
if TANK_RPC_DIR not in sys.path:
    sys.path.insert(0, TANK_RPC_DIR)

import client as tank_client  # noqa: E402
import tank_pb2  # noqa: E402
import tank_pb2_grpc  # noqa: E402
from game_engine import TANK_SIZE, TICK_RATE, TankGameEngine, _tile_to_tank_xy  # noqa: E402
from maps import (  # noqa: E402
    FLAG_POS,
    FORTRESS_TILES,
    GRID_SIZE,
    TILE_BRICK,
    TILE_EMPTY,
    TILE_FLAG,
    TILE_FLAG_DEAD,
    TILE_SIZE,
    TILE_STEEL,
)
from server import create_server  # noqa: E402


@pytest.fixture()
def grpc_server():
    server, servicer, port = create_server(port=0, autostart=False)
    try:
        yield server, servicer, port
    finally:
        servicer.stop()
        server.stop(grace=1)


def _make_stub(port: int) -> tuple[grpc.Channel, tank_pb2_grpc.TankServiceStub]:
    channel = grpc.insecure_channel(f"localhost:{port}")
    grpc.channel_ready_future(channel).result(timeout=3.0)
    return channel, tank_pb2_grpc.TankServiceStub(channel)


# ---------------------------------------------------------------------------
# gRPC Multi-Client Integration Tests
# ---------------------------------------------------------------------------


def test_join_max_players_and_ping(grpc_server):
    _, _, port = grpc_server
    ch, stub = _make_stub(port)
    try:
        joined = []
        for i in range(4):
            res = stub.JoinGame(tank_pb2.JoinRequest(name=f"P{i + 1}"))
            assert res.accepted is True
            assert res.player_id
            assert res.map_width == GRID_SIZE * TILE_SIZE
            assert res.map_height == GRID_SIZE * TILE_SIZE
            joined.append(res)

        assert len({r.player_id for r in joined}) == 4
        assert [r.color_id for r in joined] == [0, 1, 2, 3]

        rejected = stub.JoinGame(tank_pb2.JoinRequest(name="P5"))
        assert rejected.accepted is False

        ping = stub.Ping(tank_pb2.PingRequest(player_id=joined[0].player_id, client_time_ms=12345))
        assert ping.client_time_ms == 12345
        assert ping.server_time_ms > 0
        assert ping.server_tick >= 0
    finally:
        ch.close()


def test_stream_state_concurrent_clients_and_leave(grpc_server):
    _, _, port = grpc_server
    ch1, stub1 = _make_stub(port)
    ch2, stub2 = _make_stub(port)
    try:
        p1 = stub1.JoinGame(tank_pb2.JoinRequest(name="Alpha"))
        p2 = stub2.JoinGame(tank_pb2.JoinRequest(name="Bravo"))
        assert p1.accepted and p2.accepted

        start_res = stub1.SendAction(tank_pb2.ActionRequest(player_id=p1.player_id, action="START"))
        assert start_res.success is True

        frames_1 = []
        frames_2 = []

        def read_stream(stub, pid, out_list):
            for st in stub.StreamState(tank_pb2.StreamRequest(player_id=pid)):
                out_list.append(st)
                if len(out_list) >= 4:
                    break

        t1 = threading.Thread(target=read_stream, args=(stub1, p1.player_id, frames_1))
        t2 = threading.Thread(target=read_stream, args=(stub2, p2.player_id, frames_2))
        t1.start()
        t2.start()
        t1.join(timeout=4.0)
        t2.join(timeout=4.0)

        assert len(frames_1) >= 4
        assert len(frames_2) >= 4
        assert frames_1[-1].phase == "PLAYING"
        assert frames_2[-1].server_tick > frames_2[0].server_tick

        # Client 1 leaves; Client 2 remains active
        leave_res = stub1.LeaveGame(tank_pb2.LeaveRequest(player_id=p1.player_id))
        assert leave_res.success is True

        state_after = stub2.GetState(tank_pb2.Empty())
        player_ids = [t.id for t in state_after.tanks if not t.is_enemy]
        assert p1.player_id not in player_ids
        assert p2.player_id in player_ids
    finally:
        ch1.close()
        ch2.close()


def test_rpc_movement_shooting_and_stage_switching(grpc_server):
    _, servicer, port = grpc_server
    ch, stub = _make_stub(port)
    try:
        p1 = stub.JoinGame(tank_pb2.JoinRequest(name="DemoUser"))
        assert p1.accepted

        # Switch through stages via RPC (for lecturer demo convenience)
        for st_num in (2, 3, 1):
            r = stub.SendAction(tank_pb2.ActionRequest(player_id=p1.player_id, action=f"STAGE_{st_num}"))
            assert r.success is True
            state = stub.GetState(tank_pb2.Empty())
            assert state.stage == st_num
            assert state.phase == "PLAYING"

        before = stub.GetState(tank_pb2.Empty())
        my_before = next(t for t in before.tanks if t.id == p1.player_id)

        mv = stub.SendAction(tank_pb2.ActionRequest(player_id=p1.player_id, action="UP"))
        assert mv.success is True
        after = stub.GetState(tank_pb2.Empty())
        my_after = next(t for t in after.tanks if t.id == p1.player_id)
        assert my_after.y < my_before.y

        # Shoot and verify cooldown enforcement
        sh1 = stub.SendAction(tank_pb2.ActionRequest(player_id=p1.player_id, action="SHOOT"))
        sh2 = stub.SendAction(tank_pb2.ActionRequest(player_id=p1.player_id, action="SHOOT"))
        assert sh1.success is True
        assert sh2.success is False

        # Restart resets match cleanly
        rst = stub.SendAction(tank_pb2.ActionRequest(player_id=p1.player_id, action="RESTART"))
        assert rst.success is True
        assert servicer.engine.stage == 1
        assert servicer.engine.phase == "PLAYING"
    finally:
        ch.close()


# ---------------------------------------------------------------------------
# Deterministic Engine Gameplay Tests
# ---------------------------------------------------------------------------


def test_wall_water_and_tank_collisions():
    engine = TankGameEngine(autostart=True, rng=random.Random(1))
    p1 = engine.add_player("P1")
    p2 = engine.add_player("P2")
    assert p1 and p2

    # Move P1 to Stage 2 river edge (row 6 is passable, row 5 has water at col 0..1)
    engine.load_stage(2, reset_players=False)
    p1_x, p1_y = _tile_to_tank_xy(0, 7)
    p1["x"], p1["y"] = p1_x, p1_y
    # Walk up until hitting water at row 5
    for _ in range(25):
        engine.handle_action(p1["id"], "UP")
    assert p1["y"] >= 6 * TILE_SIZE  # Blocked before water row 5

    # Tank-to-tank collision
    ax, ay = _tile_to_tank_xy(4, 14)
    bx, by = _tile_to_tank_xy(5, 14)
    p1["x"], p1["y"] = ax, ay
    p2["x"], p2["y"] = bx, by
    ok, msg = engine.handle_action(p1["id"], "RIGHT")
    assert ok is True
    assert p1["x"] + TANK_SIZE <= p2["x"] + 0.01


def test_brick_destruction_steel_survival_and_bullet_cancel():
    engine = TankGameEngine(autostart=True, rng=random.Random(2))
    p1 = engine.add_player("Shooter")
    assert p1

    # Place player facing a brick at (1, 12) from (1, 13)
    p1["x"], p1["y"] = _tile_to_tank_xy(1, 13)
    p1["direction"] = "UP"
    assert engine.grid[12][1] == TILE_BRICK
    ok, _ = engine.handle_action(p1["id"], "SHOOT")
    assert ok is True

    for _ in range(15):
        engine.step(1.0 / TICK_RATE)
    assert engine.grid[12][1] == TILE_EMPTY

    # Place player facing steel at (4, 11) from (4, 12)
    p1["x"], p1["y"] = _tile_to_tank_xy(4, 12)
    p1["direction"] = "UP"
    p1["shoot_cooldown"] = 0.0
    assert engine.grid[11][4] == TILE_STEEL
    ok, _ = engine.handle_action(p1["id"], "SHOOT")
    assert ok is True
    for _ in range(15):
        engine.step(1.0 / TICK_RATE)
    assert engine.grid[11][4] == TILE_STEEL

    # Opposing bullet-vs-bullet cancellation
    engine.bullets.clear()
    engine.bullets.append(
        {"id": "b1", "owner_id": p1["id"], "from_enemy": False, "x": 200.0, "y": 200.0, "direction": "UP", "speed": 10.0}
    )
    engine.bullets.append(
        {"id": "b2", "owner_id": "enemy1", "from_enemy": True, "x": 200.0, "y": 192.0, "direction": "DOWN", "speed": 10.0}
    )
    engine.step(1.0 / TICK_RATE)
    assert len(engine.bullets) == 0


def test_enemy_kill_powerups_and_stage_progression_to_victory():
    engine = TankGameEngine(autostart=True, rng=random.Random(3))
    p1 = engine.add_player("Hero")
    assert p1

    # Test all 4 powerups directly
    p1["hp"] = 1
    engine.grid[FORTRESS_TILES[0][1]][FORTRESS_TILES[0][0]] = TILE_EMPTY
    engine._apply_powerup(p1, "HEAL")
    assert p1["hp"] == 2
    assert engine.grid[FORTRESS_TILES[0][1]][FORTRESS_TILES[0][0]] == TILE_BRICK

    engine._apply_powerup(p1, "SHIELD")
    assert p1["shield_timer"] > 0

    engine._apply_powerup(p1, "RAPID")
    assert p1["rapid_timer"] > 0

    engine._apply_powerup(p1, "FREEZE")
    assert engine.freeze_timer > 0

    # Verify frozen enemy does not move
    engine.enemy_queue = ["basic"]
    engine.enemy_spawn_cooldown = 0.0
    engine.step(1.0 / TICK_RATE)
    assert len(engine.enemies) == 1
    eid, enemy = next(iter(engine.enemies.items()))
    ex, ey = enemy["x"], enemy["y"]
    enemy["shield_timer"] = 0.0
    engine.step(1.0 / TICK_RATE)
    assert (enemy["x"], enemy["y"]) == (ex, ey)

    # Kill remaining enemy -> transitions to STAGE_CLEAR -> Stage 2 -> Stage 3 -> VICTORY
    engine.bullets.append(
        {
            "id": "kill1",
            "owner_id": p1["id"],
            "from_enemy": False,
            "x": enemy["x"] + 16,
            "y": enemy["y"] + 16,
            "direction": "UP",
            "speed": 0.0,
        }
    )
    engine.step(1.0 / TICK_RATE)
    assert p1["score"] >= 100
    assert engine.phase == "STAGE_CLEAR"

    # Advance through stage 2 and stage 3 clears to VICTORY
    engine.handle_action(p1["id"], "NEXT_STAGE")
    assert engine.stage == 2
    assert engine.phase == "PLAYING"

    engine.enemy_queue.clear()
    engine.enemies.clear()
    engine.step(1.0 / TICK_RATE)
    assert engine.phase == "STAGE_CLEAR"

    # Let timer expire naturally to Stage 3
    for _ in range(120):
        engine.step(1.0 / TICK_RATE)
    assert engine.stage == 3
    assert engine.phase == "PLAYING"

    engine.enemy_queue.clear()
    engine.enemies.clear()
    engine.step(1.0 / TICK_RATE)
    assert engine.phase == "VICTORY"


def test_flag_protection_and_game_over_conditions():
    engine = TankGameEngine(autostart=True, rng=random.Random(4))
    p1 = engine.add_player("Defender")
    assert p1

    fx = FLAG_POS[0] * TILE_SIZE + 20.0
    fy = FLAG_POS[1] * TILE_SIZE + 20.0

    # Player bullet must NOT destroy own City Flag
    engine.bullets.append(
        {"id": "pb", "owner_id": p1["id"], "from_enemy": False, "x": fx, "y": fy, "direction": "RIGHT", "speed": 0.0}
    )
    engine.step(1.0 / TICK_RATE)
    assert engine.flag_alive is True
    assert engine.phase == "PLAYING"
    assert engine.grid[FLAG_POS[1]][FLAG_POS[0]] == TILE_FLAG

    # Enemy bullet hitting City Flag triggers immediate GAME_OVER
    engine.bullets.append(
        {"id": "eb", "owner_id": "e1", "from_enemy": True, "x": fx, "y": fy, "direction": "DOWN", "speed": 0.0}
    )
    engine.step(1.0 / TICK_RATE)
    assert engine.flag_alive is False
    assert engine.phase == "GAME_OVER"
    assert engine.grid[FLAG_POS[1]][FLAG_POS[0]] == TILE_FLAG_DEAD

    # Losing all lives also triggers GAME_OVER
    engine2 = TankGameEngine(autostart=True, rng=random.Random(5))
    p2 = engine2.add_player("Solo")
    assert p2
    p2["shield_timer"] = 0.0
    p2["hp"] = 1
    p2["lives"] = 1
    engine2.bullets.append(
        {
            "id": "eb2",
            "owner_id": "e1",
            "from_enemy": True,
            "x": p2["x"] + 16,
            "y": p2["y"] + 16,
            "direction": "DOWN",
            "speed": 0.0,
        }
    )
    engine2.step(1.0 / TICK_RATE)
    assert p2["alive"] is False
    assert p2["lives"] == 0
    assert engine2.phase == "GAME_OVER"


# ---------------------------------------------------------------------------
# Headless Pygame Client End-to-End Test
# ---------------------------------------------------------------------------


def test_headless_pygame_client_end_to_end(grpc_server, monkeypatch):
    _, servicer, port = grpc_server
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")

    rc = tank_client.run_client(
        host="localhost",
        port=port,
        name="HeadlessBot",
        autoconnect=True,
        max_frames=20,
    )
    assert rc == 0

    # Allow LeaveGame RPC to settle and verify clean disconnect
    time.sleep(0.1)
    assert len(servicer.engine.players) == 0
