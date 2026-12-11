from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, MagicMock

from hub import HubState, Server
from wake_on_lan import magic_packet, normalize_adapter, send_wake, handle_wake


ADAPTER = {'mac':'00:11:22:33:44:55','ip':'192.168.20.10','prefix':24,'wake':'Enabled'}
RELAY = dict(ADAPTER, mac='00:11:22:33:44:66', ip='192.168.20.11')


class WakeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.state = HubState(Path(self.folder.name))
        key = self.state.create_deployment()
        self.devices = [self.state.enroll(key, f'Owner {i}', f'Computer {i}') for i in range(3)]
        self.target, self.relay, self.other = [d['id'] for d in self.devices]
        for ident in (self.target, self.relay, self.other): self.state.approve(ident)
        self.state.poll(self.target, {'lan_peers':[self.relay]})
        self.state.poll(self.relay, {'wake_relay':1, 'wake_adapters':[RELAY], 'lan_peers':[self.target]})
        self.state.poll(self.target, {'wake_relay':1, 'wake_adapters':[ADAPTER], 'lan_peers':[self.relay]})
        self.state.runtime[self.target]['seen'] = time.monotonic()-20

    def tearDown(self): self.folder.cleanup()

    def test_packet_is_exact_and_never_sent_outside_local_network(self):
        packet = magic_packet(ADAPTER['mac'])
        self.assertEqual(len(packet), 102)
        self.assertEqual(packet, b'\xff'*6+bytes.fromhex('001122334455')*16)
        with patch('wake_on_lan.socket.socket') as factory:
            sock = factory.return_value.__enter__.return_value
            self.assertEqual(send_wake([ADAPTER], [RELAY]), 1)
            sock.bind.assert_called_once_with(('192.168.20.11', 0))
            self.assertEqual(sock.sendto.call_count, 3)
            sock.sendto.assert_called_with(packet, ('192.168.20.255',9))
            factory.reset_mock()
            with self.assertRaisesRegex(ValueError, 'No matching'):
                send_wake([ADAPTER], [dict(RELAY, ip='192.168.30.11')])
            factory.assert_not_called()
        for invalid in ('FFFFFFFFFFFF', '000000000000', '011122334455', '../bad'):
            with self.assertRaises(ValueError): magic_packet(invalid)
        for invalid in ('8.8.8.8', '127.0.0.1', '0.0.0.0'):
            with self.assertRaises(ValueError): normalize_adapter(dict(ADAPTER, ip=invalid))

    def test_generic_hosts_persist_neighbors_and_report_delivery_separately(self):
        self.assertTrue(self.state.wake.status(self.target)['available'])
        restored = HubState(Path(self.folder.name))
        self.assertIn(self.relay, restored.devices[self.target]['wake']['neighbors'])
        self.assertFalse(restored.wake.status(self.target)['available'])
        result = self.state.wake.wake(self.target)
        self.assertEqual(result['phase'], 'queued')
        cmd = self.state.poll(self.relay, {'wake_relay':1,'wake_adapters':[RELAY]})['commands'][0]
        payload = dict(target=self.target, request_id=cmd['packet']['request_id'], sent=1)
        with self.assertRaises(ValueError): self.state.wake.result(self.other, payload)
        self.state.wake.result(self.relay, payload)
        self.assertEqual(self.state.wake.status(self.target)['phase'], 'sent')
        self.state.poll(self.target, {})
        self.assertEqual(self.state.wake.status(self.target)['phase'], 'online')

    def test_offline_unrelated_revoked_relays_and_expired_requests_are_rejected(self):
        self.assertFalse(self.state.wake.status(self.other)['available'])
        self.state.wake.wake(self.target)
        with self.assertRaisesRegex(ValueError, 'already sent'): self.state.wake.wake(self.target)
        job = self.state.wake.requests[self.target]
        job['expires'] = time.time()-1
        with self.assertRaises(ValueError):
            self.state.wake.result(self.relay, dict(target=self.target, request_id=job['request_id'], sent=1))
        self.assertEqual(self.state.wake.status(self.target)['phase'], 'error')
        self.state.revoke(self.relay)
        self.assertFalse(self.state.wake.status(self.target)['available'])
        with self.assertRaises(ValueError): self.state.wake.wake(self.target)
        fake = MagicMock(approved=True, demo=False)
        request = MagicMock()
        with patch('wake_on_lan.send_wake') as sender:
            handle_wake(fake, {'expires':time.time()-1}, request)
            sender.assert_not_called()

    def test_public_console_blocked_and_local_wake_requires_origin(self):
        servers = [Server(('127.0.0.1',0), self.state, scope=scope) for scope in ('public','admin')]
        threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in servers]
        for thread in threads: thread.start()
        def post(server, path, headers=None, data=None):
            connection = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
            connection.request('POST', path, json.dumps(data or {}), headers or {})
            response = connection.getresponse()
            result = response.status
            response.read(); connection.close()
            return result
        try:
            path = f'/api/devices/{self.target}/wake'
            self.assertEqual(post(servers[0],path),404)
            self.assertEqual(post(servers[1],path),403)
            self.assertEqual(post(servers[0],'/api/agent/wake-result'),403)
            origin = {'Origin':f'http://127.0.0.1:{servers[1].server_port}'}
            self.assertEqual(post(servers[1],path,origin),202)
        finally:
            for server in servers: server.shutdown(); server.server_close()
            for thread in threads: thread.join(3)
