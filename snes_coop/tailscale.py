"""Cross-platform Tailscale CLI discovery and peer listing."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class TailscalePeer:
    hostname: str
    dns_name: str
    ip: str
    os_name: str
    online: bool
    is_self: bool = False

    @property
    def label(self) -> str:
        dot = "●" if self.online else "○"
        os_tag = f" ({self.os_name})" if self.os_name else ""
        return f"{dot} {self.hostname}{os_tag} — {self.ip}"


@dataclass
class TailscaleStatus:
    installed: bool = False
    running: bool = False
    cli_path: Optional[str] = None
    self_peer: Optional[TailscalePeer] = None
    peers: List[TailscalePeer] = field(default_factory=list)
    error: str = ""


def find_tailscale_cli() -> Optional[str]:
    """Locate the tailscale CLI binary on Windows, macOS, or Linux."""
    found = shutil.which("tailscale")
    if found:
        return found

    sys_name = platform.system().lower()
    candidates: List[str] = []
    if sys_name == "windows":
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates = [
            os.path.join(program_files, "Tailscale", "tailscale.exe"),
            os.path.join(program_files_x86, "Tailscale", "tailscale.exe"),
        ]
    elif sys_name == "darwin":
        candidates = [
            "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
            "/opt/homebrew/bin/tailscale",
            "/usr/local/bin/tailscale",
        ]
    else:
        candidates = [
            "/usr/bin/tailscale",
            "/usr/local/bin/tailscale",
            "/snap/bin/tailscale",
        ]

    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def _pick_ipv4(ips: List[str]) -> str:
    for ip in ips or []:
        if "." in ip and not ip.startswith("fd"):
            return ip
    return ips[0] if ips else ""


def get_tailscale_status(timeout: float = 4.0) -> TailscaleStatus:
    """Query `tailscale status --json` to get self IP and all Tailnet peers."""
    cli = find_tailscale_cli()
    if not cli:
        return TailscaleStatus(
            installed=False,
            running=False,
            error="Tailscale CLI not found. Install Tailscale and sign in.",
        )

    creationflags = 0
    if platform.system().lower() == "windows":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        proc = subprocess.run(
            [cli, "status", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired:
        return TailscaleStatus(
            installed=True,
            running=False,
            cli_path=cli,
            error="Tailscale status timed out.",
        )
    except Exception as exc:
        return TailscaleStatus(
            installed=True,
            running=False,
            cli_path=cli,
            error=str(exc),
        )

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Tailscale is not running.").strip()
        return TailscaleStatus(
            installed=True,
            running=False,
            cli_path=cli,
            error=err,
        )

    try:
        data = json.loads(proc.stdout)
    except Exception as exc:
        return TailscaleStatus(
            installed=True,
            running=False,
            cli_path=cli,
            error=f"Invalid Tailscale JSON: {exc}",
        )

    backend_state = data.get("BackendState", "")
    running = backend_state == "Running"

    self_info = data.get("Self") or {}
    self_ip = _pick_ipv4(self_info.get("TailscaleIPs") or [])
    self_peer = TailscalePeer(
        hostname=self_info.get("HostName") or "this-device",
        dns_name=(self_info.get("DNSName") or "").rstrip("."),
        ip=self_ip,
        os_name=self_info.get("OS") or "",
        online=bool(self_info.get("Online", running)),
        is_self=True,
    )

    peers: List[TailscalePeer] = []
    for peer_info in (data.get("Peer") or {}).values():
        ip = _pick_ipv4(peer_info.get("TailscaleIPs") or [])
        if not ip:
            continue
        peers.append(
            TailscalePeer(
                hostname=peer_info.get("HostName") or ip,
                dns_name=(peer_info.get("DNSName") or "").rstrip("."),
                ip=ip,
                os_name=peer_info.get("OS") or "",
                online=bool(peer_info.get("Online", False)),
                is_self=False,
            )
        )

    # Sort online peers first, then alphabetically by hostname
    peers.sort(key=lambda p: (not p.online, p.hostname.lower()))

    return TailscaleStatus(
        installed=True,
        running=running,
        cli_path=cli,
        self_peer=self_peer,
        peers=peers,
        error="" if running else f"Tailscale state: {backend_state}",
    )
