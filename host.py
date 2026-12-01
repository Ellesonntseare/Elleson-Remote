"""Adaptive screen capture for the Elleson Remote host."""
from contextlib import nullcontext
from io import BytesIO
import os
import threading
import time

class Capture:
    def __init__(self, monitor=1, demo=False):
        self.monitor, self.demo = monitor, demo
        self.lock = threading.Lock()
        self.frame, self.error = None, 'Starting capture…'
        self.actual_fps = 0.0
        self.seq, self.frame_at, self.frames, self.frame_size = 0, 0, 0, 0
        self.bounds = None
        self.ink = None
        self.last_request = 0
        self.stop = threading.Event()
        def bounded_env(name, default, minimum, maximum):
            try: return max(minimum, min(maximum, int(os.environ.get(name, default))))
            except (ValueError, TypeError): return default
        self.max_fps = bounded_env('ELLESON_MAX_FPS', 18, 6, 25)
        self.jpeg_quality = bounded_env('ELLESON_JPEG_QUALITY', 70, 40, 85)
        self.max_width = bounded_env('ELLESON_MAX_WIDTH', 1600, 800, 1920)

    def run(self):
        from PIL import Image, ImageDraw
        if not self.demo:
            import mss
        try:
            with (nullcontext() if self.demo else mss.mss()) as screen:
                if not self.demo and not 1 <= self.monitor < len(screen.monitors):
                    raise ValueError('Selected monitor does not exist. Try --monitor 1.')
                self.bounds = {'left': 0, 'top': 0, 'width': 1280, 'height': 720} if self.demo else dict(screen.monitors[self.monitor])
                while not self.stop.is_set():
                    if time.monotonic() - self.last_request > 3:
                        self.stop.wait(.1)
                        continue
                    started = time.monotonic()
                    try:
                        if self.demo:
                            image = Image.new('RGB', (1280, 720), '#172b43')
                            draw = ImageDraw.Draw(image)
                            draw.text((60, 60), 'DEMO SCREEN / not a remote PC', fill='white', font_size=32)
                            draw.text((60, 120), time.strftime('%H:%M:%S'), fill='#56e0bd', font_size=48)
                        else:
                            shot = screen.grab(screen.monitors[self.monitor])
                            image = Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')
                        if self.demo and self.ink:
                            from ink import render_ink
                            image = Image.alpha_composite(image.convert('RGBA'), render_ink(image.size, self.ink.snapshot(), time.monotonic())).convert('RGB')
                        image.thumbnail((self.max_width, 1080))
                        buffer = BytesIO()
                        image.save(buffer, 'JPEG', quality=self.jpeg_quality, optimize=False)
                        completed = time.monotonic()
                        with self.lock:
                            if self.frame_at and completed-self.frame_at < 2.0:
                                measured = 1 / max(0.001, completed - self.frame_at)
                                self.actual_fps = 0.7*self.actual_fps + 0.3*measured if self.actual_fps else measured
                            else:
                                self.actual_fps = 0.0
                            self.frame, self.error = buffer.getvalue(), None
                            self.seq += 1
                            self.frames += 1
                            self.frame_size = len(self.frame)
                            self.frame_at = completed
                    except Exception:
                        with self.lock:
                            self.frame, self.error = None, 'Capture unavailable. Unlock the PC and check screen-recording permission.'
                        self.stop.wait(1)
                    self.stop.wait(max(0, 1/self.max_fps - (time.monotonic() - started)))
        except Exception as exc:
            with self.lock:
                self.error = str(exc)

