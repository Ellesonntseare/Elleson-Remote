# Release Notes — Elleson Remote v0.4.2

## Additions to v0.4.1

- A dedicated **Elleson Admin Windows desktop app**, using WebView2 instead of opening Chrome.
- Redesigned dark-theme management dashboard with sidebar, selected host preview, owner-name lists, previous/next host navigation, screen wall, groups, broadcasts and chat.
- Real host selection in the remote viewer, plus editable text fields and an **Everyone / private-to-admin** conversation switcher.
- Fixed permanent hub default URL `https://elleson.teamtrader.co.za`; host never asks for URL or PIN.
- Split listeners: public authenticated agent endpoint on `127.0.0.1:8787`; password-free local admin interface exclusively on `127.0.0.1:8788`.
- Windows **host installer build** using Inno Setup; install from USB, optional per-user Windows sign-in autostart (enabled by default during setup), tray toggle and Windows uninstall support.
- One-time first-run question **What is your name?**, brief quick guide, and Ctrl+M chat retained.
- Consolidated end-to-end setup and behavior guide: `HOW-EVERYTHING-WORKS.md`.

## Existing features retained

Multi-PC remote viewer, up to four preview tiles in the screen wall, optional same-LAN discovery, cross-network hub routing, group management, temporary fading drawings, screen/text/drawing/clipboard/voice broadcasts, host-side permissions, system audio loopback, on-demand clipboard, and group/private chat.

## Caveats

- This release is source + Windows builders, not already-compiled Admin/Host installers.
- The host auto-starts only after its Windows user logs in; no stealth service or forced restart after Exit.
- Remote admin uses the hub and its internet connection; local LAN discovery alone cannot give an off-network admin control.
- The actual Windows app, EXEs, audio and Cloudflare tunnel remain unverified on physical hardware.
