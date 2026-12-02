"""Authentication, group chat, onboarding & packaging tests for Elleson v0.4.1."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import time
import unittest
import zipfile
from hub import HubState
from test_admin_v02 import AdminIntegration
from host_chat import MOD_CONTROL, HOTKEY_ID

ROOT = Path(__file__).resolve().parent


class ChatApiTests(AdminIntegration):
    def enroll_host(self, name='Alex', approve=True):
        self.login()
        self.query('POST','/api/config',{'public_url':'https://example.com'})
        content=self.query('POST','/api/host-package',{})[2]
        with zipfile.ZipFile(BytesIO(content)) as z:
            self.assertIn('host_chat.py',z.namelist())
            self.assertIn('agent-deploy.json',z.namelist())
            key=json.loads(z.read('agent-deploy.json'))['deployment_key']
        self.cookie=''
        status,_,raw=self.query('POST','/api/agent/enroll',{'deployment_key':key,'name':name,'machine':'DEVICE-1'})
        self.assertEqual(status,201)
        host=json.loads(raw)
        if approve:
            self.login()
            self.assertEqual(self.query('POST',f'/api/devices/{host["id"]}/approve',{})[0],200)
            self.cookie=''
        return host

    def test_unapproved_host_cannot_post_or_read(self):
        h=self.enroll_host(approve=False)
        auth={'Authorization':'Bearer '+h['secret'],'X-Agent-Id':h['id']}
        self.assertEqual(self.query('GET','/api/agent/chat',headers=auth)[0],403)
        self.assertEqual(self.query('POST','/api/agent/chat',{'text':'Hello'},auth)[0],403)
        self.assertEqual(self.query('GET','/api/chat')[0],401)
        self.assertEqual(self.query('POST','/api/chat',{'text':'Hello'})[0],401)
        self.assertEqual(self.query('GET','/chat/')[0],401)
        self.assertEqual(self.query('POST','/api/agent/chat',{'text':'No auth'})[0],401)

    def test_admin_and_approved_hosts_share_room_and_server_sets_name(self):
        host=self.enroll_host(name='Alex')
        auth={'Authorization':'Bearer '+host['secret'],'X-Agent-Id':host['id']}
        self.cookie=''
        self.assertEqual(self.query('GET','/api/agent/chat',headers=auth)[0],200)
        status,_,raw=self.query('POST','/api/agent/chat',{'text':'Can you check the printer?', 'sender':'Fake admin'},auth)
        self.assertEqual(status,201)
        message=json.loads(raw)['message']
        self.assertEqual(message['sender'],'Alex')
        self.assertEqual(message['role'],'host')
        self.assertEqual(message['sender_id'],host['id'])
        self.login()
        self.assertEqual(self.query('GET','/chat/')[0],200)
        self.assertEqual(self.query('GET','/chat/app.js')[0],200)
        admin=json.loads(self.query('GET','/api/chat?after=0')[2])
        self.assertEqual(admin['messages'][0]['text'],'Can you check the printer?')
        # A slight delay meets chat send rate limit for host (different actor).
        status,_,body=self.query('POST','/api/chat',{'text':'I will check.'})
        self.assertEqual(status,201)
        self.assertEqual(json.loads(body)['message']['sender'],'Elleson')
        self.cookie=''
        data=json.loads(self.query('GET','/api/agent/chat?after=1',headers=auth)[2])
        self.assertEqual(len(data['messages']),1)
        self.assertEqual(data['messages'][0]['text'],'I will check.')
        self.assertEqual(self.query('GET','/api/agent/chat?after=-1',headers=auth)[0],400)

    def test_multiple_hosts_receive_group_chat(self):
        h1=self.enroll_host('One')
        h2=self.enroll_host('Two')
        auth1={'Authorization':'Bearer '+h1['secret'],'X-Agent-Id':h1['id']}
        auth2={'Authorization':'Bearer '+h2['secret'],'X-Agent-Id':h2['id']}
        self.cookie=''
        self.assertEqual(self.query('POST','/api/agent/chat',{'text':'Group message'},auth1)[0],201)
        self.assertEqual(json.loads(self.query('GET','/api/agent/chat',headers=auth2)[2])['messages'][0]['text'],'Group message')
        self.login()
        self.assertEqual(len(json.loads(self.query('GET','/api/chat')[2])['messages']),1)

    def test_validation_and_revocation(self):
        host=self.enroll_host()
        auth={'Authorization':'Bearer '+host['secret'],'X-Agent-Id':host['id']}
        self.cookie=''
        for value in ('','  ','x'*601,'hi\x00'):
            self.assertEqual(self.query('POST','/api/agent/chat',{'text':value},auth)[0],400)
        self.assertEqual(self.query('POST','/api/agent/chat',{'text':'Hi'},auth)[0],201)
        self.assertEqual(self.query('POST','/api/agent/chat',{'text':'too fast'},auth)[0],400)
        self.login()
        self.assertEqual(self.query('DELETE','/api/devices/'+host['id'])[0],200)
        self.cookie=''
        self.assertEqual(self.query('GET','/api/agent/chat',headers=auth)[0],401)


class ChatUnitTests(unittest.TestCase):
    def test_history_is_persistent_and_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            state=HubState(temp,password='strong-password-over-12')
            for n in range(320):
                state.chat_last_sent.clear()
                state.post_chat('admin',str(n))
            self.assertEqual(len(state.chat_messages),300)
            restored=HubState(temp)
            self.assertEqual(len(restored.chat_history()['messages']),100)
            self.assertEqual(restored.chat_history()['last_id'],320)
            self.assertEqual(restored.chat_history(after=319)['messages'][0]['text'],'319')

    def test_host_shortcut_quick_guide_and_builder(self):
        self.assertEqual(MOD_CONTROL,0x0002)
        self.assertIsInstance(HOTKEY_ID,int)
        gui=(ROOT/'host_gui.py').read_text()
        self.assertIn('What is your name?',gui)
        self.assertIn('To ask a question or open group chat, press Ctrl + M.',gui)
        self.assertIn('quick_guide_dialog()',gui)
        self.assertIn('Open chat (Ctrl+M)',gui)
        build=(ROOT/'Build-Host-EXE.ps1').read_text()
        self.assertIn('--onefile',build)
        self.assertIn('host_chat',build)

class ChatAgentIntegration(AdminIntegration):
    def test_running_agent_receives_and_sends_group_messages(self):
        from agent import Agent
        self.login()
        self.query('POST','/api/config',{'public_url':'https://example.com'})
        with zipfile.ZipFile(BytesIO(self.query('POST','/api/host-package',{})[2])) as z:
            key=json.loads(z.read('agent-deploy.json'))['deployment_key']
        self.cookie=''
        _,_,raw=self.query('POST','/api/agent/enroll',{'deployment_key':key,'name':'Support User','machine':'WORKSTATION'})
        host=json.loads(raw)
        self.login()
        self.query('POST',f'/api/devices/{host["id"]}/approve',{})
        agent=Agent({'url':self.origin,'id':host['id'],'secret':host['secret'],'name':'Support User'},demo=True)
        received=[]
        agent.on_chat_messages=lambda batch: received.extend(batch)
        try:
            agent.start()
            deadline=time.monotonic()+8
            while not agent.approved and time.monotonic()<deadline:time.sleep(.15)
            self.assertTrue(agent.approved)
            self.assertTrue(agent.send_chat('Hello from host'))
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                history=json.loads(self.query('GET','/api/chat')[2])['messages']
                if history: break
                time.sleep(.15)
            self.assertEqual(history[-1]['text'],'Hello from host')
            self.assertEqual(self.query('POST','/api/chat',{'text':'Hello from Admin'})[0],201)
            deadline=time.monotonic()+8
            while not any(m['text']=='Hello from Admin' for m in received) and time.monotonic()<deadline:
                time.sleep(.15)
            self.assertTrue(any(m['text']=='Hello from Admin' for m in received))
        finally:
            agent.close()


if __name__ == "__main__":
    unittest.main()
