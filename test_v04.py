"""Remote-admin/LAN architecture tests for v0.4 (no Windows hardware needed)."""
from io import BytesIO
import json
from pathlib import Path
import time
import unittest
import zipfile
from PIL import Image
from hub import HubState
from agent import Agent
from lan_discovery import beacon, verify
from test_admin_v02 import AdminIntegration

ROOT=Path(__file__).parent


class V04HubTests(AdminIntegration):
    def prepare(self):
        self.login()
        self.query('POST','/api/config',{'public_url':'https://remote.example.com'})
        payload=self.query('POST','/api/host-package',{})[2]
        with zipfile.ZipFile(BytesIO(payload)) as z:
            self.deployment=json.loads(z.read('agent-deploy.json'))
            for file in ('lan_discovery.py','broadcast_display.py'):
                self.assertIn(file, z.namelist())
        self.hosts=[]
        for i in range(3):
            _,_,raw=self.query('POST','/api/agent/enroll',{'deployment_key':self.deployment['deployment_key'],
                                                         'name':f'Host {i}', 'machine':f'PC{i}'})
            host=json.loads(raw);self.hosts.append(host)
            self.query('POST',f'/api/devices/{host["id"]}/approve',{})
            self.cookie=''
            self.query('POST','/api/agent/poll',{'health':{'broadcast_allowed':i<2}},
                       {'Authorization':'Bearer '+host['secret'],'X-Agent-Id':host['id']})
            self.login()

    def test_remote_admin_broadcast_restricted_to_selected_opted_in_hosts(self):
        self.prepare()
        hosts=self.hosts
        self.assertEqual(self.query('GET','/broadcast/')[0],200)
        self.assertEqual(self.query('GET','/broadcast/app.js')[0],200)
        self.assertEqual(self.query('POST','/api/broadcast/start',{'targets':[hosts[0]['id'],hosts[2]['id']]})[0],400)
        status,_,_=self.query('POST','/api/broadcast/start',{'targets':[hosts[0]['id'],hosts[1]['id']]})
        self.assertEqual(status,200)
        image=Image.new('RGB',(64,36),'red');file=BytesIO();image.save(file,'JPEG');frame=file.getvalue()
        self.assertEqual(self.query('POST','/api/broadcast/frame',frame)[0],200)
        for host in hosts:
            auth={'Authorization':'Bearer '+host['secret'],'X-Agent-Id':host['id']}
            self.cookie=''
            _,_,raw=self.query('POST','/api/agent/poll',{'health':{'broadcast_allowed':True}},auth)
            polled=json.loads(raw)
            expect=host!=hosts[2]
            self.assertEqual(polled['broadcast'],expect)
            status,headers,blob=self.query('GET','/api/agent/broadcast?after=-1',headers=auth)
            self.assertEqual(status,200 if expect else 204)
            if expect:self.assertEqual(blob,frame)
            self.login()
        self.assertEqual(self.query('POST','/api/broadcast/stop',{})[0],200)
        self.cookie=''
        self.assertEqual(self.query('GET','/api/agent/broadcast',headers={'X-Agent-Id':hosts[0]['id']})[0],401)

    def test_broadcast_requires_admin_and_valid_jpeg(self):
        self.prepare()
        ident=self.hosts[0]['id']
        self.cookie=''
        self.assertEqual(self.query('GET','/broadcast/')[0],401)
        self.assertEqual(self.query('POST','/api/broadcast/start',{'targets':[ident]})[0],401)
        self.login()
        self.assertEqual(self.query('POST','/api/broadcast/start',{'targets':[ident]})[0],200)
        self.assertEqual(self.query('POST','/api/broadcast/frame',b'garbage')[0],400)
        self.assertEqual(self.query('POST','/api/broadcast/frame',b'\xff\xd8\xffpayload\xff\xd9')[0],200)
        self.cookie=''
        self.assertEqual(self.query('POST','/api/broadcast/stop',{})[0],401)

    def test_remote_mouse_wall_routes_and_lan_peer_metadata(self):
        self.prepare()
        self.assertEqual(self.query('GET','/fleet/')[0],200)
        self.assertIn(b'flow-toggle', self.query('GET','/fleet/')[2])
        self.assertIn(b'wireControl', self.query('GET','/fleet/app.js')[2])
        host1,host2=self.hosts[:2]
        auth={'Authorization':'Bearer '+host1['secret'],'X-Agent-Id':host1['id']}
        self.cookie=''
        self.query('POST','/api/agent/poll',{'health':{'lan_peers':[host2['id'],'bad-id',host1['id']]}},auth)
        self.login()
        items=json.loads(self.query('GET','/api/devices')[2])['devices']
        a=next(x for x in items if x['id']==host1['id'])
        self.assertEqual(a['lan_peers'],[host2['id']])
        self.assertEqual(self.query('GET',f'/view/{host1["id"]}/thumb')[0],204)
        self.assertEqual(self.query('POST',f'/view/{host1["id"]}/control',{'type':'move','x':0.4,'y':0.4})[0],200)


class V04UnitTests(unittest.TestCase):
    def test_lan_beacons_verify_and_expire_without_hub(self):
        key='very-secret-site-key-value-1234567890'
        ident='b'*32
        frame=beacon(ident,key,stamp=1000,nonce='1234567890abcdef')
        self.assertEqual(verify(frame,key,now=1000),ident)
        self.assertIsNone(verify(frame,key+'different',now=1000))
        self.assertIsNone(verify(frame,key,now=1100))
        fake=frame.replace(b'"id":"b',b'"id":"a')
        self.assertIsNone(verify(fake,key,now=1000))

    def test_lan_key_survives_admin_restart(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            first=HubState(folder,password='long-test-password-123').lan_site_key
            other=HubState(folder).lan_site_key
            self.assertEqual(first,other)


if __name__=='__main__': unittest.main()
