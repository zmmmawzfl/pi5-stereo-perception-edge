import unittest
from unittest.mock import patch

import numpy as np

from pi.capture.base import CapturedPair
from pi.service import PiService
from shared.config import load_config


class _FakeBackend:
    width = 640
    height = 480
    fps = 30

    def __init__(self):
        self._done = False

    def start(self):
        pass

    def close(self):
        pass

    def set_slave_frame_duration(self, period_us):
        pass

    def read(self, strict=True):
        if self._done:
            return None
        self._done = True
        img = np.zeros((2, 2, 3), np.uint8)
        return CapturedPair(
            left=img, right=img,
            ts_left_ns=1_000_000_000, ts_right_ns=1_000_000_000,
            seq=1,
            capture={"left_request_ms": 1.0},
            meta={"left": {"ExposureTime": 33000}},
        )


class _FakeStats:
    def as_dict(self):
        return {}


class _FakePublisher:
    def __init__(self):
        self.stats = _FakeStats()

    def publish(self, pair):
        pass

    def close(self):
        pass


class ServiceCaptureStatsTest(unittest.TestCase):
    def test_run_records_capture_and_metadata(self):
        cfg = load_config(None, {"sync.enabled": False, "camera.fps": 30})
        backend = _FakeBackend()
        publisher = _FakePublisher()
        with patch("pi.service.build_backend", return_value=backend), \
                patch("pi.service.build_publisher", return_value=publisher):
            report = PiService(cfg).run(max_frames=1)

        self.assertEqual(report["pairs"], 1)
        self.assertEqual(report["capture"]["left_request_ms"]["median"], 1.0)
        self.assertEqual(report["metadata"]["exposure_us"]["median"], 33000.0)
