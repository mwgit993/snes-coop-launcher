# SNES Co-op Launcher (1-Click Tailscale Netplay)

Play **Secret of Mana** and any other SNES co-op games together across **Windows**, **macOS**, and **Linux** with 1 button — powered by **RetroArch (Snes9x)** + **Tailscale**.

## Why it works so cleanly
- **Built-in OS Detector & 1-Click Installer**: Automatically detects Windows, macOS (Apple Silicon / Intel), or Linux (`apt`, `dnf`, `pacman`, `flatpak`), checks if RetroArch, the Snes9x core, and Tailscale are installed/signed in, and shows 1-click **Install** / **Install All Missing** buttons right inside the app!
- **Auto-discovers your brother's device** via Tailscale (even when your Linux machine is on a totally different Wi-Fi / network!).
- **Live Invite Banner**: When one person clicks **HOST GAME**, the other person's app automatically lights up with a green **`JOIN NOW`** banner and auto-matches the exact ROM by SHA256 hash.
- **Zero desync config**: Automatically passes a clean netplay override config (`rewind` and `run-ahead` disabled, deterministic rollback enabled, private Tailscale-only connection).
- **Same Snes9x core everywhere**: The setup scripts install the matching `snes9x_libretro` core on Windows, macOS (Apple Silicon & Intel), and Linux.

---

## 3-Step Setup (Do once on each computer)

Clone or download this repository on each machine:
```bash
git clone https://github.com/mwgit993/snes-coop-launcher.git
cd snes-coop-launcher
```

Then run the setup for that OS:

### Windows
Double-click **`Setup_Windows.bat`**.
- Installs Python 3, RetroArch, Snes9x core, and checks Tailscale.
- Adds a **`SNES Co-op`** shortcut right on your Desktop.

### macOS (Brother's Mac)
Double-click **`Setup_macOS.command`** (if macOS asks for permission on first run, right-click → Open, or run `chmod +x Setup_macOS.command && ./Setup_macOS.command`).
- Installs Python 3 + Tk, RetroArch, matching Apple Silicon/Intel Snes9x core, and Tailscale.
- Adds a **`SNES Co-op.command`** launcher on the Desktop.

### Linux (Works from any network!)
```bash
chmod +x setup_linux.sh
./setup_linux.sh
sudo tailscale up   # sign into the same Tailscale network as your brother's Mac
```
- Installs Python 3 + Tk, RetroArch, Snes9x core, and Tailscale.
- Creates a **`SNES Co-op`** desktop & app-menu icon.

---

## Playing Together
1. Put the **exact same SNES ROM file** (e.g. `Secret of Mana (USA).sfc`) into the `roms/` folder on both computers.
   - Check the 8-character hash `[A1B2C3D4]` next to the game in the app — if they match, you're golden!
2. Player 1 picks the game and clicks **`HOST GAME`**.
3. Player 2 sees the green **`JOIN NOW`** banner pop up (or clicks **`JOIN BROTHER`**).
4. **Secret of Mana tip**: Once you have a 2nd character in your party (the Girl or Sprite), Player 2 simply presses **Start** on their controller/keyboard to take control!
