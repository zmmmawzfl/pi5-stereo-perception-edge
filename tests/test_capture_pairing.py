"""无相机：线程采集后按时间戳选最近帧，而不是先左后右硬配。"""
import unittest

import numpy as np

from pi.capture.picamera2_backend import Picamera2Backend, _Frame
from shared.config import load_config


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

    def test_pair_carries_segment_timing_and_metadata(self):
        backend = Picamera2Backend(width=2, height=2, fps=30, warmup_frames=0)
        self.addCleanup(backend.close)
        img = np.zeros((2, 2, 3), np.uint8)
        left = _Frame(img, 1_000_000, 10, 20, 25, {"ExposureTime": 33000})
        right = _Frame(img, 1_100_000, 12, 22, 27, {"ExposureTime": 33000})
        pair = backend._make_pair(left, right)
        for key in ("left_request_ms", "left_copy_ms", "left_queue_ms",
                    "left_sensor_age_ms", "right_request_ms"):
            self.assertIn(key, pair.capture)
        self.assertEqual(pair.meta["left"]["ExposureTime"], 33000)

    def test_scaler_crop_accepts_zero_origin(self):
        cfg = load_config(None, {"camera.scaler_crop": [0, 0, 640, 480]})
        self.assertEqual(cfg.camera.scaler_crop, [0, 0, 640, 480])

        for bad in ([0, 0, 0, 480], [-1, 0, 640, 480], [0, 0, 640]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    load_config(None, {"camera.scaler_crop": bad})

    def test_manual_exposure_config_requires_both_and_fits_period(self):
        cfg = load_config(None, {
            "camera.fps": 30,
            "camera.exposure_time_us": 20_000,
            "camera.analogue_gain": 4.0,
        })
        self.assertEqual(cfg.camera.exposure_time_us, 20_000)
        self.assertEqual(cfg.camera.analogue_gain, 4.0)
        for bad in (
            {"camera.exposure_time_us": 20_000},
            {"camera.analogue_gain": 4.0},
            {"camera.exposure_time_us": 40_000, "camera.analogue_gain": 4.0},
            {"camera.exposure_time_us": 20_000, "camera.analogue_gain": 0},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    load_config(None, bad)

    def test_manual_exposure_disables_ae(self):
        backend = Picamera2Backend(
            width=2, height=2, fps=30, warmup_frames=0,
            exposure_time_us=20_000, analogue_gain=4.0,
        )
        self.addCleanup(backend.close)
        self.assertEqual(backend._exposure_controls(), {
            "AeEnable": False,
            "ExposureTime": 20_000,
            "AnalogueGain": 4.0,
        })
        self.assertEqual(
            Picamera2Backend(width=2, height=2, fps=30, warmup_frames=0)._exposure_controls(),
            {},
        )


if __name__ == "__main__":
    unittest.main()
