"""1-Click SNES Co-op Launcher GUI (Windows, macOS, Linux)."""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional

from .beacon import ActiveSession, HostBeacon, scan_peers_for_sessions
from .config import APP_ROOT, AppConfig, get_os_name
from .fonts import register_bundled_fonts, resolve_retro_fonts
from .installer import (
    SystemInfo,
    detect_system,
    install_retroarch,
    install_snes9x_core,
    install_tailscale,
    open_tailscale_app,
)
from .retroarch import (
    RetroArchInfo,
    detect_retroarch,
    launch_retroarch,
)
from .roms import RomEntry, find_rom_by_hash, find_rom_by_name, scan_roms
from .tailscale import TailscaleStatus, get_tailscale_status

# Sleek modern dark gaming palette
BG_MAIN = "#0d0f18"
BG_CARD = "#161926"
BG_CARD_ALT = "#1d2133"
BG_INPUT = "#1f2336"
BG_HOVER = "#2a2f47"
BORDER_SUBTLE = "#262b42"

FG_TEXT = "#eef0f8"
FG_SUBTEXT = "#b4bad0"
FG_MUTED = "#7e85a3"

ACCENT_PURPLE = "#7c5cff"
ACCENT_PURPLE_HOVER = "#9278ff"
ACCENT_GREEN = "#00d29b"
ACCENT_GREEN_HOVER = "#1de4ae"
ACCENT_AMBER = "#f5a623"
ACCENT_AMBER_HOVER = "#ffbb47"
ACCENT_RED = "#ff5470"
ACCENT_RED_HOVER = "#ff7088"

SEARCH_PLACEHOLDER = "Search games..."


def open_folder_in_os(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os_name = get_os_name()
    if os_name == "windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif os_name == "macos":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def bind_hover(btn: tk.Button, normal_bg: str, hover_bg: str) -> None:
    """Add smooth hover feedback to flat Tk buttons."""
    def on_enter(_e) -> None:
        if str(btn.cget("state")) != "disabled":
            btn.config(bg=hover_bg)

    def on_leave(_e) -> None:
        if str(btn.cget("state")) != "disabled":
            btn.config(bg=normal_bg)

    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)


