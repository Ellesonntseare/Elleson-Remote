"""Opt-in, separately authenticated mobile namespace on the public hub."""
from http import cookies
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit


class MobileAccess:
    def __init__(self, state, hash_password, verify_password):
        self.state, self.hash_password, self.verify_password = state, hash_password, verify_password
        self.file = state.directory / 'mobile-access.json'
        self.password = ''
        if self.file.exists():
            self.password = json.loads(self.file.read_text('utf-8')).get('password_hash', '')
        self.sessions, self.attempts = {}, []

    def configure(self, password, enabled):
        if type(enabled) is not bool: raise ValueError('Choose whether mobile access is enabled')
        if enabled and (not isinstance(password, str) or not 12 <= len(password) <= 256):
            raise ValueError('Use a mobile password with 12–256 characters')
        hashed = self.hash_password(password) if enabled else ''
        with self.state.lock:
            temporary = self.file.with_suffix('.tmp')
            temporary.write_text(json.dumps({'password_hash':hashed}), encoding='utf-8')
            try: os.chmod(temporary, 0o600)
            except OSError: pass
            temporary.replace(self.file)
            self.password = hashed
            self.sessions.clear()
            self.attempts.clear()

    def cookie_key(self, handler):
        jar = cookies.SimpleCookie()
        try: jar.load(handler.headers.get('Cookie',''))
        except cookies.CookieError: return ''
        return jar['elleson_mobile'].value if 'elleson_mobile' in jar else ''

    def authenticated(self, handler):
        with self.state.lock:
            now = time.time()
            self.sessions = {key: expiry for key, expiry in self.sessions.items() if expiry > now}
            return bool(self.password and self.cookie_key(handler) in self.sessions)

    def login(self, password):
        with self.state.lock:
            now = time.time()
            self.attempts = [stamp for stamp in self.attempts if now-stamp < 60]
            if len(self.attempts) >= 10: raise TimeoutError('Too many attempts. Try again in one minute')
            self.attempts.append(now)
            if not self.password or not isinstance(password, str) or len(password) > 256 or not self.verify_password(password, self.password):
                raise PermissionError('Incorrect password or mobile access is disabled')
            while len(self.sessions) >= 16: self.sessions.pop(next(iter(self.sessions)))
            key = secrets.token_urlsafe(40)
            self.sessions[key] = now+8*3600
            return key


def route_mobile(handler, method):
    url = urlsplit(handler.path)
    mobile = handler.server.state.mobile
    if url.path == '/api/mobile-settings':
        if handler.server.scope != 'admin' or not handler.require_admin():
            handler.reply(404, {'error':'Local desktop settings only'})
            return True
        if method == 'GET': handler.reply(200, {'enabled':bool(mobile.password)})
        elif method == 'POST':
            if not handler.csrf_ok():
                handler.reply(403, {'error':'Invalid origin'}); return True
            try:
                value = handler.json_body(4096)
                mobile.configure(value.get('password'), value.get('enabled'))
                handler.reply(200, {'enabled':bool(mobile.password)})
            except (ValueError, TypeError) as exc: handler.reply(400, {'error':str(exc)})
        return True
    if not url.path.startswith('/mobile/'):
        return False
    origin = handler.server.state.public_url
    if (handler.server.scope != 'public' or urlsplit(origin).scheme != 'https'
            or handler.headers.get('Host') != urlsplit(origin).netloc
            or handler.headers.get('X-Forwarded-Proto') != 'https'):
        handler.reply(403, {'error':'Use the configured HTTPS hub address'})
        return True
    if method == 'POST' and handler.headers.get('Origin') != origin:
        handler.reply(403, {'error':'Invalid origin'}); return True
    path = url.path.removeprefix('/mobile')
    root = handler.server.state.mobile_root
    public_files = {'/':'index.html','/app.js':'app.js','/style.css':'style.css','/shell.js':'shell.js'}
    if method == 'GET' and path in public_files:
        name = public_files[path]
        mime = {'html':'text/html','js':'text/javascript','css':'text/css'}[name.rsplit('.',1)[1]]
        handler.respond(200, (root/name).read_bytes(), mime+'; charset=utf-8')
        return True
    if path == '/session' and method == 'GET':
        handler.reply(200, {'logged_in':mobile.authenticated(handler), 'enabled':bool(mobile.password)})
        return True
    if path == '/login' and method == 'POST':
        try:
            key = mobile.login(handler.json_body(4096).get('password'))
            handler.reply(200, {'ok':True}, {'Set-Cookie':f'elleson_mobile={key}; HttpOnly; Secure; SameSite=Strict; Path=/mobile/; Max-Age=28800'})
        except TimeoutError as exc: handler.reply(429, {'error':str(exc)})
        except PermissionError as exc: handler.reply(401, {'error':str(exc)})
        except (ValueError, TypeError) as exc: handler.reply(400, {'error':str(exc)})
        return True
    if not mobile.authenticated(handler):
        handler.reply(401, {'error':'Sign in to Elleson Admin'}); return True
    if path == '/logout' and method == 'POST':
        with handler.server.state.lock: mobile.sessions.pop(mobile.cookie_key(handler), None)
        handler.reply(200, {'ok':True}, {'Set-Cookie':'elleson_mobile=; HttpOnly; Secure; SameSite=Strict; Path=/mobile/; Max-Age=0'})
        return True
    viewer = re.fullmatch(r'/view/[a-f0-9]{32}/(.*)', path)
    permitted = (method == 'GET' and path in ('/api/devices','/shared-shell.css','/shared-shell.js'))
    if viewer:
        leaf = viewer.group(1)
        permitted = ((method == 'GET' and leaf in ('','index.html','app.js','style.css','files.js','files.css','frame','thumb','health','clipboard','audio','ink-status'))
                     or (method == 'POST' and leaf in ('control','ink','clipboard','files')))
    if method == 'POST' and re.fullmatch(r'/api/devices/[a-f0-9]{32}/wake', path): permitted = True
    if not permitted:
        handler.reply(404, {'error':'Not available in mobile Admin'}); return True
    if method == 'GET' and path == '/shared-shell.js':
        handler.respond(200, b"document.querySelectorAll('a[href=\"/\"]').forEach(a=>a.href='/mobile/');", 'text/javascript')
        return True
    handler.mobile_authenticated = True
    handler.path = path+('?' + url.query if url.query else '')
    return False
