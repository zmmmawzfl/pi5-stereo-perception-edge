import unittest

import numpy as np

from pi.stream.publisher import resize_for_stream
from shared.config import load_config


class TestStreamResize(unittest.TestCase):
    def test_zero_means_passthrough(self):
        img = np.zeros((480, 640, 3), np.uint8)
        self.assertIs(resize_for_stream(img, 0, 0), img)

    def test_resizes_with_area(self):
        img = np.zeros((1232, 1640, 3), np.uint8)
        out = resize_for_stream(img, 640, 480)
        self.assertEqual(out.shape, (480, 640, 3))

    def test_noop_when_already_target(self):
        img = np.zeros((480, 640, 3), np.uint8)
        self.assertIs(resize_for_stream(img, 640, 480), img)

    def test_stream_config_validates_size_pair(self):
        cfg = load_config(None, {"stream.width": 640, "stream.height": 480})
        self.assertEqual((cfg.stream.width, cfg.stream.height), (640, 480))
        with self.assertRaises(ValueError):
            load_config(None, {"stream.width": 640, "stream.height": 0})
        with self.assertRaises(ValueError):
            load_config(None, {"stream.width": -1, "stream.height": 480})


if __name__ == "__main__":
    unittest.main()