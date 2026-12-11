from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from hub import HubState, Server


class MobileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.state = HubState(Path(self.folder.name))
        self.state.public_url = 'https://hub.example.org'
        self.servers = [Server(('127.0.0.1',0),self.state,scope=scope) for scope in ('public','admin')]
        self.threads = [threading.Thread(target=s.serve_forever,daemon=True) for s in self.servers]
        for thread in self.threads: thread.start()
        self.cookie = ''
        self.password = 'Test mobile password 123!'

    def tearDown(self):
        for server in self.servers: server.shutdown(); server.server_close()
        for thread in self.threads: thread.join(3)
        self.folder.cleanup()

    def query(self, method, path, value=None, local=False, headers=None):
        server = self.servers[int(local)]
        defaults = {'Host':f'127.0.0.1:{server.server_port}','Origin':f'http://127.0.0.1:{server.server_port}'} if local else {'Host':'hub.example.org','X-Forwarded-Proto':'https','Origin':self.state.public_url,'Cookie':self.cookie}
        defaults.update(headers or {})
        connection = HTTPConnection('127.0.0.1',server.server_port,timeout=3)
        connection.request(method,path,json.dumps(value) if value is not None else None,defaults)
        response=connection.getresponse(); result=(response.status,dict(response.getheaders()),response.read());connection.close();return result

    def enable(self):
        result=self.query('POST','/api/mobile-settings',{'enabled':True,'password':self.password},local=True)
        self.assertEqual(result[0],200)
        self.assertNotIn(self.password,(Path(self.folder.name)/'mobile-access.json').read_text())

    def login(self):
        result=self.query('POST','/mobile/login',{'password':self.password})
        self.assertEqual(result[0],200,result)
        self.cookie=result[1]['Set-Cookie'].split(';')[0]
        for attr in ('HttpOnly','Secure','SameSite=Strict','Path=/mobile/'):
            self.assertIn(attr,result[1]['Set-Cookie'])

    def test_disabled_by_default_and_local_configuration_only(self):
        self.assertEqual(self.query('GET','/mobile/')[0],200)
        self.assertEqual(self.query('GET','/mobile/api/devices')[0],401)
        self.assertEqual(self.query('POST','/mobile/login',{'password':self.password})[0],401)
        self.assertEqual(self.query('POST','/api/mobile-settings',{'enabled':True,'password':self.password})[0],404)
        self.assertEqual(self.query('POST','/api/mobile-settings',{'enabled':True,'password':'short'},local=True)[0],400)
        self.enable()
        self.assertTrue(HubState(Path(self.folder.name)).mobile.password)

    def test_login_control_route_boundaries_and_revocation(self):
        self.enable();self.login()
        self.assertEqual(self.query('GET','/mobile/api/devices')[0],200)
        for method,path in [('GET','/api/devices'),('POST','/mobile/api/host-package'),('POST','/mobile/api/config'),('GET','/mobile/api/mobile-settings'),('POST','/mobile/api/agent/enroll'),('DELETE','/mobile/api/devices/'+'a'*32)]:
            self.assertIn(self.query(method,path,{} if method=='POST' else None)[0],(404,405))
        device=self.state.enroll(self.state.create_deployment(),'Owner','Generic PC');self.state.approve(device['id'])
        result=self.query('GET',f'/mobile/view/{device["id"]}/')
        self.assertEqual(result[0],200)
        self.assertIn(b'/mobile/shell.js',result[2]);self.assertIn(b'/mobile/shared-shell.js',result[2])
        self.assertEqual(self.query('GET',f'/mobile/view/{device["id"]}/files.js')[0],200)
        self.assertEqual(self.query('POST','/mobile/logout',{})[0],200)
        self.assertEqual(self.query('GET','/mobile/api/devices')[0],401)
        self.login()
        self.query('POST','/api/mobile-settings',{'enabled':False},local=True)
        self.assertEqual(self.query('GET','/mobile/api/devices')[0],401)

    def test_wrong_origin_scheme_host_and_bruteforce(self):
        self.enable()
        for headers in ({'Origin':'https://attacker.example'}, {'Host':'attacker.example'}, {'X-Forwarded-Proto':'http'}):
            self.assertEqual(self.query('POST','/mobile/login',{'password':self.password},headers=headers)[0],403)
        for _ in range(10): self.assertEqual(self.query('POST','/mobile/login',{'password':'wrong'})[0],401)
        self.assertEqual(self.query('POST','/mobile/login',{'password':self.password})[0],429)

    def test_public_auth_flag_does_not_leak_across_keepalive_requests(self):
        self.enable();self.login()
        c=HTTPConnection('127.0.0.1',self.servers[0].server_port,timeout=3)
        headers={'Host':'hub.example.org','X-Forwarded-Proto':'https','Cookie':self.cookie}
        c.request('GET','/mobile/api/devices',headers=headers);r=c.getresponse();self.assertEqual(r.status,200);r.read()
        c.request('GET','/api/devices',headers=headers);r=c.getresponse();self.assertEqual(r.status,404);r.read();c.close()
