#!/usr/bin/env bash
set -euo pipefail

APP_ROOT="$(cd "$(dirname "$0")" && pwd)"
echo "============================================"
echo "  SNES Co-op Launcher - Linux Setup"
echo "============================================"
echo "Folder: $APP_ROOT"
echo ""

# 1. Install Python3, Tkinter, RetroArch, unzip, curl
echo "[1/4] Checking Python 3, Tkinter, and RetroArch..."
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y python3 python3-tk retroarch curl unzip
elif command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y python3 python3-tkinter retroarch curl unzip
elif command -v pacman >/dev/null 2>&1; then
  sudo pacman -Sy --noconfirm python tk retroarch curl unzip
else
  echo "Please install python3, tkinter, retroarch, curl, and unzip using your distro's package manager."
fi

# 2. Download Snes9x core
CORES_DIR="$APP_ROOT/cores"
mkdir -p "$CORES_DIR"
CORE_FILE="$CORES_DIR/snes9x_libretro.so"
if [ ! -f "$CORE_FILE" ]; then
  ARCH="$(uname -m)"
  if [ "$ARCH" = "aarch64" ] || [ "$ARCH" = "arm64" ]; then
    CORE_URL="https://buildbot.libretro.com/nightly/linux/arm64/latest/snes9x_libretro.so.zip"
  else
    CORE_URL="https://buildbot.libretro.com/nightly/linux/x86_64/latest/snes9x_libretro.so.zip"
  fi
  echo "[2/4] Downloading Snes9x core ($ARCH)..."
  curl -fsSL "$CORE_URL" -o "$CORES_DIR/snes9x.zip"
  unzip -o "$CORES_DIR/snes9x.zip" -d "$CORES_DIR" >/dev/null
  rm -f "$CORES_DIR/snes9x.zip"
  echo "[2/4] Snes9x core installed to $CORE_FILE"
else
  echo "[2/4] Snes9x core already installed."
fi

# 3. Install & connect Tailscale (bridges Linux on any network to your brother's Mac!)
if ! command -v tailscale >/dev/null 2>&1; then
  echo "[3/4] Installing Tailscale so this Linux machine can join your Tailnet..."
  curl -fsSL https://tailscale.com/install.sh | sh
fi

if ! tailscale status >/dev/null 2>&1; then
  echo ""
  echo "[3/4] Tailscale is installed but not signed in yet."
  echo "Run this command to connect this Linux machine to your Tailscale network:"
  echo "    sudo tailscale up"
  echo ""
else
  echo "[3/4] Tailscale is connected!"
fi

# 4. Create Desktop & App Menu launcher
echo "[4/4] Creating desktop launcher..."
DESKTOP_ENTRY="[Desktop Entry]
Type=Application
Name=SNES Co-op
Comment=1-Click SNES Netplay over Tailscale
Exec=python3 $APP_ROOT/launch.py
Path=$APP_ROOT
Icon=$APP_ROOT/assets/icon.png
Terminal=false
Categories=Game;Emulator;
"

mkdir -p "$HOME/.local/share/applications"
printf "%s" "$DESKTOP_ENTRY" > "$HOME/.local/share/applications/snes-coop.desktop"
chmod +x "$HOME/.local/share/applications/snes-coop.desktop"

if [ -d "$HOME/Desktop" ]; then
  printf "%s" "$DESKTOP_ENTRY" > "$HOME/Desktop/SNES-Coop.desktop"
  chmod +x "$HOME/Desktop/SNES-Coop.desktop"
fi

echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo "1. Make sure Tailscale is signed in ('sudo tailscale up')."
echo "2. Drop your SNES ROMs into: $APP_ROOT/roms"
echo "3. Launch 'SNES Co-op' from your Desktop or run: python3 $APP_ROOT/launch.py"
