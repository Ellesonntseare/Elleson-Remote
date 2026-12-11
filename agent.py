"""Elleson Host Agent: visible, explicitly consented outbound connection to Admin Hub."""
import argparse
from pathlib import Path
from http.client import HTTPException
import json
import logging
import queue
import os
import socket
import sys
import threading
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from host import Capture
from ink import InkStore
from overlay_windows import WindowsOverlay, enable_dpi_awareness
from control_windows import apply_input, validate_input
from clipboard_windows import read_text, write_text
from audio_loopback import recorder, encode_wav, BLOCK_FRAMES
from lan_discovery import LanDiscovery
from file_worker import run_files
from wake_on_lan import inventory_worker, handle_wake

DATA = Path(os.environ.get('ELLESON_AGENT_DATA', str(Path(os.environ.get('APPDATA') or Path.home()/'.config')/'EllesonRemote'/'host-agent.json')))
AGENT_USER_AGENT = 'EllesonRemoteAgent/0.6'


def deployment_config_path():
    """Use the configuration sealed into a one-file Windows EXE when available.

    Source runs and older two-file EXEs continue to support a sidecar config.
    Only the administrator builds/distributes an EXE with the private key.
    """
    if getattr(sys, 'frozen', False):
        embedded = Path(getattr(sys, '_MEIPASS', '')) / 'agent-deploy.json'
        if embedded.is_file():
            return embedded
        return Path(sys.executable).resolve().parent / 'agent-deploy.json'
    return Path(__file__).resolve().parent / 'agent-deploy.json'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        raise RuntimeError('Unexpected redirect - check the admin hub URL')


if sys.platform == 'win32':
    import ssl
    import truststore
    from urllib.request import HTTPSHandler

    windows_tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    OPENER = build_opener(NoRedirect(), HTTPSHandler(context=windows_tls))
else:
    OPENER = build_opener(NoRedirect())

# Use the application's identity for all requests, including file/chat polling.
OPENER.addheaders = [('User-Agent', AGENT_USER_AGENT)]


def validate_server(url):
    url = url.strip().rstrip('/')
    parts = urlsplit(url)
    local = parts.hostname in ('127.0.0.1','localhost')
    if not parts.hostname or (parts.scheme != 'https' and not (local and parts.scheme == 'http')) or parts.path not in ('','/') or parts.query or parts.fragment or parts.username or parts.password:
        raise ValueError('Use https://your-permanent-admin-domain (or http://localhost for testing)')
    return url


def request(url, path, data, token=None, ident=None, binary=False, seq=None, content_type='image/jpeg'):
    headers = {'Accept':'application/json','User-Agent':AGENT_USER_AGENT}
    if ident and token:
        headers['X-Agent-Id'] = ident
        headers['Authorization'] = 'Bearer ' + token
    if binary:
        headers['Content-Type']=content_type
        headers['X-Audio-Seq' if content_type=='audio/wav' else 'X-Frame-Seq']=str(seq)
        payload=data
    else:
        headers['Content-Type']='application/json'
        payload=json.dumps(data).encode('utf-8')
    req=Request(url+path, data=payload, headers=headers, method='POST')
    with OPENER.open(req, timeout=8) as resp:
        raw=resp.read(64*1024)
        return json.loads(raw) if raw else {}


def store_settings(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, indent=2), encoding='utf-8')
    try:os.chmod(temp, 0o600)
    except OSError:pass
    temp.replace(path)


def valid_name(name):
    return isinstance(name, str) and bool(name.strip()) and len(name.strip()) <= 60 and not any(ord(c) < 32 for c in name)


def enroll(path=DATA, name=None):
    deploy = deployment_config_path()
    if not deploy.exists():
        raise ValueError('Missing agent-deploy.json. Download a host setup package from Elleson Admin.')
    preset = json.loads(deploy.read_text('utf-8'))
    url = validate_server(preset['url'])
    key = preset['deployment_key']
    if not isinstance(key, str) or not key:
        raise ValueError('Invalid preconfigured host package')
    if name is None:
        print('\nWELCOME TO ELLESON REMOTE HOST')
        print('This PC will be listed in Elleson Admin and must be approved by the administrator.')
        while True:
            name = input('What is your name? ').strip()
            if valid_name(name): break
            print('Please use 1–60 characters.')
    elif not valid_name(name):
        raise ValueError('Name must contain 1–60 printable characters')
    result = request(url, '/api/agent/enroll',
                     {'name':name,'machine':socket.gethostname(),'deployment_key':key})
    config={'url':url, 'id':result['id'], 'secret':result['secret'], 'name':name,
            'lan_site_key':preset.get('lan_site_key','')}
    store_settings(path,config)
    return config


