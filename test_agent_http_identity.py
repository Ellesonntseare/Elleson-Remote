from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import unittest
from urllib.request import Request

from agent import OPENER, AGENT_USER_AGENT


class AgentHTTPIdentityTests(unittest.TestCase):
    def test_background_requests_use_application_identity(self):
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get('User-Agent'))
                self.send_response(200 if seen[-1].startswith('EllesonRemoteAgent/') else 403)
                self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'{}')
            def log_message(self,*args): pass
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                for endpoint in ('files','chat','broadcast','voice-broadcast'):
                    with OPENER.open(Request(f'http://127.0.0.1:{server.server_port}/api/agent/{endpoint}'),timeout=3) as response:
                        self.assertEqual(response.status,200);response.read()
                self.assertEqual(seen,[AGENT_USER_AGENT]*4)
            finally: server.shutdown();worker.join(3)
