"""Regression checks for the clean admin-based Elleson Remote v0.2 release."""
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from host import Capture
from agent import validate_server, valid_name

BASE=pathlib.Path(__file__).resolve().parent

class ReleaseChecks(unittest.TestCase):
    def test_tuning_bounds(self):
        with patch.dict('os.environ', {'ELLESON_MAX_FPS':'1000', 'ELLESON_JPEG_QUALITY':'1', 'ELLESON_MAX_WIDTH':'99999'}):
            cap=Capture(demo=True)
            self.assertEqual((cap.max_fps, cap.jpeg_quality, cap.max_width), (25,40,1920))
    def test_no_pin_prompt(self):
        gui=(BASE/'host_gui.py').read_text()
        self.assertIn('What is your name?',gui)
        self.assertNotIn('input(',gui)
        self.assertIn('Stop sharing and exit',gui)
        self.assertIn('from pystray',gui)
    def test_windowed_exe_compilation(self):
        builder=(BASE/'Build-Host-EXE.ps1').read_text()
        self.assertIn('--onefile --windowed',builder)
        self.assertIn('agent-deploy.json',builder)
        ps=(BASE/'Start-Elleson-Host.ps1').read_text()
        self.assertIn('pythonw.exe',ps)
        self.assertIn('host_gui.py',ps)
        self.assertNotIn("'agent.py') @AppArguments",ps)
    def test_server_address_validation(self):
        for value in ('http://example.com','https://example.com/a','https://user@host.com','ftp://x.com'):
            with self.assertRaises(ValueError):validate_server(value)
        self.assertEqual(validate_server('https://connect.example.com/'), 'https://connect.example.com')
    def test_name_validation(self):
        self.assertTrue(valid_name('Thabo'))
        self.assertFalse(valid_name(''))
        self.assertFalse(valid_name('x'*61))

if __name__=='__main__':unittest.main()
