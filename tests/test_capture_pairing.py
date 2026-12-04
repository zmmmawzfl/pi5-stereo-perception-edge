"""无相机：线程采集后按时间戳选最近帧，而不是先左后右硬配。"""
import unittest

import numpy as np

from pi.capture.picamera2_backend import Picamera2Backend, _Frame


class TestPairing(unittest.TestCase):
    def test_picks_nearest_left_for_right(self):
        backend = Picamera2Backend(width=2, height=2, fps=15, max_skew_ms=30, warmup_frames=0)
        self.addCleanup(backend.close)
        img = np.zeros((2, 2, 3), np.uint8)
        backend._queues["left"].extend([_Frame(img, 0), _Frame(img, 66_000_000)])
        backend._queues["right"].append(_Frame(img, 50_000_000))
        pair = backend._next_pair()
        self.assertIsNotNone(pair)
        self.assertEqual((pair.ts_left_ns, pair.ts_right_ns), (66_000_000, 50_000_000))
        self.assertLessEqual(abs(pair.ts_diff_ns), 30_000_000)


if __name__ == "__main__":
    unittest.main()
