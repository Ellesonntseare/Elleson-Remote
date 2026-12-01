"""Local demo/integration tests for the no-PIN Admin Hub, with no Cloudflare account."""
from http.client import HTTPConnection
from io import BytesIO
import json
import tempfile
import threading
import time
import unittest
import zipfile

from PIL import Image
from hub import HubState, Server
from agent import Agent


class AdminIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = HubState(self.tmp.name, password='long-test-password-123')
        self.server = Server(('127.0.0.1', 0), self.state)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f'http://127.0.0.1:{self.port}'
        self.cookie = ''

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)
        self.tmp.cleanup()

    def query(self, method, path, body=None, headers=None):
        headers = dict(headers or {})
        if self.cookie: headers['Cookie'] = self.cookie
        if method in ('POST', 'DELETE'):
            headers.setdefault('Origin', self.origin)
        if isinstance(body, dict):
            body=json.dumps(body).encode()
            headers['Content-Type']='application/json'
        conn=HTTPConnection('127.0.0.1',self.port,timeout=6)
        conn.request(method,path,body=body,headers=headers)
        resp=conn.getresponse()
        status=resp.status
        hdr=dict(resp.getheaders())
        data=resp.read()
        conn.close()
        return status,hdr,data

    def login(self):
        status,hdr,raw=self.query('POST','/api/login',{'password':'long-test-password-123'})
        self.assertEqual(status,200)
        self.cookie = hdr['Set-Cookie'].split(';')[0]

    def test_package_without_pin_and_approval(self):
        self.assertEqual(self.query('POST','/api/host-package',{})[0],401)
        self.login()
        # v0.4.2 has the permanent HTTPS hostname set by default.
        self.assertEqual(self.query('POST','/api/host-package',{})[0],200)
        self.assertEqual(self.query('POST','/api/config',{'public_url':'http://bad'})[0],400)
        self.assertEqual(self.query('POST','/api/config',{'public_url':'https://connect.example.com'})[0],200)
        status,headers,zipbytes=self.query('POST','/api/host-package',{})
        self.assertEqual(status,200)
        with zipfile.ZipFile(BytesIO(zipbytes)) as archive:
            self.assertIn('Start-Elleson-Host.bat',archive.namelist())
            self.assertIn('Build-Host-EXE.ps1',archive.namelist())
            self.assertIn('host_autostart.py',archive.namelist())
            config=json.loads(archive.read('agent-deploy.json'))
        self.assertEqual(config['url'],'https://connect.example.com')
        self.assertNotIn('pin',config)
        self.cookie = ''  # Agents do not have an administrator cookie.
        status,_,raw=self.query('POST','/api/agent/enroll',{'deployment_key':config['deployment_key'],'name':'Alex','machine':'LAB-PC-1'})
        self.assertEqual(status,201)
        agent=json.loads(raw)
        ident=agent['id']
        self.assertFalse(agent['approved'])
        auth={'Authorization':'Bearer '+agent['secret'],'X-Agent-Id':ident}
        status,_,raw=self.query('POST','/api/agent/poll',{'health':{'ink_ready':True}},auth)
        self.assertEqual(status,200)
        self.assertFalse(json.loads(raw)['approved'])
        self.assertEqual(self.query('GET','/view/'+ident+'/')[0],401)
        self.login()
        state=json.loads(self.query('GET','/api/devices')[2])
        self.assertEqual(len(state['devices']),1)
        self.assertFalse(state['devices'][0]['approved'])
        self.assertEqual(self.query('GET','/view/'+ident+'/')[0],403)
        self.assertEqual(self.query('POST','/api/devices/'+ident+'/approve',{})[0],200)
        self.assertEqual(self.query('GET','/view/'+ident+'/')[0],200)
        self.cookie = ''
        status,_,raw=self.query('POST','/api/agent/poll',{'health':{'ink_ready':True}},auth)
        self.assertTrue(json.loads(raw)['approved'])
        self.login()
        # Control is permitted only after an admin actively opens the screen.
        self.assertEqual(self.query('GET','/view/'+ident+'/frame')[0],204)
        self.assertEqual(self.query('POST','/view/'+ident+'/control',{'type':'move','x':0.4,'y':0.3})[0],200)
        self.cookie = ''
        status,_,raw=self.query('POST','/api/agent/poll',{'health':{}},auth)
        self.assertEqual(json.loads(raw)['commands'][0]['action'],'control')
        pic=Image.new('RGB',(4,4),'red');b=BytesIO();pic.save(b,'JPEG')
        status,_,raw=self.query('POST','/api/agent/frame',body=b.getvalue(),headers={**auth,'Content-Type':'image/jpeg','X-Frame-Seq':'1'})
        self.assertEqual(status,200)
        self.login()
        status,hdr,blob=self.query('GET','/view/'+ident+'/frame')
        self.assertEqual(status,200)
        self.assertTrue(blob.startswith(b'\xff\xd8\xff'))
        self.assertEqual(hdr['X-Frame-Seq'],'1')
        self.assertEqual(self.query('DELETE','/api/devices/'+ident)[0],200)
        self.cookie = ''
        self.assertEqual(self.query('POST','/api/agent/poll',{'health':{}},auth)[0],401)

    def test_actual_agent_demo_and_reconnect_path(self):
        self.login()
        self.query('POST','/api/config',{'public_url':'https://connect.example.com'})
        package=self.query('POST','/api/host-package',{})[2]
        with zipfile.ZipFile(BytesIO(package)) as bundle:
            key=json.loads(bundle.read('agent-deploy.json'))['deployment_key']
        status,_,raw=self.query('POST','/api/agent/enroll',{'deployment_key':key,'name':'Student','machine':'PC-2'})
        self.assertEqual(status,201)
        entry=json.loads(raw)
        config={'url':self.origin,'name':'Student','id':entry['id'],'secret':entry['secret']}
        agent=Agent(config,demo=True)
        try:
            agent.start()
            deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                if self.state.runtime.get(entry['id'],{}).get('seen',0)>0:break
                time.sleep(.1)
            else:self.fail('Agent did not connect to local hub')
            self.assertIsNone(self.state.runtime[entry['id']]['image'])
            self.assertEqual(self.query('POST','/api/devices/'+entry['id']+'/approve',{})[0],200)
            self.assertEqual(self.query('GET','/view/'+entry['id']+'/frame')[0],204)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                resp=self.query('GET','/view/'+entry['id']+'/frame')
                if resp[0]==200:
                    self.assertTrue(resp[2].startswith(b'\xff\xd8\xff'))
                    break
                time.sleep(.13)
            else:self.fail('Agent never streamed demo frame after approval')
            self.assertFalse(agent.stop.is_set())
        finally:
            agent.close()

    def test_deployment_disable(self):
        self.login()
        self.query('POST','/api/config',{'public_url':'https://mydomain.example'})
        package=self.query('POST','/api/host-package',{})[2]
        with zipfile.ZipFile(BytesIO(package)) as bundle:
            key=json.loads(bundle.read('agent-deploy.json'))['deployment_key']
        self.assertEqual(self.query('POST','/api/deployments/disable',{})[0],200)
        self.cookie=''
        status,_,_=self.query('POST','/api/agent/enroll',{'deployment_key':key,'name':'Test','machine':'PC'})
        self.assertEqual(status,400)

if __name__ == '__main__':
    unittest.main()
