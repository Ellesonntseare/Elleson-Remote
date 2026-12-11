"""v0.3 API tests, including isolation, permission gates and viewer multi-PC UI."""
from io import BytesIO
import json
import wave
import unittest
from test_admin_v02 import AdminIntegration


class V03Integration(AdminIntegration):
    def setUp(self):
        super().setUp()
        if self._testMethodName not in ('test_multi_pc_ui_and_access','test_clipboard_requires_tray_approval_and_is_one_shot','test_audio_only_when_listened_to_and_enabled','test_old_viewer_and_host_cannot_start_microphone_audio','test_clipboard_denied_without_session'):
            return
        self.login()
        self.query('POST','/api/config',{'public_url':'https://example.org'})
        # Use 2 registered and approved hosts with distinct secrets.
        package=self.query('POST','/api/host-package',{})[2]
        import zipfile
        with zipfile.ZipFile(BytesIO(package)) as z:
            self.key=json.loads(z.read('agent-deploy.json'))['deployment_key']
        self.hosts=[]
        for index in range(2):
            r=self.query('POST','/api/agent/enroll',{'deployment_key':self.key,'name':f'User{index}','machine':f'PC-{index}'})
            host=json.loads(r[2]);self.hosts.append(host)
            self.query('POST',f'/api/devices/{host["id"]}/approve',{})
            self.query('POST','/api/agent/poll',{'health':{'clipboard_allowed':True,'audio_allowed':True,'audio_source':'microphone'}},
                       {'X-Agent-Id':host['id'],'Authorization':'Bearer '+host['secret']})
            self.query('GET',f'/view/{host["id"]}/frame')

    def test_multi_pc_ui_and_access(self):
        self.assertEqual(self.query('GET','/fleet/')[0],200)
        self.assertEqual(self.query('GET','/fleet/app.js')[0],200)
        self.assertEqual(self.query('GET','/api/devices')[0],200)
        self.assertEqual(self.query('GET','/fleet/style.css')[0],200)
        for d in self.hosts:
            self.assertEqual(self.query('GET',f'/view/{d["id"]}/frame')[0],204)
        self.cookie=''
        self.assertEqual(self.query('GET','/fleet/')[0],401)
        self.assertEqual(self.query('GET','/api/devices')[0],401)

    def test_clipboard_requires_tray_approval_and_is_one_shot(self):
        d=self.hosts[0]
        target=f'/view/{d["id"]}/clipboard'
        # Host explicitly allowed; get clipboard is queued and delivered only for that host.
        status,_,raw=self.query('POST',target,{'mode':'get','text':''})
        self.assertEqual(status,202)
        req=json.loads(raw)['request_id']
        self.assertEqual(self.query('GET',target+'?request='+req)[0],200)
        self.assertEqual(json.loads(self.query('GET',target+'?request='+req)[2])['status'],'waiting')
        self.cookie=''
        hdr={'X-Agent-Id':d['id'],'Authorization':'Bearer '+d['secret']}
        cmds=json.loads(self.query('POST','/api/agent/poll',{'health':{'clipboard_allowed':True,'audio_allowed':True,'audio_source':'microphone'}},hdr)[2])['commands']
        self.assertEqual(cmds[0]['packet']['mode'],'get')
        self.assertEqual(cmds[0]['packet']['request_id'],req)
        self.assertEqual(self.query('POST','/api/agent/clipboard',{'request_id':req,'text':'Hello world'},hdr)[0],200)
        self.login()
        result=json.loads(self.query('GET',target+'?request='+req)[2])
        self.assertEqual(result['text'],'Hello world')
        self.assertEqual(json.loads(self.query('GET',target+'?request='+req)[2])['status'],'expired')
        # Another PC can't use the first PC request ID.
        self.assertEqual(json.loads(self.query('GET',f'/view/{self.hosts[1]["id"]}/clipboard?request={req}')[2])['status'],'expired')
        # Deny when host has toggled clipboard OFF.
        self.cookie=''
        self.query('POST','/api/agent/poll',{'health':{'clipboard_allowed':False,'audio_allowed':True,'audio_source':'microphone'}},hdr)
        self.login()
        self.assertEqual(self.query('POST',target,{'mode':'get','text':''})[0],400)
        self.assertEqual(self.query('POST',target,{'mode':'set','text':'x'*16385})[0],400)

    def test_audio_only_when_listened_to_and_enabled(self):
        host=self.hosts[0]
        url=f'/view/{host["id"]}/audio?source=microphone'
        self.assertEqual(self.query('GET',url)[0],204)
        hdr={'X-Agent-Id':host['id'],'Authorization':'Bearer '+host['secret']}
        self.cookie=''
        commands=json.loads(self.query('POST','/api/agent/poll',{'health':{'clipboard_allowed':True,'audio_allowed':True,'audio_source':'microphone'}},hdr)[2])
        self.assertTrue(commands['audio_listening'])
        wav=BytesIO()
        with wave.open(wav,'wb') as f:
            f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000);f.writeframes(b'\x00\x00'*2400)
        status,_,_=self.query('POST','/api/agent/audio',wav.getvalue(),{**hdr,'Content-Type':'audio/wav','X-Audio-Seq':'1'})
        self.assertEqual(status,200)
        self.login()
        status,headers,raw=self.query('GET',url+'&after=0')
        self.assertEqual(status,200)
        self.assertEqual(headers['X-Audio-Seq'],'1')
        self.assertTrue(raw.startswith(b'RIFF'))
        self.cookie=''
        self.query('POST','/api/agent/poll',{'health':{'audio_allowed':True,'audio_source':'microphone','audio_error':'RuntimeError: Error 0x80070490'}},hdr)
        self.login()
        status,headers,raw=self.query('GET',url)
        self.assertEqual(status,422)
        self.assertIn('application/json',headers['Content-Type'])
        self.assertIn('0x80070490',json.loads(raw)['error'])
        self.cookie=''
        self.query('POST','/api/agent/poll',{'health':{'clipboard_allowed':True,'audio_allowed':False,'audio_source':'microphone'}},hdr)
        self.login()
        self.assertEqual(self.query('GET',url)[0],409)

    def test_old_viewer_and_host_cannot_start_microphone_audio(self):
        host = self.hosts[0]
        url = f'/view/{host["id"]}/audio'
        self.assertEqual(self.query('GET', url)[0], 409)
        self.cookie = ''
        headers = {'X-Agent-Id': host['id'], 'Authorization': 'Bearer ' + host['secret']}
        _, _, body = self.query('POST', '/api/agent/poll', {'health': {'audio_allowed': True}}, headers)
        self.assertFalse(json.loads(body)['audio_listening'])
        self.login()
        self.assertEqual(self.query('GET', url + '?source=microphone')[0], 409)


    def test_clipboard_denied_without_session(self):
        host=self.hosts[1]
        self.cookie=''
        self.assertEqual(self.query('POST',f'/view/{host["id"]}/clipboard',{'mode':'get','text':''})[0],401)


