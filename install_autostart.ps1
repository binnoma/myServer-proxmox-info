# ---------------------------------------------------------------------------
# myServer-proxmox-info - install "start at login"
# Creates a Startup shortcut (the panel appears right after you log in) and a
# convenience shortcut on the Desktop.
#
# Usage:  right-click this file -> Run with PowerShell
#         or:  powershell -ExecutionPolicy Bypass -File install_autostart.ps1
# ---------------------------------------------------------------------------
$ErrorActionPreference = "Stop"

$AppName = "myServer-proxmox-info"
$AppDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$Script  = Join-Path $AppDir "server_pulse.py"

if (-not (Test-Path -LiteralPath $Script)) {
    throw "server_pulse.py was not found next to this script ($AppDir)."
}

# 1. Locate pythonw.exe - prefer the official install registered in HKCU
$Python = $null
$reg = Get-ItemProperty "HKCU:\SOFTWARE\Python\PythonCore\*\InstallPath" -ErrorAction SilentlyContinue |
       Where-Object { $_.WindowedExecutablePath -and (Test-Path -LiteralPath $_.WindowedExecutablePath) } |
       Select-Object -First 1
if ($reg) { $Python = $reg.WindowedExecutablePath }

if (-not $Python) {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python3*\pythonw.exe",
        "$env:LOCALAPPDATA\Python\pythoncore-3*\pythonw.exe",
        "C:\Python3*\pythonw.exe",
        "C:\Program Files\Python3*\pythonw.exe"
    )
    foreach ($c in $candidates) {
        $hit = Get-ChildItem -Path $c -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit) { $Python = $hit.FullName; break }
    }
}

if (-not $Python) { throw "pythonw.exe not found. Install Python 3 (tick 'Add python.exe to PATH') first." }
Write-Host "Using Python: $Python"

function New-AppShortcut {
    param([string]$Path, [string]$Description)
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut($Path)
    $lnk.TargetPath       = $Python
    $lnk.Arguments        = "`"$Script`""
    $lnk.WorkingDirectory = $AppDir
    $lnk.WindowStyle      = 7                       # start minimized; pythonw has no console anyway
    $lnk.Description      = $Description
    $lnk.IconLocation     = "$env:SystemRoot\System32\shell32.dll,167"
    $lnk.Save()
}

# 2. Startup folder - this is what "starts with Windows" means for the panel
$Startup = [Environment]::GetFolderPath("Startup")
$LnkPath = Join-Path $Startup "$AppName.lnk"
New-AppShortcut -Path $LnkPath -Description "$AppName - Proxmox VE status monitor"
Write-Host "Startup shortcut created: $LnkPath"

# legacy name from the pre-release build
$Legacy = Join-Path $Startup "ServerPulse.lnk"
if (Test-Path -LiteralPath $Legacy) { Remove-Item -LiteralPath $Legacy -Force; Write-Host "Removed legacy shortcut: $Legacy" }

# 3. Desktop shortcut for manual starts
$Desktop = [Environment]::GetFolderPath("Desktop")
$DeskLnk = Join-Path $Desktop "$AppName.lnk"
New-AppShortcut -Path $DeskLnk -Description "$AppName"
Write-Host "Desktop shortcut created: $DeskLnk"

Write-Host ""
Write-Host "Done. The panel appears on the right edge of the screen after your next login."
Write-Host "Start it now: $LnkPath"
