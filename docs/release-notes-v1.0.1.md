## myServer-proxmox-info v1.0.1

Bug fix release. If v1.0.0 showed **"Service degraded: invalid credentials (401/403)"** while your password was definitely correct, this is the one you want.

### Fixed

- **401 on every API call after a successful login** — the panel sent the auth cookie as `PVEAuthCookie="<ticket>"` (quoted). Proxmox VE 9 rejects a quoted cookie value with `401 No ticket`, so logging in worked but every follow-up request failed, and no VM/CT list ever appeared. The cookie is now sent unquoted, which works on PVE 7, 8 and 9.

### What you get after the fix

- Host CPU / memory / uptime from `/nodes`
- Every VM and LXC container with its real state (`2/4 running` style counter)
- Alerts only when something actually changes

### Upgrade

1. Quit the running panel (right-click → Quit).
2. Replace the old `myServer-proxmox-info.exe` with the new one, keeping `config.json` next to it — your host, language and saved credentials stay intact.
3. Start it again. Settings → auth mode **password** or **API token**.

SHA-256: `E0A3390E21B56A463D16C4077E3A0FE139939E08622D8C244D3A70827E06AC0A`

---

### 中文说明

修复 v1.0.0 的一个 bug：登录成功后，程序把认证 Cookie 写成了带引号的 `PVEAuthCookie="<ticket>"`，Proxmox VE 9 会直接返回 `401 No ticket`，于是面板一直提示「凭证无效」，也永远看不到虚拟机列表。现在改成不带引号，PVE 7/8/9 都正常。

升级方式：右键退出旧面板 → 用新 EXE 覆盖旧的（`config.json` 保留在原处，配置和已保存的凭证都会保留）→ 重新打开。

---

**来自阿联酋，倾注热爱打造 · Built with love from the UAE**

[@binnoma](https://github.com/binnoma) · https://github.com/binnoma/myServer-proxmox-info