class DepthButton(tk.Canvas):
    """Tactile 3D rounded button with top highlight, bottom bevel depth, and physical press animation."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command,
        bg_parent: str = BG_CARD,
        face: str = ACCENT_PURPLE,
        hover: str = ACCENT_PURPLE_HOVER,
        shadow: str = "#4b32b8",
        highlight: str = "#a892ff",
        fg: str = "#ffffff",
        font=("Chakra Petch", 14, "bold"),
        height: int = 58,
        width: Optional[int] = None,
        radius: int = 12,
        depth: int = 5,
        disabled: bool = False,
    ) -> None:
        kwargs = dict(
            height=height,
            bg=bg_parent,
            highlightthickness=0,
            bd=0,
            cursor="arrow" if disabled else "hand2",
        )
        if width is not None:
            kwargs["width"] = width
        super().__init__(parent, **kwargs)
        self._text = text
        self._command = command
        self._face = face
        self._hover = hover
        self._shadow = shadow
        self._highlight = highlight
        self._fg = fg
        self._font = font
        self._radius = radius
        self._depth = depth
        self._disabled = disabled
        self._fixed_width = width
        self._fixed_height = height
        self._hovered = False
        self._pressed = False

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_style(
        self,
        text: str,
        face: str,
        hover: str,
        shadow: str,
        highlight: str,
        fg: str,
        disabled: Optional[bool] = None,
    ) -> None:
        self._text = text
        self._face = face
        self._hover = hover
        self._shadow = shadow
        self._highlight = highlight
        self._fg = fg
        if disabled is not None:
            self._disabled = disabled
            self.config(cursor="arrow" if disabled else "hand2")
            if disabled:
                self._hovered = False
                self._pressed = False
        self._draw()

    def _on_enter(self, _e=None) -> None:
        if self._disabled:
            return
        self._hovered = True
        self._draw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._pressed = False
        self._draw()

    def _on_press(self, _e=None) -> None:
        if self._disabled:
            return
        self._pressed = True
        self._draw()

    def _on_release(self, event=None) -> None:
        if self._disabled:
            return
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if was_pressed and event is not None:
            w, h = self.winfo_width(), self.winfo_height()
            if 0 <= event.x <= w and 0 <= event.y <= h and self._command:
                self._command()

    def _rounded_rect(self, x1: int, y1: int, x2: int, y2: int, r: int, **kwargs) -> None:
        r = min(r, max(1, (x2 - x1) // 2), max(1, (y2 - y1) // 2))
        pts = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]
        self.create_polygon(pts, smooth=True, splinesteps=24, **kwargs)

    def _draw(self) -> None:
        self.delete("all")
        w = self._fixed_width if (self._fixed_width and self.winfo_width() <= 1) else max(self.winfo_width(), self._fixed_width or 120)
        h = self._fixed_height if self.winfo_height() <= 1 else max(self.winfo_height(), self._fixed_height)
        d = self._depth
        r = self._radius
        press_offset = max(1, d - 1) if self._pressed else 0

        if self._disabled:
            # Flat recessed disabled look
            self._rounded_rect(1, 2, w - 1, h - 2, r, fill="#191c2b", outline="#23273b")
            self.create_text(
                w // 2,
                h // 2,
                text=self._text,
                fill="#4a506b",
                font=self._font,
            )
            return

        # Subtle outer drop shadow under the button
        self._rounded_rect(1, d + 1, w - 1, h - 1, r, fill="#07080f", outline="")

        # Solid 3D bottom bevel / lip (stationary base)
        self._rounded_rect(1, d, w - 1, h - 2, r, fill=self._shadow, outline="")

        # Raised button face (shifts down when pressed!)
        face_top = 1 + press_offset
        face_bot = h - 2 - d + press_offset
        face_col = self._hover if self._hovered else self._face
        self._rounded_rect(1, face_top, w - 1, face_bot, r, fill=face_col, outline="")

        # Crisp top-edge specular sheen
        if w - 2 - 2 * r > 2:
            self.create_line(
                1 + r,
                face_top + 1,
                w - 1 - r,
                face_top + 1,
                fill=self._highlight,
                width=1,
            )

        # Button label centered on the raised face
        cy = (face_top + face_bot) // 2
        self.create_text(
            w // 2,
            cy,
            text=self._text,
            fill=self._fg,
            font=self._font,
        )


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _blend_hex(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * t + 0.5)
    g = int(g1 + (g2 - g1) * t + 0.5)
    b = int(b1 + (b2 - b1) * t + 0.5)
    return f"#{r:02x}{g:02x}{b:02x}"


class SleekScrollbar(tk.Canvas):
    """Minimal dark rounded pill scrollbar that matches the dark theme (no white arrows)."""

    def __init__(
        self,
        parent: tk.Widget,
        command=None,
        bg: str = BG_INPUT,
        thumb: str = "#383f5e",
        thumb_hover: str = "#555f8c",
        thumb_drag: str = ACCENT_PURPLE,
        width: int = 10,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            bg=bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._command = command
        self._bg = bg
        self._thumb = thumb
        self._thumb_hover = thumb_hover
        self._thumb_drag = thumb_drag
        self._lo = 0.0
        self._hi = 1.0
        self._hovered = False
        self._dragging = False
        self._drag_offset = 0.0

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_motion)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, lo, hi) -> None:
        self._lo = float(lo)
        self._hi = float(hi)
        self._draw()

    def _thumb_coords(self) -> tuple[float, float]:
        h = max(self.winfo_height(), 20)
        pad = 4
        track = max(1, h - pad * 2)
        span = max(0.0, self._hi - self._lo)
        if span >= 0.999:
            return 0.0, 0.0
        thumb_h = max(26.0, track * span)
        max_y = track - thumb_h
        frac = self._lo / max(1e-6, 1.0 - span)
        y1 = pad + max_y * frac
        return y1, y1 + thumb_h

    def _draw(self) -> None:
        self.delete("all")
        w = max(self.winfo_width(), 8)
        y1, y2 = self._thumb_coords()
        if y2 <= y1:
            return
        if self._dragging:
            col = self._thumb_drag
        elif self._hovered:
            col = self._thumb_hover
        else:
            col = self._thumb
        x1, x2 = 2, w - 2
        r = max(2, (x2 - x1) / 2)
        # Pill thumb (top cap, center bar, bottom cap)
        self.create_oval(x1, y1, x2, y1 + r * 2, fill=col, outline="")
        self.create_oval(x1, y2 - r * 2, x2, y2, fill=col, outline="")
        if y2 - y1 > r * 2:
            self.create_rectangle(x1, y1 + r, x2, y2 - r, fill=col, outline="")

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self._draw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._draw()

    def _on_press(self, event) -> None:
        y1, y2 = self._thumb_coords()
        if y2 <= y1:
            return
        if y1 <= event.y <= y2:
            self._dragging = True
            self._drag_offset = event.y - y1
        else:
            # Click on track jumps thumb center to click position
            self._dragging = True
            self._drag_offset = (y2 - y1) / 2.0
            self._move_to(event.y)
        self._draw()

    def _on_motion(self, event) -> None:
        if self._dragging:
            self._move_to(event.y)

    def _on_release(self, _e=None) -> None:
        self._dragging = False
        self._draw()

    def _move_to(self, y: float) -> None:
        if not self._command:
            return
        h = max(self.winfo_height(), 20)
        pad = 4
        track = max(1, h - pad * 2)
        span = max(0.0, self._hi - self._lo)
        if span >= 0.999:
            return
        thumb_h = max(26.0, track * span)
        max_y = max(1.0, track - thumb_h)
        new_y1 = max(pad, min(pad + max_y, y - self._drag_offset))
        frac = (new_y1 - pad) / max_y
        self._command("moveto", frac * (1.0 - span))


class ToggleSwitch(tk.Frame):
    """Modern animated pill toggle switch drawn on Canvas."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        variable: tk.BooleanVar,
        command=None,
        bg: str = BG_CARD,
        fg: str = FG_SUBTEXT,
        on_color: str = ACCENT_PURPLE,
        off_color: str = "#2b3048",
        font_family: str = "Pixelify Sans",
    ) -> None:
        super().__init__(parent, bg=bg, cursor="hand2")
        self.variable = variable
        self.command = command
        self.bg = bg
        self.fg = fg
        self.on_color = on_color
        self.off_color = off_color
        self._hovered = False
        self._pos = 1.0 if self.variable.get() else 0.0
        self._anim_job: Optional[str] = None

        self.canvas = tk.Canvas(
            self,
            width=38,
            height=20,
            bg=bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.canvas.pack(side=tk.LEFT, padx=(0, 8))

        self.label = tk.Label(
            self,
            text=text,
            font=(font_family, 9),
            fg=fg,
            bg=bg,
            cursor="hand2",
        )
        self.label.pack(side=tk.LEFT)

        for widget in (self, self.canvas, self.label):
            widget.bind("<Button-1>", self._toggle)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

        self._draw()

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self.label.config(fg=FG_TEXT)
        self._draw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self.label.config(fg=self.fg)
        self._draw()

    def _toggle(self, _e=None) -> None:
        self.variable.set(not self.variable.get())
        self._animate_to(1.0 if self.variable.get() else 0.0)
        if self.command:
            self.command()

    def _animate_to(self, target: float) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

        start = self._pos
        steps = 9
        state = {"step": 0}

        def tick() -> None:
            state["step"] += 1
            t = state["step"] / steps
            # Smooth ease-out cubic
            eased = 1.0 - (1.0 - t) ** 3
            self._pos = start + (target - start) * eased
            self._draw()
            if state["step"] < steps:
                self._anim_job = self.after(14, tick)
            else:
                self._pos = target
                self._anim_job = None
                self._draw()

        tick()

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        t = self._pos
        w, h = 38, 20
        r = h // 2

        off_fill = "#363c59" if self._hovered else self.off_color
        on_fill = ACCENT_PURPLE_HOVER if self._hovered else self.on_color
        off_outline = "#464d70" if self._hovered else "#353b57"

        track_fill = _blend_hex(off_fill, on_fill, t)
        track_outline = _blend_hex(off_outline, on_fill, t)

        # Rounded pill track
        c.create_oval(1, 1, h - 1, h - 1, fill=track_fill, outline=track_outline)
        c.create_oval(w - h + 1, 1, w - 1, h - 1, fill=track_fill, outline=track_outline)
        c.create_rectangle(r, 1, w - r, h - 1, fill=track_fill, outline=track_fill)
        c.create_line(r, 1, w - r, 1, fill=track_outline)
        c.create_line(r, h - 1, w - r, h - 1, fill=track_outline)

        # Smoothly gliding circular knob
        pad = 3
        knob_d = h - pad * 2
        kx = pad + (w - pad * 2 - knob_d) * t
        knob_fill = _blend_hex("#cfd4e8", "#ffffff", t)
        c.create_oval(kx, pad, kx + knob_d, pad + knob_d, fill=knob_fill, outline="")


class SnesCoopApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("SNES Co-op")
        self.root.geometry("820x750")
        self.root.minsize(720, 640)
        self.root.configure(bg=BG_MAIN)
        self._apply_window_icon()

        self.font_display, self.font_ui, self.font_mono = resolve_retro_fonts(self.root)

        self.cfg = AppConfig.load()
        self.sys_info: SystemInfo = detect_system()
        self.ts_status = TailscaleStatus()
        self.ra_info = RetroArchInfo()
        self.roms: List[RomEntry] = []
        self.filtered_roms: List[RomEntry] = []
        self.live_sessions: List[ActiveSession] = []

        self.beacon = HostBeacon(port=self.cfg.beacon_port)
        self.active_proc: Optional[subprocess.Popen] = None
        self.is_hosting = False
        self._installing = False
        self._force_show_setup = False
        self._search_has_placeholder = True
        self._closing = False

        self._configure_styles()
        self._build_ui()

        # Initial refresh
        self.refresh_roms()
        self.refresh_environment_async()

        # Periodic live-session poll every 3 seconds
        self.root.after(1500, self._poll_sessions_loop)
        self.root.after(1000, self._watch_process_loop)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_window_icon(self) -> None:
        """Apply custom SNES controller icon to titlebar and taskbar."""
        assets_dir = APP_ROOT / "assets"
        ico_path = assets_dir / "icon.ico"
        png_path = assets_dir / "icon.png"

        if get_os_name() == "windows" and ico_path.is_file():
            # Use native multi-res .ico on Windows (don't overwrite with iconphoto,
            # which downscales a single PNG fuzzily for the taskbar/titlebar)
            try:
                self.root.iconbitmap(default=str(ico_path))
                return
            except Exception:
                pass
        if png_path.is_file():
            try:
                self._icon_photo = tk.PhotoImage(file=str(png_path))
                self.root.iconphoto(True, self._icon_photo)
            except Exception:
                pass

    def _configure_styles(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Sleek.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=FG_TEXT,
            bordercolor=BORDER_SUBTLE,
            lightcolor=BORDER_SUBTLE,
            darkcolor=BORDER_SUBTLE,
            arrowcolor=FG_SUBTEXT,
            padding=6,
        )
        style.map(
            "Sleek.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            selectbackground=[("readonly", BG_INPUT)],
            selectforeground=[("readonly", FG_TEXT)],
        )
        self.root.option_add("*TCombobox*Listbox.background", BG_INPUT)
        self.root.option_add("*TCombobox*Listbox.foreground", FG_TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_PURPLE)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.font", (self.font_ui, 10))

    def _make_card(
        self,
        parent: tk.Widget,
        bg: str = BG_CARD,
        border: str = BORDER_SUBTLE,
        padx: int = 16,
        pady: int = 14,
    ) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=bg,
            highlightbackground=border,
            highlightthickness=1,
            padx=padx,
            pady=pady,
        )

    def _make_pill_button(
        self,
        parent: tk.Widget,
        text: str,
        command,
        bg: str = BG_INPUT,
        hover_bg: str = BG_HOVER,
        fg: str = FG_SUBTEXT,
        font_size: int = 9,
        padx: int = 10,
        pady: int = 4,
        use_display: bool = False,
    ) -> tk.Button:
        family = self.font_display if use_display else self.font_ui
        btn = tk.Button(
            parent,
            text=text,
            font=(family, font_size, "bold"),
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            relief=tk.FLAT,
            bd=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            command=command,
        )
        bind_hover(btn, bg, hover_bg)
        return btn

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=BG_MAIN, padx=24, pady=18)
        container.pack(fill=tk.BOTH, expand=True)

        # --- Header ---
        header = tk.Frame(container, bg=BG_MAIN)
        header.pack(fill=tk.X, pady=(0, 14))

        title_col = tk.Frame(header, bg=BG_MAIN)
        title_col.pack(side=tk.LEFT)

        title_row = tk.Frame(title_col, bg=BG_MAIN)
        title_row.pack(anchor="w")
        tk.Label(
            title_row,
            text="SNES",
            font=(self.font_display, 22, "bold"),
            fg=ACCENT_PURPLE,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)
        tk.Label(
            title_row,
            text=" CO-OP",
            font=(self.font_display, 22, "bold"),
            fg=FG_TEXT,
            bg=BG_MAIN,
        ).pack(side=tk.LEFT)

        tk.Label(
            title_col,
            text=f"Tailscale Netplay  •  {self.sys_info.os_label}",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg=BG_MAIN,
        ).pack(anchor="w", pady=(2, 0))

        # Status pills on the right (clickable to toggle Setup Check panel)
        status_col = tk.Frame(header, bg=BG_MAIN)
        status_col.pack(side=tk.RIGHT, anchor="e")

        self.ts_badge = tk.Label(
            status_col,
            text="● Checking Tailscale...",
            font=(self.font_mono, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.ts_badge.pack(anchor="e", pady=(0, 5))
        self.ts_badge.bind("<Button-1>", lambda _e: self._toggle_setup_panel())

        self.ra_badge = tk.Label(
            status_col,
            text="● Checking RetroArch...",
            font=(self.font_mono, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.ra_badge.pack(anchor="e")
        self.ra_badge.bind("<Button-1>", lambda _e: self._toggle_setup_panel())

        # --- OS-Aware Setup & Requirements Card (auto-shown when anything is missing) ---
        self.setup_card = self._make_card(
            container, bg="#1b1829", border=ACCENT_AMBER, padx=16, pady=12
        )

        setup_top = tk.Frame(self.setup_card, bg="#1b1829")
        setup_top.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            setup_top,
            text=f"SETUP CHECK  •  {self.sys_info.os_label}",
            font=(self.font_display, 10, "bold"),
            fg=ACCENT_AMBER,
            bg="#1b1829",
        ).pack(side=tk.LEFT)

        self.recheck_btn = self._make_pill_button(
            setup_top,
            "↻ Re-check",
            self.refresh_environment_async,
            bg=BG_INPUT,
            hover_bg=BG_HOVER,
            fg=FG_TEXT,
        )
        self.recheck_btn.pack(side=tk.RIGHT, padx=(6, 0))

        self.install_all_btn = self._make_pill_button(
            setup_top,
            "⬇ Install All Missing",
            self.on_install_all_click,
            bg=ACCENT_AMBER,
            hover_bg=ACCENT_AMBER_HOVER,
            fg="#181100",
        )

        self.ra_req_label, self.ra_req_btn = self._build_req_row(
            self.setup_card, "RetroArch", self.on_install_retroarch_click
        )
        self.core_req_label, self.core_req_btn = self._build_req_row(
            self.setup_card, "Snes9x Core", self.on_install_core_click
        )
        self.ts_req_label, self.ts_req_btn = self._build_req_row(
            self.setup_card, "Tailscale", self.on_tailscale_action_click
        )

        self.setup_log_label = tk.Label(
            self.setup_card,
            text="",
            font=(self.font_mono, 8),
            fg=FG_MUTED,
            bg="#1b1829",
            anchor="w",
        )
        self.setup_log_label.pack(fill=tk.X, pady=(6, 0))

        # --- Hero Single 1-Click Tactile Button ---
        self.actions_card = self._make_card(container, padx=16, pady=14)
        self.actions_card.pack(fill=tk.X, pady=(0, 12))

        self.main_btn = DepthButton(
            self.actions_card,
            text="▶  HOST GAME",
            command=self.on_primary_action_click,
            bg_parent=BG_CARD,
            face=ACCENT_PURPLE,
            hover=ACCENT_PURPLE_HOVER,
            shadow="#482fb5",
            highlight="#ae9aff",
            fg="#ffffff",
            font=(self.font_display, 14, "bold"),
            height=58,
            radius=12,
            depth=5,
        )
        self.main_btn.pack(fill=tk.X)

        self.status_line = tk.Label(
            self.actions_card,
            text="Pick a game below and press HOST GAME — or wait for your brother to host.",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            anchor="w",
        )
        self.status_line.pack(fill=tk.X, pady=(10, 0))

        # --- Connection & Preferences Card ---
        peer_card = self._make_card(container, padx=16, pady=12)
        peer_card.pack(fill=tk.X, pady=(0, 12))

        peer_top = tk.Frame(peer_card, bg=BG_CARD)
        peer_top.pack(fill=tk.X)

        tk.Label(
            peer_top,
            text="CONNECTION",
            font=(self.font_display, 9, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)

        refresh_peers_btn = self._make_pill_button(
            peer_top,
            "↻ Refresh Peers",
            self.refresh_environment_async,
            bg=BG_INPUT,
            hover_bg=BG_HOVER,
            fg=FG_SUBTEXT,
            font_size=8,
            padx=8,
            pady=2,
        )
        refresh_peers_btn.pack(side=tk.RIGHT)

        peer_row = tk.Frame(peer_card, bg=BG_CARD)
        peer_row.pack(fill=tk.X, pady=(8, 0))

        self.peer_var = tk.StringVar(value=self.cfg.peer_ip)
        self.peer_combo = ttk.Combobox(
            peer_row,
            textvariable=self.peer_var,
            font=(self.font_ui, 10),
            style="Sleek.TCombobox",
        )
        self.peer_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12))
        self.peer_combo.bind("<<ComboboxSelected>>", self._on_peer_changed)
        self.peer_combo.bind("<FocusOut>", self._on_peer_changed)

        tk.Label(
            peer_row,
            text="Name",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side=tk.LEFT, padx=(0, 6))

        nick_wrap = tk.Frame(
            peer_row,
            bg=BG_INPUT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=8,
            pady=5,
        )
        nick_wrap.pack(side=tk.LEFT)
        self.nick_var = tk.StringVar(value=self.cfg.nickname)
        nick_entry = tk.Entry(
            nick_wrap,
            textvariable=self.nick_var,
            font=(self.font_ui, 10),
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief=tk.FLAT,
            bd=0,
            width=13,
        )
        nick_entry.pack()
        nick_entry.bind("<FocusOut>", self._save_settings)

        opts_row = tk.Frame(peer_card, bg=BG_CARD)
        opts_row.pack(fill=tk.X, pady=(12, 0))

        self.fullscreen_var = tk.BooleanVar(value=self.cfg.fullscreen)
        ToggleSwitch(
            opts_row,
            text="Fullscreen",
            variable=self.fullscreen_var,
            command=self._save_settings,
            bg=BG_CARD,
            fg=FG_SUBTEXT,
            font_family=self.font_ui,
        ).pack(side=tk.LEFT, padx=(0, 20))

        self.multitap_var = tk.BooleanVar(value=self.cfg.multitap)
        self.multitap_toggle = ToggleSwitch(
            opts_row,
            text="Multitap (3–4P)",
            variable=self.multitap_var,
            command=self._on_multitap_toggled,
            bg=BG_CARD,
            fg=FG_SUBTEXT,
            font_family=self.font_ui,
        )
        self.multitap_toggle.pack(side=tk.LEFT, padx=(0, 12))

        # Local players tactile 3D number buttons right next to Multitap (enabled only when Multitap is ON)
        local_wrap = tk.Frame(opts_row, bg=BG_CARD)
        local_wrap.pack(side=tk.LEFT)

        self.local_players_label = tk.Label(
            local_wrap,
            text="Local:",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.local_players_label.pack(side=tk.LEFT, padx=(0, 6))

        initial_local = max(1, min(3, int(self.cfg.local_players or 1)))
        if not self.cfg.multitap:
            initial_local = 1
        self.local_players_var = tk.IntVar(value=initial_local)
        self._local_player_btns: dict[int, DepthButton] = {}
        for count in (1, 2, 3):
            b = DepthButton(
                local_wrap,
                text=str(count),
                command=lambda c=count: self._set_local_players(c),
                bg_parent=BG_CARD,
                face=BG_INPUT,
                hover=BG_HOVER,
                shadow="#0f111c",
                highlight="#3a4161",
                fg=FG_SUBTEXT,
                font=(self.font_display, 10, "bold"),
                width=34,
                height=30,
                radius=7,
                depth=3,
                disabled=not self.cfg.multitap,
            )
            b.pack(side=tk.LEFT, padx=2)
            self._local_player_btns[count] = b
        self._refresh_local_player_pills()

        self.relay_var = tk.BooleanVar(value=self.cfg.use_relay_fallback)
        ToggleSwitch(
            opts_row,
            text="Relay Fallback",
            variable=self.relay_var,
            command=self._save_settings,
            bg=BG_CARD,
            fg=FG_MUTED,
            font_family=self.font_ui,
        ).pack(side=tk.RIGHT)

        # --- Games Library Card ---
        roms_card = self._make_card(container, padx=16, pady=12)
        roms_card.pack(fill=tk.BOTH, expand=True)

        roms_top = tk.Frame(roms_card, bg=BG_CARD)
        roms_top.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            roms_top,
            text="GAMES LIBRARY",
            font=(self.font_display, 9, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)

        self.rom_count_label = tk.Label(
            roms_top,
            text="",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.rom_count_label.pack(side=tk.LEFT, padx=(8, 0))

        self._make_pill_button(
            roms_top,
            "↻ Scan",
            self.refresh_roms,
            font_size=8,
            padx=8,
            pady=2,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        self._make_pill_button(
            roms_top,
            "📁 ROMs Folder",
            lambda: open_folder_in_os(Path(self.cfg.roms_dir)),
            font_size=8,
            padx=8,
            pady=2,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        self._make_pill_button(
            roms_top,
            "Change Folder",
            self.on_change_roms_folder,
            fg=FG_MUTED,
            font_size=8,
            padx=8,
            pady=2,
        ).pack(side=tk.RIGHT)

        # --- Sleek Search Bar pinned to the bottom of Games Library (packed BEFORE list so it never clips!) ---
        search_bar = tk.Frame(
            roms_card,
            bg=BG_INPUT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=10,
            pady=6,
        )
        search_bar.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))

        tk.Label(
            search_bar,
            text="🔍",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg=BG_INPUT,
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.search_var = tk.StringVar(value=SEARCH_PLACEHOLDER)
        self.search_entry = tk.Entry(
            search_bar,
            textvariable=self.search_var,
            font=(self.font_ui, 10),
            bg=BG_INPUT,
            fg=FG_MUTED,
            insertbackground=FG_TEXT,
            relief=tk.FLAT,
            bd=0,
        )
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self.search_entry.bind("<KeyRelease>", lambda _e: self._apply_rom_filter())
        self.search_entry.bind("<Escape>", lambda _e: self._clear_search())
        self.search_entry.bind("<Return>", lambda _e: self.on_host_click())

        self.clear_search_btn = tk.Button(
            search_bar,
            text="✕",
            font=(self.font_ui, 8, "bold"),
            bg=BG_INPUT,
            fg=FG_MUTED,
            activebackground=BG_HOVER,
            activeforeground=FG_TEXT,
            relief=tk.FLAT,
            bd=0,
            padx=6,
            cursor="hand2",
            command=self._clear_search,
        )
        # Packed only when a search query is active

        # Game list (fills remaining vertical space cleanly above the search bar)
        list_frame = tk.Frame(
            roms_card,
            bg=BG_INPUT,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
        )
        list_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        scrollbar = SleekScrollbar(
            list_frame,
            bg=BG_INPUT,
            width=10,
        )
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 2), pady=2)

        self.rom_listbox = tk.Listbox(
            list_frame,
            height=5,
            font=(self.font_ui, 10),
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT_PURPLE,
            selectforeground="#ffffff",
            activestyle="none",
            borderwidth=0,
            highlightthickness=0,
            yscrollcommand=scrollbar.set,
        )
        self.rom_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 4), pady=6)
        scrollbar._command = self.rom_listbox.yview
        self.rom_listbox.bind("<Double-Button-1>", lambda _e: self.on_host_click())

    def _build_req_row(
        self,
        parent: tk.Frame,
        name: str,
        command,
    ) -> tuple[tk.Label, tk.Button]:
        row = tk.Frame(parent, bg="#1b1829")
        row.pack(fill=tk.X, pady=3)
        lbl = tk.Label(
            row,
            text=f"  ○ {name}: Checking...",
            font=(self.font_ui, 9),
            fg=FG_MUTED,
            bg="#1b1829",
            anchor="w",
        )
        lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
        btn = self._make_pill_button(
            row,
            f"Install {name}",
            command,
            bg=ACCENT_PURPLE,
            hover_bg=ACCENT_PURPLE_HOVER,
            fg="#ffffff",
        )
        return lbl, btn

    # --- Search Bar ---

    def _get_search_query(self) -> str:
        if self._search_has_placeholder:
            return ""
        return self.search_var.get().strip().lower()

    def _on_search_focus_in(self, _event=None) -> None:
        if self._search_has_placeholder:
            self._search_has_placeholder = False
            self.search_var.set("")
            self.search_entry.config(fg=FG_TEXT)

    def _on_search_focus_out(self, _event=None) -> None:
        if not self.search_var.get().strip():
            self._search_has_placeholder = True
            self.search_var.set(SEARCH_PLACEHOLDER)
            self.search_entry.config(fg=FG_MUTED)
            self.clear_search_btn.pack_forget()

    def _clear_search(self) -> None:
        self._search_has_placeholder = False
        self.search_var.set("")
        self.search_entry.config(fg=FG_TEXT)
        self.clear_search_btn.pack_forget()
        self._apply_rom_filter()
        self.search_entry.focus_set()

    def _apply_rom_filter(self) -> None:
        query = self._get_search_query()
        if query:
            if not self.clear_search_btn.winfo_manager():
                self.clear_search_btn.pack(side=tk.RIGHT)
            self.filtered_roms = [
                r
                for r in self.roms
                if query in r.display_title.lower()
                or query in r.name.lower()
                or query in r.short_hash.lower()
            ]
        else:
            if self.clear_search_btn.winfo_manager():
                self.clear_search_btn.pack_forget()
            self.filtered_roms = list(self.roms)

        self.rom_listbox.delete(0, tk.END)

        if not self.roms:
            self.rom_count_label.config(text="(0 games)")
            self.rom_listbox.insert(
                tk.END,
                "  No SNES ROMs yet — click '📁 ROMs Folder' and drop .sfc / .smc / .zip files here.",
            )
            return

        if query:
            self.rom_count_label.config(
                text=f"({len(self.filtered_roms)} of {len(self.roms)} games)"
            )
        else:
            unit = "game" if len(self.roms) == 1 else "games"
            self.rom_count_label.config(text=f"({len(self.roms)} {unit})")

        if not self.filtered_roms:
            self.rom_listbox.insert(
                tk.END,
                f"  No games matching '{query}'.",
            )
            return

        selected_idx = 0
        for idx, rom in enumerate(self.filtered_roms):
            self.rom_listbox.insert(
                tk.END,
                f"  {rom.display_title}    [{rom.short_hash}]",
            )
            if rom.name == self.cfg.last_rom:
                selected_idx = idx
        self.rom_listbox.selection_set(selected_idx)
        self.rom_listbox.see(selected_idx)

    # --- State & Refresh ---

    def _set_status(self, text: str, color: str = FG_MUTED) -> None:
        self.status_line.config(text=text, fg=color)

    def _set_setup_log(self, text: str) -> None:
        if not self._closing:
            self.root.after(0, lambda: self.setup_log_label.config(text=text))

    def _toggle_setup_panel(self) -> None:
        self._force_show_setup = not self._force_show_setup
        self._refresh_setup_card_visibility()

    def _refresh_setup_card_visibility(self) -> None:
        ra_ok = self.ra_info.exe_path is not None or self.ra_info.is_flatpak
        core_ok = self.ra_info.core_path is not None
        ts_ok = self.ts_status.running
        needs_attention = not (ra_ok and core_ok and ts_ok)

        should_show = needs_attention or self._force_show_setup or self._installing
        is_packed = bool(self.setup_card.winfo_manager())
        if should_show:
            if not is_packed:
                self.setup_card.pack(fill=tk.X, pady=(0, 12), before=self.actions_card)
        else:
            if is_packed:
                self.setup_card.pack_forget()

    def _set_install_buttons_state(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        for btn in (
            self.ra_req_btn,
            self.core_req_btn,
            self.ts_req_btn,
            self.install_all_btn,
            self.recheck_btn,
        ):
            btn.config(state=state)

    def _on_multitap_toggled(self) -> None:
        if not self.multitap_var.get():
            self.local_players_var.set(1)
        self._refresh_local_player_pills()
        self._save_settings()

    def _set_local_players(self, count: int) -> None:
        if not self.multitap_var.get():
            return
        self.local_players_var.set(count)
        self._refresh_local_player_pills()
        self._save_settings()

    def _refresh_local_player_pills(self) -> None:
        enabled = bool(self.multitap_var.get())
        current = self.local_players_var.get()
        self.local_players_label.config(fg=FG_SUBTEXT if enabled else "#4a506b")
        for count, btn in self._local_player_btns.items():
            if not enabled:
                btn.set_style(
                    text=str(count),
                    face=BG_INPUT,
                    hover=BG_INPUT,
                    shadow="#0f111c",
                    highlight="#262b42",
                    fg="#4a506b",
                    disabled=True,
                )
            elif count == current:
                btn.set_style(
                    text=str(count),
                    face=ACCENT_PURPLE,
                    hover=ACCENT_PURPLE_HOVER,
                    shadow="#482fb5",
                    highlight="#ae9aff",
                    fg="#ffffff",
                    disabled=False,
                )
            else:
                btn.set_style(
                    text=str(count),
                    face="#252940",
                    hover="#313754",
                    shadow="#121424",
                    highlight="#3d4466",
                    fg=FG_SUBTEXT,
                    disabled=False,
                )

    def _save_settings(self, _event=None) -> None:
        self.cfg.nickname = self.nick_var.get().strip() or "Player"
        self.cfg.fullscreen = bool(self.fullscreen_var.get())
        self.cfg.use_relay_fallback = bool(self.relay_var.get())
        self.cfg.multitap = bool(self.multitap_var.get())
        self.cfg.local_players = max(1, min(3, int(self.local_players_var.get())))
        ip = self._extract_selected_peer_ip()
        if ip:
            self.cfg.peer_ip = ip
        self.cfg.save()

    def _extract_selected_peer_ip(self) -> str:
        raw = self.peer_var.get().strip()
        if not raw:
            return ""
        if "—" in raw:
            return raw.split("—")[-1].strip()
        return raw

    def _on_peer_changed(self, _event=None) -> None:
        self._save_settings()

    def refresh_roms(self) -> None:
        self.roms = scan_roms(self.cfg.roms_dir)
        self._apply_rom_filter()

    def on_change_roms_folder(self) -> None:
        chosen = filedialog.askdirectory(
            title="Select your SNES ROMs folder",
            initialdir=self.cfg.roms_dir,
        )
        if chosen:
            self.cfg.roms_dir = chosen
            self.cfg.save()
            self.refresh_roms()

    def refresh_environment_async(self) -> None:
        def worker() -> None:
            ts = get_tailscale_status()
            ra = detect_retroarch(self.cfg)
            if not self._closing:
                self.root.after(0, lambda: self._apply_env_status(ts, ra))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_env_status(self, ts: TailscaleStatus, ra: RetroArchInfo) -> None:
        self.ts_status = ts
        self.ra_info = ra

        ra_installed = ra.exe_path is not None or ra.is_flatpak
        core_installed = ra.core_path is not None

        if ts.running and ts.self_peer:
            self.ts_badge.config(
                text=f"● Tailscale  {ts.self_peer.ip}",
                fg=ACCENT_GREEN,
            )
        elif ts.installed:
            self.ts_badge.config(
                text="○ Tailscale Offline — Click to Fix",
                fg=ACCENT_AMBER,
            )
        else:
            self.ts_badge.config(
                text="○ Tailscale Missing — Click to Install",
                fg=ACCENT_RED,
            )

        if ra.ready:
            self.ra_badge.config(
                text="● RetroArch + Snes9x Ready",
                fg=ACCENT_GREEN,
            )
        elif ra_installed:
            self.ra_badge.config(
                text="○ Snes9x Core Missing — Click to Install",
                fg=ACCENT_AMBER,
            )
        else:
            self.ra_badge.config(
                text="○ RetroArch Missing — Click to Install",
                fg=ACCENT_RED,
            )

        missing_count = 0

        if ra_installed:
            where = "Flatpak" if ra.is_flatpak else str(ra.exe_path)
            self.ra_req_label.config(text=f"  ✓ RetroArch: Installed ({where})", fg=ACCENT_GREEN)
            self.ra_req_btn.pack_forget()
        else:
            missing_count += 1
            self.ra_req_label.config(text="  ✗ RetroArch: Not installed", fg=ACCENT_RED)
            self.ra_req_btn.config(text="⬇ Install RetroArch", bg=ACCENT_PURPLE, fg="#ffffff")
            self.ra_req_btn.pack(side=tk.RIGHT)

        if core_installed:
            self.core_req_label.config(text="  ✓ Snes9x Core: Installed", fg=ACCENT_GREEN)
            self.core_req_btn.pack_forget()
        else:
            missing_count += 1
            self.core_req_label.config(text="  ✗ Snes9x Core: Not installed", fg=ACCENT_AMBER)
            self.core_req_btn.config(text="⬇ Install Snes9x Core", bg=ACCENT_PURPLE, fg="#ffffff")
            self.core_req_btn.pack(side=tk.RIGHT)

        if ts.running and ts.self_peer:
            self.ts_req_label.config(
                text=f"  ✓ Tailscale: Connected ({ts.self_peer.ip})", fg=ACCENT_GREEN
            )
            self.ts_req_btn.pack_forget()
        elif ts.installed:
            self.ts_req_label.config(
                text="  ○ Tailscale: Installed, not signed in", fg=ACCENT_AMBER
            )
            self.ts_req_btn.config(text="Open / Sign In", bg=ACCENT_AMBER, fg="#1a1200")
            self.ts_req_btn.pack(side=tk.RIGHT)
        else:
            missing_count += 1
            self.ts_req_label.config(text="  ✗ Tailscale: Not installed", fg=ACCENT_RED)
            self.ts_req_btn.config(text="⬇ Install Tailscale", bg=ACCENT_PURPLE, fg="#ffffff")
            self.ts_req_btn.pack(side=tk.RIGHT)

        if missing_count >= 2:
            self.install_all_btn.pack(side=tk.RIGHT)
        else:
            self.install_all_btn.pack_forget()

        self._refresh_setup_card_visibility()

        labels = [p.label for p in ts.peers]
        self.peer_combo["values"] = labels
        if self.cfg.peer_ip:
            matched = next((p.label for p in ts.peers if p.ip == self.cfg.peer_ip), None)
            if matched:
                self.peer_var.set(matched)
            elif not self.peer_var.get():
                self.peer_var.set(self.cfg.peer_ip)
        elif labels:
            self.peer_var.set(labels[0])
            self._save_settings()

    # --- 1-Click Install Handlers ---

    def _run_install_task(self, title: str, fn) -> None:
        if self._installing:
            return
        self._installing = True
        self._set_install_buttons_state(False)
        self._set_setup_log(f"{title}...")
        self._set_status(f"{title}...", ACCENT_AMBER)

        def worker() -> None:
            ok = False
            try:
                ok = bool(fn())
            except Exception as exc:
                self._set_setup_log(f"Error: {exc}")
            finally:
                if not self._closing:
                    self.root.after(0, lambda: self._on_install_finished(title, ok))

        threading.Thread(target=worker, daemon=True).start()

    def _on_install_finished(self, title: str, ok: bool) -> None:
        self._installing = False
        self._set_install_buttons_state(True)
        if ok:
            self._set_setup_log(f"{title} — done!")
            self._set_status(f"{title} finished!", ACCENT_GREEN)
        else:
            self._set_status(f"{title} needs attention (see Setup Check).", ACCENT_AMBER)
        self.refresh_environment_async()

    def on_install_retroarch_click(self) -> None:
        self._run_install_task(
            "Installing RetroArch",
            lambda: install_retroarch(self.sys_info, self._set_setup_log),
        )

    def on_install_core_click(self) -> None:
        self._run_install_task(
            "Installing Snes9x Core",
            lambda: install_snes9x_core(self.cfg, self.sys_info, self._set_setup_log),
        )

    def on_tailscale_action_click(self) -> None:
        if self.ts_status.installed:
            open_tailscale_app(self.sys_info, self._set_setup_log)
            self._set_status("Sign in to Tailscale, then click Re-check.", ACCENT_AMBER)
        else:
            self._run_install_task(
                "Installing Tailscale",
                lambda: install_tailscale(self.sys_info, self._set_setup_log),
            )

    def on_install_all_click(self) -> None:
        def install_all() -> bool:
            all_ok = True
            if self.ra_info.exe_path is None and not self.ra_info.is_flatpak:
                all_ok = install_retroarch(self.sys_info, self._set_setup_log) and all_ok
            if self.ra_info.core_path is None:
                all_ok = install_snes9x_core(self.cfg, self.sys_info, self._set_setup_log) and all_ok
            if not self.ts_status.installed:
                all_ok = install_tailscale(self.sys_info, self._set_setup_log) and all_ok
            return all_ok

        self._run_install_task("Installing missing components", install_all)

    # --- Live Session Discovery Loop ---

    def _poll_sessions_loop(self) -> None:
        if self._closing:
            return
        if not self.is_hosting:
            candidate_ips: List[str] = []
            selected_ip = self._extract_selected_peer_ip()
            if selected_ip:
                candidate_ips.append(selected_ip)
            for p in self.ts_status.peers:
                if p.online:
                    candidate_ips.append(p.ip)

            if candidate_ips:
                def worker(ips: List[str]) -> None:
                    found = scan_peers_for_sessions(ips, beacon_port=self.cfg.beacon_port)
                    if not self._closing:
                        self.root.after(0, lambda: self._update_live_sessions(found))

                threading.Thread(target=worker, args=(candidate_ips,), daemon=True).start()

        self.root.after(3000, self._poll_sessions_loop)

    def _update_primary_button(self) -> None:
        """Transform the single 1-click button based on live state (Host / Stop / Join)."""
        if self.is_hosting:
            self.main_btn.set_style(
                text="■  STOP HOSTING",
                face=ACCENT_RED,
                hover=ACCENT_RED_HOVER,
                shadow="#a8203a",
                highlight="#ff8fa1",
                fg="#ffffff",
            )
        elif self.live_sessions:
            s = self.live_sessions[0]
            game_short = s.game_name if len(s.game_name) <= 28 else s.game_name[:25] + "..."
            self.main_btn.set_style(
                text=f"⚡  JOIN {s.host_name.upper()}  •  {game_short}",
                face=ACCENT_GREEN,
                hover=ACCENT_GREEN_HOVER,
                shadow="#008762",
                highlight="#69ffcf",
                fg="#051c15",
            )
            self._set_status(
                f"🎮 {s.host_name} is hosting {s.game_name} ({s.host_ip}) — press to join!",
                ACCENT_GREEN,
            )
        else:
            self.main_btn.set_style(
                text="▶  HOST GAME",
                face=ACCENT_PURPLE,
                hover=ACCENT_PURPLE_HOVER,
                shadow="#482fb5",
                highlight="#ae9aff",
                fg="#ffffff",
            )

    def _update_live_sessions(self, sessions: List[ActiveSession]) -> None:
        had_session = bool(self.live_sessions)
        self.live_sessions = sessions
        self._update_primary_button()
        if had_session and not sessions and not self.is_hosting:
            self._set_status(
                "Pick a game below and press HOST GAME — or wait for your brother to host.",
                FG_MUTED,
            )

    def _watch_process_loop(self) -> None:
        if self._closing:
            return
        if self.active_proc is not None and self.active_proc.poll() is not None:
            self.active_proc = None
            if self.is_hosting:
                self.beacon.stop()
                self.is_hosting = False
                self._update_primary_button()
            self._set_status("Game closed. Ready for the next session!", FG_MUTED)
        self.root.after(1000, self._watch_process_loop)

    # --- Launch Helpers ---

    def _get_selected_rom(self) -> Optional[RomEntry]:
        if not self.roms:
            messagebox.showinfo(
                "No SNES ROMs Found",
                f"Put your SNES ROM files (.sfc, .smc, or .zip) into:\n\n{self.cfg.roms_dir}\n\n"
                "Make sure you and your brother have the exact same ROM file!",
            )
            return None
        if not self.filtered_roms:
            messagebox.showinfo(
                "No Matching Games",
                "Clear the search box or pick a game from the list.",
            )
            return None
        sel = self.rom_listbox.curselection()
        idx = sel[0] if sel else 0
        if idx >= len(self.filtered_roms):
            return None
        rom = self.filtered_roms[idx]
        self.cfg.last_rom = rom.name
        self.cfg.save()
        return rom

    def _ensure_ready(self) -> bool:
        if not self.ra_info.ready:
            self.ra_info = detect_retroarch(self.cfg)
        if not self.ra_info.ready:
            self._force_show_setup = True
            self._refresh_setup_card_visibility()
            if self.ra_info.exe_path is not None or self.ra_info.is_flatpak:
                if messagebox.askyesno(
                    "Snes9x Core Needed",
                    "RetroArch is installed, but the Snes9x core is missing.\n\nInstall it automatically now?",
                ):
                    self.on_install_core_click()
                return False
            if messagebox.askyesno(
                "RetroArch Not Installed",
                f"RetroArch is not installed on {self.sys_info.os_label}.\n\nInstall RetroArch + Snes9x automatically now?",
            ):
                self.on_install_all_click()
            return False
        return True

    def on_primary_action_click(self) -> None:
        """Single smart 1-click action: Stop Hosting -> Join Detected Host -> Host Game."""
        if self.is_hosting:
            self._stop_active_session()
        elif self.live_sessions:
            self._join_detected_session()
        else:
            self.on_host_click()

    def on_host_click(self) -> None:
        self._save_settings()
        if self.is_hosting:
            self._stop_active_session()
            return
        if not self._ensure_ready():
            return
        rom = self._get_selected_rom()
        if rom is None:
            return

        self_ip = self.ts_status.self_peer.ip if self.ts_status.self_peer else ""
        local_count = max(1, min(3, int(self.cfg.local_players or 1)))
        use_multitap = bool(self.cfg.multitap or local_count >= 2)
        session = ActiveSession(
            host_name=self.cfg.nickname,
            host_ip=self_ip,
            game_name=rom.display_title,
            rom_filename=rom.name,
            rom_sha256=rom.sha256,
            netplay_port=self.cfg.netplay_port,
            started_at=time.time(),
            multitap=use_multitap,
            host_local_players=local_count,
        )
        try:
            self.beacon.start(session)
            self.active_proc = launch_retroarch(
                self.ra_info,
                self.cfg,
                rom.path,
                mode="host",
                host_local_players=local_count,
                force_multitap=use_multitap,
            )
            self.is_hosting = True
            self._update_primary_button()
            ip_note = f" on {self_ip}" if self_ip else ""
            self._set_status(
                f"Hosting {rom.display_title}{ip_note} — your brother's button just turned into JOIN!",
                ACCENT_GREEN,
            )
        except Exception as exc:
            self.beacon.stop()
            messagebox.showerror("Failed to Host", str(exc))

    def on_join_click(self) -> None:
        self._save_settings()
        if self.live_sessions:
            self._join_detected_session()
            return

        if not self._ensure_ready():
            return
        peer_ip = self._extract_selected_peer_ip()
        if not peer_ip:
            messagebox.showinfo(
                "Select Brother's Device",
                "Choose your brother's device from the Tailscale dropdown (or type their 100.x.x.x Tailscale IP).",
            )
            return

        rom = self._get_selected_rom()
        if rom is None:
            return

        self._launch_join(peer_ip, rom)

    def _join_detected_session(self) -> None:
        self._save_settings()
        if not self._ensure_ready() or not self.live_sessions:
            return
        session = self.live_sessions[0]

        rom = find_rom_by_hash(self.roms, session.rom_sha256)
        if rom is None:
            by_name = find_rom_by_name(self.roms, session.rom_filename)
            if by_name is not None:
                proceed = messagebox.askyesno(
                    "ROM Version Mismatch Warning",
                    f"{session.host_name} is hosting:\n  {session.rom_filename} [{session.rom_sha256[:8].upper()}]\n\n"
                    f"Your local file '{by_name.name}' has a different hash [{by_name.short_hash}].\n"
                    "Netplay works best with the exact same ROM file.\n\nTry joining anyway?",
                )
                if not proceed:
                    return
                rom = by_name
            else:
                messagebox.showwarning(
                    "Matching ROM Not Found",
                    f"{session.host_name} is hosting:\n  {session.game_name}\n"
                    f"  File: {session.rom_filename}\n"
                    f"  Hash: [{session.rom_sha256[:8].upper()}]\n\n"
                    f"Please copy that exact ROM into your ROMs folder:\n{self.cfg.roms_dir}\n"
                    "Then click 'Scan' and 'JOIN NOW'.",
                )
                return

        self._launch_join(
            session.host_ip,
            rom,
            port_override=session.netplay_port,
            host_local_players=session.host_local_players,
            force_multitap=session.multitap,
        )

    def _launch_join(
        self,
        host_ip: str,
        rom: RomEntry,
        port_override: Optional[int] = None,
        host_local_players: int = 1,
        force_multitap: bool = False,
    ) -> None:
        old_port = self.cfg.netplay_port
        if port_override:
            self.cfg.netplay_port = port_override
        try:
            self.active_proc = launch_retroarch(
                self.ra_info,
                self.cfg,
                rom.path,
                mode="join",
                host_ip=host_ip,
                host_local_players=host_local_players,
                force_multitap=force_multitap,
            )
            local_count = max(1, min(3, int(self.cfg.local_players or 1)))
            p_note = f" ({local_count} local players)" if local_count > 1 else ""
            self._set_status(
                f"Joining {host_ip} for {rom.display_title}{p_note}...",
                ACCENT_GREEN,
            )
        except Exception as exc:
            messagebox.showerror("Failed to Join", str(exc))
        finally:
            self.cfg.netplay_port = old_port

    def on_solo_click(self) -> None:
        self._save_settings()
        if not self._ensure_ready():
            return
        rom = self._get_selected_rom()
        if rom is None:
            return
        try:
            self.active_proc = launch_retroarch(
                self.ra_info, self.cfg, rom.path, mode="solo"
            )
            self._set_status(f"Playing {rom.display_title} solo.", FG_MUTED)
        except Exception as exc:
            messagebox.showerror("Failed to Launch", str(exc))

    def _stop_active_session(self) -> None:
        self.beacon.stop()
        self.is_hosting = False
        self._update_primary_button()
        if self.active_proc is not None and self.active_proc.poll() is None:
            try:
                self.active_proc.terminate()
            except Exception:
                pass
        self.active_proc = None
        self._set_status("Stopped hosting.", FG_MUTED)

    def _on_close(self) -> None:
        self._closing = True
        self.beacon.stop()
        self._save_settings()
        self.root.destroy()


def main() -> None:
    if get_os_name() == "windows":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "snes.coop.launcher.1"
            )
        except Exception:
            pass
    register_bundled_fonts()
    root = tk.Tk()
    SnesCoopApp(root)
    root.mainloop()
