"""v0.4.2: secure private conversations and correct host targeting."""
from pathlib import Path
import tempfile
import json
import unittest
from hub import HubState

ROOT=Path(__file__).resolve().parent

class ChatConversationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.state=HubState(self.tmp.name)
        deployment=self.state.create_deployment()
        self.alex=self.state.enroll(deployment,'Alex','PC-A')['id']
        self.blair=self.state.enroll(deployment,'Blair','PC-B')['id']
        self.state.approve(self.alex)
        self.state.approve(self.blair)

    def tearDown(self):
        self.tmp.cleanup()

    def test_private_messages_not_broadcast(self):
        s=self.state
        s.post_chat('admin','For everyone')
        s.chat_last_sent.clear()
        s.post_chat('admin','Only for Alex',to=self.alex)
        s.chat_last_sent.clear()
        s.post_chat(self.alex,'Private reply',to='admin')
        s.chat_last_sent.clear()
        s.post_chat(self.blair,'Hello everyone',to='all')
        self.assertEqual([m['text'] for m in s.chat_history(viewer='admin',room='all')['messages']],
                         ['For everyone','Hello everyone'])
        self.assertEqual([m['text'] for m in s.chat_history(viewer='admin',room=self.alex)['messages']],
                         ['Only for Alex','Private reply'])
        self.assertEqual([m['text'] for m in s.chat_history(viewer=self.blair,room='inbox')['messages']],
                         ['For everyone','Hello everyone'])
        self.assertEqual([m['text'] for m in s.chat_history(viewer=self.alex,room='inbox')['messages']],
                         ['For everyone','Only for Alex','Private reply','Hello everyone'])

    def test_existing_messages_display_elleson_only_for_the_operator(self):
        messages = [
            {'id':1, 'sender_id':'admin', 'role':'admin', 'sender':'Admin', 'to':self.alex},
            {'id':2, 'sender_id':self.alex, 'role':'host', 'sender':'Admin', 'to':'admin'},
        ]
        self.state.chat_file.write_text(json.dumps({'messages':messages}), encoding='utf-8')
        restored = HubState(self.tmp.name)
        for viewer,room in [('admin',self.alex), (self.alex,'inbox')]:
            history = restored.chat_history(viewer=viewer, room=room)['messages']
            self.assertEqual([m['sender'] for m in history], ['Elleson','Admin'])

    def test_unapproved_and_invalid_recipients_rejected(self):
        s=self.state
        with self.assertRaises(PermissionError):
            s.post_chat(self.alex,'Unauthorized target',to=self.blair)
        with self.assertRaises(ValueError):
            s.post_chat('admin','Invalid destination',to='nonexistent')
        with self.assertRaises(ValueError):
            s.chat_history(viewer='admin',room='nonexistent')
        s.devices[self.blair]['approved']=False
        with self.assertRaises(PermissionError):
            s.chat_history(viewer=self.blair,room='inbox')

    def test_source_has_switching_controls_and_editable_chat(self):
        viewer=(ROOT/'web/index.html').read_text()
        js=(ROOT/'web/app.js').read_text()
        chat=(ROOT/'chat/index.html').read_text()
        host=(ROOT/'host_chat.py').read_text()
        self.assertIn('id="hostPicker"',viewer)
        self.assertIn('location.assign',js)
        self.assertIn('id="contacts"',chat)
        self.assertIn('id="text"',chat)
        self.assertIn("'Everyone'",host)
        self.assertNotIn('Shared conversation',chat)
        self.assertNotIn('Shared conversation',host)

if __name__=='__main__': unittest.main()
