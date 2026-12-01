import unittest
from pathlib import Path
from unittest.mock import patch
import tempfile
import agent

BASE = Path(__file__).parent

class OneClickHostTests(unittest.TestCase):
    def test_deploy_config_source_mode(self):
        with patch.object(agent.sys, 'frozen', False, create=True):
            self.assertEqual(agent.deployment_config_path(), BASE / 'agent-deploy.json')

    def test_deploy_config_prefers_embedded_in_onefile_exe(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / 'agent-deploy.json').write_text('{}')
            with patch.object(agent.sys, 'frozen', True, create=True), \
                patch.object(agent.sys, '_MEIPASS', str(base), create=True), \
                patch.object(agent.sys, 'executable', str(base / 'Elleson-Host.exe')):
                self.assertEqual(agent.deployment_config_path(), base / 'agent-deploy.json')

    def test_builder_bundles_config_in_exe(self):
        script=(BASE/'Build-Host-EXE.ps1').read_text('utf-8')
        self.assertIn('--onefile', script)
        self.assertIn('--windowed', script)
        self.assertIn("'agent-deploy.json;.'",script)
        self.assertNotIn("Copy-Item -LiteralPath 'agent-deploy.json'",script)
        self.assertTrue((BASE/'Build-Host-EXE.bat').exists())

if __name__ == '__main__':
    unittest.main()
