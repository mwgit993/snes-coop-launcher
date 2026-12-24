"""Persistent configuration for SNES Co-op Launcher."""

from __future__ import annotations

import getpass
import json
import os
import platform
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

APP_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = APP_ROOT / "config.json"
DEFAULT_ROMS_DIR = APP_ROOT / "roms"

NETPLAY_PORT = 55435
BEACON_PORT = 55436


@dataclass
class AppConfig:
    nickname: str = field(default_factory=lambda: getpass.getuser() or "Player")
    peer_ip: str = ""
    peer_name: str = ""
    roms_dir: str = str(DEFAULT_ROMS_DIR)
    retroarch_path: str = ""
    core_path: str = ""
    netplay_port: int = NETPLAY_PORT
    beacon_port: int = BEACON_PORT
    last_rom: str = ""
    use_relay_fallback: bool = False
    fullscreen: bool = False
    multitap: bool = False
    local_players: int = 1

    def save(self, path: Path = CONFIG_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> "AppConfig":
        if not path.exists():
            cfg = cls()
            Path(cfg.roms_dir).mkdir(parents=True, exist_ok=True)
            cfg.save(path)
            return cfg
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            valid_keys = {k for k in cls.__dataclass_fields__}
            filtered = {k: v for k, v in data.items() if k in valid_keys}
            cfg = cls(**filtered)
        except Exception:
            cfg = cls()
        Path(cfg.roms_dir).mkdir(parents=True, exist_ok=True)
        return cfg


def get_os_name() -> str:
    sys_name = platform.system().lower()
    if sys_name == "darwin":
        return "macos"
    if sys_name == "windows":
        return "windows"
    return "linux"
