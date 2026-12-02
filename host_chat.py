"""Windows host chat: Ctrl+M opens a standard, dismissible chat window.

No keystroke capture or background text monitoring: uses Windows RegisterHotKey
for one specific shortcut. Chat runs on a dedicated Tk thread, with messages
handed off through a queue to avoid calling Tk from the network worker.
"""
import ctypes
from ctypes import wintypes
import logging
import queue
import sys
import threading
import time

HOTKEY_ID = 0xE11E
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012


class ChatHotkey:
    def __init__(self, callback):
        self.callback = callback
        self.thread = None
        self.thread_id = None
        self.active = threading.Event()
        self.registered = False

    def start(self):
        if sys.platform != 'win32':
            return
        self.active.set()
        self.thread = threading.Thread(target=self._loop, name='EllesonChatHotkey', daemon=True)
        self.thread.start()

    def _loop(self):
        user32 = ctypes.windll.user32
        kernel = ctypes.windll.kernel32
        self.thread_id = kernel.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_NOREPEAT, ord('M')):
            logging.warning('Ctrl+M unavailable (another app may own the shortcut). Use tray menu to open chat.')
            return
        self.registered = True
        try:
            message = wintypes.MSG()
            while self.active.is_set():
                status = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if status <= 0:
                    break
                if message.message == WM_HOTKEY and message.wParam == HOTKEY_ID:
                    self.callback()
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.registered = False

    def close(self):
        self.active.clear()
        if self.thread_id and sys.platform == 'win32':
            try: ctypes.windll.user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            except (OSError, AttributeError): pass
        if self.thread:
            self.thread.join(timeout=2)


