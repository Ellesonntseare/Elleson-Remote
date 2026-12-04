"""v0.4.2: the public Cloudflare listener must never serve admin pages."""
import json
import tempfile
import unittest
from http.client import HTTPConnection
from hub import HubState, Server, DEFAULT_PUBLIC_URL
from threading import Thread


class ServerIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = HubState(self.temp.name)
        self.public = Server(('127.0.0.1', 0), self.state, scope='public')
        self.admin = Server(('127.0.0.1', 0), self.state, scope='admin')
        self.threads = []
        for server in (self.public, self.admin):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.threads.append(thread)

    def tearDown(self):
        for server in (self.public, self.admin):
            server.shutdown()
            server.server_close()
        for thread in self.threads:
            thread.join(2)
        self.temp.cleanup()

    def query(self, server, path, method='GET', body=None):
        conn = HTTPConnection('127.0.0.1', server.server_port, timeout=4)
        headers = {}
        if body is not None:
            headers['Origin'] = f'http://127.0.0.1:{server.server_port}'
            headers['Content-Type'] = 'application/json'
            body = json.dumps(body).encode()
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        code = resp.status
        raw = resp.read()
        conn.close()
        return code, raw

    def test_cloudflare_public_port_does_not_serve_admin(self):
        for path in ('/', '/api/session', '/api/devices', '/api/host-package', '/chat/', '/fleet/', '/view/test/'):
            with self.subTest(path=path):
                self.assertEqual(self.query(self.public, path)[0], 404)
        self.assertEqual(self.query(self.public, '/api/host-package', 'POST', {})[0], 404)

    def test_local_admin_port_uses_preset_host_and_accepts_no_password(self):
        self.assertEqual(self.state.public_url, DEFAULT_PUBLIC_URL)
        status, body = self.query(self.admin, '/api/session')
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['logged_in'])
        self.assertEqual(self.query(self.admin, '/')[0], 200)
        self.assertEqual(self.query(self.admin, '/api/agent/chat')[0], 404)
        self.assertEqual(self.query(self.admin, '/api/login', 'POST', {'password': 'anything'})[0], 404)

    def test_public_route_identifies_the_same_running_hub(self):
        code, probe = self.query(self.public, '/api/agent/reachability')
        self.assertEqual(code, 200)
        status, dashboard = self.query(self.admin, '/api/devices')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(probe), {'instance':json.loads(dashboard)['instance']})
        self.assertEqual(self.query(self.admin, '/api/agent/reachability')[0], 404)


if __name__ == '__main__':
    unittest.main()
