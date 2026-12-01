"""Universal Broadcast: authenticated fanout and per-recipient opt-in regression."""
import json
from io import BytesIO
import zipfile
from test_admin_v02 import AdminIntegration
from agent import Agent

class UniversalBroadcastTests(AdminIntegration):
    def enroll_hosts(self):
        self.login()
        self.query('POST','/api/config',{'public_url':'https://remote.example.com'})
        raw=self.query('POST','/api/host-package',{})[2]
        with zipfile.ZipFile(BytesIO(raw)) as z:
            self.assertIn('announcement_display.py',z.namelist())
            config=json.loads(z.read('agent-deploy.json'))
        result=[]
        for i in range(3):
            self.cookie=''
            h=json.loads(self.query('POST','/api/agent/enroll',{'deployment_key':config['deployment_key'],'name':f'User {i}','machine':f'PC-{i}'})[2])
            result.append(h)
            self.login()
            self.query('POST',f'/api/devices/{h["id"]}/approve',{})
        return result

    def poll(self,h,health):
        self.cookie=''
        resp=self.query('POST','/api/agent/poll',{'health':health},{'Authorization':'Bearer '+h['secret'],'X-Agent-Id':h['id']})
        self.assertEqual(resp[0],200)
        return json.loads(resp[2])

    def test_message_is_opt_in_and_selected_only(self):
        hosts=self.enroll_hosts()
        self.poll(hosts[0],{'message_allowed':True})
        self.poll(hosts[1],{'message_allowed':False})
        self.poll(hosts[2],{'message_allowed':True})
        self.login()
        status,_,raw=self.query('POST','/api/broadcast/action',{'mode':'message','targets':[hosts[0]['id'],hosts[1]['id']], 'packet':{'text':'Please save your work.'}})
        self.assertEqual(status,200)
        reply=json.loads(raw)
        self.assertEqual(reply['queued'],1)
        self.assertEqual(reply['sent'],[hosts[0]['id']])
        self.assertEqual(len(reply['skipped']),1)
        cmd=self.poll(hosts[0],{'message_allowed':True})['commands']
        self.assertEqual(cmd,[{'action':'broadcast_message','packet':{'text':'Please save your work.'}}])
        self.assertFalse(self.poll(hosts[1],{'message_allowed':False})['commands'])
        self.assertFalse(self.poll(hosts[2],{'message_allowed':True})['commands'])

    def test_clipboard_and_drawings_require_separate_permissions(self):
        hosts=self.enroll_hosts()
        self.poll(hosts[0],{'clipboard_allowed':True,'annotation_allowed':True,'ink_ready':True})
        self.poll(hosts[1],{'clipboard_allowed':True,'annotation_allowed':False,'ink_ready':True})
        self.poll(hosts[2],{'clipboard_allowed':False,'annotation_allowed':True,'ink_ready':False})
        self.login()
        ids=[h['id'] for h in hosts]
        r=json.loads(self.query('POST','/api/broadcast/action',{'mode':'clipboard','targets':ids,'packet':{'text':'a common note'}})[2])
        self.assertEqual(r['queued'],2)
        packet={'seq':1,'strokes':[{'points':[[0.1,0.2],[0.3,0.4]],'color':'#123abc','delay':2000,'age':0}]}
        r=json.loads(self.query('POST','/api/broadcast/action',{'mode':'drawing','targets':ids,'packet':packet})[2])
        self.assertEqual(r['queued'],1)
        self.assertEqual([c['action'] for c in self.poll(hosts[0],{'clipboard_allowed':True,'annotation_allowed':True,'ink_ready':True})['commands']],['broadcast_clipboard','broadcast_drawing'])
        self.assertEqual([c['action'] for c in self.poll(hosts[1],{'clipboard_allowed':True,'annotation_allowed':False,'ink_ready':True})['commands']],['broadcast_clipboard'])
        self.assertFalse(self.poll(hosts[2],{'clipboard_allowed':False,'annotation_allowed':True,'ink_ready':False})['commands'])
        self.login()
        self.assertEqual(self.query('POST','/api/broadcast/action',{'mode':'drawing','targets':ids,'packet':{'seq':3,'strokes':[{'points':[[5,8]],'color':'#123abc','delay':2000,'age':0}]}})[0],400)

    def test_rejects_unauthenticated_actions_invalid_text_and_targets(self):
        hosts=self.enroll_hosts()
        self.poll(hosts[0],{'message_allowed':True})
        ids=[hosts[0]['id']]
        self.cookie=''
        self.assertEqual(self.query('POST','/api/broadcast/action',{'mode':'message','targets':ids,'packet':{'text':'Hi'}})[0],401)
        self.login()
        self.assertEqual(self.query('POST','/api/broadcast/action',{'mode':'message','targets':ids,'packet':{'text':'\x00hi'}})[0],400)
        self.assertEqual(self.query('POST','/api/broadcast/action',{'mode':'message','targets':ids,'packet':{'text':'A'*1201}})[0],400)
        self.assertEqual(self.query('POST','/api/broadcast/action',{'mode':'message','targets':ids+ids,'packet':{'text':'Hi'}})[0],400)
        self.assertEqual(self.query('POST','/api/broadcast/action',{'mode':'mouse','targets':ids,'packet':{'text':'Hi'}})[0],400)
        self.assertEqual(self.query('GET','/broadcast/')[0],200)
        self.assertIn(b'Universal text message',self.query('GET','/broadcast/')[2])

    def test_short_voice_broadcast_only_for_opted_in_selected_hosts(self):
        import wave
        hosts=self.enroll_hosts()
        self.poll(hosts[0],{'voice_allowed':True})
        self.poll(hosts[1],{'voice_allowed':False})
        self.poll(hosts[2],{'voice_allowed':True})
        data=BytesIO()
        with wave.open(data,'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
            w.writeframes(b'\x00\x00'*1600)
        blob=data.getvalue()
        self.login()
        headers={'Content-Type':'audio/wav','X-Elleson-Targets':','.join(h['id'] for h in hosts[:2])}
        status,_,payload=self.query('POST','/api/broadcast/voice',body=blob,headers=headers)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(payload)['queued'],1)
        self.cookie=''
        auth=lambda h:{'Authorization':'Bearer '+h['secret'],'X-Agent-Id':h['id']}
        a=json.loads(self.query('POST','/api/agent/poll',{'health':{'voice_allowed':True}},auth(hosts[0]))[2])
        self.assertTrue(a['voice_broadcast'])
        self.assertEqual(self.query('GET','/api/agent/voice-broadcast?after=-1',headers=auth(hosts[0]))[2],blob)
        self.assertEqual(self.query('GET','/api/agent/voice-broadcast?after=-1',headers=auth(hosts[1]))[0],204)
        self.assertEqual(self.query('GET','/api/agent/voice-broadcast?after=-1',headers=auth(hosts[2]))[0],204)
        self.assertEqual(self.query('GET','/api/agent/voice-broadcast?after=-1')[0],401)
        self.login()
        self.assertEqual(self.query('POST','/api/broadcast/voice',body=b'BAD AUDIO',headers=headers)[0],400)

    def test_agent_drawing_command_still_respects_host_opt_in(self):
        agent=Agent({'url':'http://localhost:9','id':'a'*32,'secret':'test','name':'host'},demo=True)
        agent.approved=True
        agent.ready=True
        packet={'seq':10,'strokes':[{'points':[[0.1,0.2],[0.3,0.4]],'color':'#123abc','delay':4000,'age':0}]}
        agent.handle({'action':'broadcast_drawing','packet':packet})
        self.assertFalse(agent.ink.snapshot())
        agent.annotation_allowed=True
        agent.handle({'action':'broadcast_drawing','packet':packet})
        self.assertEqual(len(agent.ink.snapshot()),1)
        agent.close()
