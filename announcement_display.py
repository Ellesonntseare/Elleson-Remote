"""Opt-in, dismissible Windows announcement overlay.

Only active for explicitly enabled host notifications. No key capture, elevation,
remote execution, audio capture, or persistent popup is involved.
"""
import queue
import threading
import time

class AnnouncementDisplay:
    def __init__(self):
        self.messages=queue.Queue(maxsize=4)
        self.stopped=threading.Event()
        self.thread=threading.Thread(target=self._run, daemon=True, name='EllesonAnnouncement')
        self.thread.start()

    def show(self, message):
        if self.stopped.is_set() or not isinstance(message,str) or not message.strip():return
        if self.messages.full():
            try:self.messages.get_nowait()
            except queue.Empty:pass
        try:self.messages.put_nowait(message[:1200])
        except queue.Full:pass

    def close(self):
        self.stopped.set()
        try:self.messages.put_nowait(None)
        except queue.Full:pass

    def _run(self):
        import tkinter as tk
        root=tk.Tk()
        root.withdraw()
        window=None
        expires=0
        text_widget=None
        def dismiss():
            nonlocal window, text_widget, expires
            if window is not None:
                window.destroy()
                window=None
                text_widget=None
            expires=0
        def tick():
            nonlocal window, text_widget, expires
            if self.stopped.is_set():
                dismiss();root.destroy();return
            latest=None
            try:
                while True:
                    item=self.messages.get_nowait()
                    if item is None:continue
                    latest=item
            except queue.Empty:pass
            if latest is not None:
                if window is None:
                    window=tk.Toplevel(root)
                    window.title('Elleson message')
                    window.configure(bg='#102036')
                    window.attributes('-topmost',True)
                    window.resizable(False,False)
                    width,height=400,226
                    sx=window.winfo_screenwidth();sy=window.winfo_screenheight()
                    window.geometry(f'{width}x{height}+{max(0,sx-width-22)}+{max(0,sy-height-65)}')
                    tk.Label(window,text='Message from Elleson',bg='#102036',fg='#7ee7bd',font=('Segoe UI',12,'bold')).pack(padx=14,pady=(13,7),anchor='w')
                    text_widget=tk.Message(window,bg='#102036',fg='#f4f7fb',font=('Segoe UI',11),width=367,justify='left')
                    text_widget.pack(padx=14,fill='both',expand=True)
                    tk.Button(window,text='Dismiss',command=dismiss).pack(anchor='e',padx=14,pady=(3,13))
                    window.protocol('WM_DELETE_WINDOW', dismiss)
                text_widget.configure(text=latest)
                expires=time.monotonic()+18
            if window is not None and time.monotonic()>expires:
                dismiss()
            root.after(150,tick)
        root.after(100,tick)
        try:root.mainloop()
        finally:self.stopped.set()
