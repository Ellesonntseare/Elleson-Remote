"""Elleson Remote Windows host: name-only first launch, quiet system-tray mode.

The tray icon remains available whenever the app is running, including when an
administrator is viewing or controlling this computer. No notification balloons
or additional on-screen status windows are displayed.
"""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import threading
import time

from agent import Agent, DATA, enroll, valid_name, validate_server
from host_autostart import is_enabled as autostart_enabled, set_enabled as set_autostart

PENDING = DATA.with_name('pending-name.json')
GUIDE = DATA.with_name('quick-guide-seen.json')


def logging_setup():
    folder = DATA.parent
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder/'host.log', maxBytes=200000, backupCount=1, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format='%(asctime)s %(levelname)s %(message)s')


def show_quick_guide(parent):
    import tkinter as tk
    tk.Label(parent, text='Quick guide', font=('Segoe UI', 14, 'bold'),
             bg='#f8fafc', fg='#17253a').pack(anchor='w', pady=(0, 9))
    for line in ('A message, temporary drawing, or shared screen may appear.',
                 'Temporary drawings can disappear automatically.',
                 'To ask a question or open group chat, press Ctrl + M.',
                 'Your message will be sent to admin.'):
        tk.Label(parent, text='•  '+line, wraplength=380, justify='left',
                 bg='#f8fafc', fg='#26384a', font=('Segoe UI', 9)).pack(anchor='w', pady=4)


def name_dialog():
    """Collect the display name and show the first-run guide."""
    import tkinter as tk
    root = tk.Tk()
    root.title('Elleson Remote')
    root.resizable(False, False)
    root.configure(bg='#f8fafc')

    header = tk.Frame(root, bg='#172d40', padx=26, pady=20)
    header.pack(fill='x')
    tk.Label(header, text='What is your name?', font=('Segoe UI', 18, 'bold'),
             bg='#172d40', fg='white').pack(anchor='w')
    name = tk.StringVar()
    field = tk.Frame(header, bg='white', padx=10, pady=7,
                     highlightthickness=2, highlightbackground='#7d97a4')
    field.pack(fill='x', pady=(12, 0))
    entry = tk.Entry(field, textvariable=name, font=('Segoe UI', 12),
                     bg='white', fg='#172d40', insertbackground='#172d40', relief='flat')
    entry.pack(fill='x')
    entry.bind('<FocusIn>', lambda _: field.configure(highlightbackground='#59d5c3'))
    entry.bind('<FocusOut>', lambda _: field.configure(highlightbackground='#7d97a4'))
    feedback = tk.StringVar()
    error_label = tk.Label(header, textvariable=feedback, fg='#ffcbbe', bg='#172d40',
                           font=('Segoe UI', 10), justify='left', wraplength=370)

    holder = tk.Frame(root, bg='#f8fafc', padx=26, pady=20)
    holder.pack(fill='both', expand=True)
    show_quick_guide(holder)
    result = {'name': None}

    def submit(_evt=None):
        value = name.get().strip()
        if not valid_name(value):
            feedback.set('Enter a name of 1 to 60 printable characters.')
            error_label.pack(anchor='w', pady=(6, 0))
            entry.focus_set()
            return
        result['name'] = value
        root.destroy()

    tk.Frame(holder, height=1, bg='#d6e1e6').pack(fill='x', pady=(14, 12))
    tk.Button(holder, text='Continue', font=('Segoe UI', 11, 'bold'), command=submit,
              bg='#13695f', fg='white', activebackground='#10574f', activeforeground='white',
              relief='flat', cursor='hand2', padx=20, pady=6).pack(anchor='e')
    entry.bind('<Return>', submit)
    root.protocol('WM_DELETE_WINDOW', root.destroy)
    root.update_idletasks()
    root.eval(f'tk::PlaceWindow {root.winfo_toplevel()} center')
    entry.focus_force()
    root.mainloop()
    return result['name']


def quick_guide_dialog():
    """Shown once after name entry; no account setup, PIN, or extra configuration."""
    import tkinter as tk
    root = tk.Tk()
    root.title('Elleson Remote — Quick guide')
    root.resizable(False, False)
    root.configure(bg='#f8fafc')
    frame = tk.Frame(root, padx=22, pady=17, bg='#f8fafc')
    frame.pack(fill='both', expand=True)
    show_quick_guide(frame)
    accepted = False
    def accept():
        nonlocal accepted
        accepted = True
        root.destroy()
    tk.Button(frame, text='Got it', command=accept, padx=24,
              font=('Segoe UI', 10, 'bold')).pack(anchor='e', pady=(9, 0))
    root.protocol('WM_DELETE_WINDOW', root.destroy)
    root.update_idletasks()
    root.eval(f'tk::PlaceWindow {root.winfo_toplevel()} center')
    root.mainloop()
    return accepted


