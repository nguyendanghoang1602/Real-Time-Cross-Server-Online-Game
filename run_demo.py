"""One-click demo launcher: starts 1 gRPC Server + N Pygame clients side-by-side."""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_SCRIPT = os.path.join(ROOT_DIR, "tank_rpc", "server.py")
CLIENT_SCRIPT = os.path.join(ROOT_DIR, "tank_rpc", "client.py")

WINDOW_POSITIONS = ["30,70", "910,70", "30,700", "910,700"]


def wait_for_port(host: str, port: int, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch 1-click Tank Shoot 2D gRPC multiplayer demo")
    parser.add_argument("--players", type=int, default=2, choices=[1, 2, 3, 4], help="Number of client windows (1-4)")
    parser.add_argument("--port", type=int, default=50051, help="gRPC server port (default: 50051)")
    parser.add_argument("--autostart", action="store_true", help="Start match immediately without waiting in LOBBY")
    args = parser.parse_args()

    server_cmd = [sys.executable, SERVER_SCRIPT, "--port", str(args.port)]
    if args.autostart:
        server_cmd.append("--autostart")

    print(f"[DEMO] Starting gRPC Server on port {args.port}...")
    server_proc = subprocess.Popen(server_cmd, cwd=ROOT_DIR)

    client_procs: list[subprocess.Popen] = []
    try:
        if not wait_for_port("127.0.0.1", args.port, timeout=8.0):
            print("[DEMO] ERROR: Server failed to start within 8 seconds.", file=sys.stderr)
            return 1

        print(f"[DEMO] Server ready! Launching {args.players} client window(s)...")
        for i in range(args.players):
            pos = WINDOW_POSITIONS[i % len(WINDOW_POSITIONS)]
            client_cmd = [
                sys.executable,
                CLIENT_SCRIPT,
                "--host",
                "localhost",
                "--port",
                str(args.port),
                "--name",
                f"Player{i + 1}",
                "--autoconnect",
                "--window-pos",
                pos,
            ]
            client_procs.append(subprocess.Popen(client_cmd, cwd=ROOT_DIR))
            time.sleep(0.35)

        print("[DEMO] Demo is running. Close all client windows or press Ctrl+C here to stop.")
        while any(proc.poll() is None for proc in client_procs):
            if server_proc.poll() is not None:
                print("[DEMO] Server exited unexpectedly.")
                break
            time.sleep(0.3)
    except KeyboardInterrupt:
        print("\n[DEMO] Stopping demo...")
    finally:
        for proc in client_procs:
            if proc.poll() is None:
                proc.terminate()
        if server_proc.poll() is None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server_proc.kill()
        for proc in client_procs:
            if proc.poll() is None:
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
