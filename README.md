# Elleson Remote v0.5.0 — Windows Admin

Version 0.5.0 adds remote file browsing and drag-and-drop transfers with progress, Cancel and Retry; microphone input through the existing Listen button; Reconnect; and faster screen polling. Screen/audio uploads run independently of the host heartbeat. Existing approved hosts keep screen access; update the host separately for microphone capture, files, and upload improvements. Microphone sharing remains opt-in on the host. Files with matching names are saved with a numbered suffix.

**Start with [`HOW-EVERYTHING-WORKS.md`](HOW-EVERYTHING-WORKS.md).** It explains every feature, the network architecture, Cloudflare setup, building both apps, putting the permanent Host installer on a USB, first-run screens, Ctrl+M chat, user switching, screen wall, broadcasting, permissions, testing limitations and troubleshooting.

## Quick build instructions

- **Admin PC (Windows):** run `Build-Admin-EXE.bat`; launch `dist\Elleson-Admin\Elleson-Admin.exe` and keep the whole output folder together. Or use `Start-Admin.bat` to run from source.
- **Cloudflare:** configure named tunnel `elleson.teamtrader.co.za` to `http://localhost:8787` on the hub PC. The admin desktop stays **local-only on 127.0.0.1:8788**.
- **Host installer:** from the Admin app, use **Download host setup**, extract the **private** ZIP on the Windows build computer, then run `Build-Host-Installer.bat` (Python + Inno Setup 6 required). Copy `dist\Elleson-Host-Setup.exe` to USB. Host users install it, enter their name once, read the short guide, and are approved by the administrator. No pairing PINs or URL entry on hosts.
- **Start with Windows:** selected by default in the host installer; starts on *Windows sign-in*, not before Windows login. Users may disable it from the tray or uninstall.
- **No typed admin password:** only because its management interface is bound to localhost; **never publish port 8788**.

This repository contains the source and Windows build scripts. The packaged dashboard opened in WebView2, and the host installer compiled with a temporary test address. See [test results](TEST_RESULTS.md) for the checks completed on Windows and the remaining device tests.
