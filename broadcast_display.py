"""Optional Windows host-side display of an approved admin screen broadcast.

No window is opened unless the host has opted in through the system tray AND
an approved admin selected it for an active broadcast. The host can close the
window or turn off sharing from the tray at any time.
"""
from io import BytesIO
import queue
import threading


class BroadcastDisplay:
    def __init__(self, on_close=None):
        self.on_close = on_close
        self.commands = queue.Queue(maxsize=2)
        self.thread = None
        self.closed = threading.Event()

    def show(self, jpeg):
        if self.closed.is_set(): return
        if not self.thread:
            self.thread = threading.Thread(target=self._main, daemon=True, name='EllesonBroadcastWindow')
            self.thread.start()
        if self.commands.full():
            try: self.commands.get_nowait()
            except queue.Empty: pass
        try: self.commands.put_nowait(jpeg)
        except queue.Full: pass

    def close(self):
        self.closed.set()
        try: self.commands.put_nowait(None)
        except queue.Full: pass

    def _main(self):
        import tkinter as tk
        from PIL import Image, ImageTk
        window = tk.Tk()
        window.title('Elleson Remote — Screen shared by Elleson')
        window.geometry('800x485')
        window.minsize(380,240)
        window.configure(bg='#0b1627')
        label = tk.Label(window, bg='#0b1627', fg='white', text='Connecting to the screen shared by Elleson…')
        label.pack(fill='both',expand=True)
        photo = [None]

        def stop_by_user():
            self.close()
            if self.on_close: self.on_close()

        window.protocol('WM_DELETE_WINDOW', stop_by_user)
        def update():
            if self.closed.is_set():
                window.destroy()
                return
            latest = None
            try:
                while True:
                    item = self.commands.get_nowait()
                    if item is None:
                        window.destroy()
                        return
                    latest = item
            except queue.Empty: pass
            if latest:
                try:
                    with Image.open(BytesIO(latest)) as jpeg:
                        frame=jpeg.convert('RGB')
                        frame.thumbnail((max(200,window.winfo_width()-20),max(150,window.winfo_height()-20)))
                        photo[0]=ImageTk.PhotoImage(frame)
                        label.configure(image=photo[0], text='')
                except Exception:
                    label.configure(text='Broadcast frame unavailable')
            window.after(120, update)
        window.after(100, update)
        try: window.mainloop()
        finally: self.closed.set()
