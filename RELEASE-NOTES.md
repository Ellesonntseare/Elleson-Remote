Elleson Admin v0.6.0

Adds the Android Admin app source and an opt-in mobile endpoint for approved-computer viewing, touch mouse control, microphone listening, files and Wake-on-LAN. Mobile access has separate password authentication and limited routes; enrollment packages and desktop configuration remain local-only.

In Windows Admin, set a password under Mobile access, then sign in from the Android app. Mobile access is disabled until configured. Changing the password or disabling access signs out all phones. The Windows Admin hub and tunnel must remain running.

Includes all v0.5.0 file, audio, reconnect and streaming changes, plus v0.5.1 Wake-on-LAN for any enrolled host using an online approved host on the same LAN. Host software and firmware/network adapter support must be updated/configured separately. No hosts are automatically updated.

This ZIP contains Windows Admin. Build the Android APK separately using android/build.ps1. Keep the entire Windows folder together. Never publish private Host Setup packages or APK signing keys.
