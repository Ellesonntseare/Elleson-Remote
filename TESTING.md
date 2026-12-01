# Testing — Elleson Remote v0.4.2

From the project root on a Python 3.11+ environment with dependencies:

```bash
python -m unittest -q test_admin_v02 test_v02_regression test_admin_v03 test_oneclick_host test_v04 test_v04_groups test_universal_broadcast test_v041_chat test_v042_switching test_host_autostart test_v042_public_isolation
python -m compileall -q .
node --check admin/app.js
node --check admin/shared-shell.js
node --check web/app.js
node --check fleet/app.js
node --check groups/app.js
node --check broadcast/app.js
node --check chat/app.js
```

The Python suites can have inherited duplicate test cases. For quicker feedback, run them in smaller groups. Windows-only checks require physical Windows devices:

1. Build Admin with `Build-Admin-EXE.bat`. Confirm it opens a native WebView2 window and serves the local UI without Chrome.
2. Generate a private host package; build `Elleson-Host-Setup.exe` with Inno Setup 6; install from USB.
3. Confirm question-only name prompt, one-time guide, tray mode, Ctrl+M, Windows sign-in startup, Stop sharing/Exit, uninstall.
4. Confirm public port 8787 cannot open the local admin UI; confirm port 8788 is not exposed through Cloudflare.
5. With two real hosts, approve/revoke, switch active person, open screen wall, send group and private chats, broadcast screen/text/drawing/audio, test permissions.
6. Test same-LAN discovery and hosts on different internet networks; disconnect/reconnect; test system-speaker audio and clipboard on Windows.

Automated tests do **not** prove the Windows native UI or Cloudflare service works end to end.
