"""Elleson Admin Hub: consent-based, centrally enrolled remote desktops.

The public endpoint is for authenticated agents. Admin pages require a separate
password-protected session; devices must use an administrator-issued deployment bundle.
"""
import argparse
from io import BytesIO
import zipfile
import hashlib
import hmac
from http import cookies
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import os
import re
from pathlib import Path
import secrets
import socket
import sys
import wave
import threading
import time
import uuid
from urllib.parse import urlsplit, parse_qs
import webbrowser
from file_bridge import FileBridge, handle_files
from wake_bridge import WakeBridge, handle_wake_route
from mobile_access import MobileAccess, route_mobile

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
DEFAULT_PUBLIC_URL = 'https://elleson.teamtrader.co.za'  # permanent named Cloudflare Tunnel hostname
DATA = Path(os.environ.get('ELLESON_HUB_DATA', str(Path.home() / '.elleson-remote' / 'hub')))
MAX_FRAME = 2_000_000
MAX_AUDIO = 128_000
MAX_CLIP = 16_384
MAX_BROADCAST_FRAME = 450_000
MAX_VOICE = 330_000  # max ten seconds of 16kHz mono signed 16-bit PCM
PUBLIC_ORIGIN = re.compile(r'https://(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::\d{1,5})?')


def make_password(password):
    if len(password) < 12:
        raise ValueError('Admin password must be at least 12 characters.')
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 270_000)
    return salt.hex() + ':' + digest.hex()


def verify_password(password, stored):
    try:
        salt, digest = stored.split(':')
        actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), 270_000)
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


