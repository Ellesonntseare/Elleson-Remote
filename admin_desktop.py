"""Native Windows admin application (WebView2 window, not a Chrome tab).

The passwordless administrator interface is on 127.0.0.1:8788 ONLY.
Only the authenticated agent HTTP API on 127.0.0.1:8787 is published
through the named Cloudflare tunnel. Windows session provides local access.
"""
import argparse
from pathlib import Path
import time
from urllib.request import urlopen
from urllib.error import URLError

from hub import DATA, start_services


def existing_local_admin(port):
    try:
        with urlopen(f'http://127.0.0.1:{port}/api/session', timeout=1.5) as response:
            import json
            return json.loads(response.read(2048)).get("logged_in") is True
    except (OSError, URLError):
        return False


def main():
    args = argparse.ArgumentParser(description='Elleson Admin native desktop')
    args.add_argument('--public-port', type=int, default=8787)
    args.add_argument('--admin-port', type=int, default=8788)
    args.add_argument('--data-dir', type=Path, default=DATA)
    cfg = args.parse_args()
    try:
        import webview  # Windows WebView2-backed desktop shell
    except ImportError as exc:
        raise SystemExit('pywebview is missing. Run Start-Admin.bat or Build-Admin-EXE.bat on Windows.') from exc

    servers = None
    try:
        servers = start_services(cfg.data_dir, cfg.public_port, cfg.admin_port)
    except OSError:
        # An already-running local hub is fine; don't start a second one.
        if not existing_local_admin(cfg.admin_port):
            raise SystemExit('Cannot start local Elleson hub. Check whether ports 8787 and 8788 are in use.')
    try:
        webview.settings['ALLOW_DOWNLOADS'] = True
        webview.create_window('Elleson Admin v0.5.0',f'http://127.0.0.1:{cfg.admin_port}/',
                              width=1440,height=900,min_size=(950,680))
        webview.start(gui='edgechromium')  # Require WebView2; no Chrome browser window.
    finally:
        if servers:
            for server in servers:
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    main()
