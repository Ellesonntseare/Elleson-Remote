"""File IO runs independently of screen capture and host check-ins."""
import json
import time
from urllib.request import Request
from urllib.error import HTTPError

from file_access import FileAccess


def run_files(agent, opener):
    access = FileAccess()
    completed = {}
    headers = {'X-Agent-Id': agent.config['id'],
               'Authorization': 'Bearer ' + agent.config['secret'],
               'Content-Type': 'application/json'}
    url = agent.config['url'] + '/api/agent/files'
    try:
        while not agent.stop.is_set():
            try:
                access.cleanup()
                if not agent.approved or agent.last_logged_state != 'online':
                    agent.stop.wait(1)
                    continue
                with opener.open(Request(url, headers=headers), timeout=8) as response:
                    item = json.loads(response.read(400001)).get('job')
                if not item:
                    agent.stop.wait(.35)
                    continue
                key = item['request_id']
                completed = {key: value for key, value in completed.items()
                             if time.monotonic() - value[0] < 120}
                while len(completed) > 16:
                    completed.pop(next(iter(completed)))
                if key in completed:
                    result = completed[key][1]
                else:
                    try:
                        result = access.execute(item)
                    except (OSError, ValueError, TypeError) as exc:
                        result = {'error': str(exc)[:300]}
                    completed[key] = (time.monotonic(), result)
                payload = json.dumps({'request_id': key, 'result': result}).encode('utf-8')
                with opener.open(Request(url, data=payload, headers=headers), timeout=8) as response:
                    response.read(4096)
            except HTTPError as exc:
                exc.close()
                if exc.code in (401, 403):
                    access.cleanup(all_files=True)
                agent.stop.wait(2)
            except (OSError, ValueError, KeyError, TypeError):
                agent.stop.wait(2)
    finally:
        access.cleanup(all_files=True)
