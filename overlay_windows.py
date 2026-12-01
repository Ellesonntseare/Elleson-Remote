"""Windows per-pixel-alpha, click-through, non-activating desktop ink overlay.

Uses only ctypes and Pillow. Keep creation, painting, message pumping and cleanup
on the creating thread. Coordinates are physical pixels on the selected monitor.
"""
import ctypes as C
from ctypes import wintypes as W
import sys
import time
from ink import render_ink


def enable_dpi_awareness():
    if sys.platform == 'win32':
        try:
            C.windll.user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
        except (AttributeError, OSError):
            C.windll.user32.SetProcessDPIAware()


class WindowsOverlay:
    def __init__(self, monitor, store):
        if sys.platform != 'win32':
            raise RuntimeError('Host desktop ink currently requires Windows 10/11.')
        self.store = store
        self.hwnd = self.dc = self.bitmap = self.original = None
        self.user = C.WinDLL('user32', use_last_error=True)
        self.gdi = C.WinDLL('gdi32', use_last_error=True)
        self._bind()
        import mss
        with mss.mss() as screen:
            if not 1 <= monitor < len(screen.monitors):
                raise ValueError('Selected monitor does not exist.')
            bounds = screen.monitors[monitor]
        self.x, self.y = bounds['left'], bounds['top']
        self.width, self.height = bounds['width'], bounds['height']
        self.last_signature = None
        try:
            # LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE.
            self.hwnd = self.user.CreateWindowExW(0x080800A8, 'STATIC', 'Elleson Host Ink',
                                                 0x80000000, self.x, self.y, self.width, self.height,
                                                 None, None, None, None)
            if not self.hwnd:
                raise C.WinError(C.get_last_error())
            self.dc = self.gdi.CreateCompatibleDC(None)
            if not self.dc:
                raise C.WinError(C.get_last_error())
            info = self.BITMAPINFO()
            info.header.size = C.sizeof(self.BITMAPINFOHEADER)
            info.header.width, info.header.height = self.width, -self.height
            info.header.planes, info.header.bits = 1, 32
            self.pixels = C.c_void_p()
            self.bitmap = self.gdi.CreateDIBSection(self.dc, C.byref(info), 0, C.byref(self.pixels), None, 0)
            if not self.bitmap or not self.pixels.value:
                raise C.WinError(C.get_last_error())
            self.original = self.gdi.SelectObject(self.dc, self.bitmap)
            if not self.original or self.original == C.c_void_p(-1).value:
                raise C.WinError(C.get_last_error())
            # Avoid filming the host overlay back into the viewer and doubling the ink.
            self.excluded = False
            if sys.getwindowsversion().build >= 19041:
                self.excluded = bool(self.user.SetWindowDisplayAffinity(self.hwnd, 0x11))
            self.paint([])
            self.user.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        except Exception:
            self.close()
            raise

    def _bind(self):
        handle, ptr = C.c_void_p, C.c_void_p
        class BITMAPINFOHEADER(C.Structure):
            _fields_ = [('size', W.DWORD), ('width', W.LONG), ('height', W.LONG),
                        ('planes', W.WORD), ('bits', W.WORD), ('compression', W.DWORD),
                        ('image_size', W.DWORD), ('xppm', W.LONG), ('yppm', W.LONG),
                        ('used', W.DWORD), ('important', W.DWORD)]
        class BITMAPINFO(C.Structure):
            _fields_ = [('header', BITMAPINFOHEADER), ('colors', W.DWORD * 1)]
        class BLEND(C.Structure):
            _fields_ = [('operation', C.c_ubyte), ('flags', C.c_ubyte),
                        ('alpha', C.c_ubyte), ('format', C.c_ubyte)]
        self.BITMAPINFOHEADER, self.BITMAPINFO, self.BLEND = BITMAPINFOHEADER, BITMAPINFO, BLEND
        signatures = [
            (self.user.CreateWindowExW, handle, [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, handle, handle, handle, ptr]),
            (self.user.DestroyWindow, W.BOOL, [handle]),
            (self.user.ShowWindow, W.BOOL, [handle, C.c_int]),
            (self.user.SetWindowDisplayAffinity, W.BOOL, [handle, W.DWORD]),
            (self.user.UpdateLayeredWindow, W.BOOL, [handle, handle, C.POINTER(W.POINT), C.POINTER(W.SIZE), handle, C.POINTER(W.POINT), W.DWORD, C.POINTER(BLEND), W.DWORD]),
            (self.user.PeekMessageW, W.BOOL, [C.POINTER(W.MSG), handle, W.UINT, W.UINT, W.UINT]),
            (self.user.TranslateMessage, W.BOOL, [C.POINTER(W.MSG)]),
            (self.user.DispatchMessageW, C.c_ssize_t, [C.POINTER(W.MSG)]),
            (self.gdi.CreateCompatibleDC, handle, [handle]),
            (self.gdi.CreateDIBSection, handle, [handle, C.POINTER(BITMAPINFO), W.UINT, C.POINTER(ptr), handle, W.DWORD]),
            (self.gdi.SelectObject, handle, [handle, handle]),
            (self.gdi.DeleteObject, W.BOOL, [handle]),
            (self.gdi.DeleteDC, W.BOOL, [handle]),
        ]
        for function, result, arguments in signatures:
            function.restype, function.argtypes = result, arguments

    def paint(self, strokes):
        image = render_ink((self.width, self.height), strokes, time.monotonic(),
                           width=max(3, round(self.width / 400)))
        # Windows expects premultiplied BGRA for AC_SRC_ALPHA.
        pixels = image.convert('RGBa').tobytes('raw', 'BGRa')
        C.memmove(self.pixels, pixels, len(pixels))
        destination, source = W.POINT(self.x, self.y), W.POINT(0, 0)
        size, blend = W.SIZE(self.width, self.height), self.BLEND(0, 0, 255, 1)
        if not self.user.UpdateLayeredWindow(self.hwnd, None, C.byref(destination), C.byref(size),
                                            self.dc, C.byref(source), 0, C.byref(blend), 2):
            raise C.WinError(C.get_last_error())

    def tick(self):
        message = W.MSG()
        while self.user.PeekMessageW(C.byref(message), None, 0, 0, 1):
            self.user.TranslateMessage(C.byref(message))
            self.user.DispatchMessageW(C.byref(message))
        strokes = self.store.snapshot()
        now = time.monotonic()
        signature = tuple((s['color'], s['delay'], s['ended'], len(s['points']),
                           hash(tuple(s['points']))) for s in strokes)
        fading = any(s['ended'] is not None and now-s['ended'] > s['delay'] for s in strokes)
        if signature != self.last_signature or fading:
            self.paint(strokes)
            self.last_signature = signature

    def close(self):
        if self.hwnd:
            self.user.DestroyWindow(self.hwnd)
            self.hwnd = None
        if self.dc and self.original:
            self.gdi.SelectObject(self.dc, self.original)
            self.original = None
        if self.bitmap:
            self.gdi.DeleteObject(self.bitmap)
            self.bitmap = None
        if self.dc:
            self.gdi.DeleteDC(self.dc)
            self.dc = None
