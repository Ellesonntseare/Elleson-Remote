import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event
from unittest.mock import patch
from PIL import Image
from hub import HubState


class PreviewConcurrencyTests(unittest.TestCase):
    def test_slow_encode_does_not_block_other_hosts_or_publish_after_revocation(self):
        with tempfile.TemporaryDirectory() as folder:
            state = HubState(folder)
            key = state.create_deployment()
            slow, other = [state.enroll(key, name, 'Test PC')['id'] for name in ('A', 'B')]
            frame = BytesIO()
            Image.new('RGB', (32, 32)).save(frame, 'JPEG')
            for host in (slow, other):
                state.approve(host)
                state.frame(host, frame.getvalue(), 1)
            started, resume = Event(), Event()
            original = Image.Image.thumbnail

            def pause(image, *args, **kwargs):
                started.set()
                if not resume.wait(4):
                    raise TimeoutError('Thumbnail was not released')
                return original(image, *args, **kwargs)

            with ThreadPoolExecutor(2) as pool, patch.object(Image.Image, 'thumbnail', pause):
                request = pool.submit(state.read_preview, slow, True, -1)
                try:
                    self.assertTrue(started.wait(2))
                    ready = pool.submit(state.read_preview, other, False, -1)
                    self.assertEqual(ready.result(timeout=2), (200, 1, frame.getvalue()))
                    self.assertTrue(state.revoke(slow))
                finally:
                    resume.set()
                self.assertEqual(request.result(), (403, -1, b''))