class HubState:
    def __init__(self, directory=DATA, password=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db = self.directory / 'registry.json'
        self.lock = threading.RLock()
        self.instance_id = uuid.uuid4().hex  # Public identifier for this run; never an access token.
        self.deployments = {}  # no user-entered pairing PINs; preconfigured host bundles
        self.sessions = {}   # cookie -> expiry
        self.files = FileBridge(self)
        self.wake = WakeBridge(self)
        self.mobile = MobileAccess(self, make_password, verify_password)
        self.mobile_root = ROOT/'mobile'
        self.runtime = {}    # device id -> {seen, image, frame_seq, watched, commands, health}
        self.failed_login = []
        self.chat_file = self.directory / 'chat-history.json'
        self.chat_messages = []
        self.chat_seq = 0
        self.chat_last_sent = {}
        if self.chat_file.exists():
            try:
                chat = json.loads(self.chat_file.read_text('utf-8'))
                self.chat_messages = chat.get('messages', [])[-300:]
                for message in self.chat_messages:
                    if message.get('sender_id') == 'admin' or (not message.get('sender_id') and message.get('role') == 'admin'):
                        message['sender'] = 'Elleson'
                self.chat_seq = max((int(m['id']) for m in self.chat_messages), default=0)
            except (ValueError, KeyError, TypeError):
                self.chat_messages = []
                self.chat_seq = 0
        self.broadcast = {'active': False, 'targets': set(), 'frame': None, 'seq': -1, 'at': 0}
        self.voice_broadcast = {'targets': set(), 'payload': None, 'seq': 0, 'at': 0}
        if self.db.exists():
            stored = json.loads(self.db.read_text('utf-8'))
            self.password_hash = stored['password_hash']
            self.devices = stored.get('devices', {})
            self.deployments = stored.get('deployments', {})
            self.groups = stored.get('groups', {})
            self.public_url = stored.get('public_url') or DEFAULT_PUBLIC_URL
            self.lan_site_key = stored.get('lan_site_key') or secrets.token_urlsafe(32)
        else:
            # No typed password for the desktop app. A legacy hash remains for old test APIs.
            # Production admin routes are never reachable via the public tunnel listener.
            self.password_hash = make_password(password or secrets.token_urlsafe(40))
            self.devices = {}
            self.groups = {}
            self.public_url = DEFAULT_PUBLIC_URL
            self.lan_site_key = secrets.token_urlsafe(32)
            self.save()

    def save(self):
        with self.lock:
            tmp = self.db.with_suffix('.tmp')
            tmp.write_text(json.dumps({'password_hash': self.password_hash,
                                       'devices': self.devices, 'deployments': self.deployments, 'groups': self.groups, 'public_url': self.public_url,
                                       'lan_site_key': self.lan_site_key}, indent=2), 'utf-8')
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            tmp.replace(self.db)

    def chat_history(self, after=0, viewer='admin', room='all'):
        if not isinstance(after, int) or after < 0:
            raise ValueError('Invalid chat cursor')
        with self.lock:
            if viewer == 'admin':
                if room != 'all' and (room not in self.devices or not self.devices[room].get('approved')):
                    raise ValueError('Chat participant unavailable')
            elif viewer not in self.devices or not self.devices[viewer].get('approved'):
                raise PermissionError('Host not approved')
            elif room not in ('inbox', 'all', 'admin'):
                raise ValueError('Invalid host conversation')

            def permitted(m):
                target = m.get('to', 'all')  # Older group messages have no 'to' field.
                sender = m.get('sender_id')
                if viewer == 'admin':
                    if room == 'all': return target == 'all'
                    return ((sender == 'admin' and target == room)
                            or (sender == room and target == 'admin'))
                own_private = ((sender == 'admin' and target == viewer)
                               or (sender == viewer and target == 'admin'))
                if room == 'inbox': return target == 'all' or own_private
                if room == 'all': return target == 'all'
                return own_private

            return {'messages': [dict(m) for m in self.chat_messages if m['id'] > after and permitted(m)][-100:],
                    'last_id': self.chat_seq}

    def post_chat(self, sender_id, message, to='all'):
        """The server sets sender identity: neither host nor browser may impersonate it."""
        if (not isinstance(message, str) or not 1 <= len(message.strip()) <= 600
                or any(ord(c) < 32 and c not in '\r\n\t' for c in message)):
            raise ValueError('Enter a message between 1 and 600 characters')
        with self.lock:
            if sender_id != 'admin':
                device = self.devices.get(sender_id)
                if not device or not device.get('approved'):
                    raise PermissionError('Computer awaiting administrator approval')
                name = device['name']
                role = 'host'
            else:
                name, role = 'Elleson', 'admin'
            if not isinstance(to, str) or len(to) > 50:
                raise ValueError('Invalid recipient')
            if sender_id == 'admin':
                if to != 'all' and (to not in self.devices or not self.devices[to].get('approved')):
                    raise ValueError('Recipient unavailable')
            elif to not in ('all', 'admin'):
                raise PermissionError('Hosts may message Elleson or Everyone')
            now = time.monotonic()
            if now - self.chat_last_sent.get(sender_id, -100) < 0.6:
                raise ValueError('Please wait before sending another message')
            self.chat_last_sent[sender_id] = now
            self.chat_seq += 1
            item = {'id': self.chat_seq, 'sender': name, 'role': role,
                    'sender_id': sender_id, 'to': to, 'text': message.strip(), 'time': int(time.time())}
            self.chat_messages.append(item)
            self.chat_messages = self.chat_messages[-300:]
            tmp = self.chat_file.with_suffix('.tmp')
            tmp.write_text(json.dumps({'messages': self.chat_messages}, ensure_ascii=False), encoding='utf-8')
            try: os.chmod(tmp, 0o600)
            except OSError: pass
            tmp.replace(self.chat_file)
            return dict(item)

    def create_deployment(self):
        """Administrator creates an installer key; users never enter a pairing PIN.

        A key grants only a *pending* device enrollment, never remote-control permission.
        """
        with self.lock:
            key = secrets.token_urlsafe(48)
            digest = hashlib.sha256(key.encode()).hexdigest()
            now = time.time()
            self.deployments = {k: v for k, v in self.deployments.items()
                                if v.get('expires', 0) > now and v.get('uses', 0) < 50}
            self.deployments[digest] = {'created': now, 'expires': now+14*86400, 'uses': 0}
            self.save()
            return key

    def enroll(self, deploy_key, name, machine):
        if not isinstance(deploy_key, str) or not isinstance(name, str) or not isinstance(machine, str):
            raise ValueError('Invalid enrollment request')
        name = name.strip()
        if not (1 <= len(name) <= 60) or len(machine) > 100 or any(ord(c) < 32 for c in name):
            raise ValueError('Provide a display name (1–60 characters)')
        if len(deploy_key) < 32 or len(deploy_key) > 256:
            raise ValueError('Invalid deployment configuration')
        with self.lock:
            digest = hashlib.sha256(deploy_key.encode()).hexdigest()
            deployment = self.deployments.get(digest)
            if not deployment or deployment['expires'] < time.time() or deployment['uses'] >= 50:
                raise ValueError('Host setup package expired or disabled; request a fresh package')
            deployment['uses'] += 1
            ident = uuid.uuid4().hex
            secret = secrets.token_urlsafe(36)
            self.devices[ident] = {'name': name, 'machine': machine[:100],
                                   'token_hash': hashlib.sha256(secret.encode()).hexdigest(),
                                   'approved': False, 'joined': time.time()}
            self.runtime[ident] = self.new_runtime()
            self.save()
            return {'id': ident, 'secret': secret, 'name': name, 'approved': False}

    def approve(self, ident):
        with self.lock:
            device = self.devices.get(ident)
            if not device:
                return False
            device['approved'] = True
            self.save()
            return True

    def reset_deployments(self):
        with self.lock:
            self.deployments = {}
            self.save()

    @staticmethod
    def new_runtime():
        return {'seen': 0, 'watched': 0, 'image': None, 'frame_seq': -1,
                'commands': [], 'health': {}, 'audio_wanted': 0,
                'audio': None, 'audio_seq': -1, 'audio_at': 0, 'thumb': None, 'thumb_seq': -1, 'thumb_at': 0,
                'clipboard_pending': None,
                'clipboard_result': None}

    def verify_agent(self, ident, token):
        with self.lock:
            device = self.devices.get(ident)
            return bool(device and token and
                        hmac.compare_digest(device['token_hash'], hashlib.sha256(token.encode()).hexdigest()))

    def poll(self, ident, info):
        with self.lock:
            data = self.runtime.setdefault(ident, self.new_runtime())
            data['seen'] = time.monotonic()
            data['health'] = info if isinstance(info, dict) else {}
            if not data['health'].get('audio_allowed') or data['health'].get('audio_source') != 'microphone':
                data['audio_wanted'] = 0
                data['audio'] = None
            approved = self.devices.get(ident, {}).get('approved', False)
            if not approved:
                data['commands'].clear()
                data['watched'] = 0
                data['audio_wanted'] = 0
                data['audio'] = None
                data['clipboard_pending'] = None
                data['clipboard_result'] = None
                return {'commands': [], 'watching': False, 'audio_listening': False, 'approved': False, 'broadcast': False}
            self.wake.update(ident, data['health'])
            commands = data['commands'][:60]
            del data['commands'][:60]
            return {'commands': commands, 'watching': data['watched'] > time.monotonic(),
                    'audio_listening': data['audio_wanted'] > time.monotonic() and data['watched'] > time.monotonic()
                    and bool(data['health'].get('audio_allowed')), 'audio_source': 'microphone', 'approved': True,
                    'broadcast': bool(self.broadcast['active'] and ident in self.broadcast['targets']
                                      and bool(data['health'].get('broadcast_allowed'))
                                      and time.monotonic() - self.broadcast['at'] < 15),
                    'voice_broadcast': bool(ident in self.voice_broadcast['targets']
                                      and self.voice_broadcast['payload'] is not None
                                      and bool(data['health'].get('voice_allowed'))
                                      and time.monotonic() - self.voice_broadcast['at'] < 60)}

    def frame(self, ident, jpeg, seq):
        with self.lock:
            data = self.runtime.setdefault(ident, self.new_runtime())
            if seq > data['frame_seq']:
                data['image'] = jpeg
                data['frame_seq'] = seq
            data['seen'] = time.monotonic()

    def read_preview(self, ident, thumbnail, after):
        with self.lock:
            if not self.devices.get(ident, {}).get('approved'):
                return 403, -1, b''
            data = self.runtime.get(ident)
            now = time.monotonic()
            if not data or now - data['seen'] > 8:
                return 503, -1, b''
            data['watched'] = now + 5
            if (data['health'].get('capture_error') not in (None, '', 'Starting capture…')
                    or data['health'].get('frame_error')):
                return 502, -1, b''
            seq, image = data['frame_seq'], data['image']
            if thumbnail and (data.get('thumb_building') or data['thumb_seq'] == seq
                              or (data['thumb'] is not None and now - data['thumb_at'] < .5)):
                seq, image = data['thumb_seq'], data['thumb']
                thumbnail = False
            if image is None or seq <= after:
                return 204, seq, b''
            if not thumbnail:
                return 200, seq, image
            data['thumb_building'] = True

        try:
            from PIL import Image
            with Image.open(BytesIO(image)) as pic:
                pic.thumbnail((640, 360))
                buff = BytesIO()
                pic.convert('RGB').save(buff, 'JPEG', quality=55, optimize=True)
                encoded = buff.getvalue()
            with self.lock:
                if self.runtime.get(ident) is not data or not self.devices.get(ident, {}).get('approved'):
                    return 403, -1, b''
                data.update(thumb=encoded, thumb_seq=seq, thumb_at=time.monotonic())
            return 200, seq, encoded
        except (OSError, ValueError):
            return 503, seq, b''
        finally:
            with self.lock:
                data['thumb_building'] = False

    def audio_frame(self, ident, payload, seq):
        with self.lock:
            data = self.runtime.setdefault(ident, self.new_runtime())
            now = time.monotonic()
            if (not self.devices.get(ident, {}).get('approved') or
                data['watched'] <= now or data['audio_wanted'] <= now or
                not data['health'].get('audio_allowed') or data['health'].get('audio_source') != 'microphone'
                or seq <= data['audio_seq']):
                return False
            data['audio'], data['audio_seq'], data['audio_at'] = payload, seq, now
            return True

    def clipboard_begin(self, ident, mode, value):
        if mode not in ('get', 'set') or not isinstance(value, str) or len(value) > MAX_CLIP:
            raise ValueError('Text clipboard limit is 16K characters')
        with self.lock:
            data = self.runtime.get(ident)
            now = time.monotonic()
            if (not self.devices.get(ident, {}).get('approved') or not data or
                now - data['seen'] > 8 or data['watched'] <= now or
                not data['health'].get('clipboard_allowed')):
                raise ValueError('Host unavailable or clipboard sharing disabled on host')
            if len(data['commands']) >= 90:
                raise ValueError('Host command queue is busy')
            ident_request = uuid.uuid4().hex
            data['clipboard_pending'] = {'id': ident_request, 'mode': mode, 'created': now}
            data['clipboard_result'] = None
            data['commands'].append({'action':'clipboard', 'packet':{
                'mode':mode, 'request_id':ident_request, 'text':value if mode=='set' else ''}})
            return ident_request

    def clipboard_finish(self, ident, result):
        with self.lock:
            data = self.runtime.get(ident)
            pending = data.get('clipboard_pending') if data else None
            if not pending or pending['id'] != result.get('request_id') or time.monotonic()-pending['created'] > 20:
                return False
            message = str(result.get('error') or '')[:180]
            value = result.get('text', '')
            if not isinstance(value, str) or len(value) > MAX_CLIP:
                return False
            data['clipboard_result'] = {'id': pending['id'], 'ok': not bool(message), 'text': value, 'error': message}
            data['clipboard_pending'] = None
            return True

    def clipboard_status(self, ident, request_id):
        with self.lock:
            data = self.runtime.get(ident) or {}
            result = data.get('clipboard_result')
            if result and result['id'] == request_id:
                data['clipboard_result'] = None
                return {'status': 'done', **result}
            pending = data.get('clipboard_pending')
            if pending and pending['id'] == request_id and time.monotonic()-pending['created'] < 20:
                return {'status': 'waiting'}
            return {'status':'expired'}

    def queue(self, ident, command):
        with self.lock:
            data = self.runtime.get(ident)
            if not self.devices.get(ident, {}).get('approved', False) or not data or time.monotonic() - data['seen'] > 8 or data['watched'] <= time.monotonic():
                return False
            commands = data['commands']
            # Only drop redundant pointer movement, not button/key releases.
            if command.get('action') == 'control' and command.get('packet', {}).get('type') == 'move':
                if commands and commands[-1].get('action') == 'control' and commands[-1].get('packet', {}).get('type') == 'move':
                    commands[-1] = command
                    return True
            if len(commands) >= 100:
                return False
            commands.append(command)
            return True

    def start_broadcast(self, targets):
        """Only an authenticated admin may start a screen broadcast; hosts opt in."""
        if not isinstance(targets, list) or not 1 <= len(targets) <= 20 or len(targets) != len(set(targets)):
            raise ValueError('Select 1–20 different computers')
        with self.lock:
            now = time.monotonic()
            for ident in targets:
                runtime = self.runtime.get(ident)
                if (not isinstance(ident, str) or not self.devices.get(ident, {}).get('approved')
                    or not runtime or now-runtime['seen'] > 8
                    or not runtime['health'].get('broadcast_allowed')):
                    raise ValueError('All targets must be online, approved and have host broadcast enabled')
            self.broadcast = {'active': True, 'targets': set(targets), 'frame': None, 'seq': -1, 'at': now}
            return {'ok': True, 'targets': len(targets)}

    def put_broadcast(self, frame):
        with self.lock:
            if not self.broadcast['active']:
                raise ValueError('No active broadcast')
            self.broadcast['seq'] += 1
            self.broadcast['frame'] = frame
            self.broadcast['at'] = time.monotonic()
            return self.broadcast['seq']

    def get_broadcast(self, ident, after):
        with self.lock:
            b = self.broadcast
            data = self.runtime.get(ident)
            if (not b['active'] or ident not in b['targets']
                or not self.devices.get(ident, {}).get('approved') or not data
                or not data['health'].get('broadcast_allowed')
                or time.monotonic()-b['at']>15):
                return None, -1
            return (b['frame'] if b['seq'] > after else None), b['seq']

    def stop_broadcast(self):
        with self.lock:
            self.broadcast = {'active': False, 'targets': set(), 'frame': None, 'seq': -1, 'at': 0}

    def put_voice_broadcast(self, targets, payload):
        """Validate a short, opt-in audio announcement before distributing it."""
        if (not isinstance(targets, list) or not 1 <= len(targets) <= 50
            or len(targets) != len(set(targets))
            or any(not isinstance(i, str) or len(i) != 32 for i in targets)):
            raise ValueError('Select 1–50 different computers')
        if not isinstance(payload, bytes) or not 44 <= len(payload) <= MAX_VOICE:
            raise ValueError('Voice clip too large; maximum ten seconds')
        try:
            from io import BytesIO
            with wave.open(BytesIO(payload), 'rb') as wav:
                if (wav.getnchannels() != 1 or wav.getframerate() != 16000 or
                    wav.getsampwidth() != 2 or wav.getcomptype() != 'NONE' or
                    not 0 < wav.getnframes() <= 160000):
                    raise ValueError('Expected a mono, 16kHz PCM WAV under ten seconds')
                if len(wav.readframes(wav.getnframes())) != wav.getnframes()*2:
                    raise ValueError('Incomplete PCM WAV data')
        except (wave.Error, EOFError) as exc:
            raise ValueError('Invalid PCM WAV clip') from exc
        with self.lock:
            now=time.monotonic()
            sent=[];skipped=[]
            for ident in targets:
                rt=self.runtime.get(ident)
                if (self.devices.get(ident,{}).get('approved') and rt and
                    now-rt['seen']<=8 and rt['health'].get('voice_allowed')):
                    sent.append(ident)
                else:
                    skipped.append({'id':ident,'reason':'Offline, unapproved, or voice disabled'})
            if sent:
                self.voice_broadcast={'targets':set(sent), 'payload':payload,
                                      'seq':max(self.voice_broadcast['seq']+1,int(time.time()*1000)),'at':now}
            return {'ok':bool(sent),'queued':len(sent),'sent':sent,'skipped':skipped}

    def get_voice_broadcast(self, ident, after):
        with self.lock:
            b=self.voice_broadcast
            rt=self.runtime.get(ident)
            if (ident not in b['targets'] or not self.devices.get(ident,{}).get('approved')
                or not rt or not rt['health'].get('voice_allowed')
                or time.monotonic()-b['at']>60 or b['seq']<=after):
                return None,-1
            return b['payload'],b['seq']

    def dispatch_broadcast_action(self, targets, mode, packet):
        """Fan out a consent-gated, one-way action to approved online hosts.

        Works for remote hosts on ANY network through the central authenticated hub.
        Each recipient must independently enable the particular broadcast permission.
        No remote execution, clipboard readback, or arbitrary input is accepted here.
        """
        permissions = {'message': 'message_allowed', 'clipboard': 'clipboard_allowed',
                       'drawing': 'annotation_allowed'}
        if mode not in permissions:
            raise ValueError('Unsupported broadcast action')
        if (not isinstance(targets, list) or not 1 <= len(targets) <= 50
            or any(not isinstance(t, str) or len(t) != 32 for t in targets)
            or len(set(targets)) != len(targets)):
            raise ValueError('Select 1–50 different registered computers')
        if mode in ('message', 'clipboard'):
            if not isinstance(packet, dict):
                raise ValueError('Text broadcast requires a packet')
            text = packet.get('text')
            limit = 1200 if mode == 'message' else MAX_CLIP
            if (not isinstance(text, str) or not text.strip() or len(text) > limit
                or any(ord(c) < 32 and c not in '\r\n\t' for c in text)):
                raise ValueError('Enter valid text within the broadcast size limit')
            command_packet = {'text': text}
        else:
            if not isinstance(packet, dict):
                raise ValueError('Drawing packet required')
            # Reuse the same stroke validator as a normal host overlay.
            from ink import InkStore
            InkStore().update('broadcast-validation', packet)
            command_packet = {'seq': packet['seq'], 'strokes': packet['strokes']}
        results = {'sent': [], 'skipped': []}
        now = time.monotonic()
        with self.lock:
            for ident in targets:
                device = self.devices.get(ident)
                data = self.runtime.get(ident)
                reason = None
                if not device or not device.get('approved'):
                    reason = 'Not approved'
                elif not data or now - data['seen'] > 8:
                    reason = 'Offline'
                elif not data['health'].get(permissions[mode]):
                    reason = 'Disabled on host'
                elif mode == 'drawing' and not data['health'].get('ink_ready'):
                    reason = 'Host drawing unavailable'
                elif len(data['commands']) >= 90:
                    reason = 'Host is busy'
                if reason:
                    results['skipped'].append({'id': ident, 'reason': reason})
                    continue
                data['commands'].append({'action': 'broadcast_'+mode,
                                         'packet': command_packet})
                results['sent'].append(ident)
        return {'ok': bool(results['sent']), 'queued': len(results['sent']), **results}

    def listing(self):
        with self.lock:
            now = time.monotonic()
            return [{'id': ident, 'name': d['name'], 'machine': d['machine'],
                     'approved': d.get('approved', False),
                     'online': bool(ident in self.runtime and now - self.runtime[ident]['seen'] < 8),
                     'last_seen_seconds': round(now-self.runtime[ident]['seen'], 1) if ident in self.runtime and self.runtime[ident]['seen'] else None,
                     'viewing': bool(ident in self.runtime and self.runtime[ident]['watched'] > now),
                     'health': self.runtime.get(ident, {}).get('health', {}),
                     'wake': self.wake.status(ident),
                     'lan_peers': [peer for peer in self.runtime.get(ident, {}).get('health', {}).get('lan_peers', [])
                                   if isinstance(peer, str) and peer != ident and peer in self.devices
                                   and self.devices[peer].get('approved') and peer in self.runtime
                                   and now-self.runtime[peer]['seen']<8][:32]}
                    for ident, d in self.devices.items()]

    def list_groups(self):
        with self.lock:
            return [{'id': ident, 'name': data['name'],
                     'devices': [d for d in data['devices'] if d in self.devices]}
                    for ident, data in self.groups.items()]

    def upsert_group(self, name, device_ids, ident=None):
        """Group changes are admin-only; IDs must belong to enrolled hosts."""
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 50 or any(ord(c)<32 for c in name):
            raise ValueError('Group name must contain 1–50 printable characters')
        if not isinstance(device_ids, list) or len(device_ids)>100 or len(set(map(str,device_ids)))!=len(device_ids):
            raise ValueError('Select up to 100 unique computers')
        with self.lock:
            if any(not isinstance(d,str) or d not in self.devices for d in device_ids):
                raise ValueError('Unknown computer in group')
            if len(self.groups)>=100 and (ident is None or ident not in self.groups):
                raise ValueError('Maximum number of groups reached')
            if ident is not None and ident not in self.groups:
                raise ValueError('Group not found')
            ident = ident or uuid.uuid4().hex
            self.groups[ident] = {'name': name.strip(), 'devices': list(device_ids)}
            self.save()
            return {'id':ident, **self.groups[ident]}

    def delete_group(self, ident):
        with self.lock:
            if ident not in self.groups: return False
            del self.groups[ident]
            self.save()
            return True

    def revoke(self, ident):
        with self.lock:
            removed = self.devices.pop(ident, None) is not None
            self.runtime.pop(ident, None)
            for group in self.groups.values():
                if ident in group['devices']:
                    group['devices'].remove(ident)
            if ident in self.broadcast['targets']:
                self.broadcast['targets'].discard(ident)
            self.voice_broadcast['targets'].discard(ident)
            if removed:
                self.save()
            return removed


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, state, scope='legacy'):
        self.state = state
        self.scope = scope
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def handle_one_request(self):
        self.body_consumed = False
        super().handle_one_request()
    def log_message(self, fmt, *args):
        # Avoid logging agent secrets, session cookies, and screen URLs.
        return
    def respond(self, code, content=b'', mime='application/json', headers=None):
        if getattr(self, 'mobile_authenticated', False) and mime.startswith('text/html'):
            page = content.decode('utf-8').replace('href="/', 'href="/mobile/').replace('src="/', 'src="/mobile/')
            page = page.replace('<head>', '<head><script src="/mobile/shell.js"></script>')
            content = page.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        connect = "'self'"
        public_url = self.server.state.public_url
        if self.path.split('?')[0] in ('/', '/index.html') and PUBLIC_ORIGIN.fullmatch(public_url or ''):
            connect += ' ' + public_url
        self.send_header('Content-Security-Policy', f"default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src {connect}; frame-ancestors 'none'")
        for key, val in (headers or {}).items():
            self.send_header(key, str(val))
        self.send_header('Content-Length', str(len(content)))
        # Handlers may reject or finish a request without reading its body.
        # Never let those bytes become the next request on a reused connection.
        if not self.body_consumed and self.headers.get('Content-Length', '0') != '0':
            self.close_connection = True
        if self.close_connection:
            self.send_header('Connection', 'close')
        self.end_headers()
        if content:
            try:
                self.wfile.write(content)
            except (OSError, ConnectionError):
                pass
    def reply(self, code, data, headers=None):
        return self.respond(code, json.dumps(data).encode('utf-8'), headers=headers)
    def body(self, limit=65536):
        try:
            n = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            raise ValueError('Invalid body size')
        if not 0 < n <= limit:
            raise ValueError('Invalid body size')
        payload = self.rfile.read(n)
        if len(payload) != n:
            raise ValueError('Incomplete request body')
        self.body_consumed = True
        return payload
    def json_body(self, limit=65536):
        obj = json.loads(self.body(limit))
        if not isinstance(obj, dict):
            raise ValueError('JSON object required')
        return obj
    def csrf_ok(self):
        origin = self.headers.get('Origin')
        if not origin:
            # Agents and scripts have no Origin; admin POSTs require it.
            return False
        parsed = urlsplit(origin)
        return parsed.scheme in ('http', 'https') and parsed.netloc == self.headers.get('Host')
    def token(self):
        value = self.headers.get('Authorization', '')
        return value[7:] if value.startswith('Bearer ') else ''
    def session_ok(self):
        if self.server.scope == 'admin' and self.client_address[0] in ('127.0.0.1', '::1'):
            return True  # Windows login protects the local desktop; never served on public listener
        if self.server.scope == 'public':
            return bool(getattr(self, 'mobile_authenticated', False))
        jar = cookies.SimpleCookie()
        try: jar.load(self.headers.get('Cookie', ''))
        except cookies.CookieError: return False
        cookie = jar.get('elleson_admin')
        if not cookie: return False
        with self.server.state.lock:
            return self.server.state.sessions.get(cookie.value, 0) > time.time()
    def agent_ok(self):
        ident = self.headers.get('X-Agent-Id', '')
        return ident if self.server.state.verify_agent(ident, self.token()) else ''
    def require_admin(self):
        if not self.session_ok():
            self.reply(401, {'error': 'Administrator sign-in required'})
            return False
        return True
    def route_allowed(self, path):
        self.mobile_authenticated = False
        if path.startswith('/mobile/') and self.command not in ('GET','POST'):
            self.reply(405, {'error':'Method not allowed'})
            return False
        # Block DNS rebinding and foreign Host headers on the local-only console.
        if self.server.scope == 'admin':
            host = self.headers.get('Host', '')
            allowed = ('127.0.0.1:'+str(self.server.server_port),
                       'localhost:'+str(self.server.server_port))
            if host not in allowed or self.client_address[0] not in ('127.0.0.1', '::1'):
                self.close_connection = True
                self.reply(403, {'error':'Local admin console only'})
                return False
        if self.server.scope == 'public' and not path.startswith(('/api/agent/', '/mobile/')):
            self.close_connection = True
            self.reply(404, {'error':'Endpoint not available'})
            return False
        if self.server.scope == 'admin' and path.startswith('/api/agent/'):
            self.close_connection = True
            self.reply(404, {'error':'Not available on admin console'})
            return False
        return True

    def do_GET(self):
        self.mobile_authenticated = False
        path = urlsplit(self.path).path
        if not self.route_allowed(path): return
        if route_mobile(self, 'GET'): return
        path = urlsplit(self.path).path
        if handle_files(self, self.command): return
        if path == '/api/agent/reachability' and self.server.scope == 'public':
            return self.reply(200, {'instance':self.server.state.instance_id},
                              {'Access-Control-Allow-Origin':'*'})
        if path in ('/shared-shell.css', '/shared-shell.js'):
            filename = path.removeprefix('/')
            return self.respond(200, (ROOT/'admin'/filename).read_bytes(),
                                'text/css; charset=utf-8' if filename.endswith('.css') else 'text/javascript; charset=utf-8')
        if path in ('/', '/index.html', '/admin.js', '/admin.css'):
            filename = {'/':'index.html','/index.html':'index.html', '/admin.js':'app.js', '/admin.css':'style.css'}[path]
            mime = {'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}[filename.rsplit('.',1)[1]]
            return self.respond(200, (ROOT/'admin'/filename).read_bytes(), mime)
        if path in ('/fleet/', '/fleet/index.html', '/fleet/app.js', '/fleet/style.css',
                    '/broadcast/', '/broadcast/index.html', '/broadcast/app.js', '/broadcast/style.css',
                    '/groups/', '/groups/index.html', '/groups/app.js', '/groups/style.css',
                    '/chat/', '/chat/index.html', '/chat/app.js', '/chat/style.css'):
            if not self.require_admin(): return
            filename = path.split('/')[-1] or 'index.html'
            mime = {'html':'text/html; charset=utf-8', 'js':'text/javascript; charset=utf-8',
                    'css':'text/css; charset=utf-8'}[filename.rsplit('.',1)[1]]
            return self.respond(200, (ROOT/('chat' if path.startswith('/chat/') else ('broadcast' if path.startswith('/broadcast/') else ('groups' if path.startswith('/groups/') else 'fleet')))/filename).read_bytes(), mime)
        if path == '/api/agent/voice-broadcast':
            ident=self.agent_ok()
            if not ident: return self.reply(401, {'error':'Host authentication required'})
            try:after=int(parse_qs(urlsplit(self.path).query).get('after',['-1'])[0])
            except (ValueError,TypeError):after=-1
            audio,seq=self.server.state.get_voice_broadcast(ident,after)
            if audio is None: return self.respond(204,b'')
            return self.respond(200,audio,'audio/wav',{'X-Voice-Seq':seq})
        if path == '/api/agent/broadcast':
            ident = self.agent_ok()
            if not ident:
                return self.reply(401, {'error': 'Host authentication required'})
            try: after = int(parse_qs(urlsplit(self.path).query).get('after', ['-1'])[0])
            except (ValueError, TypeError): after = -1
            frame, seq = self.server.state.get_broadcast(ident, after)
            if frame is None:
                return self.respond(204, b'', headers={'X-Broadcast-Seq': seq})
            return self.respond(200, frame, 'image/jpeg', {'X-Broadcast-Seq': seq})
        if path == '/api/agent/chat':
            ident = self.agent_ok()
            if not ident: return self.reply(401, {'error':'Host authentication required'})
            if not self.server.state.devices.get(ident, {}).get('approved'):
                return self.reply(403, {'error':'Approval from Elleson required'})
            try: after = int(parse_qs(urlsplit(self.path).query).get('after', ['0'])[0])
            except (ValueError, TypeError): return self.reply(400, {'error':'Invalid chat cursor'})
            try: return self.reply(200, self.server.state.chat_history(after, viewer=ident, room='inbox'))
            except ValueError as exc: return self.reply(400, {'error':str(exc)})
        if path == '/api/session':
            return self.reply(200, {'logged_in': self.session_ok()})
        if not self.require_admin():
            return
        if path == '/api/broadcast/status':
            b = self.server.state.broadcast
            return self.reply(200, {'active': b['active'], 'targets': len(b['targets'])})
        if path == '/api/devices':
            return self.reply(200, {'devices': self.server.state.listing(), 'public_url': self.server.state.public_url,
                                    'instance': self.server.state.instance_id})
        if path == '/api/groups':
            return self.reply(200, {'groups': self.server.state.list_groups()})
        if path == '/api/chat':
            try: after = int(parse_qs(urlsplit(self.path).query).get('after', ['0'])[0])
            except (ValueError, TypeError): return self.reply(400, {'error':'Invalid chat cursor'})
            room = parse_qs(urlsplit(self.path).query).get('room', ['all'])[0]
            try: return self.reply(200, self.server.state.chat_history(after, viewer='admin', room=room))
            except ValueError as exc: return self.reply(400, {'error':str(exc)})
        parts = path.strip('/').split('/')
        if len(parts) >= 2 and parts[0] == 'view':
            ident = parts[1]
            if ident not in self.server.state.devices:
                return self.reply(404, {'error': 'Device not found'})
            if not self.server.state.devices[ident].get('approved', False):
                return self.reply(403, {'error': 'Device awaiting administrator approval'})
            leaf = '/'.join(parts[2:])
            if leaf in ('', 'index.html', 'app.js', 'style.css', 'files.js', 'files.css'):
                filename = {'': 'index.html','index.html':'index.html','app.js':'app.js','style.css':'style.css','files.js':'files.js','files.css':'files.css'}[leaf]
                mime = {'html':'text/html; charset=utf-8','js':'text/javascript; charset=utf-8','css':'text/css; charset=utf-8'}[filename.rsplit('.',1)[1]]
                return self.respond(200, (ROOT/'web'/filename).read_bytes(), mime)
            if leaf in ('frame','thumb'):
                try:
                    after = int(parse_qs(urlsplit(self.path).query).get('after', ['-1'])[0])
                except (ValueError, TypeError):
                    after = -1
                code, seq, image = self.server.state.read_preview(ident, leaf == 'thumb', after)
                if code == 403:
                    return self.reply(code, {'error':'Approval required'})
                if code == 503:
                    return self.reply(code, {'error':'Host is offline or its screen is unavailable. Reconnecting…'})
                if code == 502:
                    with self.server.state.lock:
                        health = self.server.state.runtime.get(ident, {}).get('health', {})
                        message = health.get('capture_error') or health.get('frame_error')
                    return self.reply(code, {'error':'Screen unavailable: '+str(message or 'Capture failed')[:300]})
                return self.respond(code, image, 'image/jpeg', {'X-Frame-Seq':seq})
            with self.server.state.lock:
                data = self.server.state.runtime.get(ident)
                if not data or time.monotonic() - data['seen'] > 8:
                    return self.reply(503, {'error': 'Host is offline'})
                if leaf == 'health':
                    return self.reply(200, data['health'])
                if leaf == 'clipboard':
                    request_id = parse_qs(urlsplit(self.path).query).get('request',[''])[0]
                    if not request_id or len(request_id) != 32:
                        return self.reply(400, {'error':'Clipboard request id required'})
                    return self.reply(200, self.server.state.clipboard_status(ident, request_id))
                if leaf == 'audio':
                    if data['watched'] <= time.monotonic():
                        return self.reply(409, {'error':'Open the screen before listening to audio'})
                    query = parse_qs(urlsplit(self.path).query)
                    if query.get('source') != ['microphone'] or data['health'].get('audio_source') != 'microphone':
                        return self.reply(409, {'error':'Update the host and viewer to use microphone audio'})
                    if not data['health'].get('audio_allowed'):
                        return self.reply(409, {'error':'Microphone sharing is disabled on the host tray'})
                    data['audio_wanted'] = time.monotonic()+3
                    if data['health'].get('audio_error'):
                        return self.reply(422, {'error':str(data['health']['audio_error'])[:300]})
                    seq = data['audio_seq']
                    try: after = int(query.get('after', ['-1'])[0])
                    except (ValueError, TypeError): after = -1
                    if not data['audio'] or time.monotonic()-data['audio_at']>3 or seq <= after:
                        return self.respond(204, b'', headers={'X-Audio-Seq':seq})
                    return self.respond(200, data['audio'], 'audio/wav', {'X-Audio-Seq':seq})
                if leaf == 'ink-status':
                    return self.reply(200, {'ready': data['health'].get('ink_ready', False),
                                            'message': data['health'].get('ink_message', 'Checking host')})
        return self.reply(404, {'error':'Not found'})
    def do_POST(self):
        self.mobile_authenticated = False
        path = urlsplit(self.path).path
        if not self.route_allowed(path): return
        if route_mobile(self, 'POST'): return
        path = urlsplit(self.path).path
        if handle_wake_route(self): return
        if handle_files(self, self.command): return
        try:
            if path == '/api/agent/enroll':
                item = self.json_body(4096)
                with self.server.state.lock:
                    # Restrict outstanding codes and invalid attempts by global rate control.
                    if not hasattr(self.server.state, 'failed_enroll'):
                        self.server.state.failed_enroll = []
                    now = time.monotonic()
                    failed = self.server.state.failed_enroll
                    failed[:] = [t for t in failed if now-t < 60]
                    if len(failed) >= 20:
                        return self.reply(429, {'error': 'Too many enrollment attempts'})
                    try:
                        result = self.server.state.enroll(item.get('deployment_key'), item.get('name'), item.get('machine', ''))
                    except ValueError:
                        failed.append(now)
                        raise
                return self.reply(201, result)
            if path == '/api/agent/chat':
                ident = self.agent_ok()
                if not ident: return self.reply(401, {'error':'Host authentication required'})
                if not self.server.state.devices.get(ident, {}).get('approved'):
                    return self.reply(403, {'error':'Approval from Elleson required'})
                content = self.json_body(2048)
                return self.reply(201, {'message': self.server.state.post_chat(ident, content.get('text'), content.get('to', 'all'))})
            if path == '/api/agent/poll':
                ident = self.agent_ok()
                if not ident:
                    return self.reply(401, {'error': 'Device revoked or key invalid'})
                data = self.json_body(4096)
                return self.reply(200, self.server.state.poll(ident, data.get('health', {})))
            if path == '/api/agent/frame':
                ident = self.agent_ok()
                if not ident:
                    return self.reply(401, {'error':'Device revoked or key invalid'})
                try: seq = int(self.headers.get('X-Frame-Seq', '-1'))
                except ValueError: raise ValueError('Invalid frame sequence')
                if seq < 0: raise ValueError('Invalid frame sequence')
                jpeg = self.body(MAX_FRAME)
                if not jpeg.startswith(b'\xff\xd8\xff') or not jpeg.endswith(b'\xff\xd9'):
                    raise ValueError('Invalid JPEG')
                if not self.server.state.devices.get(ident, {}).get('approved', False):
                    return self.reply(403, {'error': 'Device approval required'})
                self.server.state.frame(ident, jpeg, seq)
                return self.reply(200, {'ok':True})
            if path in ('/api/agent/audio', '/api/agent/clipboard'):
                ident = self.agent_ok()
                if not ident: return self.reply(401, {'error':'Device revoked or key invalid'})
                if path.endswith('/audio'):
                    try: seq = int(self.headers.get('X-Audio-Seq','-1'))
                    except ValueError: raise ValueError('Invalid audio sequence')
                    if seq < 0: raise ValueError('Invalid audio sequence')
                    wav = self.body(MAX_AUDIO)
                    if not (wav.startswith(b'RIFF') and wav[8:12] == b'WAVE'):
                        raise ValueError('Invalid audio block')
                    ok = self.server.state.audio_frame(ident, wav, seq)
                    return self.reply(200 if ok else 409, {'ok':ok})
                else:
                    result = self.json_body(80000)
                    ok = self.server.state.clipboard_finish(ident,result)
                    return self.reply(200 if ok else 409, {'ok':ok})
            if path == '/api/login' and self.server.scope != 'legacy':
                return self.reply(404, {'error':'Password login disabled in desktop app'})
            if path == '/api/login':
                if not self.csrf_ok():
                    return self.reply(403, {'error':'Invalid origin'})
                data = self.json_body(4096)
                with self.server.state.lock:
                    now = time.monotonic()
                    failures = self.server.state.failed_login
                    failures[:] = [t for t in failures if now-t < 60]
                    if len(failures) >= 10:
                        return self.reply(429, {'error':'Too many attempts; retry in one minute'})
                    if not verify_password(str(data.get('password','')), self.server.state.password_hash):
                        failures.append(now)
                        return self.reply(401, {'error': 'Incorrect password'})
                    key = secrets.token_urlsafe(40)
                    self.server.state.sessions[key] = time.time()+8*3600
                forwarded = self.headers.get('X-Forwarded-Proto','')
                secure = (forwarded == 'https') or (urlsplit(self.headers.get('Origin','')).scheme=='https')
                cookie = f'elleson_admin={key}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800' + ('; Secure' if secure else '')
                return self.reply(200, {'ok':True}, {'Set-Cookie':cookie})
            if not self.require_admin():
                return
            if not self.csrf_ok():
                return self.reply(403, {'error':'Invalid origin'})
            if path == '/api/logout':
                jar = cookies.SimpleCookie()
                jar.load(self.headers.get('Cookie', ''))
                with self.server.state.lock:
                    if 'elleson_admin' in jar:
                        self.server.state.sessions.pop(jar['elleson_admin'].value, None)
                return self.reply(200, {'ok':True}, {'Set-Cookie':'elleson_admin=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict'})
            if path == '/api/host-package':
                state = self.server.state
                if not state.public_url:
                    return self.reply(400, {'error':'Save the permanent HTTPS address first'})
                deploy_key = state.create_deployment()
                data = BytesIO()
                with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as bundle:
                    for fname in ('host_gui.py','host_chat.py','host_autostart.py','agent.py','host.py','control_windows.py','ink.py',
                                  'overlay_windows.py','clipboard_windows.py', 'audio_loopback.py','file_worker.py','file_access.py','wake_on_lan.py',
                                  'lan_discovery.py', 'broadcast_display.py', 'announcement_display.py', 'voice_player.py','requirements.txt',
                                  'Start-Elleson-Host.bat','Start-Elleson-Host.ps1',
                                  'Build-Host-EXE.ps1','Build-Host-EXE.bat','Build-Host-Installer.ps1','Build-Host-Installer.bat','Elleson-Host.iss','HOST-SETUP-INSTRUCTIONS.txt'):
                        bundle.write(ROOT/fname, fname)
                    config = json.dumps({'url':state.public_url, 'deployment_key':deploy_key,
                                         'lan_site_key': state.lan_site_key},indent=2)
                    bundle.writestr('agent-deploy.json',config)
                    bundle.writestr('READ-ME-FIRST.txt',
                        '1. Extract this private host package on an authorized Windows PC.\n'
                        '2. Double-click Start-Elleson-Host.bat to run from source.\n'
                        '3. On YOUR ADMIN Windows PC, double-click Build-Host-EXE.bat once.\n'
                        '4. Run Build-Host-Installer.bat to create dist\\Elleson-Host-Setup.exe.\n'
                        '5. The host enters their name, reads the quick guide, then sees a tray icon.\n'
                        '6. Press Ctrl+M to open Elleson Chat (admin and approved computers).\n'
                        '7. No pairing code or Python is needed on the host. Elleson approves the new PC.\n'
                        'Keep this package private: it contains a 14-day enrollment credential.\n')
                return self.respond(200, data.getvalue(), 'application/zip',
                    {'Content-Disposition':'attachment; filename="Elleson-Host-Setup.zip"'})
            if path == '/api/chat':
                item = self.json_body(2048)
                return self.reply(201, {'message': self.server.state.post_chat('admin', item.get('text'), item.get('to', 'all'))})
            if path == '/api/groups':
                item = self.json_body(8192)
                result = self.server.state.upsert_group(item.get('name'), item.get('devices', []), item.get('id'))
                return self.reply(200, result)
            if path == '/api/broadcast/voice':
                raw_ids=self.headers.get('X-Elleson-Targets','')
                ids=raw_ids.split(',') if raw_ids else []
                wav_bytes=self.body(MAX_VOICE)
                return self.reply(200,self.server.state.put_voice_broadcast(ids,wav_bytes))
            if path == '/api/broadcast/action':
                params = self.json_body(85000)
                return self.reply(200, self.server.state.dispatch_broadcast_action(
                    params.get('targets'), params.get('mode'), params.get('packet')))
            if path == '/api/broadcast/start':
                params = self.json_body(4096)
                return self.reply(200, self.server.state.start_broadcast(params.get('targets')))
            if path == '/api/broadcast/stop':
                self.server.state.stop_broadcast()
                return self.reply(200, {'ok': True})
            if path == '/api/broadcast/frame':
                frame = self.body(MAX_BROADCAST_FRAME)
                if not frame.startswith(b'\xff\xd8\xff') or not frame.endswith(b'\xff\xd9'):
                    raise ValueError('Invalid JPEG broadcast frame')
                seq = self.server.state.put_broadcast(frame)
                return self.reply(200, {'ok': True, 'seq': seq})
            if path == '/api/deployments/disable':
                self.server.state.reset_deployments()
                return self.reply(200, {'ok':True})
            if path == '/api/config':
                data = self.json_body(4096)
                url = data.get('public_url','').strip().rstrip('/')
                parsed = urlsplit(url)
                if url and (not PUBLIC_ORIGIN.fullmatch(url) or not parsed.hostname or parsed.port == 0):
                    raise ValueError('Enter a permanent HTTPS URL without a path')
                self.server.state.public_url = url
                self.server.state.save()
                return self.reply(200, {'ok':True})
            parts = path.strip('/').split('/')
            if len(parts)==4 and parts[:2]==['api','devices'] and parts[3]=='approve':
                return self.reply(200, {'ok':self.server.state.approve(parts[2])})
            if len(parts)==3 and parts[0]=='view' and parts[2]=='clipboard':
                item = self.json_body(80000)
                request_id = self.server.state.clipboard_begin(parts[1], item.get('mode'), item.get('text',''))
                return self.reply(202, {'request_id':request_id})
            if len(parts)==3 and parts[0]=='view' and parts[2] in ('control','ink'):
                item = self.json_body(65536)
                if parts[2]=='control':
                    # Whitelist only supported remote input shapes.
                    from control_windows import validate_input
                    validate_input(item)
                elif not (isinstance(item.get('client'), str) and isinstance(item.get('strokes'), list)):
                    raise ValueError('Invalid ink packet')
                queued = self.server.state.queue(parts[1], {'action':parts[2], 'packet':item})
                return self.reply(200 if queued else 503, {'ok':queued, 'error':None if queued else 'Host unavailable or busy'})
            return self.reply(404, {'error':'Not found'})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self.reply(400, {'error':str(exc)[:180]})
    def do_DELETE(self):
        if not self.route_allowed(urlsplit(self.path).path): return
        if not self.require_admin():return
        if not self.csrf_ok():return self.reply(403, {'error':'Invalid origin'})
        path = urlsplit(self.path).path
        if path.startswith('/api/groups/') and len(path.split('/'))==4:
            ok = self.server.state.delete_group(path.rsplit('/', 1)[-1])
            return self.reply(200 if ok else 404, {'ok': ok})
        parts = urlsplit(self.path).path.strip('/').split('/')
        if len(parts)==3 and parts[:2]==['api','devices']:
            return self.reply(200, {'ok':self.server.state.revoke(parts[2])})
        return self.reply(404, {'error':'Not found'})
    def setup(self):
        super().setup()
        self.connection.settimeout(15)


def start_services(data_dir=DATA, public_port=8787, admin_port=8788):
    """Separate PUBLIC host API and LOCAL-ONLY passwordless Windows console.

    The Cloudflare tunnel MUST target public_port. Never expose admin_port.
    """
    if public_port == admin_port:
        raise ValueError('Public and local admin ports must differ')
    state = HubState(data_dir)
    public = Server(('127.0.0.1', public_port), state, scope='public')
    try:
        admin = Server(('127.0.0.1', admin_port), state, scope='admin')
    except Exception:
        public.server_close()
        raise
    for srv in (public, admin):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    return public, admin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8787, help='Cloudflare public host-agent port')
    parser.add_argument('--admin-port', type=int, default=8788, help='Local console port (never expose)')
    parser.add_argument('--data-dir', type=Path, default=DATA)
    args = parser.parse_args()
    servers = start_services(args.data_dir, args.port, args.admin_port)
    print('ELLESON HUB: Public agent endpoint http://127.0.0.1:%s' % args.port)
    print('LOCAL-ONLY ADMIN: http://127.0.0.1:%s (Windows desktop app)' % args.admin_port)
    print('Permanent hostname: %s' % servers[0].state.public_url)
    print('Tunnel the PUBLIC port only. Never publish the local admin port.')
    try:
        while True: time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        for srv in servers:
            srv.shutdown()
            srv.server_close()

if __name__ == '__main__':
    main()
