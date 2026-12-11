import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from urllib.request import build_opener
import uuid

from file_access import FileAccess, CHUNK_SIZE, file_name
from file_worker import run_files
from hub import HubState, Server


class LocalFiles(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.files = FileAccess(self.root)

    def tearDown(self):
        self.files.cleanup(all_files=True)
        self.temp.cleanup()

    def test_retried_chunks_and_finish_never_duplicate_or_overwrite(self):
        existing = self.root / 'report.txt'
        existing.write_bytes(b'original')
        key = uuid.uuid4().hex
        begin = dict(action='begin', transfer=key, path=str(self.root), name='report.txt', size=6)
        self.assertEqual(self.files.execute(begin)['offset'], 0)
        chunk = dict(action='write', transfer=key, offset=0, data=base64.b64encode(b'abcdef').decode())
        self.assertEqual(self.files.execute(chunk)['offset'], 6)
        self.assertEqual(self.files.execute(chunk)['offset'], 6)
        self.assertEqual(self.files.execute(begin)['offset'], 6)
        result = self.files.execute(dict(action='finish', transfer=key))
        self.assertEqual(self.files.execute(dict(action='finish', transfer=key)), result)
        self.assertEqual(existing.read_bytes(), b'original')
        self.assertEqual(Path(result['path']).read_bytes(), b'abcdef')
        self.assertEqual(result['sha256'], hashlib.sha256(b'abcdef').hexdigest())

    def test_empty_file_cancel_partial_and_changed_download(self):
        key = uuid.uuid4().hex
        self.files.execute(dict(action='begin', transfer=key, path=str(self.root), name='empty', size=0))
        self.files.execute(dict(action='finish', transfer=key))
        self.assertEqual((self.root / 'empty').read_bytes(), b'')
        key = uuid.uuid4().hex
        self.files.execute(dict(action='begin', transfer=key, path=str(self.root), name='partial', size=100))
        self.files.execute(dict(action='cancel', transfer=key))
        self.assertEqual(list(self.root.iterdir()), [self.root / 'empty'])
        target = self.root / 'changing'
        target.write_bytes(b'a')
        info = self.files.execute(dict(action='stat', path=str(target)))
        target.write_bytes(b'bb')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.files.execute(dict(action='read', path=str(target), offset=0, size=info['size'], modified=info['modified']))

    def test_invalid_paths_and_chunk_offsets(self):
        for name in ('../bad', 'CON.txt', 'file:stream', 'x\\y', 'x/', '..', 'trailing.'):
            with self.assertRaises(ValueError):
                file_name(name)
        with self.assertRaises(ValueError):
            self.files.path('relative')
        key = uuid.uuid4().hex
        self.files.execute(dict(action='begin', transfer=key, path=str(self.root), name='target', size=10))
        with self.assertRaisesRegex(ValueError, 'Missing'):
            self.files.execute(dict(action='write', transfer=key, offset=2, data='YQ=='))
        with self.assertRaisesRegex(ValueError, 'not finished'):
            self.files.execute(dict(action='finish', transfer=key))


class TransferIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.state = HubState(self.root / 'hub')
        self.host = self.state.enroll(self.state.create_deployment(), 'Test host', 'Test machine')
        self.state.approve(self.host['id'])
        self.state.poll(self.host['id'], {'file_transfer': 1})
        self.admin = Server(('127.0.0.1', 0), self.state, scope='admin')
        self.public = Server(('127.0.0.1', 0), self.state, scope='public')
        self.servers = [self.admin, self.public]
        self.listeners = []
        for server in self.servers:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.listeners.append(thread)
        self.agent = SimpleNamespace(config=dict(self.host, url=f'http://127.0.0.1:{self.public.server_port}'),
                                     approved=True, last_logged_state='online', stop=threading.Event())
        self.worker = threading.Thread(target=run_files, args=(self.agent, build_opener()), daemon=True)
        self.worker.start()

    def tearDown(self):
        self.agent.stop.set()
        self.worker.join(10)
        for server in self.servers:
            server.shutdown()
            server.server_close()
        for thread in self.listeners:
            thread.join(2)
        self.temp.cleanup()

    def query(self, server, method, path, payload=None, headers=None):
        headers = dict(headers or {})
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers['Content-Type'] = 'application/json'
        connection = HTTPConnection('127.0.0.1', server.server_port, timeout=26)
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        code = response.status
        connection.close()
        return code, json.loads(raw)

    def operation(self, **payload):
        self.state.poll(self.host['id'], {'file_transfer': 1})
        code, result = self.query(self.admin, 'POST', f'/view/{self.host["id"]}/files',
                                  dict(request_id=uuid.uuid4().hex, **payload),
                                  {'Origin': f'http://127.0.0.1:{self.admin.server_port}'})
        self.assertEqual(code, 200, result)
        return result

    def test_browse_upload_download_and_approval_boundaries(self):
        folder = self.root / 'files'
        folder.mkdir()
        listing = self.operation(action='browse', path=str(folder))
        self.assertEqual(listing['entries'], [])
        data = bytes(range(256)) * 1500
        key = uuid.uuid4().hex
        self.operation(action='begin', transfer=key, path=str(folder), name='transfer.bin', size=len(data))
        for offset in range(0, len(data), CHUNK_SIZE):
            self.operation(action='write', transfer=key, offset=offset,
                           data=base64.b64encode(data[offset:offset + CHUNK_SIZE]).decode())
        final = self.operation(action='finish', transfer=key)
        self.assertEqual(Path(final['path']).read_bytes(), data)
        info = self.operation(action='stat', path=final['path'])
        received = bytearray()
        for offset in range(0, len(data), CHUNK_SIZE):
            chunk = self.operation(action='read', path=final['path'], size=info['size'], modified=info['modified'], offset=offset)
            received.extend(base64.b64decode(chunk['data']))
        self.assertEqual(received, data)
        path = f'/view/{self.host["id"]}/files'
        self.assertEqual(self.query(self.public, 'POST', path, {})[0], 404)
        self.assertEqual(self.query(self.admin, 'POST', path, {})[0], 403)
        self.assertEqual(self.query(self.public, 'GET', '/api/agent/files')[0], 403)
        other = self.state.enroll(self.state.create_deployment(), 'Other', 'Other')
        self.state.approve(other['id'])
        # An approved second host cannot complete a request belonging to the first host.
        ident = uuid.uuid4().hex
        event = threading.Event()
        with self.state.files.lock:
            self.state.files.jobs[(self.host['id'], ident)] = dict(payload={}, event=event, result=None, created=time.monotonic())
        self.state.files.complete(other['id'], dict(request_id=ident, result={'data': 'wrong'}))
        self.assertFalse(event.is_set())
        self.state.revoke(self.host['id'])
        headers = {'X-Agent-Id': self.host['id'], 'Authorization': 'Bearer ' + self.host['secret']}
        self.assertEqual(self.query(self.public, 'GET', '/api/agent/files', headers=headers)[0], 403)


if __name__ == '__main__':
    unittest.main()
