"""Multi-threaded gRPC Pygame Client for Tank Shoot 2D."""

from __future__ import annotations

import argparse
import os
import queue
import sys
import threading
import time
from typing import Optional

# Ensure sibling protobuf modules resolve regardless of CWD
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import grpc
import pygame
import tank_pb2
import tank_pb2_grpc
from renderer import ConnectScreen, GameRenderer, WINDOW_HEIGHT, WINDOW_WIDTH
from sound import SoundManager


def _connect_and_join(host: str, port: int, name: str, timeout: float = 3.0):
    target = f"{host}:{port}"
    channel = grpc.insecure_channel(target)
    grpc.channel_ready_future(channel).result(timeout=timeout)
    stub = tank_pb2_grpc.TankServiceStub(channel)
    res = stub.JoinGame(tank_pb2.JoinRequest(name=name), timeout=timeout)
    if not res.accepted:
        channel.close()
        raise RuntimeError(res.message or "Server rejected join request")
    return channel, stub, res


def run_client(
    host: str = "localhost",
    port: int = 50051,
    name: str = "",
    autoconnect: bool = False,
    window_pos: Optional[str] = None,
    max_frames: Optional[int] = None,
) -> int:
    """Launch the Pygame client, connect via gRPC, and run until exit or max_frames."""
    if window_pos:
        os.environ["SDL_VIDEO_WINDOW_POS"] = window_pos

    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("Tank Shoot 2D - Battle to Save City Flag")

    channel = None
    stub = None
    join_res = None
    cur_host, cur_port, cur_name = host, port, (name or "Player1")

    if autoconnect:
        try:
            channel, stub, join_res = _connect_and_join(cur_host, cur_port, cur_name)
        except Exception as exc:
            print(f"[CLIENT] Failed to connect to {cur_host}:{cur_port}: {exc}", file=sys.stderr)
            pygame.quit()
            return 1
    else:
        connect_ui = ConnectScreen(screen, cur_host, cur_port, name)
        while True:
            selection = connect_ui.run()
            if selection is None:
                pygame.quit()
                return 0
            cur_host, cur_port, cur_name = selection
            try:
                channel, stub, join_res = _connect_and_join(cur_host, cur_port, cur_name)
                break
            except Exception as exc:
                connect_ui.error_message = f"Connect failed ({cur_host}:{cur_port}): {exc}"

    player_id = join_res.player_id
    server_label = f"{cur_host}:{cur_port}"
    pygame.display.set_caption(f"Tank Shoot 2D - {cur_name} [{player_id}] @ {server_label}")

    sound_mgr = SoundManager()
    renderer = GameRenderer(screen, server_label)
    clock = pygame.time.Clock()

    state_lock = threading.Lock()
    shared = {
        "state": None,
        "rtt_ms": 0.0,
        "last_phase": None,
    }
    seen_explosions: set[str] = set()
    stop_event = threading.Event()
    action_queue: queue.Queue[Optional[str]] = queue.Queue(maxsize=48)

    def enqueue_action(act: str) -> None:
        try:
            action_queue.put_nowait(act)
        except queue.Full:
            pass

    def stream_worker() -> None:
        while not stop_event.is_set():
            try:
                stream = stub.StreamState(tank_pb2.StreamRequest(player_id=player_id))
                for st in stream:
                    if stop_event.is_set():
                        break
                    # Detect new events for audio cues
                    new_exps = []
                    for exp in st.explosions:
                        if exp.id not in seen_explosions:
                            seen_explosions.add(exp.id)
                            new_exps.append(exp.kind)
                    if len(seen_explosions) > 300:
                        seen_explosions.clear()
                        seen_explosions.update(e.id for e in st.explosions)

                    prev_phase = shared["last_phase"]
                    if prev_phase is not None and st.phase != prev_phase:
                        if st.phase in {"STAGE_CLEAR", "VICTORY"}:
                            sound_mgr.play("stage_clear")
                        elif st.phase == "GAME_OVER":
                            sound_mgr.play("game_over")
                    for kind in new_exps:
                        if kind in {"tank", "flag"}:
                            sound_mgr.play("explosion")
                        elif kind == "brick":
                            sound_mgr.play("brick")
                        elif kind == "spark":
                            sound_mgr.play("steel")

                    with state_lock:
                        shared["state"] = st
                        shared["last_phase"] = st.phase
            except grpc.RpcError:
                if not stop_event.is_set():
                    time.sleep(0.3)

    def ping_worker() -> None:
        while not stop_event.is_set():
            try:
                t0 = time.perf_counter()
                stub.Ping(
                    tank_pb2.PingRequest(
                        player_id=player_id,
                        client_time_ms=int(time.time() * 1000),
                    ),
                    timeout=1.5,
                )
                rtt = (time.perf_counter() - t0) * 1000.0
                with state_lock:
                    shared["rtt_ms"] = rtt
            except grpc.RpcError:
                pass
            stop_event.wait(1.0)

    def action_worker() -> None:
        while not stop_event.is_set():
            try:
                act = action_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if act is None:
                break
            try:
                stub.SendAction(
                    tank_pb2.ActionRequest(player_id=player_id, action=act),
                    timeout=1.0,
                )
            except grpc.RpcError:
                pass

    threads = [
        threading.Thread(target=stream_worker, daemon=True),
        threading.Thread(target=ping_worker, daemon=True),
        threading.Thread(target=action_worker, daemon=True),
    ]
    for th in threads:
        th.start()

    last_move_sent = 0.0
    last_shot_sent = 0.0
    frame_count = 0
    running = True

    try:
        while running:
            clock.tick(60)
            now = time.monotonic()

            with state_lock:
                cur_state = shared["state"]
                rtt_ms = shared["rtt_ms"]

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif event.key == pygame.K_m:
                        sound_mgr.toggle_mute()
                    elif event.key == pygame.K_r:
                        enqueue_action("RESTART")
                    elif event.key == pygame.K_F1:
                        enqueue_action("STAGE_1")
                    elif event.key == pygame.K_F2:
                        enqueue_action("STAGE_2")
                    elif event.key == pygame.K_F3:
                        enqueue_action("STAGE_3")
                    elif event.key == pygame.K_RETURN and cur_state is not None:
                        if cur_state.phase == "LOBBY":
                            enqueue_action("START")
                        elif cur_state.phase == "STAGE_CLEAR":
                            enqueue_action("NEXT_STAGE")
                    elif event.key == pygame.K_SPACE:
                        if now - last_shot_sent >= 0.14:
                            enqueue_action("SHOOT")
                            sound_mgr.play("shoot")
                            last_shot_sent = now

            keys = pygame.key.get_pressed()
            if keys[pygame.K_SPACE] and now - last_shot_sent >= 0.18:
                enqueue_action("SHOOT")
                sound_mgr.play("shoot")
                last_shot_sent = now

            if now - last_move_sent >= (1.0 / 30.0):
                move_act = None
                if keys[pygame.K_UP] or keys[pygame.K_w]:
                    move_act = "UP"
                elif keys[pygame.K_DOWN] or keys[pygame.K_s]:
                    move_act = "DOWN"
                elif keys[pygame.K_LEFT] or keys[pygame.K_a]:
                    move_act = "LEFT"
                elif keys[pygame.K_RIGHT] or keys[pygame.K_d]:
                    move_act = "RIGHT"
                if move_act is not None:
                    enqueue_action(move_act)
                    last_move_sent = now

            renderer.render(
                state=cur_state,
                my_player_id=player_id,
                rtt_ms=rtt_ms,
                fps=clock.get_fps(),
                muted=sound_mgr.muted,
            )

            frame_count += 1
            if max_frames is not None and frame_count >= max_frames:
                running = False
    finally:
        stop_event.set()
        try:
            action_queue.put_nowait(None)
        except queue.Full:
            pass
        try:
            stub.LeaveGame(tank_pb2.LeaveRequest(player_id=player_id), timeout=1.0)
        except Exception:
            pass
        try:
            channel.close()
        except Exception:
            pass
        pygame.quit()

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Tank Shoot 2D gRPC Client")
    parser.add_argument("--host", default="localhost", help="Server hostname or IP (default: localhost)")
    parser.add_argument("--port", type=int, default=50051, help="Server gRPC port (default: 50051)")
    parser.add_argument("--name", default="", help="Player callsign")
    parser.add_argument("--autoconnect", action="store_true", help="Skip connect screen and join immediately")
    parser.add_argument("--window-pos", default=None, help="Optional SDL window position X,Y (e.g. 30,80)")
    args = parser.parse_args()

    raise SystemExit(
        run_client(
            host=args.host,
            port=args.port,
            name=args.name,
            autoconnect=args.autoconnect,
            window_pos=args.window_pos,
        )
    )


if __name__ == "__main__":
    main()
