"""Cross-platform retro pixel font loader for Tkinter (zero external dependencies)."""

from __future__ import annotations

import ctypes
import shutil
import subprocess
from pathlib import Path
from typing import Tuple

from .config import APP_ROOT, get_os_name

FONTS_DIR = APP_ROOT / "assets" / "fonts"

_loaded = False


def register_bundled_fonts() -> None:
    """Register bundled .ttf fonts for the current process before Tk loads them."""
    global _loaded
    if _loaded or not FONTS_DIR.is_dir():
        return
    _loaded = True

    ttf_files = list(FONTS_DIR.glob("*.ttf"))
    if not ttf_files:
        return

    os_name = get_os_name()
    if os_name == "windows":
        FR_PRIVATE = 0x10
        try:
            gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
            for ttf in ttf_files:
                gdi32.AddFontResourceExW(str(ttf), FR_PRIVATE, 0)
        except Exception:
            pass
    elif os_name == "macos":
        try:
            core_text = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreText.framework/CoreText"
            )
            core_foundation = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
            )
            core_foundation.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
            core_foundation.CFURLCreateFromFileSystemRepresentation.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_long,
                ctypes.c_bool,
            ]
            core_text.CTFontManagerRegisterFontsForURL.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.c_void_p,
            ]
            kCTFontManagerScopeProcess = 1
            for ttf in ttf_files:
                raw = str(ttf.resolve()).encode("utf-8")
                url = core_foundation.CFURLCreateFromFileSystemRepresentation(
                    None, raw, len(raw), False
                )
                if url:
                    core_text.CTFontManagerRegisterFontsForURL(
                        url, kCTFontManagerScopeProcess, None
                    )
        except Exception:
            pass
    else:
        # Linux: copy into user font dir if missing so Fontconfig/Tk picks them up
        try:
            user_fonts = Path.home() / ".local" / "share" / "fonts" / "snes-coop"
            copied = False
            for ttf in ttf_files:
                dest = user_fonts / ttf.name
                if not dest.exists():
                    user_fonts.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ttf, dest)
                    copied = True
            if copied and shutil.which("fc-cache"):
                subprocess.run(["fc-cache", "-f", str(user_fonts)], capture_output=True)
        except Exception:
            pass


def resolve_retro_fonts(root) -> Tuple[str, str, str]:
    """Return (display_font, ui_font, mono_font) available in Tk."""
    import tkinter.font as tkfont

    families = set(tkfont.families(root))
    ui_fallback = "Segoe UI" if get_os_name() == "windows" else "Helvetica"
    mono_fallback = "Consolas" if get_os_name() == "windows" else "Courier New"

    display = "Chakra Petch" if "Chakra Petch" in families else (
        "Space Grotesk" if "Space Grotesk" in families else ui_fallback
    )
    ui = "Space Grotesk" if "Space Grotesk" in families else (
        "Chakra Petch" if "Chakra Petch" in families else ui_fallback
    )
    mono = "JetBrains Mono" if "JetBrains Mono" in families else mono_fallback

    return display, ui, mono
