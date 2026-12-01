"""Windows-only mouse/keyboard input. Never called on non-Windows hosts."""
import ctypes
import sys

VK_SPECIAL = {
    'Enter': 0x0D, 'Escape': 0x1B, 'Tab': 0x09, 'Backspace': 0x08,
    'Delete': 0x2E, 'Insert': 0x2D, 'Space': 0x20, 'Home': 0x24, 'End': 0x23,
    'PageUp': 0x21, 'PageDown': 0x22,
    'ArrowUp': 0x26, 'ArrowDown': 0x28, 'ArrowLeft': 0x25, 'ArrowRight': 0x27,
    'ShiftLeft': 0x10, 'ShiftRight': 0x10,
    'ControlLeft': 0x11, 'ControlRight': 0x11,
    'AltLeft': 0x12, 'AltRight': 0x12,
    'CapsLock': 0x14, 'MetaLeft': 0x5B, 'MetaRight': 0x5C,
    'Minus': 0xBD, 'Equal': 0xBB, 'BracketLeft': 0xDB, 'BracketRight': 0xDD,
    'Backslash': 0xDC, 'Semicolon': 0xBA, 'Quote': 0xDE, 'Comma': 0xBC,
    'Period': 0xBE, 'Slash': 0xBF, 'Backquote': 0xC0,
}


def virtual_key(code):
    if code in VK_SPECIAL:
        return VK_SPECIAL[code]
    if len(code) == 4 and code.startswith('Key') and 'A' <= code[3] <= 'Z':
        return ord(code[3])
    if len(code) == 6 and code.startswith('Digit') and code[5].isdigit():
        return ord(code[5])
    if code.startswith('Numpad') and len(code) == 7 and code[-1].isdigit():
        return 0x60 + int(code[-1])
    if code.startswith('F') and code[1:].isdigit() and 1 <= int(code[1:]) <= 12:
        return 0x6F + int(code[1:])
    return None


def apply_input(packet, bounds):
    if sys.platform != 'win32':
        raise RuntimeError('Remote input requires a Windows desktop.')
    if not bounds:
        raise RuntimeError('Desktop capture is not ready.')
    user32 = ctypes.windll.user32
    kind = packet.get('type')
    if kind in ('move', 'button'):
        x, y = packet.get('x'), packet.get('y')
        if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in (x, y)):
            raise ValueError('Mouse coordinates must be between 0 and 1')
        px = round(bounds['left'] + x * max(1, bounds['width'] - 1))
        py = round(bounds['top'] + y * max(1, bounds['height'] - 1))
        if not user32.SetCursorPos(px, py):
            raise RuntimeError('Mouse position could not be set.')
    if kind == 'move':
        return
    if kind == 'button':
        button = packet.get('button')
        down = packet.get('down')
        if button not in ('left', 'right', 'middle') or type(down) is not bool:
            raise ValueError('Invalid mouse button')
        codes = {'left': (0x0002, 0x0004), 'right': (0x0008, 0x0010), 'middle': (0x0020, 0x0040)}
        user32.mouse_event(codes[button][0 if down else 1], 0, 0, 0, 0)
        return
    if kind == 'wheel':
        delta = packet.get('delta')
        if type(delta) is not int or not -10 <= delta <= 10:
            raise ValueError('Invalid scroll amount')
        user32.mouse_event(0x0800, 0, 0, ctypes.c_ulong(120 * delta).value, 0)
        return
    if kind == 'key':
        code, down = packet.get('code'), packet.get('down')
        vk = virtual_key(code) if isinstance(code, str) else None
        if vk is None or type(down) is not bool:
            raise ValueError('Unsupported key')
        user32.keybd_event(vk, 0, 0 if down else 0x0002, 0)
        return
    raise ValueError('Unknown input type')


def validate_input(packet):
    """Validate input BEFORE it is queued through the admin hub."""
    if not isinstance(packet, dict):
        raise ValueError('Control packet must be an object')
    kind = packet.get('type')
    if kind in ('move', 'button'):
        if any(type(packet.get(k)) not in (int, float) or not 0 <= packet[k] <= 1 for k in ('x', 'y')):
            raise ValueError('Invalid pointer position')
    if kind == 'move':
        return True
    if kind == 'button' and packet.get('button') in ('left','right','middle') and type(packet.get('down')) is bool:
        return True
    if kind == 'wheel' and type(packet.get('delta')) is int and -10 <= packet['delta'] <= 10:
        return True
    if kind == 'key' and isinstance(packet.get('code'), str) and virtual_key(packet['code']) is not None and type(packet.get('down')) is bool:
        return True
    raise ValueError('Unsupported remote-control command')