def make_icon(color):
    from PIL import Image, ImageDraw
    icon = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((5, 6, 59, 47), radius=10, fill='#172b4d')
    draw.rounded_rectangle((11, 12, 53, 40), radius=5, fill='#edf7ff')
    draw.rectangle((27, 47, 37, 54), fill='#172b4d')
    draw.rounded_rectangle((19, 54, 45, 59), radius=3, fill='#172b4d')
    draw.ellipse((43, 2, 62, 21), fill=color, outline='#f8fafc', width=2)
    return icon


def current_status(agent, error):
    if error:
        return 'Connection setup unavailable'
    if agent is None:
        return 'Connecting to Elleson Hub'
    if agent.stop.is_set():
        return 'Disconnected'
    if agent.last_logged_state == 'offline':
        return 'Reconnecting'
    if agent.last_logged_state is None:
        return 'Connecting to Elleson Hub'
    if not agent.approved:
        return 'Waiting for Elleson to approve this PC'
    if agent.watching:
        return 'Elleson is viewing this PC'
    return 'Online — ready for remote access'


class TrayHost:
    def __init__(self, pending):
        self.pending = pending
        self.quit = threading.Event()
        self.agent = None
        self.error = None
        self.worker = None
        self.icon = None
        self.status = ''
        self.clipboard_pref = False
        self.audio_pref = False
        self.broadcast_pref = False
        self.message_pref = False
        self.voice_pref = False
        self.annotation_pref = False
        self.chat = None
        self.chat_hotkey = None

    def stop(self, icon=None, _item=None):
        self.quit.set()
        if self.agent:
            self.agent.stop.set()
        if icon:
            icon.stop()

    def toggle_autostart(self, _icon, _item):
        """Visible user-controlled startup switch; never restart after Exit."""
        try:
            set_autostart(not autostart_enabled())
            self.error = None
        except (OSError, RuntimeError, ValueError) as exc:
            logging.exception('Could not change Windows startup setting')
            self.error = 'Startup setting: ' + str(exc)[:90]
        if self.icon:
            self.icon.update_menu()

    def enable_clipboard(self, _icon, _item):
        self.clipboard_pref = not self.clipboard_pref
        if self.agent: self.agent.clipboard_allowed = self.clipboard_pref
        if self.icon: self.icon.update_menu()

    def enable_audio(self, _icon, _item):
        self.audio_pref = not self.audio_pref
        if self.agent: self.agent.audio_allowed = self.audio_pref
        if self.icon: self.icon.update_menu()

    def enable_broadcast(self, _icon, _item):
        self.broadcast_pref = not self.broadcast_pref
        if self.agent: self.agent.broadcast_allowed = self.broadcast_pref
        if self.icon: self.icon.update_menu()

    def enable_messages(self, _icon, _item):
        self.message_pref = not self.message_pref
        if self.agent: self.agent.message_allowed = self.message_pref
        if self.icon: self.icon.update_menu()

    def enable_voice(self, _icon, _item):
        self.voice_pref = not self.voice_pref
        if self.agent:self.agent.voice_allowed=self.voice_pref
        if self.icon:self.icon.update_menu()

    def enable_annotations(self, _icon, _item):
        self.annotation_pref = not self.annotation_pref
        if self.agent: self.agent.annotation_allowed = self.annotation_pref
        if self.icon: self.icon.update_menu()

    def broadcast_closed(self):
        self.broadcast_pref = False
        if self.icon:
            try: self.icon.update_menu()
            except Exception: pass

    def worker_main(self):
        """All overlay creation, pumping, and cleanup remain on this one thread."""
        delay = 2
        while not self.quit.is_set():
            agent = None
            try:
                if DATA.exists():
                    config = json.loads(DATA.read_text('utf-8'))
                    config['url'] = validate_server(config['url'])
                else:
                    config = enroll(DATA, self.pending)
                    # Enrollment succeeded; remove the pending-name cache.
                    try: PENDING.unlink(missing_ok=True)
                    except OSError: pass
                self.error = None
                agent = Agent(config)
                agent.clipboard_allowed = self.clipboard_pref
                agent.audio_allowed = self.audio_pref
                agent.broadcast_allowed = self.broadcast_pref
                agent.message_allowed = self.message_pref
                agent.voice_allowed = self.voice_pref
                agent.annotation_allowed = self.annotation_pref
                agent.on_broadcast_close = self.broadcast_closed
                if self.chat is not None:
                    agent.on_chat_messages = self.chat.receive
                    agent.on_chat_error = self.chat.error
                self.agent = agent
                agent.start()
                delay = 2
                while not self.quit.is_set() and not agent.stop.is_set():
                    agent.tick()
                    self.quit.wait(1/30)
                # A revoked device doesn't silently register again.
                if agent.stop.is_set() and not self.quit.is_set():
                    self.error = 'Computer access revoked by Elleson'
                    self.quit.wait(3)
                    break
            except Exception as exc:
                # No modal error windows: errors remain accessible in the tray and log.
                logging.exception('Host startup or connection error')
                self.error = type(exc).__name__ + ': ' + str(exc)[:100]
                self.quit.wait(delay)
                delay = min(30, delay*2)
            finally:
                if agent:
                    try: agent.close()
                    except Exception: logging.exception('Host cleanup error')
                self.agent = None

    def run(self):
        from pystray import Icon, Menu, MenuItem
        from host_chat import HostChatUI, ChatHotkey
        def session_status():
            agent = self.agent
            ready = bool(agent and agent.approved and not agent.stop.is_set()
                         and agent.last_logged_state not in (None, 'offline'))
            return current_status(agent, self.error), ready
        self.chat = HostChatUI(lambda: self.agent, session_status, lambda: self.stop(self.icon))
        self.chat_hotkey = ChatHotkey(self.chat.open)
        self.worker = threading.Thread(target=self.worker_main, name='EllesonAgent', daemon=True)

        def status_label(_item):
            return 'Status: ' + current_status(self.agent, self.error)

        def on_ready(icon):
            if self.quit.is_set():
                icon.stop()
                return
            icon.visible = True
            # pystray setup runs independently, permitting periodic title/icon updates.
            last = ''
            while not self.quit.wait(0.8):
                status = current_status(self.agent, self.error)
                if status != last:
                    self.status = status
                    last = status
                    try:
                        icon.title = 'Elleson Remote — ' + status
                        icon.icon = make_icon('#16a34a' if self.agent and self.agent.approved and self.agent.watching
                                              else '#f59e0b' if 'approval' in status.lower()
                                              else '#64748b' if 'reconnect' in status.lower() or self.error
                                              else '#0ea5e9')
                        icon.update_menu()
                    except Exception: logging.exception('Tray update failed')

        self.icon = Icon('elleson-remote', make_icon('#0ea5e9'),
                         'Elleson Remote — Connecting to Elleson Hub',
                         menu=Menu(MenuItem(status_label, None, enabled=False),
                                   MenuItem('Open chat (Ctrl+M)', lambda _icon, _item:self.chat.open(), default=True),
                                   MenuItem('Help / Quick guide', lambda _icon, _item:quick_guide_dialog()),
                                   MenuItem('Start with Windows (after sign-in)', self.toggle_autostart,
                                            checked=lambda _item:autostart_enabled(),
                                            enabled=lambda _item:bool(getattr(sys, 'frozen', False))),
                                   MenuItem('Allow text clipboard transfers', self.enable_clipboard,
                                            checked=lambda _item:self.clipboard_pref),
                                   MenuItem('Allow system audio sharing', self.enable_audio,
                                            checked=lambda _item:self.audio_pref),
                                   MenuItem('Allow screen broadcasts from Elleson', self.enable_broadcast,
                                            checked=lambda _item:self.broadcast_pref),
                                   MenuItem('Allow text announcements from Elleson', self.enable_messages,
                                            checked=lambda _item:self.message_pref),
                                   MenuItem('Allow voice broadcasts from Elleson', self.enable_voice,
                                            checked=lambda _item:self.voice_pref),
                                   MenuItem('Allow broadcast drawings', self.enable_annotations,
                                            checked=lambda _item:self.annotation_pref),
                                   MenuItem('Stop sharing and exit', self.stop)))
        try:
            self.chat.start()
            self.chat_hotkey.start()
            self.worker.start()
            self.icon.run(setup=on_ready)
        finally:
            self.stop()
            if self.chat_hotkey: self.chat_hotkey.close()
            if self.chat: self.chat.close()
            if self.worker:
                self.worker.join(timeout=5)


