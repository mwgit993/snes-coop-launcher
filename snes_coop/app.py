"""1-Click SNES Co-op Launcher GUI (Windows, macOS, Linux)."""

from __future__ import annotations

import os
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional

from .beacon import ActiveSession, HostBeacon, scan_peers_for_sessions
from .config import AppConfig, get_os_name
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

# SNES-inspired dark palette
BG_MAIN = "#12131f"
BG_CARD = "#1b1d2e"
BG_INPUT = "#25283d"
FG_TEXT = "#f1f2f6"
FG_MUTED = "#9aa0b8"
ACCENT_PURPLE = "#7c5cff"
ACCENT_PURPLE_HOVER = "#9175ff"
ACCENT_GREEN = "#00c896"
ACCENT_GREEN_HOVER = "#14dba8"
ACCENT_AMBER = "#f5a623"
ACCENT_RED = "#ff5c77"
BORDER_SUBTLE = "#2d314a"


def open_folder_in_os(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os_name = get_os_name()
    if os_name == "windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif os_name == "macos":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class SnesCoopApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("SNES Co-op Launcher")
        self.root.geometry("780x720")
        self.root.minsize(680, 620)
        self.root.configure(bg=BG_MAIN)

        self.cfg = AppConfig.load()
        self.sys_info: SystemInfo = detect_system()
        self.ts_status = TailscaleStatus()
        self.ra_info = RetroArchInfo()
        self.roms: List[RomEntry] = []
        self.live_sessions: List[ActiveSession] = []

        self.beacon = HostBeacon(port=self.cfg.beacon_port)
        self.active_proc: Optional[subprocess.Popen] = None
        self.is_hosting = False
        self._installing = False
        self._force_show_setup = False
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

    def _configure_styles(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_INPUT,
            foreground=FG_TEXT,
            bordercolor=BORDER_SUBTLE,
            arrowcolor=FG_TEXT,
        )

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=BG_MAIN, padx=20, pady=16)
        container.pack(fill=tk.BOTH, expand=True)

        # --- Header ---
        header = tk.Frame(container, bg=BG_MAIN)
        header.pack(fill=tk.X, pady=(0, 12))

        title_col = tk.Frame(header, bg=BG_MAIN)
        title_col.pack(side=tk.LEFT)
        tk.Label(
            title_col,
            text="SNES CO-OP",
            font=("Segoe UI", 20, "bold"),
            fg=FG_TEXT,
            bg=BG_MAIN,
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text=f"1-Click Tailscale Netplay  •  Detected: {self.sys_info.os_label}",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_MAIN,
        ).pack(anchor="w")

        # Status pills on the right (clickable to toggle Setup Check panel)
        status_col = tk.Frame(header, bg=BG_MAIN)
        status_col.pack(side=tk.RIGHT, anchor="e")

        self.ts_badge = tk.Label(
            status_col,
            text="● Checking Tailscale...",
            font=("Segoe UI", 9, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.ts_badge.pack(anchor="e", pady=(0, 4))
        self.ts_badge.bind("<Button-1>", lambda _e: self._toggle_setup_panel())

        self.ra_badge = tk.Label(
            status_col,
            text="● Checking RetroArch...",
            font=("Segoe UI", 9, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.ra_badge.pack(anchor="e")
        self.ra_badge.bind("<Button-1>", lambda _e: self._toggle_setup_panel())

        # --- OS-Aware Setup & Requirements Card (auto-shown when anything is missing) ---
        self.setup_card = tk.Frame(
            container,
            bg="#211d30",
            highlightbackground=ACCENT_AMBER,
            highlightthickness=1,
            padx=14,
            pady=10,
        )

        setup_top = tk.Frame(self.setup_card, bg="#211d30")
        setup_top.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            setup_top,
            text=f"Setup Check ({self.sys_info.os_label})",
            font=("Segoe UI", 10, "bold"),
            fg=ACCENT_AMBER,
            bg="#211d30",
        ).pack(side=tk.LEFT)

        self.recheck_btn = tk.Button(
            setup_top,
            text="↻ Re-check",
            font=("Segoe UI", 8, "bold"),
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.refresh_environment_async,
        )
        self.recheck_btn.pack(side=tk.RIGHT, padx=(6, 0))

        self.install_all_btn = tk.Button(
            setup_top,
            text="⬇ Install All Missing",
            font=("Segoe UI", 8, "bold"),
            bg=ACCENT_AMBER,
            fg="#1a1200",
            relief=tk.FLAT,
            padx=10,
            pady=2,
            cursor="hand2",
            command=self.on_install_all_click,
        )

        # Requirement rows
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
            font=("Consolas", 8),
            fg=FG_MUTED,
            bg="#211d30",
            anchor="w",
        )
        self.setup_log_label.pack(fill=tk.X, pady=(6, 0))

        # --- Live Session Invite Banner (hidden until brother is hosting) ---
        self.invite_frame = tk.Frame(
            container,
            bg="#0e3b2e",
            highlightbackground=ACCENT_GREEN,
            highlightthickness=2,
            padx=14,
            pady=10,
        )
        self.invite_label = tk.Label(
            self.invite_frame,
            text="",
            font=("Segoe UI", 11, "bold"),
            fg="#d8fff2",
            bg="#0e3b2e",
        )
        self.invite_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.invite_join_btn = tk.Button(
            self.invite_frame,
            text="JOIN NOW",
            font=("Segoe UI", 10, "bold"),
            bg=ACCENT_GREEN,
            fg="#091f18",
            activebackground=ACCENT_GREEN_HOVER,
            relief=tk.FLAT,
            padx=16,
            pady=6,
            cursor="hand2",
            command=self._join_detected_session,
        )
        self.invite_join_btn.pack(side=tk.RIGHT)

        # --- Big 1-Click Action Buttons ---
        self.actions_card = tk.Frame(
            container,
            bg=BG_CARD,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        self.actions_card.pack(fill=tk.X, pady=(0, 12))

        btn_row = tk.Frame(self.actions_card, bg=BG_CARD)
        btn_row.pack(fill=tk.X)

        self.host_btn = tk.Button(
            btn_row,
            text="HOST GAME",
            font=("Segoe UI", 13, "bold"),
            bg=ACCENT_PURPLE,
            fg="#ffffff",
            activebackground=ACCENT_PURPLE_HOVER,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            pady=12,
            cursor="hand2",
            command=self.on_host_click,
        )
        self.host_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        self.join_btn = tk.Button(
            btn_row,
            text="JOIN BROTHER",
            font=("Segoe UI", 13, "bold"),
            bg=ACCENT_GREEN,
            fg="#082019",
            activebackground=ACCENT_GREEN_HOVER,
            activeforeground="#082019",
            relief=tk.FLAT,
            pady=12,
            cursor="hand2",
            command=self.on_join_click,
        )
        self.join_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 8))

        self.solo_btn = tk.Button(
            btn_row,
            text="Solo",
            font=("Segoe UI", 10, "bold"),
            bg=BG_INPUT,
            fg=FG_TEXT,
            activebackground="#323652",
            activeforeground=FG_TEXT,
            relief=tk.FLAT,
            padx=14,
            pady=12,
            cursor="hand2",
            command=self.on_solo_click,
        )
        self.solo_btn.pack(side=tk.RIGHT)

        self.status_line = tk.Label(
            self.actions_card,
            text="Pick a game below, then click HOST GAME or JOIN BROTHER.",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            anchor="w",
        )
        self.status_line.pack(fill=tk.X, pady=(10, 0))

        # --- Middle Card: Peer + Settings ---
        peer_card = tk.Frame(
            container,
            bg=BG_CARD,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=14,
            pady=12,
        )
        peer_card.pack(fill=tk.X, pady=(0, 12))

        peer_top = tk.Frame(peer_card, bg=BG_CARD)
        peer_top.pack(fill=tk.X)

        tk.Label(
            peer_top,
            text="Brother's Device (Tailscale Peer)",
            font=("Segoe UI", 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)

        tk.Button(
            peer_top,
            text="↻ Refresh Peers",
            font=("Segoe UI", 8, "bold"),
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.refresh_environment_async,
        ).pack(side=tk.RIGHT)

        peer_row = tk.Frame(peer_card, bg=BG_CARD)
        peer_row.pack(fill=tk.X, pady=(8, 0))

        self.peer_var = tk.StringVar(value=self.cfg.peer_ip)
        self.peer_combo = ttk.Combobox(
            peer_row,
            textvariable=self.peer_var,
            font=("Segoe UI", 10),
        )
        self.peer_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        self.peer_combo.bind("<<ComboboxSelected>>", self._on_peer_changed)
        self.peer_combo.bind("<FocusOut>", self._on_peer_changed)

        tk.Label(
            peer_row,
            text="Your Name:",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.nick_var = tk.StringVar(value=self.cfg.nickname)
        nick_entry = tk.Entry(
            peer_row,
            textvariable=self.nick_var,
            font=("Segoe UI", 10),
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief=tk.FLAT,
            width=14,
        )
        nick_entry.pack(side=tk.LEFT)
        nick_entry.bind("<FocusOut>", self._save_settings)

        opts_row = tk.Frame(peer_card, bg=BG_CARD)
        opts_row.pack(fill=tk.X, pady=(8, 0))

        self.fullscreen_var = tk.BooleanVar(value=self.cfg.fullscreen)
        tk.Checkbutton(
            opts_row,
            text="Launch Fullscreen",
            variable=self.fullscreen_var,
            bg=BG_CARD,
            fg=FG_MUTED,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
            command=self._save_settings,
        ).pack(side=tk.LEFT, padx=(0, 14))

        self.relay_var = tk.BooleanVar(value=self.cfg.use_relay_fallback)
        tk.Checkbutton(
            opts_row,
            text="Use Relay Fallback (only if Tailscale is off)",
            variable=self.relay_var,
            bg=BG_CARD,
            fg=FG_MUTED,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=("Segoe UI", 9),
            command=self._save_settings,
        ).pack(side=tk.LEFT)

        # --- Games List Card ---
        roms_card = tk.Frame(
            container,
            bg=BG_CARD,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            padx=14,
            pady=12,
        )
        roms_card.pack(fill=tk.BOTH, expand=True)

        roms_top = tk.Frame(roms_card, bg=BG_CARD)
        roms_top.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            roms_top,
            text="SNES Games (put identical ROM files in both folders)",
            font=("Segoe UI", 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)

        tk.Button(
            roms_top,
            text="↻ Scan",
            font=("Segoe UI", 8, "bold"),
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.refresh_roms,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            roms_top,
            text="📁 Open ROMs Folder",
            font=("Segoe UI", 8, "bold"),
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=lambda: open_folder_in_os(Path(self.cfg.roms_dir)),
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            roms_top,
            text="Change Folder",
            font=("Segoe UI", 8),
            bg=BG_INPUT,
            fg=FG_MUTED,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.on_change_roms_folder,
        ).pack(side=tk.RIGHT)

        list_frame = tk.Frame(roms_card, bg=BG_INPUT)
        list_frame.pack(fill=tk.BOTH, expand=True)

        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.rom_listbox = tk.Listbox(
            list_frame,
            font=("Segoe UI", 10),
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT_PURPLE,
            selectforeground="#ffffff",
            activestyle="none",
            borderwidth=0,
            highlightthickness=0,
            yscrollcommand=scrollbar.set,
        )
        self.rom_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, pady=6)
        scrollbar.config(command=self.rom_listbox.yview)
        self.rom_listbox.bind("<Double-Button-1>", lambda _e: self.on_host_click())

        # Footer tip
        tk.Label(
            container,
            text="Tip for Secret of Mana: Once a 2nd character joins your party, Player 2 presses Start to take control!  •  Both players must have the same ROM hash [XXXXXXXX].",
            font=("Segoe UI", 8),
            fg=FG_MUTED,
            bg=BG_MAIN,
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 0))

    def _build_req_row(
        self,
        parent: tk.Frame,
        name: str,
        command,
    ) -> tuple[tk.Label, tk.Button]:
        row = tk.Frame(parent, bg="#211d30")
        row.pack(fill=tk.X, pady=2)
        lbl = tk.Label(
            row,
            text=f"  ○ {name}: Checking...",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg="#211d30",
            anchor="w",
        )
        lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
        btn = tk.Button(
            row,
            text=f"Install {name}",
            font=("Segoe UI", 8, "bold"),
            bg=ACCENT_PURPLE,
            fg="#ffffff",
            relief=tk.FLAT,
            padx=10,
            pady=2,
            cursor="hand2",
            command=command,
        )
        return lbl, btn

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
                target = (
                    self.invite_frame
                    if self.invite_frame.winfo_manager()
                    else self.actions_card
                )
                self.setup_card.pack(fill=tk.X, pady=(0, 12), before=target)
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

    def _save_settings(self, _event=None) -> None:
        self.cfg.nickname = self.nick_var.get().strip() or "Player"
        self.cfg.fullscreen = bool(self.fullscreen_var.get())
        self.cfg.use_relay_fallback = bool(self.relay_var.get())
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
        self.rom_listbox.delete(0, tk.END)
        if not self.roms:
            self.rom_listbox.insert(
                tk.END,
                "  No SNES ROMs found yet — click 'Open ROMs Folder' and drop .sfc / .smc / .zip files here.",
            )
            return

        selected_idx = 0
        for idx, rom in enumerate(self.roms):
            self.rom_listbox.insert(
                tk.END,
                f"  {rom.display_title}    [{rom.short_hash}]",
            )
            if rom.name == self.cfg.last_rom:
                selected_idx = idx
        self.rom_listbox.selection_set(selected_idx)
        self.rom_listbox.see(selected_idx)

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

        # Top-right badges
        if ts.running and ts.self_peer:
            self.ts_badge.config(
                text=f"● Tailscale Online ({ts.self_peer.ip})",
                fg=ACCENT_GREEN,
            )
        elif ts.installed:
            self.ts_badge.config(
                text="○ Tailscale Offline — Click to Fix",
                fg=ACCENT_AMBER,
            )
        else:
            self.ts_badge.config(
                text="○ Tailscale Not Installed — Click to Install",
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

        # Setup Check rows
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

        # Populate Tailscale peers dropdown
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

    def _update_live_sessions(self, sessions: List[ActiveSession]) -> None:
        self.live_sessions = sessions
        if sessions and not self.is_hosting:
            s = sessions[0]
            self.invite_label.config(
                text=f"🎮  {s.host_name} is hosting {s.game_name}!  ({s.host_ip})"
            )
            if not self.invite_frame.winfo_manager():
                self.invite_frame.pack(fill=tk.X, pady=(0, 12), before=self.actions_card)
        else:
            if self.invite_frame.winfo_manager():
                self.invite_frame.pack_forget()

    def _watch_process_loop(self) -> None:
        if self._closing:
            return
        if self.active_proc is not None and self.active_proc.poll() is not None:
            self.active_proc = None
            if self.is_hosting:
                self.beacon.stop()
                self.is_hosting = False
                self.host_btn.config(text="HOST GAME", bg=ACCENT_PURPLE)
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
        sel = self.rom_listbox.curselection()
        idx = sel[0] if sel else 0
        if idx >= len(self.roms):
            return None
        rom = self.roms[idx]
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
        session = ActiveSession(
            host_name=self.cfg.nickname,
            host_ip=self_ip,
            game_name=rom.display_title,
            rom_filename=rom.name,
            rom_sha256=rom.sha256,
            netplay_port=self.cfg.netplay_port,
            started_at=time.time(),
        )
        try:
            self.beacon.start(session)
            self.active_proc = launch_retroarch(
                self.ra_info, self.cfg, rom.path, mode="host"
            )
            self.is_hosting = True
            self.host_btn.config(text="STOP HOSTING", bg=ACCENT_RED)
            ip_note = f" on {self_ip}" if self_ip else ""
            self._set_status(
                f"Hosting {rom.display_title}{ip_note} — your brother can click JOIN BROTHER now!",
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

        self._launch_join(session.host_ip, rom, port_override=session.netplay_port)

    def _launch_join(
        self,
        host_ip: str,
        rom: RomEntry,
        port_override: Optional[int] = None,
    ) -> None:
        old_port = self.cfg.netplay_port
        if port_override:
            self.cfg.netplay_port = port_override
        try:
            self.active_proc = launch_retroarch(
                self.ra_info, self.cfg, rom.path, mode="join", host_ip=host_ip
            )
            self._set_status(
                f"Joining {host_ip} for {rom.display_title}...",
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
        self.host_btn.config(text="HOST GAME", bg=ACCENT_PURPLE)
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
    root = tk.Tk()
    SnesCoopApp(root)
    root.mainloop()
