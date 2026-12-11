# Elleson Remote v0.4.2 — How Everything Works

**Edition:** Windows Admin Desktop + Host USB Installer + Chat/Screen Wall/Broadcast

**Read this first.** This archive contains the actual Python/HTML/JavaScript source, Windows build scripts, and Inno Setup installer definition. **It does not contain a compiled Windows `Elleson-Admin.exe` or `Elleson-Host-Setup.exe`.** Those files must be compiled on a Windows build computer. Automated protocol checks were run on Linux; the real Windows EXEs, audio and Cloudflare deployment still require physical testing.

## 1. Overview

Elleson Remote has **two Windows applications** and one central hub:

- **Elleson Admin:** a separate desktop window built with WebView2 (not a Chrome tab). Shows registered users by the name they entered, lets the administrator approve/revoke PCs, view a live screen, switch PCs, open the screen wall, manage groups, broadcast, and chat. No typed admin password in the desktop UI. Only the locally signed-in Windows account on the **hub PC** can use this administrative interface.
- **Elleson Host:** a small Windows tray application running on each participating PC. On first launch, it asks **“What is your name?”**, then shows a short guide. Later it runs without a taskbar button; it remains visible and stoppable in the system tray. New PCs must be approved in Elleson Admin.
- **Elleson Hub:** routes authenticated host connections and remote-management commands. It must run on an admin-owned PC/server with internet access to support hosts elsewhere.

```
  ADMIN PC / HUB SERVER                HOST PCs (same LAN or different networks)
  +------------------------+           +------------------+  +------------------+
  | Elleson Admin desktop  |           | Host owned by A  |  | Host owned by B  |
  | LOCAL 127.0.0.1:8788   |           | Tray app & chat  |  | Tray app & chat  |
  +------------+-----------+           +--------+---------+  +--------+---------+
               |                                |                     |
  +------------v-----------+                    | outbound HTTPS      |
  | Hub PUBLIC agent API   |<-------------------+---------------------+
  | 127.0.0.1:8787         |    Cloudflare tunnel: https://elleson.teamtrader.co.za
  +------------------------+
```

**Important separation:** Cloudflare must route to **port 8787**, which allows authenticated **host-agent API routes only**. The password-free administrator UI must remain on **127.0.0.1:8788**, NEVER published through Cloudflare or port forwarded to the internet.

The URL above is already the source-code default. A URL written into source does not create a working tunnel: you must configure DNS, a Cloudflare named tunnel, and its connector service yourself.

## 2. Building the Admin Windows desktop app (once)

On an **admin-owned Windows 10/11 build PC**:

1. Extract this ZIP into a normal folder. Install **Python 3.11–3.14** and the current Windows **WebView2 Runtime** if missing (Windows 11 usually has the latter).
2. Double-click **`Build-Admin-EXE.bat`** (or use `Build-Admin-EXE.ps1`). It installs build dependencies and uses PyInstaller.
3. The result is **`dist\Elleson-Admin\Elleson-Admin.exe`**. **Keep that entire folder together**; this Admin build is not a single-file EXE.
4. Run `Elleson-Admin.exe`. It starts the local hub and opens a dedicated Windows application window with sidebar navigation, the live-PC list, screen wall, broadcasts, groups, chat, and Host Setup.
5. For source-only use, double-click **`Start-Admin.bat`**. It can install a private local Python runtime and opens the same desktop interface. This is a development convenience, not a compiled EXE.

**No typed admin password:** this is intentional for the locally signed-in administrator on the hub machine. Restrict Windows sign-in access to this computer; do not expose the local admin port to other devices. New host approval remains mandatory. The public agent API is separate.

**Hub uptime:** to accept remote host connections consistently, the hub computer must be powered on, connected to the internet, and running the hub. The optional **`Install-Admin-Autostart.ps1`** creates a task to start the headless hub **when that Windows administrator signs in**. It is not a boot-before-login service.

## 3. Setting up the permanent Cloudflare address

1. In Cloudflare Zero Trust / Tunnels, configure a **named tunnel** (not a temporary `trycloudflare.com` link).
2. Route your chosen hostname **`elleson.teamtrader.co.za`** to **`http://localhost:8787`** on the SAME computer that runs the hub.
3. Run **`Install-Permanent-Tunnel.ps1`** in elevated PowerShell on that hub PC and supply the genuine named-tunnel token. It installs Cloudflare's official connector as a Windows service.
4. Make sure the hub and connector are running. The host EXEs contact the public HTTPS URL over outbound internet connections.
5. **Never** make `127.0.0.1:8788` publicly reachable. Cloudflare Access policies and auditing are recommended additional protections where compatible with the host-agent API.

