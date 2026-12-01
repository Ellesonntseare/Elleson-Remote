"""Low-bandwidth, authenticated LAN neighbor discovery.

The shared site key is sealed in the admin-built host setup. This process announces
identity *only*: it NEVER accepts screen/control commands over UDP. Admin operations
still require central hub authentication and individual administrator approval.
"""
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import threading
import time

PORT = 45699
TTL = 17


def sign(ident, timestamp, nonce, secret):
    message = f'1|{ident}|{timestamp}|{nonce}'.encode('ascii')
    return hmac.new(secret.encode('utf8'), message, hashlib.sha256).hexdigest()


def beacon(ident, secret, stamp=None, nonce=None):
    stamp = int(time.time()) if stamp is None else stamp
    nonce = secrets.token_hex(8) if nonce is None else nonce
    return json.dumps({'v': 1, 'id': ident, 'at': stamp, 'nonce': nonce,
                       'sig': sign(ident, stamp, nonce, secret)}, separators=(',', ':')).encode()


def verify(payload, secret, now=None):
    try:
        if len(payload) > 400: return None
        obj = json.loads(payload)
        if obj.get('v') != 1: return None
        ident, stamp, nonce = obj['id'], obj['at'], obj['nonce']
        if not (isinstance(ident, str) and len(ident)==32 and
                all(c in '0123456789abcdef' for c in ident) and
                type(stamp) is int and isinstance(nonce, str) and len(nonce)==16 and
                all(c in '0123456789abcdef' for c in nonce)): return None
        if abs((time.time() if now is None else now) - stamp)>60: return None
        if not hmac.compare_digest(obj.get('sig',''), sign(ident,stamp,nonce,secret)): return None
        return ident
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


class LanDiscovery:
    def __init__(self, ident, secret):
        self.ident, self.secret = ident, secret
        self.stop = threading.Event()
        self.nearby = {}
        self.lock = threading.Lock()
        self.thread = None
        self.error = None

    def start(self):
        if self.thread and self.thread.is_alive(): return
        self.thread = threading.Thread(target=self.run, daemon=True, name='EllesonLANDiscovery')
        self.thread.start()

    def peers(self):
        with self.lock:
            cutoff = time.monotonic()-TTL
            self.nearby = {k:t for k,t in self.nearby.items() if t>=cutoff}
            return sorted(self.nearby)[:32]

    def run(self):
        while not self.stop.is_set():
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.bind(('', PORT))
                    sock.settimeout(1)
                    next_beacon = 0
                    while not self.stop.is_set():
                        if time.monotonic() >= next_beacon:
                            try: sock.sendto(beacon(self.ident, self.secret), ('255.255.255.255', PORT))
                            except OSError: pass
                            next_beacon=time.monotonic()+4
                        try: payload, addr = sock.recvfrom(512)
                        except socket.timeout: continue
                        try:
                            if not ipaddress.ip_address(addr[0]).is_private: continue
                        except ValueError: continue
                        peer = verify(payload, self.secret)
                        if peer and peer != self.ident:
                            with self.lock: self.nearby[peer]=time.monotonic()
            except OSError as exc:
                self.error = type(exc).__name__
                self.stop.wait(6)

    def close(self):
        self.stop.set()
        if self.thread: self.thread.join(timeout=2)
