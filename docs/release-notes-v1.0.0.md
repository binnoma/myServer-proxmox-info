## myServer-proxmox-info v1.0.0

First public release. A single-file Windows app that keeps an eye on a Proxmox VE host and tells you the moment it goes quiet.

### What it does

- **Right-edge status panel** — always on top, full height, one click to collapse into a thin strip.
- **Two-layer health check** — TCP `:8006` first, then the Proxmox REST API (`/nodes`, `/cluster/resources`). If the socket fails it pings the host, so *"machine down"* and *"web UI down"* look different.
- **Guest list** — every VM and LXC container with running/stopped state, plus host CPU, memory and uptime when credentials are configured.
- **Alerts only on transitions** — server offline, API failing, or a guest dropping from running to stopped. Popup and beep can be turned off.
- **Three auth modes** — `none` (port only, zero credentials), password ticket, or API token (recommended).
- **Login guard** — 3 consecutive `401/403` responses pause auto-login, so a wrong password can never lock `root@pam` out.
- **Credentials encrypted at rest** with Windows DPAPI; `config.json` never holds a plaintext secret.
- **Start with Windows** — one toggle in the right-click menu (HKCU Run entry, no admin, no installer, no registry mess).

### Languages

English (default) · 中文 · العربية. Arabic switches the entire panel to a mirrored RTL layout.

### Install

1. Download `myServer-proxmox-info.exe` below (Windows 10/11 x64, ~12 MB, no Python needed).
2. Put it in a folder you can write to (config and logs are created next to it).
3. Double-click, then right-click the panel → **Settings** to enter your Proxmox host.
4. Right-click → **Start with Windows** so it appears at every login.

Not code-signed: Windows SmartScreen may show *"Windows protected your PC"* once — **More info → Run anyway**, or build the binary yourself with `build_exe.ps1`.

### Requirement

Proxmox VE 7/8 reachable from the same machine (LAN or VPN). Nothing is installed on the Proxmox host.

---

### 中文说明

首个公开版本，单文件 Windows 程序，常驻屏幕右侧，一眼看出 Proxmox VE 主机是否在线、哪些虚拟机/容器在运行；掉线或服务停止会弹窗提醒。默认英文界面，右键菜单可切换中文/阿拉伯语。下载后双击即可运行，右键菜单里勾选「开机自启」即可随 Windows 启动。未做数字签名，首次运行如遇 SmartScreen 提示，点「更多信息 → 仍要运行」。

---

**来自阿联酋，倾注热爱打造 · Built with love from the UAE**

[@binnoma](https://github.com/binnoma) · https://github.com/binnoma/myServer-proxmox-info
