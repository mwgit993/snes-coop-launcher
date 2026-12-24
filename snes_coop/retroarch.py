"""Cross-platform RetroArch + Snes9x core detection, core download, and netplay launch."""

from __future__ import annotations

import io
import os
import platform
import shutil
import subprocess
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .config import APP_ROOT, AppConfig, get_os_name


@dataclass
class RetroArchInfo:
    exe_path: Optional[Path] = None
    core_path: Optional[Path] = None
    is_flatpak: bool = False

    @property
    def ready(self) -> bool:
        return (self.exe_path is not None or self.is_flatpak) and self.core_path is not None


def _core_filename() -> str:
    os_name = get_os_name()
    if os_name == "windows":
        return "snes9x_libretro.dll"
    if os_name == "macos":
        return "snes9x_libretro.dylib"
    return "snes9x_libretro.so"


def _buildbot_core_url() -> str:
    os_name = get_os_name()
    machine = platform.machine().lower()
    if os_name == "windows":
        arch = "x86_64" if "64" in machine or machine in ("amd64", "x86_64") else "x86"
        return f"https://buildbot.libretro.com/nightly/windows/{arch}/latest/snes9x_libretro.dll.zip"
    if os_name == "macos":
        arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64"
        return f"https://buildbot.libretro.com/nightly/apple/osx/{arch}/latest/snes9x_libretro.dylib.zip"
    # Linux
    arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64"
    return f"https://buildbot.libretro.com/nightly/linux/{arch}/latest/snes9x_libretro.so.zip"