Cloudflare account/domain setup and a live tunnel are not supplied by this ZIP.

## 4. Creating ONE permanent Host USB installer

On the **admin desktop app**:

1. Under **Host Setup**, select **Download host setup**. This downloads a **PRIVATE** ZIP. It contains a temporary deployment credential and server information; do not give this ZIP to host users or post it publicly.
2. Extract that private ZIP onto your Windows **build PC**. It includes `agent-deploy.json` and the builder scripts.
3. Install **Python 3.11–3.14** and **Inno Setup 6** on the build PC. These are BUILD requirements only; host users do not need them.
4. Double-click **`Build-Host-Installer.bat`**. It first compiles **`dist\Elleson-Host.exe`**, then creates **`dist\Elleson-Host-Setup.exe`** with Inno Setup.
5. Copy **only `Elleson-Host-Setup.exe`** onto your USB drive. Use this installer repeatedly on computers where you have permission to install and support Elleson Remote.
6. On each host PC, insert USB, manually double-click setup, and complete the normal Windows installer. The user can choose the **Start with Windows** option (selected by default and removable later).
7. The host asks only **“What is your name?”** (not for a pairing PIN or URL), then presents a **one-time quick guide**. The host sends its registration request to the hub. The admin approves it in the Admin app.
8. The app is installed under the signed-in Windows user's local application directory. **You can remove the USB.** The installed host stays on that PC and can be uninstalled via **Windows Settings → Installed apps**.

**No autorun on USB insertion:** Windows will not reliably/safely auto-launch a newly inserted USB installer; the user starts it manually. Also, the current builder does not sign the installer; Windows SmartScreen may display a warning for unsigned builds. For broader distribution use a legitimate code-signing certificate and test on Windows first.

## 5. What a host user sees

### First run

1. A small dialog asks: **What is your name?**
2. After they submit a valid name, a short guide explains screen access, remote control and how to stop sharing. **Ctrl+M** opens chat. Select **Elleson** for a private message or **Everyone** for the group.
3. The guide closes. No persistent taskbar button or command window is required once the installed windowed EXE is running.
4. A system-tray icon remains visible. Its menu shows status, **Open chat**, **Help / Quick guide**, **Start with Windows**, optional sharing permissions, and **Stop sharing and exit**.

### Later launches and reboots

- The name/guide is one-time for each user profile unless local host setup data is reset.
- If **Start with Windows** is enabled, the host starts **after that Windows user signs in**, and reconnects automatically after temporary network loss.
- Deliberately choosing **Stop sharing and exit** stops it until the user restarts it or signs in again with startup enabled. The app does **not** invisibly override Exit or run before any Windows user signs in.
- When a PC is offline from the hub, admin cannot remotely view/control it. Hosts can still discover compatible peers on their own LAN, but the offline host is not remotely manageable from elsewhere.

## 6. Admin Dashboard / user switching

- The dashboard displays host **owners' entered names**, not Windows machine names. Machine ID/name can be seen in advanced diagnostics.
- Select a name from the left list: the central **Selected Computer** card changes to that host, including real preview availability, connection information and approval state.
- Use **Previous / Next**, **Open remote desktop**, or the host drop-down in the viewer to switch between enrolled people.
- The **Screen Wall** page previews multiple computers (up to four tiles in the current implementation). Its mouse-flow option can send input to the screen tile currently under your mouse. This is NOT operating-system-level seamless cross-PC cursor teleportation.
- The app **never generates fake live desktops** when no host frame is available; it shows waiting or offline status instead.
- You can approve a new device, revoke a device, and organize approved hosts into **Computer Groups**.

## 7. Chat and Ctrl + M

- On a host, pressing **Ctrl + M** opens an ordinary, resizable **Elleson Chat window** (not a floating notification balloon). The host can type and send messages.
- The host can send to **Everyone** (approved hosts plus Admin) or directly to **Admin**. Host users cannot open arbitrary private conversations with one another in this version.
- In Elleson Admin, select **Elleson Chat**. Choose **Everyone** or an individual host owner in the left conversation list. The message box accepts typing; **Enter sends** and **Shift+Enter inserts a new line**.
- Individual host conversations are private between that host and the admin. Group messages appear in the shared Everyone conversation.
- Messages are transmitted through the central hub and can work when hosts are on unrelated internet networks. Only approved devices can chat.
- The hub saves a rolling history of approximately **300 messages** in local server data; protect your hub files and do not treat it as encrypted-at-rest messaging storage.

