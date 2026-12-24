#!/bin/bash
set -e

APP_ROOT="$(cd "$(dirname "$0")" && pwd)"
echo "============================================"
echo "  SNES Co-op Launcher - macOS Setup"
echo "============================================"
echo "Folder: $APP_ROOT"
echo ""

# 1. Check Homebrew
if ! command -v brew >/dev/null 2>&1; then
  echo "[1/5] Homebrew not found. Installing Homebrew..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  if [ -x /opt/homebrew/bin/brew ]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  fi
fi

# 2. Check Python 3 + Tkinter
PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ] || ! "$PYTHON_BIN" -c "import tkinter" >/dev/null 2>&1; then
  echo "[2/5] Installing Python 3 with Tk support via Homebrew..."
  brew install python python-tk
  if [ -x /opt/homebrew/bin/python3 ]; then
    PYTHON_BIN="/opt/homebrew/bin/python3"
  elif [ -x /usr/local/bin/python3 ]; then
    PYTHON_BIN="/usr/local/bin/python3"
  else
    PYTHON_BIN="$(command -v python3)"
  fi
else
  echo "[2/5] Python 3 + tkinter OK ($PYTHON_BIN)"
fi

# 3. Check RetroArch
if [ ! -d "/Applications/RetroArch.app" ] && [ ! -d "$HOME/Applications/RetroArch.app" ]; then
  echo "[3/5] Installing RetroArch via Homebrew..."
  brew install --cask retroarch
else
  echo "[3/5] RetroArch found."
fi

# 4. Download Snes9x core (matching Apple Silicon vs Intel)
CORES_DIR="$APP_ROOT/cores"
mkdir -p "$CORES_DIR"
CORE_FILE="$CORES_DIR/snes9x_libretro.dylib"
if [ ! -f "$CORE_FILE" ]; then
  ARCH="$(uname -m)"
  if [ "$ARCH" = "arm64" ]; then
    CORE_URL="https://buildbot.libretro.com/nightly/apple/osx/arm64/latest/snes9x_libretro.dylib.zip"
  else
    CORE_URL="https://buildbot.libretro.com/nightly/apple/osx/x86_64/latest/snes9x_libretro.dylib.zip"
  fi
  echo "[4/5] Downloading Snes9x core ($ARCH)..."
  curl -fsSL "$CORE_URL" -o "$CORES_DIR/snes9x.zip"
  unzip -o "$CORES_DIR/snes9x.zip" -d "$CORES_DIR" >/dev/null
  rm -f "$CORES_DIR/snes9x.zip"
  # Remove macOS quarantine attribute so RetroArch can load the dylib cleanly
  xattr -dr com.apple.quarantine "$CORE_FILE" 2>/dev/null || true
  echo "[4/5] Snes9x core installed."
else
  echo "[4/5] Snes9x core already installed."
fi

# 5. Check Tailscale
if [ ! -d "/Applications/Tailscale.app" ] && ! command -v tailscale >/dev/null 2>&1; then
  echo "[5/5] Installing Tailscale..."
  brew install --cask tailscale
  echo "Please open Tailscale from Applications and sign in!"
else
  echo "[5/5] Tailscale found."
fi

# Create double-clickable Desktop launcher
DESKTOP_CMD="$HOME/Desktop/SNES Co-op.command"
cat > "$DESKTOP_CMD" <<EOF
#!/bin/bash
cd "$APP_ROOT"
"$PYTHON_BIN" "$APP_ROOT/launch.py" &
EOF
chmod +x "$DESKTOP_CMD"

echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo "1. Drop your SNES ROMs into: $APP_ROOT/roms"
echo "2. Double-click 'SNES Co-op.command' on your Desktop!"
echo ""
read -p "Press Enter to launch SNES Co-op now..."
"$PYTHON_BIN" "$APP_ROOT/launch.py" &
