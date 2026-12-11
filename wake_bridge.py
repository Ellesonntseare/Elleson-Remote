"""Approved hosts relay wake requests only to previously observed LAN neighbors."""
import ipaddress
import time
import uuid
from urllib.parse import urlsplit
from wake_on_lan import normalize_adapter


class WakeBridge:
    def __init__(self, state):
        self.state = state
        self.saved_at = {}
        self.requests = {}

    def update(self, ident, info):
        now = time.time()
        if info.get('wake_relay') != 1 or now-self.saved_at.get(ident, 0) < 60:
            return
        raw = info.get('wake_adapters', [])
        if not isinstance(raw, list) or len(raw) > 6:
            return
        try: adapters = [normalize_adapter(item) for item in raw]
        except (ValueError, TypeError): return
        device = self.state.devices[ident]
        previous = device.get('wake', {})
        neighbors = {peer: stamp for peer, stamp in previous.get('neighbors', {}).items()
                     if peer in self.state.devices and now-stamp < 7*86400}
        peers = info.get('lan_peers', [])
        if not isinstance(peers, list): peers = []
        for peer in peers[:32]:
            if not isinstance(peer, str) or peer == ident:
                continue
            rt = self.state.runtime.get(peer, {})
            if (self.state.devices.get(peer, {}).get('approved')
                    and time.monotonic()-rt.get('seen', 0) < 8
                    and ident in rt.get('health', {}).get('lan_peers', [])):
                neighbors[peer] = now
        device['wake'] = {'adapters': adapters, 'neighbors': neighbors, 'updated': now}
        self.saved_at[ident] = now
        self.state.save()

    def relay(self, ident):
        device = self.state.devices.get(ident, {})
        wake = device.get('wake', {})
        if not device.get('approved'):
            return None, 'Computer approval required'
        if not wake.get('adapters') or time.time()-wake.get('updated', 0) > 7*86400:
            return None, 'Update and connect this host to register its network adapters'
        for peer, stamp in wake.get('neighbors', {}).items():
            rt = self.state.runtime.get(peer, {})
            if (time.time()-stamp < 7*86400 and self.state.devices.get(peer, {}).get('approved')
                    and time.monotonic()-rt.get('seen', 0) < 8
                    and rt.get('health', {}).get('wake_relay') == 1
                    and rt.get('health', {}).get('wake_adapters')):
                try:
                    targets = {ipaddress.IPv4Network(f"{a['ip']}/{a['prefix']}", strict=False)
                               for a in wake['adapters']}
                    local = [normalize_adapter(a) for a in rt['health']['wake_adapters'][:6]]
                    if any(ipaddress.IPv4Network(f"{a['ip']}/{a['prefix']}", strict=False) in targets for a in local):
                        return peer, None
                except (ValueError, TypeError, KeyError):
                    continue
        return None, 'An updated Elleson host must be online on the same LAN'

    def status(self, ident):
        relay, reason = self.relay(ident)
        job = self.requests.get(ident)
        phase, message = 'idle', reason or 'Ready'
        if job:
            phase, message = job['phase'], job['message']
            rt = self.state.runtime.get(ident, {})
            if rt.get('seen', 0) >= job['started']:
                phase, message = 'online', 'Computer is online'
            elif time.time() > job['expires'] and phase == 'queued':
                phase, message = 'error', 'Relay did not confirm the wake request'
            elif time.time() > job['expires']+90 and phase == 'sent':
                phase, message = 'error', 'Wake packet sent, but the computer is still offline'
        return {'available': bool(relay), 'reason': reason, 'phase': phase, 'message': message}

    def wake(self, ident):
        with self.state.lock:
            relay, reason = self.relay(ident)
            if not relay: raise ValueError(reason)
            rt = self.state.runtime.get(ident, {})
            if time.monotonic()-rt.get('seen', 0) < 8:
                raise ValueError('Computer is already online')
            previous = self.requests.get(ident)
            if previous and time.monotonic()-previous['started'] < 10:
                raise ValueError('Wake request already sent; wait before retrying')
            queue = self.state.runtime[relay]['commands']
            if len(queue) >= 60: raise ValueError('Relay is busy; retry shortly')
            job = {'request_id': uuid.uuid4().hex, 'relay': relay, 'started': time.monotonic(),
                   'expires': time.time()+30, 'phase': 'queued', 'message': 'Wake request queued'}
            self.requests[ident] = job
            queue.append({'action': 'wake_on_lan', 'packet': {
                'target': ident, 'request_id': job['request_id'], 'expires': job['expires'],
                'adapters': self.state.devices[ident]['wake']['adapters']}})
            return self.status(ident)

    def result(self, relay, value):
        with self.state.lock:
            job = self.requests.get(value.get('target'))
            if (not job or job['relay'] != relay or job['request_id'] != value.get('request_id')
                    or time.time() > job['expires'] or job['phase'] != 'queued'):
                raise ValueError('Wake request expired or belongs to another relay')
            sent = value.get('sent')
            if type(sent) is int and 1 <= sent <= 36:
                job.update(phase='sent', message='Wake packet sent; waiting for the computer')
            else:
                job.update(phase='error', message=str(value.get('error') or 'Relay could not send the wake packet')[:200])


def handle_wake_route(handler):
    path = urlsplit(handler.path).path
    parts = path.strip('/').split('/')
    result = path == '/api/agent/wake-result'
    wake = len(parts) == 4 and parts[:2] == ['api', 'devices'] and parts[3] == 'wake'
    if not result and not wake: return False
    try:
        if result:
            ident = handler.agent_ok()
            if not ident or not handler.server.state.devices.get(ident, {}).get('approved'):
                handler.reply(403, {'error':'Approved relay authentication required'})
                return True
            handler.server.state.wake.result(ident, handler.json_body(2048))
            handler.reply(200, {'ok':True})
        else:
            if not handler.require_admin(): return True
            if not handler.csrf_ok():
                handler.reply(403, {'error':'Invalid origin'})
                return True
            handler.json_body(1024)
            handler.reply(202, handler.server.state.wake.wake(parts[2]))
    except (ValueError, TypeError) as exc:
        handler.reply(400, {'error':str(exc)})
    return True
