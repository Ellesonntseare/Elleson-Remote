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
    def __init__(self, get_agent):
        self.get_agent = get_agent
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

        def relevant(item):
            to = item.get('to', 'all')
            if target.get() == 'Everyone':
                return to == 'all'
            ident = getattr(self.get_agent(), 'config', {}).get('id')
            return (to == 'admin' and item.get('sender_id') == ident) or (to == ident and item.get('sender_id') == 'admin')

        def render():
            if view is None: return
            view.config(state='normal')
            view.delete('1.0', 'end')
            for item in [m for m in history if relevant(m)][-100:]:
                sender = 'Elleson' if item.get('role') == 'admin' else item.get('sender', 'Unknown')
                stamp = time.strftime('%H:%M', time.localtime(item.get('time', 0)))
                view.insert('end', f'{sender}  ·  {stamp}\n', 'author')
                view.insert('end', str(item.get('text', '')) + '\n\n')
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
                window.geometry('480x480')
                window.minsize(350, 320)
                window.configure(bg='#0c1723')
                window.protocol('WM_DELETE_WINDOW', dismiss)
                tk.Label(window, text='Elleson Chat', font=('Segoe UI', 16, 'bold'),
                         fg='#effcf7', bg='#0c1723').pack(anchor='w', padx=18, pady=(15, 2))
                roomrow = tk.Frame(window, bg='#0c1723')
                roomrow.pack(fill='x', padx=18, pady=(0, 12))
                tk.Label(roomrow, text='Chat with', font=('Segoe UI', 9),
                         fg='#85a99d', bg='#0c1723').pack(side='left')
                selector = tk.OptionMenu(roomrow, target, 'Elleson', 'Everyone', command=lambda _: render())
                selector.config(bg='#1b3546', fg='#effcf7', activebackground='#285c57',
                                highlightthickness=0, borderwidth=0, padx=12)
                selector['menu'].config(bg='#1b3546', fg='#effcf7')
                selector.pack(side='left', padx=12)
                frame = tk.Frame(window, bg='#0c1723')
                view = tk.Text(frame, wrap='word', bg='#122537', fg='#effcf7',
                               borderwidth=0, font=('Segoe UI', 10), padx=12, pady=10)
                scrollbar = tk.Scrollbar(frame, command=view.yview)
                view.config(yscrollcommand=scrollbar.set)
                scrollbar.pack(side='right', fill='y')
                view.pack(side='left', fill='both', expand=True)
                view.tag_config('author', foreground='#70ebba', font=('Segoe UI', 10, 'bold'))
                entry = tk.Text(window, height=3, wrap='word', bg='#f8fafc', fg='#15253b',
                                font=('Segoe UI', 10), padx=8, pady=6)
                entry.bind('<Control-Return>', send)
                entry.bind('<Return>', lambda event: None if event.state & 0x0001 else send(event))
                controls = tk.Frame(window, bg='#0c1723')
                controls.pack(side='bottom', fill='x', padx=16, pady=(0, 10))
                entry.pack(side='bottom', fill='x', padx=16, pady=(12, 6))
                frame.pack(fill='both', expand=True, padx=16)
                tk.Button(controls, text='Send', command=send, bg='#3fe2aa', fg='#06251d',
                          padx=17, font=('Segoe UI', 10, 'bold')).pack(side='right')
                notice = tk.Label(controls, text='Enter to send • Shift+Enter for new line',
                                  bg='#0c1723', fg='#86aaa3', font=('Segoe UI', 9))
                notice.pack(side='left')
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

        root.after(100, tick)
        try: root.mainloop()
        finally: self.stopped.set()