class HostChatUI:
    def __init__(self, get_agent, session_status=None, stop_sharing=None):
        self.get_agent = get_agent
        self.session_status = session_status
        self.stop_sharing = stop_sharing
        self.queue = queue.Queue(maxsize=200)
        self.thread = None
        self.stopped = threading.Event()

    def start(self):
        self.thread = threading.Thread(target=self._run, name='EllesonChatWindow', daemon=True)
        self.thread.start()

    def _put(self, event):
        if self.stopped.is_set():
            return
        try: self.queue.put_nowait(event)
        except queue.Full:
            # Event overflow does not block the agent or remote desktop.
            logging.warning('Elleson chat event queue full')

    def open(self):
        self._put(('open', None))

    def receive(self, messages):
        self._put(('messages', messages))

    def error(self, message):
        self._put(('error', message))

    def close(self):
        self.stopped.set()
        try: self.queue.put_nowait(('exit', None))
        except queue.Full: pass
        if self.thread:
            self.thread.join(timeout=2)

    def _run(self):
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        window = None
        history = []
        known = set()
        first_batch = True
        view = None
        entry = None
        notice = None
        target = tk.StringVar(value='Elleson')
        current_room = 'Elleson'
        drafts = {}
        room_buttons = {}

        def switch_room(next_room):
            nonlocal current_room
            if next_room != current_room:
                drafts[current_room] = entry.get('1.0','end-1c')
                current_room = next_room
                target.set(next_room)
                entry.delete('1.0','end')
                entry.insert('1.0',drafts.pop(next_room,''))
            render()

        def private_chat():
            show()
            switch_room('Elleson')

        def relevant(item):
            to = item.get('to', 'all')
            if target.get() == 'Everyone':
                return to == 'all'
            ident = getattr(self.get_agent(), 'config', {}).get('id')
            return (to == 'admin' and item.get('sender_id') == ident) or (to == ident and item.get('sender_id') == 'admin')

        def render():
            if view is None: return
            for room, button in room_buttons.items():
                selected = room == target.get()
                button.configure(bg='#d2f1ea' if selected else '#20394b',
                                 fg='#104d46' if selected else '#e7f1f4')
            view.config(state='normal')
            view.delete('1.0', 'end')
            for item in [m for m in history if relevant(m)][-100:]:
                sender = 'Elleson' if item.get('role') == 'admin' else item.get('sender', 'Unknown')
                stamp = time.strftime('%H:%M', time.localtime(item.get('time', 0)))
                outgoing = item.get('sender_id') == getattr(self.get_agent(), 'config', {}).get('id')
                side = 'out' if outgoing else 'in'
                view.insert('end', f'{sender}  ·  {stamp}\n', side + '_author')
                view.insert('end', str(item.get('text', '')) + '\n', side + '_body')
            view.config(state='disabled')
            view.see('end')

        def dismiss():
            if window is not None:
                window.withdraw()

        def send(_event=None):
            if entry is None: return 'break'
            text = entry.get('1.0', 'end-1c').strip()
            if not text: return 'break'
            agent = self.get_agent()
            if agent is None or not agent.approved:
                notice.config(text='Waiting for approval from Elleson or a connection.')
                return 'break'
            if not agent.send_chat(text, to='admin' if target.get() == 'Elleson' else 'all'):
                notice.config(text='Message queue is full, please try again.')
                return 'break'
            entry.delete('1.0', 'end')
            notice.config(text='Sending through Elleson Hub…')
            return 'break'

        def show():
            nonlocal window, view, entry, notice
            if window is None:
                window = tk.Toplevel(root)
                window.title('Elleson Chat')
                window.geometry('490x500')
                window.minsize(350, 350)
                window.configure(bg='#f6f9fa')
                window.protocol('WM_DELETE_WINDOW', dismiss)

                header = tk.Frame(window, bg='#172d40', padx=20, pady=16)
                header.pack(fill='x')
                tk.Label(header, text='Elleson Chat', bg='#172d40', fg='white',
                         font=('Segoe UI', 18, 'bold')).pack(anchor='w')
                rooms = tk.Frame(header, bg='#172d40')
                rooms.pack(anchor='w', pady=(10, 0))
                for room in ('Elleson', 'Everyone'):
                    button = tk.Button(rooms, text=room, command=lambda r=room: switch_room(r),
                                       relief='flat', borderwidth=0, padx=14, pady=4, cursor='hand2',
                                       activebackground='#c0e6de', activeforeground='#104d46',
                                       font=('Segoe UI', 10, 'bold'))
                    button.pack(side='left', padx=(0, 6))
                    room_buttons[room] = button

                composer = tk.Frame(window, bg='#f6f9fa', padx=16, pady=12)
                composer.pack(side='bottom', fill='x')
                controls = tk.Frame(composer, bg='#f6f9fa')
                controls.pack(side='bottom', fill='x', pady=(7, 0))
                tk.Button(controls, text='Send', command=send, bg='#13695f', fg='white',
                          relief='flat', activebackground='#10574f', activeforeground='white',
                          cursor='hand2', padx=18, pady=4, font=('Segoe UI', 10, 'bold')).pack(side='right')
                notice = tk.Label(controls, text='Enter to send • Shift+Enter for new line',
                                  bg='#f6f9fa', fg='#465e6c', font=('Segoe UI', 9),
                                  anchor='w', justify='left', wraplength=230)
                notice.pack(side='left', fill='x', expand=True)
                entry = tk.Text(composer, height=2, wrap='word', bg='white', fg='#162e3b',
                                font=('Segoe UI', 11), relief='flat', highlightthickness=1,
                                highlightbackground='#adbfc6', highlightcolor='#13776a', padx=10, pady=7)
                entry.pack(fill='x')
                entry.bind('<Control-Return>', send)
                entry.bind('<Return>', lambda event: None if event.state & 0x0001 else send(event))

                frame = tk.Frame(window, bg='white')
                frame.pack(fill='both', expand=True)
                view = tk.Text(frame, wrap='word', bg='white', fg='#162e3b', relief='flat',
                               font=('Segoe UI', 11), padx=20, pady=9)
                scrollbar = tk.Scrollbar(frame, command=view.yview)
                view.config(yscrollcommand=scrollbar.set)
                scrollbar.pack(side='right', fill='y')
                view.pack(side='left', fill='both', expand=True)
                for side, align in (('in', 'left'), ('out', 'right')):
                    margins = dict(lmargin1=44, lmargin2=44) if side == 'out' else dict(rmargin=44)
                    view.tag_config(side + '_author', justify=align, spacing1=10, spacing3=2,
                                    foreground='#17695f' if side == 'out' else '#415e70',
                                    font=('Segoe UI', 9, 'bold'), **margins)
                    view.tag_config(side + '_body', justify=align, spacing3=8, **margins)
                render()
            window.deiconify()
            window.lift()
            entry.focus_set()

        def tick():
            nonlocal first_batch
            if self.stopped.is_set():
                root.destroy()
                return
            for _ in range(70):
                try: kind, payload = self.queue.get_nowait()
                except queue.Empty: break
                if kind == 'exit':
                    self.stopped.set()
                    root.destroy()
                    return
                if kind == 'open':
                    show()
                elif kind == 'error':
                    if notice is not None: notice.config(text=str(payload)[:90])
                elif kind == 'messages':
                    fresh = []
                    for m in payload:
                        if not isinstance(m, dict) or not isinstance(m.get('id'), int): continue
                        if m['id'] not in known:
                            known.add(m['id'])
                            history.append(m)
                            fresh.append(m)
                    history[:] = history[-100:]
                    if fresh:
                        render()
                        # Initial backlog is quiet; later incoming messages open a normal window.
                        if not first_batch and any(m.get('sender_id') !=
                                                   getattr(self.get_agent(), 'config', {}).get('id')
                                                   for m in fresh):
                            show()
                        elif notice is not None:
                            notice.config(text='Messages updated')
                    first_batch = False
            root.after(120, tick)

        if self.session_status is not None and self.stop_sharing is not None:
            root.title('Elleson Remote')
            root.resizable(False, False)
            panel = tk.Frame(root, bg='#101e2d', padx=8, pady=4)
            panel.pack()
            tk.Label(panel, text='Screen sharing', bg='#101e2d', fg='white').pack(side='left')
            tk.Button(panel, text='Stop', command=self.stop_sharing).pack(side='left', padx=(8,0))
            root.protocol('WM_DELETE_WINDOW', self.stop_sharing)
            visible = False

            def update_status():
                nonlocal visible
                agent = self.get_agent()
                active = bool(agent and agent.approved and agent.watching and not agent.stop.is_set())
                if active != visible:
                    visible = active
                    if active:
                        root.deiconify()
                    else:
                        root.withdraw()
                if not self.stopped.is_set():
                    root.after(500, update_status)

            update_status()
        root.after(100, tick)
        try: root.mainloop()
        finally: self.stopped.set()