def main():
    if sys.platform != 'win32':
        raise RuntimeError('The Elleson Remote tray host is for Windows 10 and 11.')
    logging_setup()
    # Mutex prevents multiple copies of the host registering or running together.
    import ctypes
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'Local\\EllesonRemoteHostAgent')
    if not mutex:
        return 1
    try:
        if ctypes.windll.kernel32.GetLastError() == 183:
            return 0
        if DATA.exists():
            pending = None
        elif PENDING.exists():
            try: pending = json.loads(PENDING.read_text('utf-8'))['name']
            except (OSError, KeyError, ValueError): pending = None
            if not valid_name(pending): pending = None
        else:
            pending = None
        guide_shown = False
        if pending is None and not DATA.exists():
            pending = name_dialog()
            if pending is None:
                return 0
            guide_shown = True
            PENDING.parent.mkdir(parents=True, exist_ok=True)
            PENDING.write_text(json.dumps({'name':pending}),encoding='utf-8')
        if not GUIDE.exists():
            if not guide_shown and not quick_guide_dialog():
                return 0
            GUIDE.parent.mkdir(parents=True, exist_ok=True)
            GUIDE.write_text(json.dumps({'shown':True}), encoding='utf-8')
        TrayHost(pending).run()
        return 0
    finally:
        ctypes.windll.kernel32.ReleaseMutex(mutex)
        ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == '__main__':
    sys.exit(main())
