# ---------------------------------------------------------------------------
# myServer-proxmox-info - remove "start at login"
# Deletes only this app's own shortcuts. Program files stay where they are.
# ---------------------------------------------------------------------------
$AppName = "myServer-proxmox-info"
$AppDir  = Split-Path -Parent $MyInvocation.MyCommand.Path

$targets = @(
    (Join-Path ([Environment]::GetFolderPath("Startup")) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"),
    # legacy names from the pre-release build
    (Join-Path ([Environment]::GetFolderPath("Startup")) "ServerPulse.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop"))  "ServerPulse.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop"))  "ServerPulse 服务器监视器.lnk")
)

foreach ($t in $targets) {
    if (Test-Path -LiteralPath $t) {
        Remove-Item -LiteralPath $t -Force
        Write-Host "Removed: $t"
    }
}

Write-Host "Auto-start removed. Program files are still in $AppDir"
