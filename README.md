# myServer-proxmox-info

<p align="center"><img src="docs/icon.png" width="96" alt="myServer-proxmox-info icon"></p>

A tiny, always-on-top status panel for the right edge of your Windows desktop. It answers two questions at a glance:

1. **Is my Proxmox VE host alive?** — host reachable, web port open, API answering, latency.
2. **Which guests are running right now?** — VMs and LXC containers, plus CPU / RAM / uptime for the host.

It starts automatically at login, sits quietly on the right side of the screen, and only makes noise when something changes: the server goes down, the API stops answering, or a guest stops running.

Built for a home lab or office "internal server". No cloud account, no agent installed on the server, no third-party Python packages.

## Download (Windows, no Python required)

**[Download myServer-proxmox-info.exe v1.0.0](https://github.com/binnoma/myServer-proxmox-info/releases/latest)** — single file, ~12 MB, Windows 10/11 x64.

1. Put the EXE in a folder you can write to, e.g. `C:\Users\<you>\Programs\myServer-proxmox-info\`. `config.json` and `logs\` are created next to the EXE, so avoid `C:\Program Files`.
2. Double-click it. The panel docks to the right edge of the screen.
3. Right-click the panel → **Settings** to set your Proxmox host (and an API token if you want the guest list).
4. Right-click → **Start with Windows** to make it launch at every login (writes one `HKCU\...\Run` entry; no admin rights, no installer).

> The build is not code-signed, so Windows SmartScreen may say *"Windows protected your PC"* the first time. Click **More info → Run anyway**. You can also verify the binary yourself by building it from source with `build_exe.ps1`.
>
> SHA-256 of `myServer-proxmox-info.exe` (v1.0.1): `E0A3390E21B56A463D16C4077E3A0FE139939E08622D8C244D3A70827E06AC0A`

```
+-------------------------------+
| * myServer-proxmox-info  ! x  |
|                               |
|  Server online                |
|  192.168.0.25:8006 . 24ms     |
|  Online . API ok              |
|                               |
|  CPU      12%                 |
|  Memory   38%                 |
|  Uptime   6d 4h               |
|                               |
|  Services                 5   |
|  * 100 docker-server  CT      |
|  * 101 docker         CT      |
|  o 102 real-estate    VM      |
|  * 103 family-tree    CT      |
|                               |
|  Last check 10:12:05 . 10s    |
|  Built with love from the UAE |
+-------------------------------+
```

## Screenshots

| English (default) | 中文 | العربية (RTL) |
|---|---|---|
| <img src="docs/preview-en.png" width="240"> | <img src="docs/preview-zh.png" width="240"> | <img src="docs/preview-ar.png" width="240"> |

The three shots above use `none` auth mode, so host metrics read `—` on purpose: without credentials the panel refuses to guess. Signed in with a password it looks like this — CPU / memory / uptime plus every guest with its real state:

<img src="docs/preview-live.png" width="260" alt="panel with live data"> 

## Features

- **Right-edge dock** — full height, always on top, remembers its side and width. Collapse mode shrinks it to a thin strip.
- **Two-layer health check** — first a TCP connect to `:8006`, then the Proxmox REST API (`/nodes` and `/cluster/resources`). If the socket fails it pings the host, so *"machine is down"* and *"web UI is down"* are reported differently.
- **Three auth modes** — `none` (port check only, zero credentials), `password` (ticket login), `token` (API token, recommended).
- **Alerts only on transitions** — no spam. Fires when online goes to offline, when the API starts failing, and when a guest goes from running to stopped. Popup and beep are optional.
- **Login guard** — after 3 consecutive `401/403` responses it stops trying and shows *auto-login paused*, so a wrong password can never lock out `root@pam`. Saving corrected credentials resumes it.
- **Credentials encrypted at rest** — Windows DPAPI, tied to the current Windows user. `config.json` never holds a plaintext password.
- **Single instance, rotating logs, zero dependencies** — plain Python 3 + tkinter.

## Languages

English is the default. Switch at runtime with right-click then **Language**: English / 中文 / العربية.

The Arabic UI is fully mirrored (RTL): the status dot moves to the right, rows flip, labels are right-aligned.

## Requirements

| Item | Version |
|---|---|
| Windows | 10 / 11 (x64) |
| Python | only for the source build — 3.9+ with tkinter (tested on 3.14) |
| Proxmox VE | 7.x / 8.x (API v2) |

## Run from source (optional)

1. Install Python 3 from [python.org](https://www.python.org/downloads/windows/) and tick **Add python.exe to PATH**.
2. Copy this repository into a folder, e.g. `C:\Tools\myServer-proxmox-info`.
3. Run `install_autostart.ps1` (right-click then *Run with PowerShell*). It creates a login shortcut in your Startup folder plus a desktop shortcut.
4. Launch it, then right-click the panel and open **Settings** to fill in your host.
5. Recommended: add an API token so the guest list and host metrics appear.

## Build the EXE yourself

```powershell
python -m pip install pyinstaller
powershell -ExecutionPolicy Bypass -File build_exe.ps1
# -> dist\myServer-proxmox-info.exe
```

The build is a single `--onefile --windowed` binary with the icon and version resource embedded (`build\version_info.txt`). Nothing else is required on the target machine.

## Proxmox API token (recommended)

1. Proxmox web UI: **Datacenter > Permissions > API Tokens > Add**.
2. User `root@pam` (or a dedicated `monitor@pve` user), Token ID e.g. `panel`.
3. Uncheck **Privilege Separation**, or grant the token `PVEAuditor` on `/`.
4. Copy the secret **once** — it is never shown again.
5. In the panel: Settings, auth mode **API token**, user `root@pam`, token ID `panel`, paste the secret, Save.

The panel builds the header `PVEAPIToken=root@pam!panel=<secret>` for you and encrypts the secret with DPAPI on disk.

Password mode works too, but a Proxmox account with TFA enabled will reject it with `401` — use a token there.

## Configuration (`config.json`)

The app creates this file on first run; `config.example.json` is a clean template.

| Key | Meaning |
|---|---|
| `lang` | `en` (default), `zh`, `ar` |
| `server.host` / `server.port` / `server.scheme` | Proxmox endpoint, e.g. `192.168.0.25`, `8006`, `https` |
| `auth.mode` | `none` / `password` / `token` |
| `auth.user` | e.g. `root@pam` |
| `auth.token_id` | token name only, without the `user!` prefix |
| `auth.password_enc` / `auth.token_secret_enc` | DPAPI blobs, written by the app — do not edit by hand |
| `check_interval` | seconds between checks (default 10) |
| `extra_endpoints` | extra `host:port` probes shown as rows, e.g. `["192.168.0.25:22"]` |
| `ui.width` / `ui.collapsed_width` | panel width in px |
| `ui.opacity`, `ui.always_on_top`, `ui.side` | appearance |
| `alerts.popup`, `alerts.sound`, `alerts.on_service_stop` | notifications |

`config.json`, `logs/` and `__pycache__/` are git-ignored on purpose: they hold machine-specific data and encrypted secrets.

## Alerts

| Event | Trigger |
|---|---|
| Server offline | TCP `:8006` fails (host down, network, firewall) |
| API failing | Port open but REST calls error or return non-200 |
| Guest stopped | A VM/CT that was `running` is not running anymore |

Transitions are written to `logs/myserver-proxmox-info.log` (1 MB x 3 rotation).

## Troubleshooting

- **"Server offline" but the Proxmox web UI opens in a browser** — this machine cannot reach the host (VPN, firewall, wrong scheme). Test with `Test-NetConnection 192.168.0.25 -Port 8006`.
- **"Auto-login paused after 3 failures"** — wrong password or token, or the account enforces TFA. Use an API token, then Save; the counter resets.
- **No guest list** — auth mode is `none`. The panel intentionally shows *No service data yet* instead of guessing.
- **Nothing appears at login** — EXE build: right-click the panel and make sure **Start with Windows** is ticked. Source build: check the shortcut in `shell:startup`.
- **Panel hides behind fullscreen apps** — expected for a normal window; uncheck *Always on top* if it gets in the way.
- **Config not saved next to the EXE** — the folder is read-only (e.g. `C:\Program Files`). Move the EXE somewhere writable.

## Uninstall

- **EXE build** — right-click the panel → untick **Start with Windows**, quit it, then delete the folder (and `logs\`/`config.json` inside it). Nothing else is left behind.
- **Source build** — run `uninstall_autostart.ps1`, then delete the folder.

## Security notes

- The Proxmox API is called over HTTPS with certificate verification disabled by default (typical self-signed home-lab certificate). Use `https` only on a trusted LAN.
- Credentials are DPAPI-encrypted per Windows user; copying `config.json` to another machine makes them unusable.
- Read-only access is enough: `PVEAuditor` needs no write privileges.

## Credits

MIT licensed. Issues and pull requests are welcome.

**来自阿联酋，倾注热爱打造 · Built with love from the UAE**

[@binnoma](https://github.com/binnoma) · https://github.com/binnoma/myServer-proxmox-info
