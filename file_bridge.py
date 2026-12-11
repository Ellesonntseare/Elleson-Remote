"""Small authenticated file-operation messages relayed through the existing hub."""
import json
import re
import threading
import time
from urllib.parse import urlsplit

MAX_MESSAGE = 400000


class FileBridge:
    def __init__(self, state):
        self.state = state
        self.lock = threading.Lock()
        self.jobs = {}

    def allowed(self, ident):
        with self.state.lock:
            return bool(self.state.devices.get(ident, {}).get('approved'))

    def ready(self, ident):
        with self.state.lock:
            data = self.state.runtime.get(ident, {})
            if not self.state.devices.get(ident, {}).get('approved'):
                raise PermissionError('Computer approval required')
            if time.monotonic() - data.get('seen', 0) > 12:
                raise ValueError('Host offline. Reconnect and retry')
            if data.get('health', {}).get('file_transfer') != 1:
                raise ValueError('Update this host to enable file transfer')

    def clean(self):
        now = time.monotonic()
        kept = {}
        for key, job in reversed(list(self.jobs.items())):
            if job['event'].is_set():
                host = key[0]
                kept[host] = kept.get(host, 0) + 1
                if kept[host] > 16:
                    del self.jobs[key]
        for key, job in list(self.jobs.items()):
            if now - job['created'] > 90:
                job['result'] = {'error': 'File request expired. Retry'}
                job['event'].set()
                del self.jobs[key]

    def call(self, ident, payload):
        self.ready(ident)
        request_id = payload.get('request_id')
        if not isinstance(request_id, str) or not re.fullmatch('[a-f0-9]{32}', request_id):
            raise ValueError('Invalid file request')
        if payload.get('action') not in ('browse', 'stat', 'read', 'begin', 'write', 'finish', 'cancel'):
            raise ValueError('Unknown file operation')
        key = (ident, request_id)
        with self.lock:
            self.clean()
            job = self.jobs.get(key)
            if job and job['payload'] != payload:
                raise ValueError('Request identifier already used')
            if job is None:
                outstanding = sum(1 for (host, _), value in self.jobs.items()
                                  if host == ident and not value['event'].is_set())
                if outstanding >= 8 or len(self.jobs) >= 2048:
                    raise ValueError('File transfer busy. Retry shortly')
                job = {'payload': payload, 'created': time.monotonic(),
                       'event': threading.Event(), 'result': None}
                self.jobs[key] = job
        if not job['event'].wait(22):
            raise TimeoutError('Host did not respond. Retry the transfer')
        if not self.allowed(ident):
            raise PermissionError('Computer access was revoked')
        return job['result']

    def next(self, ident):
        with self.lock:
            self.clean()
            for (host, _), job in self.jobs.items():
                if host == ident and not job['event'].is_set():
                    return job['payload']
        return None

    def complete(self, ident, payload):
        result = payload.get('result')
        if not isinstance(result, dict):
            raise ValueError('Invalid file result')
        with self.lock:
            self.clean()
            job = self.jobs.get((ident, payload.get('request_id')))
            if job is None:
                return
            if not job['event'].is_set():
                job['result'] = result
                job['event'].set()


def handle_files(handler, method):
    path = urlsplit(handler.path).path
    agent_route = path == '/api/agent/files'
    parts = path.strip('/').split('/')
    admin_route = len(parts) == 3 and parts[0] == 'view' and parts[2] == 'files'
    if not agent_route and not admin_route:
        return False
    bridge = handler.server.state.files
    try:
        if agent_route:
            ident = handler.agent_ok()
            if not ident or not bridge.allowed(ident):
                handler.reply(403, {'error': 'Approved host authentication required'})
                return True
            if method == 'GET':
                handler.reply(200, {'job': bridge.next(ident)})
            else:
                bridge.complete(ident, handler.json_body(MAX_MESSAGE))
                handler.reply(200, {'ok': True})
        else:
            if not handler.require_admin():
                return True
            if method != 'POST' or not handler.csrf_ok():
                handler.reply(403, {'error': 'Invalid file request origin'})
                return True
            result = bridge.call(parts[1], handler.json_body(MAX_MESSAGE))
            handler.reply(422 if result.get('error') else 200, result)
    except PermissionError as exc:
        handler.reply(403, {'error': str(exc)})
    except TimeoutError as exc:
        handler.reply(504, {'error': str(exc)})
    except (ValueError, TypeError, OSError) as exc:
        handler.reply(400, {'error': str(exc)})
    return True