if __name__=='__main__':unittest.main()

class V03FunctionalUtilities(unittest.TestCase):
    def test_audio_wave_chunk(self):
        from audio_loopback import encode_wav
        import numpy as np
        data = np.zeros((4800, 2), dtype=np.float32)
        blob = encode_wav(data)
        with wave.open(BytesIO(blob), 'rb') as wav:
            self.assertEqual(wav.getnframes(), 4800)
            self.assertEqual(wav.getframerate(), 24000)
            self.assertEqual(wav.getnchannels(), 1)
            self.assertEqual(wav.getsampwidth(), 2)

    def test_thumb_is_downscaled(self):
        from PIL import Image
        from hub import HubState, Server
        import tempfile, threading
        with tempfile.TemporaryDirectory() as tmp:
            state=HubState(tmp,'long-test-password-123')
            server=Server(('127.0.0.1',0),state)
            # Directly set a trusted runtime fixture for the image helper.
            import time
            ident='thumb-demo'
            state.devices[ident]={'approved':True, 'name':'Demo','machine':'PC','token_hash':'mock'}
            state.runtime[ident]=state.new_runtime()
            state.runtime[ident]['seen']=time.monotonic()
            img=Image.new('RGB',(1920,1080),'#23658f');b=BytesIO();img.save(b,'JPEG')
            state.frame(ident,b.getvalue(),1)
            state.sessions['test']=time.time()+60
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                from http.client import HTTPConnection
                conn=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
                conn.request('GET',f'/view/{ident}/thumb',headers={'Cookie':'elleson_admin=test'})
                resp=conn.getresponse();self.assertEqual(resp.status,200)
                tiny=Image.open(BytesIO(resp.read()))
                self.assertLessEqual(tiny.width,640)
                self.assertLessEqual(tiny.height,360)
                conn.close()
            finally:
                server.shutdown();server.server_close();worker.join(3)