def find_retroarch_executable(configured_path: str = "") -> tuple[Optional[Path], bool]:
    """Return (exe_path, is_flatpak)."""
    if configured_path:
        p = Path(configured_path)
        if p.is_file():
            return p, False

    os_name = get_os_name()
    found = shutil.which("retroarch")
    if found:
        return Path(found), False

    candidates: List[Path] = []
    if os_name == "windows":
        home = Path.home()
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        localappdata = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        candidates = [
            Path(r"C:\RetroArch-Win64\retroarch.exe"),
            Path(r"C:\RetroArch\retroarch.exe"),
            appdata / "RetroArch" / "retroarch.exe",
            localappdata / "Programs" / "RetroArch" / "retroarch.exe",
            program_files / "RetroArch" / "retroarch.exe",
            home / "scoop" / "apps" / "retroarch" / "current" / "retroarch.exe",
            Path(r"C:\Program Files (x86)\Steam\steamapps\common\RetroArch\retroarch.exe"),
        ]
    elif os_name == "macos":
        candidates = [
            Path("/Applications/RetroArch.app/Contents/MacOS/RetroArch"),
            Path.home() / "Applications" / "RetroArch.app" / "Contents" / "MacOS" / "RetroArch",
        ]
    else:
        candidates = [
            Path("/usr/bin/retroarch"),
            Path("/usr/local/bin/retroarch"),
            Path("/snap/bin/retroarch"),
        ]

    for cand in candidates:
        if cand.is_file():
            return cand, False

    # Check Linux Flatpak
    if os_name == "linux" and shutil.which("flatpak"):
        try:
            proc = subprocess.run(
                ["flatpak", "info", "org.libretro.RetroArch"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0:
                return None, True
        except Exception:
            pass

    return None, False


def get_core_search_dirs(exe_path: Optional[Path], is_flatpak: bool = False) -> List[Path]:
    os_name = get_os_name()
    home = Path.home()
    dirs: List[Path] = [APP_ROOT / "cores"]

    if exe_path is not None:
        dirs.append(exe_path.parent / "cores")

    if os_name == "windows":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        dirs.extend([
            Path(r"C:\RetroArch-Win64\cores"),
            appdata / "RetroArch" / "cores",
        ])
    elif os_name == "macos":
        dirs.extend([
            home / "Library" / "Application Support" / "RetroArch" / "cores",
            Path("/Applications/RetroArch.app/Contents/Resources/cores"),
        ])
    else:
        if is_flatpak:
            dirs.append(home / ".var" / "app" / "org.libretro.RetroArch" / "config" / "retroarch" / "cores")
        dirs.extend([
            home / ".config" / "retroarch" / "cores",
            Path("/usr/lib/libretro"),
            Path("/usr/lib/x86_64-linux-gnu/libretro"),
            Path("/usr/lib64/libretro"),
            Path("/usr/share/libretro/cores"),
        ])

    # Deduplicate preserving order
    unique: List[Path] = []
    seen = set()
    for d in dirs:
        s = str(d)
        if s not in seen:
            seen.add(s)
            unique.append(d)
    return unique


def find_snes9x_core(
    configured_core: str = "",
    exe_path: Optional[Path] = None,
    is_flatpak: bool = False,
) -> Optional[Path]:
    if configured_core:
        p = Path(configured_core)
        if p.is_file():
            return p

    core_name = _core_filename()
    for d in get_core_search_dirs(exe_path, is_flatpak):
        candidate = d / core_name
        if candidate.is_file():
            return candidate
    return None


def detect_retroarch(cfg: AppConfig) -> RetroArchInfo:
    exe_path, is_flatpak = find_retroarch_executable(cfg.retroarch_path)
    core_path = find_snes9x_core(cfg.core_path, exe_path, is_flatpak)
    return RetroArchInfo(exe_path=exe_path, core_path=core_path, is_flatpak=is_flatpak)


def download_snes9x_core(
    target_dir: Optional[Path] = None,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download the official snes9x_libretro core from Libretro buildbot."""
    dest_dir = target_dir or (APP_ROOT / "cores")
    dest_dir.mkdir(parents=True, exist_ok=True)
    url = _buildbot_core_url()
    if progress_cb:
        progress_cb(f"Downloading Snes9x core from {url}...")

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SNES-Coop-Launcher/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()

    core_name = _core_filename()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(dest_dir)

    core_path = dest_dir / core_name
    if not core_path.is_file():
        raise FileNotFoundError(f"Expected {core_name} in archive, not found.")
    if progress_cb:
        progress_cb(f"Installed Snes9x core to {core_path}")
    return core_path


def write_netplay_override_config(
    cfg: AppConfig,
    mode: str = "host",
    host_local_players: int = 1,
    force_multitap: bool = False,
) -> Path:
    """Write a safe netplay appendconfig with Multitap & multi-local-player support."""
    override_path = APP_ROOT / "retroarch_netplay.cfg"
    mitm = "true" if cfg.use_relay_fallback else "false"
    fullscreen = "true" if cfg.fullscreen else "false"
    nick = (cfg.nickname or "Player").replace('"', "")

    local_count = max(1, min(3, int(cfg.local_players or 1)))
    host_count = max(1, min(3, int(host_local_players or 1)))
    use_multitap = bool(cfg.multitap or force_multitap or local_count >= 2 or (mode == "join" and host_count + local_count > 2))

    # Port 2 device: 257 = SNES Multitap (3-4P), 1 = standard SNES Joypad (2P)
    p2_device = "257" if use_multitap else "1"

    # Assign requested local player device slots (1..4)
    # Host claims slots 1..local_count; Joiner claims next free slots after host_count
    requested = [False, False, False, False]
    if mode == "join":
        start_slot = host_count  # 0-indexed (e.g. host has 1 -> joiner starts at slot 1 = P2)
        for i in range(local_count):
            slot = start_slot + i
            if 0 <= slot < 4:
                requested[slot] = True
    else:
        for i in range(local_count):
            if 0 <= i < 4:
                requested[i] = True

    lines = [
        f'netplay_nickname = "{nick}"',
        f'netplay_ip_port = "{cfg.netplay_port}"',
        'netplay_max_connections = "4"',
        f'netplay_use_mitm_server = "{mitm}"',
        'netplay_public_announce = "false"',
        'netplay_nat_traversal = "false"',
        'netplay_start_as_spectator = "false"',
        'netplay_check_frames = "600"',
        'netplay_input_latency_frames_min = "1"',
        'netplay_input_latency_frames_range = "2"',
        'netplay_allow_slaves = "true"',
        'netplay_require_slaves = "false"',
        'netplay_stateless_mode = "false"',
        'savestate_auto_load = "false"',
        'savestate_auto_save = "false"',
        'rewind_enable = "false"',
        'run_ahead_enabled = "false"',
        f'video_fullscreen = "{fullscreen}"',
        f'input_libretro_device_p2 = "{p2_device}"',
        f'netplay_request_device_p1 = "{"true" if requested[0] else "false"}"',
        f'netplay_request_device_p2 = "{"true" if requested[1] else "false"}"',
        f'netplay_request_device_p3 = "{"true" if requested[2] else "false"}"',
        f'netplay_request_device_p4 = "{"true" if requested[3] else "false"}"',
    ]
    override_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return override_path


def build_launch_command(
    ra: RetroArchInfo,
    cfg: AppConfig,
    rom_path: Path,
    mode: str,
    host_ip: str = "",
    host_local_players: int = 1,
    force_multitap: bool = False,
) -> List[str]:
    """Build the RetroArch CLI command for 'host', 'join', or 'solo'."""
    if not ra.ready:
        raise RuntimeError("RetroArch or Snes9x core is not installed.")

    override_cfg = write_netplay_override_config(
        cfg,
        mode=mode,
        host_local_players=host_local_players,
        force_multitap=force_multitap,
    )

    if ra.is_flatpak:
        cmd: List[str] = ["flatpak", "run", "org.libretro.RetroArch"]
    else:
        assert ra.exe_path is not None
        cmd = [str(ra.exe_path)]

    cmd.extend([
        "-L", str(ra.core_path),
        "--appendconfig", str(override_cfg),
    ])

    nick = cfg.nickname or "Player"
    if mode == "host":
        cmd.extend([
            "--host",
            "--port", str(cfg.netplay_port),
            "--nick", nick,
        ])
    elif mode == "join":
        if not host_ip:
            raise ValueError("Host IP is required to join a game.")
        cmd.extend([
            "--connect", host_ip,
            "--port", str(cfg.netplay_port),
            "--nick", nick,
        ])

    cmd.append(str(rom_path))
    return cmd


def launch_retroarch(
    ra: RetroArchInfo,
    cfg: AppConfig,
    rom_path: Path,
    mode: str,
    host_ip: str = "",
    host_local_players: int = 1,
    force_multitap: bool = False,
) -> subprocess.Popen:
    """Launch RetroArch as a child process."""
    cmd = build_launch_command(
        ra,
        cfg,
        rom_path,
        mode=mode,
        host_ip=host_ip,
        host_local_players=host_local_players,
        force_multitap=force_multitap,
    )
    return subprocess.Popen(cmd)