class Agent:
    def __init__(self,config, monitor=1, demo=False):
        self.config=config
        self.capture=Capture(monitor, demo)
        self.ink=InkStore()
        self.ink_visible_strokes=0
        self.capture.ink=self.ink
        self.demo=demo
        self.overlay=None
        self.ink_message='Host drawing overlay initializing'
        self.ready=False
        self.stop=threading.Event()
        self.thread=None
        self.capture_thread=None
        self.file_thread=None
        self.wake_thread=None
        self.wake_adapters=[]
        self.wake_error=None
        self.media_threads=[]
        self.last_poll_at=0
        self.frame_error=None
        self.last_uploaded=-1
        self.last_upload_at=0
        self.last_logged_state=None
        self.failure_count=0
        self.last_error=None
        self.approved=False
        self.watching=False
        self.clipboard_allowed=False
        self.audio_allowed=False
        self.audio_listening=False
        self.audio_seq=-1
        self.audio_chunk=None
        self.audio_error=None
        self.audio_thread=None
        self.last_audio_upload=-1
        self.audio_lock=threading.Lock()
        self.broadcast_allowed=False
        self.message_allowed=False
        self.voice_allowed=False
        self.voice_seq=-1
        self.voice_player=None
        self.annotation_allowed=False
        self.announcement_display=None
        self.broadcast_display=None
        self.broadcast_seq=-1
        self.on_broadcast_close = None
        self.chat_since = 0
        self.chat_at = 0
        self.chat_initialized = False
        self.chat_outbox = queue.Queue(maxsize=20)
        self.on_chat_messages = None
        self.on_chat_error = None
        self.lan = None
        if isinstance(config.get('lan_site_key'), str) and len(config.get('lan_site_key'))>=32:
            self.lan=LanDiscovery(config['id'], config['lan_site_key'])
    def start(self):
        enable_dpi_awareness()
        if self.lan: self.lan.start()
        if sys.platform=='win32' and not self.demo:
            try:
                self.overlay=WindowsOverlay(self.capture.monitor,self.ink)
                self.ready=True
                self.ink_message='Host drawings enabled'
            except Exception as exc:
                self.ink_message='Drawing overlay not available: '+str(exc)
        elif self.demo:
            self.ready=True
            self.ink_message='Demo drawing available'
        else:
            self.ink_message='Host overlay requires Windows'
        self.capture_thread=threading.Thread(target=self.capture.run,daemon=True)
        self.capture_thread.start()
        self.thread=threading.Thread(target=self.run_network,daemon=True)
        self.thread.start()
        for audio in (False, True):
            worker = threading.Thread(target=self.run_media, args=(audio,), daemon=True)
            self.media_threads.append(worker)
            worker.start()
        self.file_thread = threading.Thread(target=run_files, args=(self, OPENER), daemon=True)
        self.file_thread.start()
        if sys.platform == 'win32' and not self.demo:
            self.wake_thread = threading.Thread(target=inventory_worker, args=(self,), daemon=True)
            self.wake_thread.start()
        if sys.platform=='win32' and not self.demo:
            self.audio_thread=threading.Thread(target=self.capture_audio,daemon=True)
            self.audio_thread.start()

    def send_chat(self, text, to='all'):
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 600 or to not in ('all', 'admin'):
            return False
        try:
            self.chat_outbox.put_nowait({'text': text.strip(), 'to': to})
            return True
        except queue.Full:
            return False

    def chat_refresh(self):
        if not self.approved:
            return
        now = time.monotonic()
        if now - self.chat_at < 1.8:
            return
        self.chat_at = now
        try:
            # Send pending text first, to make typing feel immediate.
            if not self.chat_outbox.empty():
                value = self.chat_outbox.queue[0]
                request(self.config['url'], '/api/agent/chat', value,
                        self.config['secret'], self.config['id'])
                self.chat_outbox.get_nowait()
            req = Request(self.config['url']+'/api/agent/chat?after='+str(self.chat_since),
                          headers={'Authorization':'Bearer '+self.config['secret'],
                                   'X-Agent-Id':self.config['id']})
            with OPENER.open(req, timeout=7) as response:
                result = json.loads(response.read(100_000))
            updates = result.get('messages', [])
            if self.on_chat_messages and (updates or not self.chat_initialized):
                self.on_chat_messages(updates)
            self.chat_initialized = True
            self.chat_since = max(self.chat_since, result.get('last_id', self.chat_since))
        except HTTPError as exc:
            if exc.code == 400 and self.on_chat_error:
                self.on_chat_error('Message not sent; please try again')
                try:self.chat_outbox.get_nowait()
                except queue.Empty:pass
            elif exc.code == 403:
                return
        except (URLError, TimeoutError, OSError, ValueError, RuntimeError):
            pass  # Keep the message queued while connectivity is recovering.

    def capture_audio(self):
        # No audio device is opened while audio sharing is switched off or not requested.
        while not self.stop.is_set():
            if not (self.approved and self.watching and self.audio_allowed and self.audio_listening):
                self.stop.wait(.25)
                continue
            try:
                with recorder() as rec:
                    self.audio_error=None
                    while (not self.stop.is_set() and self.approved and self.watching
                           and self.audio_allowed and self.audio_listening):
                        samples = rec.record(numframes=BLOCK_FRAMES)
                        block = encode_wav(samples)
                        with self.audio_lock:
                            self.audio_seq += 1
                            self.audio_chunk = block
            except Exception as exc:
                self.audio_error=type(exc).__name__ + ': '+str(exc)[:100]
                self.stop.wait(2)

    def handle(self,cmd):
        try:
            action=cmd.get('action')
            packet=cmd.get('packet')
            if action=='wake_on_lan':
                handle_wake(self, packet, request)
            elif action=='control':
                validate_input(packet)
                if self.demo: return
                apply_input(packet,self.capture.bounds)
            elif action=='clipboard':
                # Text clipboard operations are individually requested from the viewer.
                if not self.clipboard_allowed or not self.approved or not self.watching:
                    return
                if not isinstance(packet,dict) or not isinstance(packet.get('request_id'),str):
                    raise ValueError('Invalid clipboard request')
                mode=packet.get('mode')
                if mode=='get':
                    result=read_text()
                elif mode=='set':
                    write_text(packet.get('text',''))
                    result=''
                else:
                    raise ValueError('Unsupported clipboard command')
                request(self.config['url'],'/api/agent/clipboard',
                        {'request_id':packet['request_id'],'text':result},self.config['secret'],self.config['id'])
            elif action=='broadcast_message':
                if self.approved and self.message_allowed and isinstance(packet, dict):
                    value = packet.get('text')
                    if isinstance(value, str) and 0 < len(value) <= 1200:
                        if sys.platform=='win32' and not self.demo:
                            if self.announcement_display is None:
                                from announcement_display import AnnouncementDisplay
                                self.announcement_display=AnnouncementDisplay()
                            self.announcement_display.show(value)
            elif action=='broadcast_clipboard':
                if self.approved and self.clipboard_allowed and isinstance(packet, dict):
                    value = packet.get('text')
                    if isinstance(value, str) and 0 < len(value) <= 16384:
                        if sys.platform=='win32' and not self.demo:
                            write_text(value)
            elif action=='broadcast_drawing':
                if self.approved and self.annotation_allowed and self.ready and isinstance(packet, dict):
                    self.ink.update('universal-broadcast', packet)
            elif action=='ink' and self.ready:
                if isinstance(packet,dict) and isinstance(packet.get('client'),str):
                    self.ink.update(packet['client'],packet)
        except (ValueError,TypeError,RuntimeError,OSError,HTTPError,URLError) as exc:
            self.last_error='Remote command failed: '+str(exc)
            if cmd.get('action')=='clipboard' and isinstance(cmd.get('packet'),dict):
                ident=cmd['packet'].get('request_id')
                if ident:
                    try:
                        request(self.config['url'],'/api/agent/clipboard',
                                {'request_id':ident,'text':'','error':str(exc)[:150]},
                                self.config['secret'],self.config['id'])
                    except Exception: pass
    def voice_refresh(self, wanted):
        if not (wanted and self.approved and self.voice_allowed):return
        try:
            req=Request(self.config['url']+'/api/agent/voice-broadcast?after='+str(self.voice_seq),
                        headers={'Authorization':'Bearer '+self.config['secret'],
                                 'X-Agent-Id':self.config['id']})
            with OPENER.open(req,timeout=6) as response:
                if response.status!=200:return
                raw=response.read(330001)
                seq=int(response.headers.get('X-Voice-Seq','-1'))
            if seq<=self.voice_seq or len(raw)>330000 or not raw.startswith(b'RIFF'):return
            self.voice_seq=seq
            if sys.platform=='win32' and not self.demo:
                if self.voice_player is None:
                    from voice_player import VoicePlayer
                    self.voice_player=VoicePlayer()
                self.voice_player.play(raw)
        except (HTTPError,URLError,TimeoutError,OSError,ValueError) as exc:
            self.last_error='Voice broadcast download: '+type(exc).__name__

    def broadcast_closed(self):
        self.broadcast_allowed=False
        if self.on_broadcast_close:
            self.on_broadcast_close()

    def broadcast_refresh(self, wanted):
        if not wanted or not self.broadcast_allowed or not self.approved:
            self.broadcast_seq = -1
            if self.broadcast_display:
                self.broadcast_display.close()
                self.broadcast_display = None
            return
        try:
            url = self.config['url'] + '/api/agent/broadcast?after=' + str(self.broadcast_seq)
            req = Request(url, headers={'Authorization': 'Bearer '+self.config['secret'],
                                        'X-Agent-Id': self.config['id']})
            with OPENER.open(req, timeout=5) as response:
                if response.status == 204: return
                if response.status != 200: return
                data = response.read(450001)
                if len(data)>450000 or not (data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9')): return
                seq = int(response.headers.get('X-Broadcast-Seq', '-1'))
            if seq <= self.broadcast_seq: return
            self.broadcast_seq=seq
            if sys.platform == 'win32' and not self.demo:
                if not self.broadcast_display:
                    from broadcast_display import BroadcastDisplay
                    self.broadcast_display=BroadcastDisplay(on_close=self.broadcast_closed)
                self.broadcast_display.show(data)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            self.last_error='Broadcast download: '+type(exc).__name__

    def run_media(self, audio=False):
        """Upload the latest sample independently of the connection heartbeat."""
        cfg = self.config
        while not self.stop.wait(.03):
            if not self.approved or not self.watching or time.monotonic()-self.last_poll_at > 8:
                continue
            if audio:
                if not self.audio_listening or not self.audio_allowed:
                    continue
                with self.audio_lock:
                    seq, payload = self.audio_seq, self.audio_chunk
                previous = self.last_audio_upload
            else:
                self.capture.last_request = time.monotonic()
                with self.capture.lock:
                    seq, payload = self.capture.seq, self.capture.frame
                previous = self.last_uploaded
            if payload is None or seq <= previous:
                continue
            try:
                request(cfg['url'], '/api/agent/audio' if audio else '/api/agent/frame',
                        payload, cfg['secret'], cfg['id'], binary=True, seq=seq,
                        content_type='audio/wav' if audio else 'image/jpeg')
                if audio:
                    self.last_audio_upload = seq
                else:
                    self.last_uploaded = seq
                    self.last_upload_at = time.monotonic()
                    self.frame_error = None
            except (HTTPError, HTTPException, URLError, OSError, TimeoutError, RuntimeError, ValueError) as exc:
                if isinstance(exc, HTTPError):
                    exc.close()
                    if exc.code == 401:
                        self.stop.set()
                if audio:
                    self.audio_error = 'Microphone upload: '+type(exc).__name__
                else:
                    self.frame_error = 'Screen upload: '+type(exc).__name__
                self.stop.wait(.5)

    def run_network(self):
        cfg=self.config
        while not self.stop.is_set():
            try:
                info={'file_transfer': 1, 'ink_ready':self.ready,'ink_message':self.ink_message,
                      'ink_visible_strokes':self.ink_visible_strokes,
                      'wake_relay':int(sys.platform == 'win32' and not self.demo),
                      'wake_adapters':self.wake_adapters, 'wake_error':self.wake_error,
                      'control':sys.platform=='win32' and not self.demo,
                      'demo':self.demo, 'capture_error':self.capture.error,
                      'frame_error':self.frame_error,
                      'screen':self.capture.bounds,'name':cfg['name'],
                      'frame_seq':self.capture.seq,'frame_bytes':self.capture.frame_size,
                      'capture_fps':round(self.capture.actual_fps, 1),
                      'max_fps':self.capture.max_fps,
                      'agent_error':self.last_error, 'clipboard_allowed':self.clipboard_allowed,
                      'audio_allowed':self.audio_allowed, 'audio_source':'microphone',
                      'audio_error':self.audio_error,
                      'broadcast_allowed': self.broadcast_allowed,
                      'message_allowed': self.message_allowed,
                      'voice_allowed': self.voice_allowed,
                      'annotation_allowed': self.annotation_allowed,
                      'lan_peers': self.lan.peers() if self.lan else []}
                reply=request(cfg['url'],'/api/agent/poll',{'health':info},cfg['secret'],cfg['id'])
                self.last_poll_at = time.monotonic()
                self.approved = bool(reply.get('approved', False))
                self.watching = self.approved and bool(reply.get('watching', False))
                self.audio_listening = (self.watching and reply.get('audio_source') == 'microphone'
                                        and bool(reply.get('audio_listening', False)))
                self.last_error=None
                for cmd in reply.get('commands',[]):
                    if isinstance(cmd,dict):self.handle(cmd)
                self.chat_refresh()
                self.broadcast_refresh(reply.get('broadcast', False))
                self.voice_refresh(reply.get('voice_broadcast',False))
                status = 'online' if self.approved else 'pending'
                if self.last_logged_state != status:
                    logging.info('Connected to admin hub: %s', status)
                    self.last_logged_state=status
                self.failure_count=0
                self.stop.wait(.12 if reply.get('watching') else .7)
            except HTTPError as exc:
                exc.close()
                if exc.code==401:
                    logging.warning('Device revoked by admin; stop connecting')
                    self.last_error='Device revoked / invalid key'
                    self.stop.set()
                    break
                self.handle_offline('Hub HTTP error '+str(exc.code))
            except (HTTPException,URLError,TimeoutError,OSError,RuntimeError,ValueError) as exc:
                self.handle_offline(type(exc).__name__)
    def handle_offline(self,reason):
        self.watching=False
        self.audio_listening=False
        self.broadcast_refresh(False)
        if self.last_logged_state!='offline':
            logging.warning('Hub unavailable; reconnecting (%s)', reason)
            self.last_logged_state='offline'
        self.failure_count=min(self.failure_count+1,5)
        self.stop.wait(min(20,2**self.failure_count))
    def tick(self):
        if self.overlay:
            try:
                self.overlay.tick()
                self.ink_visible_strokes=len(self.overlay.last_signature or ())
            except Exception as exc:
                self.ink_message='Host overlay stopped: '+str(exc)
                self.ready=False
                try:self.overlay.close()
                except Exception:pass
                self.overlay=None
    def close(self):
        self.stop.set()
        self.capture.stop.set()
        self.broadcast_refresh(False)
        if self.announcement_display: self.announcement_display.close()
        if self.voice_player: self.voice_player.close()
        if self.lan: self.lan.close()
        if self.overlay:self.overlay.close()
        if self.thread:self.thread.join(timeout=2)
        if self.capture_thread:self.capture_thread.join(timeout=2)
        if self.audio_thread:self.audio_thread.join(timeout=2)
        if self.file_thread:self.file_thread.join(timeout=9)
        if self.wake_thread:self.wake_thread.join(timeout=13)
        for worker in self.media_threads:worker.join(timeout=9)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--monitor',type=int,default=1)
    parser.add_argument('--demo',action='store_true',help='Show a safe demo screen for testing')
    parser.add_argument('--settings',type=Path,default=DATA)
    parser.add_argument('--re-enroll',action='store_true')
    args=parser.parse_args()
    try:
        if args.re_enroll or not args.settings.exists():config=enroll(args.settings)
        else:config=json.loads(args.settings.read_text('utf-8'))
        config['url']=validate_server(config['url'])
    except (OSError,KeyError,ValueError,HTTPError,URLError) as exc:
        print('Enrollment failed:',exc)
        return 1
    print('\nELLESON REMOTE HOST')
    print('Name:',config['name'])
    print('Admin hub:',config['url'])
    print('This app will share the desktop with an authorized admin and accept mouse/keyboard commands.')
    print('You can STOP sharing at any time with Ctrl+C or by closing this window.')
    if input('Start screen sharing now? Type YES to consent: ').strip()!='YES':
        print('Sharing not started.')
        return 0
    agent=Agent(config,args.monitor,args.demo)
    agent.start()
    print('SHARING ACTIVE. Keep this window open; Ctrl+C stops sharing.\n')
    try:
        while not agent.stop.is_set():
            agent.tick()
            agent.stop.wait(1/30)
    except KeyboardInterrupt:pass
    finally:
        print('Sharing stopped.')
        agent.close()
    return 0

if __name__=='__main__':sys.exit(main())
