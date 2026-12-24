"""OS detection and 1-click installation helpers for RetroArch, Snes9x, and Tailscale."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .config import APP_ROOT, AppConfig, get_os_name
from .retroarch import download_snes9x_core


@dataclass
class SystemInfo:
    os_id: str          # "windows", "macos", "linux"
    os_label: str       # e.g. "Windows 11 (x64)", "macOS (Apple Silicon)", "Linux (apt)"
    arch: str           # "x64", "arm64", "x86"
    pkg_manager: str    # "winget", "brew", "apt", "dnf", "pacman", "flatpak", ""


def _find_brew() -> Optional[str]:
    for cand in (shutil.which("brew"), "/opt/homebrew/bin/brew", "/usr/local/bin/brew"):
        if cand and Path(cand).is_file():
            return cand
    return None


def _detect_linux_pkg_manager() -> str:
    for mgr, exe in (
        ("apt", "apt-get"),
        ("dnf", "dnf"),
        ("pacman", "pacman"),
        ("flatpak", "flatpak"),
    ):
        if shutil.which(exe):
            return mgr
    return ""


def detect_system() -> SystemInfo:
    os_id = get_os_name()
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        arch = "arm64"
    elif "64" in machine or machine in ("amd64", "x86_64"):
        arch = "x64"
    else:
        arch = "x86"

    if os_id == "windows":
        pkg = "winget" if shutil.which("winget") else ""
        rel = platform.release()
        label = f"Windows {rel} ({arch})"
    elif os_id == "macos":
        pkg = "brew" if _find_brew() else ""
        chip = "Apple Silicon" if arch == "arm64" else "Intel"
        label = f"macOS ({chip})"
    else:
        pkg = _detect_linux_pkg_manager()
        distro = ""
        try:
            os_release = Path("/etc/os-release")
            if os_release.is_file():
                for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("PRETTY_NAME="):
                        distro = line.split("=", 1)[1].strip().strip('"')
                        break
        except Exception:
            pass
        if distro:
            label = f"{distro} ({arch})"
        else:
            label = f"Linux ({arch})"

    return SystemInfo(os_id=os_id, os_label=label, arch=arch, pkg_manager=pkg)


def _run_streamed(
    cmd: List[str],
    log_cb: Callable[[str], None],
) -> int:
    """Run a command and stream stdout/stderr lines to log_cb."""
    creationflags = 0
    if get_os_name() == "windows":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    log_cb(f"$ {' '.join(cmd)}")
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        text = line.strip()
        if text:
            log_cb(text)
    return proc.wait()


def _linux_elevated_cmd(inner_cmd: List[str]) -> Optional[List[str]]:
    if shutil.which("pkexec"):
        return ["pkexec", *inner_cmd]
    if shutil.which("sudo"):
        return ["sudo", "-n", *inner_cmd]
    return None


def install_retroarch(
    sys_info: SystemInfo,
    log_cb: Callable[[str], None],
) -> bool:
    """Install RetroArch for the detected OS. Returns True on success."""
    if sys_info.os_id == "windows":
        if sys_info.pkg_manager == "winget":
            log_cb("Installing RetroArch via winget...")
            rc = _run_streamed(
                [
                    "winget", "install", "-e", "--id", "Libretro.RetroArch",
                    "--accept-package-agreements", "--accept-source-agreements",
                ],
                log_cb,
            )
            return rc == 0
        log_cb("winget not found — opening official RetroArch download page...")
        webbrowser.open("https://www.retroarch.com/?page=platforms")
        return False

    if sys_info.os_id == "macos":
        brew = _find_brew()
        if brew:
            log_cb("Installing RetroArch via Homebrew...")
            rc = _run_streamed([brew, "install", "--cask", "retroarch"], log_cb)
            return rc == 0
        log_cb("Homebrew not found — opening RetroArch macOS download page...")
        webbrowser.open("https://www.retroarch.com/?page=platforms")
        return False

    # Linux
    if sys_info.pkg_manager == "flatpak":
        log_cb("Installing RetroArch via Flatpak...")
        rc = _run_streamed(
            ["flatpak", "install", "-y", "flathub", "org.libretro.RetroArch"],
            log_cb,
        )
        return rc == 0

    pkg_cmds = {
        "apt": ["sh", "-c", "apt-get update -y && apt-get install -y retroarch"],
        "dnf": ["dnf", "install", "-y", "retroarch"],
        "pacman": ["pacman", "-Sy", "--noconfirm", "retroarch"],
    }
    inner = pkg_cmds.get(sys_info.pkg_manager)
    if inner:
        elevated = _linux_elevated_cmd(inner)
        if elevated:
            log_cb(f"Installing RetroArch via {sys_info.pkg_manager}...")
            rc = _run_streamed(elevated, log_cb)
            return rc == 0

    log_cb("Could not auto-install RetroArch on this Linux distro. Opening download page...")
    webbrowser.open("https://www.retroarch.com/?page=platforms")
    return False


def install_snes9x_core(
    cfg: AppConfig,
    sys_info: SystemInfo,
    log_cb: Callable[[str], None],
) -> bool:
    """Download the official snes9x_libretro core for the current OS/arch."""
    try:
        core_path = download_snes9x_core(target_dir=APP_ROOT / "cores", progress_cb=log_cb)
        if sys_info.os_id == "macos":
            # Strip macOS quarantine attribute so RetroArch loads the dylib smoothly
            subprocess.run(
                ["xattr", "-dr", "com.apple.quarantine", str(core_path)],
                capture_output=True,
            )
        cfg.core_path = str(core_path)
        cfg.save()
        log_cb("Snes9x core ready!")
        return True
    except Exception as exc:
        log_cb(f"Error downloading Snes9x core: {exc}")
        return False


def install_tailscale(
    sys_info: SystemInfo,
    log_cb: Callable[[str], None],
) -> bool:
    """Install Tailscale for the detected OS. Returns True on success."""
    if sys_info.os_id == "windows":
        if sys_info.pkg_manager == "winget":
            log_cb("Installing Tailscale via winget...")
            rc = _run_streamed(
                [
                    "winget", "install", "-e", "--id", "Tailscale.Tailscale",
                    "--accept-package-agreements", "--accept-source-agreements",
                ],
                log_cb,
            )
            return rc == 0
        log_cb("winget not found — opening Tailscale download page...")
        webbrowser.open("https://tailscale.com/download/windows")
        return False

    if sys_info.os_id == "macos":
        brew = _find_brew()
        if brew:
            log_cb("Installing Tailscale via Homebrew...")
            rc = _run_streamed([brew, "install", "--cask", "tailscale"], log_cb)
            return rc == 0
        log_cb("Homebrew not found — opening Tailscale macOS download page...")
        webbrowser.open("https://tailscale.com/download/mac")
        return False

    # Linux
    elevated = _linux_elevated_cmd(
        ["sh", "-c", "curl -fsSL https://tailscale.com/install.sh | sh"]
    )
    if elevated:
        log_cb("Installing Tailscale via official Linux install script...")
        rc = _run_streamed(elevated, log_cb)
        return rc == 0

    log_cb("Opening Tailscale Linux install instructions...")
    webbrowser.open("https://tailscale.com/download/linux")
    return False


def open_tailscale_app(sys_info: SystemInfo, log_cb: Callable[[str], None]) -> None:
    """Launch Tailscale UI / login flow on the current OS."""
    if sys_info.os_id == "windows":
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        gui_exe = Path(program_files) / "Tailscale" / "tailscale-ipn.exe"
        if gui_exe.is_file():
            subprocess.Popen([str(gui_exe)])
            log_cb("Opened Tailscale app — sign in from the system tray.")
            return
        ts_cli = shutil.which("tailscale") or str(Path(program_files) / "Tailscale" / "tailscale.exe")
        if Path(ts_cli).is_file():
            subprocess.Popen([ts_cli, "up"])
            log_cb("Triggered Tailscale login.")
            return
    elif sys_info.os_id == "macos":
        subprocess.Popen(["open", "-a", "Tailscale"])
        log_cb("Opened Tailscale app — sign in from the menu bar.")
        return
    else:
        elevated = _linux_elevated_cmd(["tailscale", "up"])
        if elevated:
            subprocess.Popen(elevated)
            log_cb("Running 'tailscale up' — follow the login URL if prompted.")
            return
        log_cb("Run 'sudo tailscale up' in a terminal to sign in.")
