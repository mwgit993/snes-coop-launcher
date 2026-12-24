$ErrorActionPreference = "Stop"

$AppRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Write-Host "Installing SNES Co-op Launcher from: $AppRoot" -ForegroundColor Cyan

# 1. Check Python 3
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "[1/4] Python 3 not found. Installing via winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
} else {
    Write-Host "[1/4] Python found: $($python.Source)" -ForegroundColor Green
}

# 2. Check RetroArch
$raPaths = @(
    "C:\RetroArch-Win64\retroarch.exe",
    "C:\RetroArch\retroarch.exe",
    "$env:APPDATA\RetroArch\retroarch.exe",
    "$env:LOCALAPPDATA\Programs\RetroArch\retroarch.exe",
    "$env:ProgramFiles\RetroArch\retroarch.exe",
    "$env:USERPROFILE\scoop\apps\retroarch\current\retroarch.exe",
    "C:\Program Files (x86)\Steam\steamapps\common\RetroArch\retroarch.exe"
)
$raFound = $raPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $raFound) {
    Write-Host "[2/4] RetroArch not found. Installing via winget..." -ForegroundColor Yellow
    winget install -e --id Libretro.RetroArch --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "[2/4] RetroArch found: $raFound" -ForegroundColor Green
}

# 3. Download Snes9x core
$coresDir = Join-Path $AppRoot "cores"
$coreFile = Join-Path $coresDir "snes9x_libretro.dll"
if (-not (Test-Path $coreFile)) {
    Write-Host "[3/4] Downloading official Snes9x core..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $coresDir | Out-Null
    $zipPath = Join-Path $coresDir "snes9x_libretro.dll.zip"
    Invoke-WebRequest -Uri "https://buildbot.libretro.com/nightly/windows/x86_64/latest/snes9x_libretro.dll.zip" -OutFile $zipPath
    Expand-Archive -Path $zipPath -DestinationPath $coresDir -Force
    Remove-Item $zipPath -Force
    Write-Host "[3/4] Snes9x core installed to $coreFile" -ForegroundColor Green
} else {
    Write-Host "[3/4] Snes9x core already installed." -ForegroundColor Green
}

# 4. Check Tailscale
$ts = Get-Command tailscale -ErrorAction SilentlyContinue
if (-not $ts -and -not (Test-Path "$env:ProgramFiles\Tailscale\tailscale.exe")) {
    Write-Host "[4/4] Tailscale not found. Installing via winget..." -ForegroundColor Yellow
    winget install -e --id Tailscale.Tailscale --accept-package-agreements --accept-source-agreements
    Write-Host "Please open Tailscale and sign in to your Tailnet!" -ForegroundColor Yellow
} else {
    Write-Host "[4/4] Tailscale found." -ForegroundColor Green
}

# 5. Create Desktop Shortcut
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktop "SNES Co-op.lnk"
$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pythonw) { $pythonw = (Get-Command python).Source }

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$AppRoot\launch.py`""
$shortcut.WorkingDirectory = $AppRoot
$iconPath = Join-Path $AppRoot "assets\icon.ico"
if (Test-Path $iconPath) { $shortcut.IconLocation = "$iconPath,0" }
$shortcut.Description = "1-Click SNES Co-op Launcher"
$shortcut.Save()

Write-Host ""
Write-Host "Setup complete! A 'SNES Co-op' shortcut was created on your Desktop." -ForegroundColor Green
Write-Host "Drop your SNES ROMs (e.g. Secret of Mana) into: $AppRoot\roms" -ForegroundColor Cyan
