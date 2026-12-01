# Test Results — Elleson Remote v0.4.2

## Windows verification on 2 December 2026

All 79 test executions passed, including the check that older operator messages display Elleson while host users keep their own names. The packaged dashboard opened in WebView2 and generated a host setup package. The Windows host executable and Inno Setup installer built successfully using a temporary test address.

All six web screens rendered at desktop, tablet and phone widths. Physical testing across two Windows PCs through Cloudflare, USB installation and removal, sign-in startup, and live audio and clipboard transfer are still pending.

## Earlier Linux verification

**Environment:** Linux, Python 3.13, Node.js; tests run against the packaged source directory.

| Test block | Executions | Result |
| --- | ---: | --- |
| v0.4.2 host switching, Windows-sign-in autostart, one-click-host package | 10 | PASS |
| v0.4 multi-PC, groups, broadcast | 30 | PASS |
| Legacy hub/regression, v0.3, v0.4.1 chat integration | 36 | PASS |
| New public/private listener separation, default URL, no password form | 2 | PASS |
| **Total test executions across these blocks** | **78** | **PASS** |

The legacy test was updated to expect the new, preconfigured permanent URL instead of requiring the admin to enter a URL first. Some tests are repeated through inheritance and are not 78 distinct functional scenarios.

**Other automated checks:** `python -m compileall -q .` passed; Node `--check` passed for admin, chat, screen wall, groups, broadcast and remote viewer JavaScript.

**UI check limitation:** A headless Chromium visit to the local admin page was blocked in this environment (`ERR_BLOCKED_BY_ADMINISTRATOR`). It was **not** possible to validate the native Windows WebView2 appearance or interaction on a live desktop in this runtime.

**Not yet verified on Windows:** building `Elleson-Admin.exe`, building `Elleson-Host.exe` and Inno Setup `Elleson-Host-Setup.exe`, installing/removing from a USB, tray behavior, actual host sound/capture, Ctrl+M keyboard hook, Windows startup registry, Cloudflare named tunnel, real multi-host streaming and permission behavior. Run the checklist in `TESTING.md` before deployment.
