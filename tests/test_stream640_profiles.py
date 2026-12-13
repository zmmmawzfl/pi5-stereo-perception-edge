"""Control commands only: no device, service loop, network, or measured camera FPS."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pi.capture.picamera2_backend import Picamera2Backend
from pi.service import PiService
from shared.config import config_to_dict, load_config


CONFIGS = Path(__file__).resolve().parents[1] / "configs"
BASE = CONFIGS / "pi_stream640.yaml"
PROFILES = ((15, "pi_stream640_sync15.yaml"), (18, "pi_stream640_18.yaml"))


def requested_and_applied(cfg):
    # Instantiate exactly the service controller, but neither real backend nor publisher.
    with patch("pi.service.build_backend"), patch("pi.service.build_publisher"):
        controller = PiService(cfg).ctl
    recording_stub = SimpleNamespace(fps=cfg.camera.fps, _right=Mock())
    requested, applied = [], []
    master = 1_000_000_000
    for error_ns in (10_000_000, 0, -10_000_000):  # late / on time / early slave
        period = controller.update(master, master + cfg.sync.target_offset_ns + error_ns)
        requested.append(period)
        Picamera2Backend.set_slave_frame_duration(recording_stub, period)
        applied.append(recording_stub._right.set_controls.call_args.args[0]["FrameDurationLimits"])
    return requested, applied


class TestStream640Profiles(unittest.TestCase):
    def test_default_live_profile_uses_10ms_skew_limit(self):
        for filename in ("pi_stream640_live.yaml", "pi_stream640_live30.yaml"):
            with self.subTest(filename=filename):
                cfg = load_config(CONFIGS / filename)
                self.assertEqual((cfg.camera.fps, cfg.camera.max_skew_ms), (30, 10))

    def test_default_profiles_use_the_optical_frame(self):
        for filename in ("default.yaml", "pi_stream640_live.yaml"):
            with self.subTest(filename=filename):
                cfg = load_config(CONFIGS / filename)
                self.assertEqual(cfg.pointcloud.frame_id, "camera_left_optical")

    def test_only_nominal_fps_and_controller_bounds_differ(self):
        for fps, filename in PROFILES:
            with self.subTest(fps=fps):
                cfg = load_config(CONFIGS / filename)
                nominal = round(1_000_000 / fps)
                expected = load_config(BASE, {"camera.fps": fps, "sync.min_frame_us": nominal - 2000,
                                              "sync.max_frame_us": nominal + 2000})
                self.assertEqual(config_to_dict(cfg), config_to_dict(expected))
                self.assertEqual((cfg.camera.width, cfg.camera.height, cfg.camera.buffer_count), (1640, 1232, 3))
                self.assertEqual((cfg.stream.width, cfg.stream.height, cfg.stream.jpeg_quality), (640, 480, 90))
                self.assertEqual((cfg.camera.max_skew_ms, cfg.sync.max_step_us), (1000, 300))

    def test_zero_error_and_both_corrections_survive_backend_clamp(self):
        for fps, filename in PROFILES:
            with self.subTest(fps=fps):
                cfg = load_config(CONFIGS / filename)
                nominal = round(1_000_000 / fps)
                expected = [nominal - 300, nominal, nominal + 300]
                requested, applied = requested_and_applied(cfg)
                self.assertEqual(requested, expected)
                self.assertEqual(applied, [(p, p) for p in expected])
                for lo, _ in applied:
                    self.assertAlmostEqual(1_000_000 / lo, fps, delta=0.11)  # command Hz, not delivered Hz

    def test_default_sync_window_covers_15fps(self):
        cfg = load_config(BASE)
        nominal = round(1_000_000 / cfg.camera.fps)
        self.assertGreaterEqual(cfg.sync.max_frame_us, nominal)
        requested, _ = requested_and_applied(cfg)
        self.assertTrue(all(abs(p - nominal) <= 300 for p in requested), requested)

    def test_old_30hz_window_at_15hz_explains_two_clamps(self):
        # Reproduce the old settings explicitly, without prescribing that future defaults keep the bug.
        cfg = load_config(BASE, {"camera.fps": 15, "sync.min_frame_us": 30_000, "sync.max_frame_us": 40_000})
        requested, applied = requested_and_applied(cfg)
        self.assertEqual(requested, [40_000] * 3)
        self.assertEqual(applied, [(53_333, 53_333)] * 3)


if __name__ == "__main__":
    unittest.main()