## 8. Broadcast and drawing tools

Open **Universal Broadcast** in the Admin app. Select individual approved, online hosts, a saved computer group, or all ready PCs. Available controls:

- **Message:** send a short text announcement to consenting hosts. It appears in a visible dismissible window.
- **Screen:** broadcast a selected admin screen/window; receiving users see a normal presentation window they can close. Pause/resume/stop and fullscreen preview are available.
- **Drawing:** send temporary fading strokes visible on the hosts' screen overlays when allowed.
- **Clipboard:** copy one text value to selected hosts' clipboards; it does not continuously read their clipboards.
- **Voice announcement:** distribute a short authorized audio announcement. Separate from the per-PC microphone listening feature.

The tray host starts with its **Allow ...** settings enabled. Host users can turn each feature off in the tray menu. The tray shows when Elleson is viewing the PC and provides **Stop sharing and exit**. A queued command is not evidence that a user has seen it.

## 9. Remote PC control, audio and clipboard

- Open an approved online host using **Open remote desktop**. The viewer has a screen stream, click/keyboard controls, and fading ink visible on the host.
- Mouse/keyboard control is explicitly enabled from the viewer; clicking a thumbnail alone does not automatically grant control.
- Microphone sharing and clipboard read/write are optional host-side permissions. Enable **Allow microphone sharing** in the host tray to let Elleson Admin listen to the default microphone. Microphone sharing starts off each time the host app launches.
- Audio/clipboard transfer are on-demand, not perpetual background capture.
- Windows may restrict input injection into elevated applications, the secure desktop/UAC prompts, or other desktops. Test realistically before using it for support work.

## 10. Same LAN vs different networks

- **Same LAN:** hosts can exchange signed UDP **discovery beacons** (port `45699`) to show neighbor information. The admin still controls them through the hub in this version.
- **Different LANs / countries:** each host connects outbound to the permanent Cloudflare HTTPS hostname; a common LAN is NOT required for remote access, chat, screen wall or broadcasts.
- **Internet outage on one host:** its local LAN discovery may continue; its cloud admin control, chat and broadcasts do not work until it reconnects.
- **Not yet implemented:** LAN multicast video distribution, direct host-to-host screen relay, offline remote admin control, self-updating signed host installers, 24/7 pre-login Windows service operation, and hardware-level recovery.

## 11. Diagnostics and problems

| Symptom | Check |
| --- | --- |
| Host never appears | Hub and tunnel online; HTTPS hostname routes to **8787**; temporary deployment bundle not expired; host tray connection status |
| Host says pending | Approve it inside Elleson Admin on the hub PC |
| Admin page won't open | Hub local console uses **127.0.0.1:8788**; run `Elleson-Admin.exe` or `Start-Admin.bat` on the hub PC |
| Admin shows offline | Host connected to internet, signed in, host tray running, Cloudflare connector online |
| Ctrl+M doesn't open | Another Windows app may own the shortcut; use tray → **Open chat (Ctrl+M)** |
| No broadcast/audio/clipboard | Enable the specific permission in the recipient host's tray; verify Windows audio device and capture support |
| PC missing after reboot | Start with Windows enabled for the correct **Windows user**; someone must sign in |
| Can't compile installer | Build PC needs Python and **Inno Setup 6**; extract the private host bundle including `agent-deploy.json` |
| Windows warns about EXE | Unsigned builds may trigger SmartScreen; verify the build and source rather than disabling security protections |

## 12. Security and testing status

- Hosts use private agent credentials; admin approval is required before control. No pairing PIN and no user-typed host server URL.
- The local admin screen has no password form. **Its port 8788 must never be exposed.** The internet-facing port **8787** accepts host-agent API endpoints, not the dashboard.
- Host users can see/stop the app using the system tray and may disable optional permissions. Installer/Windows-startup options are reversible.
- Keep the generated **private host package** and Cloudflare tunnel token secure. Revoke unused packages and revoked PCs.
- Automated Python source tests and JavaScript syntax checks have been run in this environment. Real Windows UI, USB installation, EXE compilation, Cloudflare tunnel and hardware audio require tests on authorized Windows PCs.

**Build outputs are not included in this ZIP.** For distributing to hosts, first create `Elleson-Host-Setup.exe` on a Windows computer, then copy that installer to USB. 
