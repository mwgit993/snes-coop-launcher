"""ROM scanner and SHA256 fingerprinting for exact netplay matching."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

SNES_EXTENSIONS = {".sfc", ".smc", ".zip", ".fig", ".swc", ".bs"}

_HASH_CACHE: Dict[str, tuple[float, int, str]] = {}


@dataclass
class RomEntry:
    name: str
    path: Path
    sha256: str
    size_bytes: int

    @property
    def short_hash(self) -> str:
        return self.sha256[:8].upper()

    @property
    def display_title(self) -> str:
        return self.path.stem


def compute_sha256(path: Path) -> str:
    """Compute SHA256 with simple mtime/size caching."""
    stat = path.stat()
    key = str(path.resolve())
    cached = _HASH_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return cached[2]

    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 256)
            if not chunk:
                break
            h.update(chunk)
    digest = h.hexdigest()
    _HASH_CACHE[key] = (stat.st_mtime, stat.st_size, digest)
    return digest


def scan_roms(roms_dir: str | Path) -> List[RomEntry]:
    """Scan a directory (and immediate subdirectories) for SNES ROMs."""
    root = Path(roms_dir)
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
        return []

    entries: List[RomEntry] = []
    for dirpath, _, filenames in os.walk(root):
        for fname in filenames:
            ext = Path(fname).suffix.lower()
            if ext not in SNES_EXTENSIONS:
                continue
            full_path = Path(dirpath) / fname
            try:
                digest = compute_sha256(full_path)
                size = full_path.stat().st_size
                entries.append(
                    RomEntry(
                        name=fname,
                        path=full_path,
                        sha256=digest,
                        size_bytes=size,
                    )
                )
            except OSError:
                continue

    entries.sort(key=lambda r: r.display_title.lower())
    return entries


def find_rom_by_hash(roms: List[RomEntry], sha256: str) -> Optional[RomEntry]:
    if not sha256:
        return None
    target = sha256.lower()
    for rom in roms:
        if rom.sha256.lower() == target:
            return rom
    return None


def find_rom_by_name(roms: List[RomEntry], filename: str) -> Optional[RomEntry]:
    if not filename:
        return None
    target = filename.lower()
    for rom in roms:
        if rom.name.lower() == target or rom.display_title.lower() == Path(target).stem:
            return rom
    return None
