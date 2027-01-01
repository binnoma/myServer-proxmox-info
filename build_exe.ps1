# ---------------------------------------------------------------------------
# myServer-proxmox-info - build the standalone Windows EXE (single file)
#
# Requirements: Python 3.9+ on PATH, then once:
#     python -m pip install pyinstaller
# Optional (icon regeneration only): pillow
#
# Usage:  powershell -ExecutionPolicy Bypass -File build_exe.ps1
# Output: dist\myServer-proxmox-info.exe
# ---------------------------------------------------------------------------
$ErrorActionPreference = "Stop"

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Script = Join-Path $AppDir "server_pulse.py"
$Icon   = Join-Path $AppDir "assets\app.ico"
$VerFile = Join-Path $AppDir "build\version_info.txt"

$Python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $Python) { throw "python not found on PATH." }

& $Python -m PyInstaller --version 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw "PyInstaller is missing. Run: python -m pip install pyinstaller" }

Write-Host "Building myServer-proxmox-info.exe ..."
& $Python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name "myServer-proxmox-info" `
    --icon "$Icon" `
    --add-data "$Icon;." `
    --version-file "$VerFile" `
    --distpath "$AppDir\dist" `
    --workpath "$AppDir\build\work" `
    --specpath "$AppDir\build" `
    "$Script"

$Exe = Join-Path $AppDir "dist\myServer-proxmox-info.exe"
if (-not (Test-Path -LiteralPath $Exe)) { throw "Build failed: $Exe not found." }

$Size = [math]::Round((Get-Item -LiteralPath $Exe).Length / 1MB, 2)
Write-Host ""
Write-Host "Done: $Exe ($Size MB)"
Write-Host "Upload it to the GitHub release, e.g.:"
Write-Host "  gh release upload v1.0.0 `"$Exe`" --clobber"
