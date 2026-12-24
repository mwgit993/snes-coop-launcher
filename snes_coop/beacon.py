"""Lightweight HTTP discovery beacon over Tailscale for 1-click Join."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import List, Optional


@dataclass
class ActiveSession:
    host_name: str
    host_ip: str
    game_name: str
    rom_filename: str
    rom_sha256: str
    netplay_port: int
    started_at: float
    multitap: bool = False
    host_local_players: int = 1


class HostBeacon:
    """Advertises the currently hosted SNES game on port 55436 (Tailscale)."""

    def __init__(self, port: int = 55436) -> None:
        self.port = port
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._session: Optional[ActiveSession] = None

    def start(self, session: ActiveSession) -> None:
        self.stop()
        self._session = session
        beacon_ref = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path != "/session":
                    self.send_response(404)
                    self.end_headers()
                    return
                payload = json.dumps(asdict(beacon_ref._session)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return  # Keep stdout clean

        self._server = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="snes-coop-beacon",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        self._session = None


def probe_peer_session(
    ip: str,
    beacon_port: int = 55436,
    timeout: float = 0.8,
) -> Optional[ActiveSession]:
    """Check if a peer is currently advertising an active SNES co-op session."""
    if not ip:
        return None
    url = f"http://{ip}:{beacon_port}/session"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
        return ActiveSession(
            host_name=data.get("host_name", "Brother"),
            host_ip=ip,
            game_name=data.get("game_name", "SNES Game"),
            rom_filename=data.get("rom_filename", ""),
            rom_sha256=data.get("rom_sha256", ""),
            netplay_port=int(data.get("netplay_port", 55435)),
            started_at=float(data.get("started_at", time.time())),
            multitap=bool(data.get("multitap", False)),
            host_local_players=int(data.get("host_local_players", 1)),
        )
    except Exception:
        return None


def scan_peers_for_sessions(
    ips: List[str],
    beacon_port: int = 55436,
    timeout: float = 0.7,
) -> List[ActiveSession]:
    """Concurrently probe online Tailscale peers for active hosted games."""
    unique_ips = [ip for ip in dict.fromkeys(ips) if ip]
    if not unique_ips:
        return []

    sessions: List[ActiveSession] = []
    with ThreadPoolExecutor(max_workers=min(8, len(unique_ips))) as pool:
        futures = {
            pool.submit(probe_peer_session, ip, beacon_port, timeout): ip
            for ip in unique_ips
        }
        for fut in as_completed(futures):
            res = fut.result()
            if res is not None:
                sessions.append(res)
    return sessions
