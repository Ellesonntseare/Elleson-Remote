# Elleson Remote v0.6.0 — Windows Admin

Version 0.5.0 adds remote file browsing and drag-and-drop transfers with progress, Cancel and Retry; microphone input through the existing Listen button; Reconnect; and faster screen polling. Screen/audio uploads run independently of the host heartbeat. Existing approved hosts keep screen access; update the host separately for microphone capture, files, and upload improvements. Microphone sharing remains opt-in on the host. Files with matching names are saved with a numbered suffix.

**Start with [`HOW-EVERYTHING-WORKS.md`](HOW-EVERYTHING-WORKS.md).** It explains every feature, the network architecture, Cloudflare setup, building both apps, putting the permanent Host installer on a USB, first-run screens, Ctrl+M chat, user switching, screen wall, broadcasting, permissions, testing limitations and troubleshooting.

## Quick build instructions

- **Admin PC (Windows):** run `Build-Admin-EXE.bat`; launch `dist\Elleson-Admin\Elleson-Admin.exe` and keep the whole output folder together. Or use `Start-Admin.bat` to run from source.
- **Cloudflare:** configure named tunnel `elleson.teamtrader.co.za` to `http://localhost:8787` on the hub PC. The admin desktop stays **local-only on 127.0.0.1:8788**.
- **Host installer:** from the Admin app, use **Download host setup**, extract the **private** ZIP on the Windows build computer, then run `Build-Host-Installer.bat` (Python + Inno Setup 6 required). Copy `dist\Elleson-Host-Setup.exe` to USB. Host users install it, enter their name once, read the short guide, and are approved by the administrator. No pairing PINs or URL entry on hosts.
- **Start with Windows:** selected by default in the host installer; starts on *Windows sign-in*, not before Windows login. Users may disable it from the tray or uninstall.
- **No typed admin password:** only because its management interface is bound to localhost; **never publish port 8788**.

This repository contains the source and Windows build scripts. The packaged dashboard opened in WebView2, and the host installer compiled with a temporary test address. See [test results](TEST_RESULTS.md) for the checks completed on Windows and the remaining device tests.

## Wake-on-LAN

Any updated, approved Windows host can relay a wake request for another approved PC previously observed on its LAN. Select an offline PC in Admin, open Advanced diagnostics & access, and press Wake PC. No hostname is hardcoded. Hosts register physical adapter MAC/IPv4 information and report the adapter wake setting; this does not automatically configure BIOS, NIC power settings or Windows Fast Startup.

At least one updated host on the target LAN must remain online. The target must first connect with the updated host software to register its adapters and LAN peers. Neighbor records expire after seven days. Requests expire after 30 seconds. Admin shows queued, packet sent, confirmed online, or failure separately. A packet being sent does not prove the hardware woke up.

Wake from sleep, hibernation or shutdown depends on firmware, adapter/driver support and power settings. See [Microsoft's Wake-on-LAN behavior](https://learn.microsoft.com/en-us/troubleshoot/windows-client/deployment/wake-on-lan-feature). Wi-Fi wake support varies by hardware. Hardware wake has not been verified on the enrolled computers.

## Android Admin

The Android app supports Android 8+ with an up-to-date Android System WebView. It connects to `https://elleson.teamtrader.co.za/mobile/`. Windows Admin must be running and the tunnel must be online. In Windows Admin, set a password of at least 12 characters under Mobile access. Sign in with that password on the phone. Mobile access is disabled by default; disabling it or changing its password invalidates all mobile sessions.

Mobile can list approved computers, open their screen, use touch mouse control, listen to the enabled host microphone, transfer files through Android's document picker, and request Wake-on-LAN. Microphone/file/Wake-on-LAN features require the matching host updates. The APK requests Internet permission only and does not capture the phone microphone. The existing text clipboard tools remain available; a native phone keyboard for remote typing is not included in this version.

The mobile namespace uses an independent password hash and HttpOnly, Secure, SameSite cookies with eight-hour sessions. It cannot reach host enrollment packages, device approval/revocation or desktop configuration. Local desktop access remains local-only. Do not expose the local Admin port to the Internet.

Build Android with JDK 21, Android SDK platform 36 and build-tools 36.0.0: set JAVA_HOME/ANDROID_HOME and run `android/build.ps1`. The script generates a private local signing key in `android/.signing/`; retain that excluded directory for compatible future APK updates. Never commit the signing key or password. The Android APK is built separately from the Windows release ZIP.
