import unittest
from ink import InkStore, render_ink


class InkDelivery(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.store = InkStore(lambda: self.now)

    def packet(self, seq, strokes=(), clear=False):
        return dict(seq=seq, retain=True, clear=clear, strokes=list(strokes))

    def stroke(self, age=5000):
        return dict(id=1, points=[[.1, .1], [.9, .9]], color='#52f5c5', delay=2000, age=age)

    def test_delayed_stroke_survives_following_empty_packet_before_paint(self):
        self.store.update('phone', self.packet(1, [self.stroke()]))
        self.store.update('phone', self.packet(2))
        strokes = self.store.snapshot()
        self.assertEqual(len(strokes), 1)
        self.assertEqual(strokes[0]['ended'], 100)
        self.assertIsNotNone(render_ink((100, 100), strokes, self.now).getbbox())
        self.now += 2.7
        self.assertEqual(self.store.snapshot(), [])

    def test_updates_do_not_restart_fade_and_clear_is_immediate(self):
        self.store.update('phone', self.packet(1, [self.stroke(0)]))
        self.now += 1
        self.store.update('phone', self.packet(2, [self.stroke(1000)]))
        self.assertEqual(self.store.snapshot()[0]['ended'], 100)
        self.store.update('phone', self.packet(3, clear=True))
        self.assertEqual(self.store.snapshot(), [])
        self.assertFalse(self.store.update('phone', self.packet(2, [self.stroke()])))

    def test_legacy_viewer_clear_still_works(self):
        self.store.update('old', dict(seq=1, strokes=[self.stroke(0)]))
        self.store.update('old', dict(seq=2, strokes=[]))
        self.assertEqual(self.store.snapshot(), [])

if __name__ == '__main__':
    unittest.main()
