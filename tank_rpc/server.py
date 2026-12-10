"""gRPC Server for Tank Shoot 2D - Battle to Save City Flag."""

from __future__ import annotations

import argparse
from concurrent import futures
import os
import socket
import sys
import threading
import time

# Ensure sibling protobuf modules resolve regardless of CWD
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import grpc
import tank_pb2
import tank_pb2_grpc
from game_engine import TICK_RATE, TankGameEngine
from maps import GRID_SIZE, MAP_HEIGHT, MAP_WIDTH, TILE_SIZE


def get_lan_ip() -> str:
    """Best-effort detection of the host's LAN IPv4 address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


class TankGameServicer(tank_pb2_grpc.TankServiceServicer):
    """Thread-safe gRPC servicer wrapping the authoritative TankGameEngine."""

    def __init__(self, autostart: bool = False) -> None:
        self.engine = TankGameEngine(autostart=autostart)
        self.lock = threading.Lock()
        self.state_cond = threading.Condition()
        self.stop_event = threading.Event()
        self.active_streams: set[str] = set()

        self._latest_state = self.engine.to_proto()
        self._last_phase = self.engine.phase
        self._last_stage = self.engine.stage
        self._loop_thread = threading.Thread(target=self._game_loop, daemon=True)
        self._loop_thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        with self.state_cond:
            self.state_cond.notify_all()

    def _refresh_state_locked(self) -> None:
        self._latest_state = self.engine.to_proto()
        if self.engine.phase != self._last_phase or self.engine.stage != self._last_stage:
            print(
                f"[SERVER] Phase={self.engine.phase} Stage={self.engine.stage} ({self.engine.stage_name}) | {self.engine.status_message}",
                flush=True,
            )
            self._last_phase = self.engine.phase
            self._last_stage = self.engine.stage

    def _notify_streams(self) -> None:
        with self.state_cond:
            self.state_cond.notify_all()

    def _game_loop(self) -> None:
        interval = 1.0 / TICK_RATE
        prev = time.monotonic()
        while not self.stop_event.is_set():
            now = time.monotonic()
            dt = max(0.005, min(0.1, now - prev))
            prev = now

            with self.lock:
                self.engine.step(dt)
                if self.engine.server_tick % TICK_RATE == 0:
                    pruned = self.engine.prune_inactive_players(
                        timeout_sec=20.0, active_stream_ids=set(self.active_streams)
                    )
                    for pid in pruned:
                        print(f"[SERVER] - Timed out inactive player {pid}", flush=True)
                self._refresh_state_locked()

            self._notify_streams()
            elapsed = time.monotonic() - now
            sleep_time = max(0.002, interval - elapsed)
            self.stop_event.wait(sleep_time)

    def JoinGame(self, request, context):
        with self.lock:
            player = self.engine.add_player(request.name)
            if player is None:
                return tank_pb2.JoinResponse(
                    accepted=False,
                    message="Match is full (max 4 players).",
                )
            self._refresh_state_locked()
            print(
                f"[SERVER] + Player '{player['name']}' ({player['id']}) joined from {context.peer()}",
                flush=True,
            )
            resp = tank_pb2.JoinResponse(
                player_id=player["id"],
                map_width=MAP_WIDTH,
                map_height=MAP_HEIGHT,
                grid_size=GRID_SIZE,
                tile_size=TILE_SIZE,
                color_id=player["color_id"],
                message="Joined match",
                accepted=True,
            )
        self._notify_streams()
        return resp

    def LeaveGame(self, request, context):
        with self.lock:
            ok = self.engine.remove_player(request.player_id)
            if ok:
                print(f"[SERVER] - Player {request.player_id} left match", flush=True)
                self._refresh_state_locked()
        if ok:
            self._notify_streams()
        return tank_pb2.ActionResponse(
            success=ok,
            message="Left match" if ok else "Unknown player_id",
        )

    def SendAction(self, request, context):
        with self.lock:
            ok, msg = self.engine.handle_action(request.player_id, request.action)
            self._refresh_state_locked()
        self._notify_streams()
        return tank_pb2.ActionResponse(success=ok, message=msg)

    def GetState(self, request, context):
        with self.lock:
            return self._latest_state

    def StreamState(self, request, context):
        pid = (request.player_id or "").strip()
        if pid:
            with self.lock:
                self.active_streams.add(pid)
                self.engine.touch_player(pid)
        try:
            with self.lock:
                state = self._latest_state
            last_tick = state.server_tick
            yield state

            while not self.stop_event.is_set() and context.is_active():
                with self.state_cond:
                    self.state_cond.wait_for(
                        lambda: self.stop_event.is_set()
                        or not context.is_active()
                        or self._latest_state.server_tick != last_tick,
                        timeout=0.25,
                    )
                if self.stop_event.is_set() or not context.is_active():
                    break
                with self.lock:
                    if pid:
                        self.engine.touch_player(pid)
                    state = self._latest_state
                if state.server_tick != last_tick:
                    last_tick = state.server_tick
                    yield state
        finally:
            if pid:
                with self.lock:
                    self.active_streams.discard(pid)

    def Ping(self, request, context):
        with self.lock:
            if request.player_id:
                self.engine.touch_player(request.player_id)
            tick = self.engine.server_tick
        return tank_pb2.PingResponse(
            client_time_ms=request.client_time_ms,
            server_time_ms=int(time.time() * 1000),
            server_tick=tick,
        )


def create_server(
    port: int = 50051, autostart: bool = False
) -> tuple[grpc.Server, TankGameServicer, int]:
    """Create, bind, and start a TankService gRPC server (port=0 picks an ephemeral port)."""
    servicer = TankGameServicer(autostart=autostart)
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=32))
    tank_pb2_grpc.add_TankServiceServicer_to_server(servicer, server)
    bound_port = server.add_insecure_port(f"[::]:{port}")
    if bound_port == 0:
        servicer.stop()
        raise RuntimeError(f"Failed to bind gRPC server on port {port}")
    server.start()
    return server, servicer, bound_port


def serve(port: int = 50051, autostart: bool = False) -> None:
    server, servicer, bound_port = create_server(port=port, autostart=autostart)
    lan_ip = get_lan_ip()
    print("=" * 60)
    print("  TANK SHOOT 2D - gRPC MULTIPLAYER SERVER")
    print(f"  Local address : localhost:{bound_port}")
    print(f"  LAN address   : {lan_ip}:{bound_port}")
    print(f"  Tick rate     : {TICK_RATE} Hz | Max players: 4 | Autostart: {autostart}")
    print("=" * 60)
    print("Press Ctrl+C to stop server...", flush=True)
    try:
        while not servicer.stop_event.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down...", flush=True)
    finally:
        servicer.stop()
        server.stop(grace=1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tank Shoot 2D gRPC Server")
    parser.add_argument("--port", type=int, default=50051, help="TCP port to listen on (default: 50051)")
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Start match immediately instead of waiting in LOBBY",
    )
    args = parser.parse_args()
    serve(port=args.port, autostart=args.autostart)


if __name__ == "__main__":
    main()
