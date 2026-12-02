from http.client import IncompleteRead
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import agent
from hub import HubState, Server


class HostReconnectTests(unittest.TestCase):
    def wait_until(self, predicate):
        deadline = time.monotonic() + 12
        while not predicate():
            self.assertLess(time.monotonic(), deadline, 'Timed out waiting for host state')
            time.sleep(.05)

    def test_existing_enrollment_recovers_and_revocation_stops_retries(self):
        with tempfile.TemporaryDirectory() as folder:
            state = HubState(Path(folder))
            enrolled = state.enroll(state.create_deployment(), 'Test owner', 'Demo computer')
            state.approve(enrolled['id'])
            with Server(('127.0.0.1', 0), state, scope='public') as server:
                listener = threading.Thread(target=server.serve_forever, daemon=True)
                listener.start()
                host = agent.Agent(dict(enrolled, name='Test owner',
                                        url=f'http://127.0.0.1:{server.server_port}'), demo=True)
                interrupted = threading.Event()
                real_request = agent.request
                def request(url, path, *args, **kwargs):
                    if interrupted.is_set() and path == '/api/agent/poll':
                        raise IncompleteRead(b'{')
                    return real_request(url, path, *args, **kwargs)

                worker = threading.Thread(target=host.run_network, daemon=True)
                try:
                    with patch.object(agent, 'request', request):
                        worker.start()
                        self.wait_until(lambda: host.last_logged_state == 'online')
                        interrupted.set()
                        self.wait_until(lambda: host.last_logged_state == 'offline')
                        self.assertFalse(host.watching)
                        interrupted.clear()
                        self.wait_until(lambda: host.last_logged_state == 'online')
                        self.assertTrue(host.approved)
                        self.assertEqual(list(state.devices), [enrolled['id']])
                        state.revoke(enrolled['id'])
                        self.assertTrue(host.stop.wait(5))
                        worker.join(3)
                        self.assertFalse(worker.is_alive())
                finally:
                    host.stop.set()
                    worker.join(3)
                    server.shutdown()
                    listener.join(3)
