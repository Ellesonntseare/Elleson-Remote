import threading
import time
import unittest
from unittest.mock import patch

import agent


class MediaUploadTests(unittest.TestCase):
    def test_slow_upload_does_not_block_heartbeat_and_skips_stale_frames(self):
        host = agent.Agent({'url':'http://localhost', 'id':'test', 'secret':'test', 'name':'Test'}, demo=True)
        host.chat_refresh = lambda: None
        host.broadcast_refresh = lambda wanted: None
        host.voice_refresh = lambda wanted: None
        entered, release, heartbeat, latest = (threading.Event() for _ in range(4))
        uploaded = []
        def request(url, path, data, *args, **kwargs):
            if path.endswith('/poll'):
                if entered.is_set(): heartbeat.set()
                return {'approved':True, 'watching':True}
            if path.endswith('/frame'):
                uploaded.append(kwargs['seq'])
                if len(uploaded) == 1:
                    entered.set()
                    release.wait(3)
                else:
                    latest.set()
                return {}
            raise AssertionError(path)
        host.capture.seq, host.capture.frame = 1, b'frame1'
        workers = [threading.Thread(target=host.run_network), threading.Thread(target=host.run_media)]
        with patch.object(agent, 'request', request):
            try:
                for worker in workers: worker.start()
                self.assertTrue(entered.wait(2))
                self.assertTrue(heartbeat.wait(2), 'Heartbeat blocked by frame upload')
                with host.capture.lock:
                    host.capture.seq, host.capture.frame = 9, b'frame9'
                release.set()
                self.assertTrue(latest.wait(2))
                self.assertEqual(uploaded[:2], [1, 9])
                self.assertEqual(host.last_logged_state, 'online')
            finally:
                release.set()
                host.stop.set()
                for worker in workers: worker.join(3)

    def test_inactive_or_stale_session_never_uploads(self):
        host = agent.Agent({'url':'http://localhost', 'id':'test', 'secret':'test', 'name':'Test'}, demo=True)
        host.approved = host.watching = True
        host.last_poll_at = time.monotonic()-10
        host.capture.seq, host.capture.frame = 1, b'frame'
        with patch.object(agent, 'request') as request:
            worker = threading.Thread(target=host.run_media)
            worker.start()
            host.stop.wait(.12)
            host.stop.set()
            worker.join(1)
            request.assert_not_called()
