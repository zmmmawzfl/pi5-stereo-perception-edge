"""libcamera SyncMode 同步模式：配置/工厂/采集控制项/服务接线测试（不打开真实相机）。"""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pi.capture.factory import build_backend
from pi.capture.picamera2_backend import Picamera2Backend
from pi.service import PiService
from shared.config import SyncConfig, load_config

CONFIGS = Path(__file__).resolve().parents[1] / "configs"


def open_kwargs(*, sync_mode="p_controller", sync_frames=100, side="left", index=0):
    backend = Picamera2Backend(
        width=1640, height=1232, fps=30, isp_output=True, output_size=(640, 480),
        sync_mode=sync_mode, sync_frames=sync_frames,
    )
    cam = Mock()
    cam.create_video_configuration.side_effect = lambda **opts: opts
    cam.capture_metadata.return_value = {"SensorTimestamp": 1_000_000}
    fake = Mock(return_value=cam)
    with patch("pi.capture.picamera2_backend.time.sleep"):
        backend._open(fake, index, side)
    return cam.create_video_configuration.call_args.kwargs["controls"]


class SyncConfigModeTest(unittest.TestCase):
    def test_defaults_and_live_profile(self):
        self.assertEqual(SyncConfig().mode, "p_controller")
        self.assertEqual(SyncConfig().sync_frames, 100)
        cfg = load_config(CONFIGS / "pi_stream640_live.yaml")
        self.assertEqual(cfg.sync.mode, "libcamera")
        self.assertEqual(cfg.sync.sync_frames, 100)

    def test_libcamera_mode_parses(self):
        cfg = SyncConfig(mode=" LibCamera ", sync_frames=250)
        self.assertEqual(cfg.mode, "libcamera")
        self.assertEqual(cfg.sync_frames, 250)

    def test_invalid_mode_or_frames_rejected(self):
        for kwargs in (dict(mode="ptp"), dict(mode=""),
                       dict(sync_frames=99), dict(sync_frames=100001),
                       dict(sync_frames=True), dict(sync_frames="100")):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SyncConfig(**kwargs)


class BackendSyncControlsTest(unittest.TestCase):
    def test_libcamera_mode_sets_server_and_client_controls(self):
        left = open_kwargs(sync_mode="libcamera", sync_frames=250, side="left", index=0)
        right = open_kwargs(sync_mode="libcamera", sync_frames=250, side="right", index=1)
        self.assertEqual(left["SyncMode"], 1)
        self.assertEqual(left["SyncFrames"], 250)
        self.assertEqual(right["SyncMode"], 2)
        self.assertEqual(right["SyncFrames"], 250)
        self.assertEqual(left["FrameDurationLimits"], (33333, 33333))

    def test_p_controller_leaves_libcamera_controls_untouched(self):
        controls = open_kwargs()
        self.assertNotIn("SyncMode", controls)
        self.assertNotIn("SyncFrames", controls)

    def test_backend_rejects_bad_sync_options(self):
        with self.assertRaises(ValueError):
            Picamera2Backend(sync_mode="ptp")
        with self.assertRaises(ValueError):
            Picamera2Backend(sync_mode="libcamera", sync_frames=99)

    def test_factory_passes_mode_from_config(self):
        base = load_config(CONFIGS / "pi_stream640_live.yaml")
        with patch("pi.capture.picamera2_backend.Picamera2Backend") as cls:
            build_backend(base)
            self.assertEqual(cls.call_args.kwargs["sync_mode"], "libcamera")
            self.assertEqual(cls.call_args.kwargs["sync_frames"], 100)
        cfg = load_config(CONFIGS / "pi_stream640_live.yaml",
                          {"sync.mode": "p_controller", "sync.sync_frames": 150})
        with patch("pi.capture.picamera2_backend.Picamera2Backend") as cls:
            build_backend(cfg)
            self.assertEqual(cls.call_args.kwargs["sync_mode"], "p_controller")
            self.assertEqual(cls.call_args.kwargs["sync_frames"], 150)


class ServiceSyncModeTest(unittest.TestCase):
    def _service(self, overrides):
        cfg = load_config(CONFIGS / "pi_stream640_live.yaml", overrides)
        with patch("pi.service.build_backend", return_value=Mock()), \
             patch("pi.service.build_publisher", return_value=Mock()):
            return PiService(cfg)

    def test_p_controller_uses_pid_loop(self):
        svc = self._service({"sync.mode": "p_controller"})
        self.assertIsNotNone(svc.ctl)
        self.assertTrue(svc._sync_active)

    def test_libcamera_mode_skips_pid_loop(self):
        svc = self._service({})
        self.assertIsNone(svc.ctl)
        self.assertTrue(svc._sync_active)

    def test_disabled_sync_has_no_loop(self):
        svc = self._service({"sync.enabled": False})
        self.assertIsNone(svc.ctl)
        self.assertFalse(svc._sync_active)

    def test_cli_sync_overrides_reach_config(self):
        seen = {}
        class FakeService:
            def __init__(self, cfg, record_root=None, replay_root=None):
                seen["cfg"] = cfg
            def run(self, max_frames=None, duration_s=None):
                return {"pairs": 0}
        from pi import service as service_mod
        with patch.object(service_mod, "PiService", FakeService), \
             patch.object(service_mod, "write_json"):
            rc = service_mod.main([
                "--config", str(CONFIGS / "pi_stream640_live.yaml"),
                "--sync-mode", "libcamera", "--sync-frames", "150",
                "--no-stream", "--duration", "0.01",
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(seen["cfg"].sync.mode, "libcamera")
        self.assertEqual(seen["cfg"].sync.sync_frames, 150)


if __name__ == "__main__":
    unittest.main()
