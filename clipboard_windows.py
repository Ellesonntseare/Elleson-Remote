"""Explicit, text-only Windows clipboard transfer; never monitors clipboard changes."""
import ctypes
import sys
import time

MAX_CHARS = 16384
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _api():
    if sys.platform != 'win32':
        raise RuntimeError('Clipboard transfer is only available on Windows')
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    ptr = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = (ctypes.c_uint, ctypes.c_size_t)
    kernel32.GlobalAlloc.restype = ptr
    kernel32.GlobalLock.argtypes = (ptr,)
    kernel32.GlobalLock.restype = ptr
    kernel32.GlobalUnlock.argtypes = (ptr,)
    kernel32.GlobalFree.argtypes = (ptr,)
    kernel32.GlobalSize.argtypes = (ptr,)
    kernel32.GlobalSize.restype = ctypes.c_size_t
    user32.GetClipboardData.argtypes = (ctypes.c_uint,)
    user32.GetClipboardData.restype = ptr
    user32.SetClipboardData.argtypes = (ctypes.c_uint, ptr)
    user32.SetClipboardData.restype = ptr
    return user32, kernel32


def _open(user32):
    for _ in range(12):
        if user32.OpenClipboard(None):
            return
        time.sleep(0.035)
    raise RuntimeError('Windows clipboard is currently busy')


def read_text():
    user32, kernel32 = _api()
    _open(user32)
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ''
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            raise RuntimeError('Cannot read clipboard text')
        address = kernel32.GlobalLock(handle)
        if not address:
            raise RuntimeError('Cannot lock clipboard memory')
        try:
            size = kernel32.GlobalSize(handle)
            if size > (MAX_CHARS + 1) * 2:
                raise ValueError('Host clipboard exceeds the 16K text limit')
            return ctypes.wstring_at(address).split('\0', 1)[0]
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def write_text(value):
    if not isinstance(value, str) or len(value) > MAX_CHARS:
        raise ValueError('Clipboard text must not exceed 16K characters')
    user32, kernel32 = _api()
    payload = (value + '\0').encode('utf-16-le')
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
    if not handle:
        raise RuntimeError('Cannot allocate clipboard memory')
    try:
        addr = kernel32.GlobalLock(handle)
        if not addr:
            raise RuntimeError('Cannot lock clipboard memory')
        try:
            ctypes.memmove(addr, payload, len(payload))
        finally:
            kernel32.GlobalUnlock(handle)
        _open(user32)
        try:
            if not user32.EmptyClipboard():
                raise RuntimeError('Cannot clear clipboard')
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                raise RuntimeError('Cannot set clipboard text')
            handle = None  # Windows owns memory now.
        finally:
            user32.CloseClipboard()
    finally:
        if handle:
            kernel32.GlobalFree(handle)
