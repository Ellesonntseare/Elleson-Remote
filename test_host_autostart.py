"""Regression tests for transparent, user-controlled Windows sign-in startup."""
from pathlib import Path
import unittest

import host_autostart as h

ROOT = Path(__file__).resolve().parent

class Key:
    def __init__(self, store): self.store = store
    def __enter__(self): return self
    def __exit__(self, *_): pass

class Registry:
    HKEY_CURRENT_USER = object()
    REG_SZ = 1
    KEY_SET_VALUE = 2
    def __init__(self): self.store = {}
    def CreateKey(self, root, path): return Key(self.store)
    def OpenKey(self, root, path, *args):
        if not self.store: raise FileNotFoundError()
        return Key(self.store)
    def QueryValueEx(self, key, name):
        if name not in key.store: raise FileNotFoundError()
        return (key.store[name], self.REG_SZ)
    def SetValueEx(self, key, name, _, kind, data): key.store[name]=data
    def DeleteValue(self, key, name):
        if name not in key.store: raise FileNotFoundError()
        del key.store[name]

class AutostartTests(unittest.TestCase):
    def setUp(self): self.reg=Registry(); self.exe=r'C:\Program Files\Elleson Remote\Elleson-Host.exe'

    def test_toggle_writes_only_user_run_entry(self):
        self.assertFalse(h.is_enabled(self.exe, self.reg))
        h.set_enabled(True, self.exe, self.reg)
        self.assertEqual(self.reg.store[h.VALUE_NAME], '"'+self.exe+'"')
        self.assertTrue(h.is_enabled(self.exe, self.reg))
        h.set_enabled(False, self.exe, self.reg)
        self.assertFalse(h.is_enabled(self.exe, self.reg))
        h.set_enabled(False, self.exe, self.reg)

    def test_does_not_accept_entry_for_another_exe(self):
        h.set_enabled(True, self.exe, self.reg)
        self.assertFalse(h.is_enabled(r'C:\Other\App.exe', self.reg))

    def test_bad_path_is_not_installed(self):
        with self.assertRaises(ValueError): h.set_enabled(True, 'x"hijack', self.reg)
        self.assertFalse(self.reg.store)

    def test_installer_requires_consented_visible_autostart(self):
        iss=(ROOT/'Elleson-Host.iss').read_text(encoding='utf-8')
        host=(ROOT/'host_gui.py').read_text(encoding='utf-8')
        self.assertIn('Name: "autostart"',iss)
        self.assertNotIn('Flags: unchecked',iss)
        self.assertIn('Start with Windows (after sign-in)',host)
        self.assertIn('Stop sharing and exit',host)
        self.assertIn('self.enable_clipboard',host)
        self.assertIn('checked=lambda _item:autostart_enabled()',host)
        self.assertNotIn('PrivilegesRequired=admin',iss)

if __name__=='__main__': unittest.main()
