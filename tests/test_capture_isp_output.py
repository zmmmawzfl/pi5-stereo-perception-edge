"""ISP 直出 640 的配置测试：不打开真实相机。"""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pi.capture.factory import build_backend
from pi.capture.picamera2_backend import Picamera2Backend
from shared.config import load_config


CONFIGS = Path(__file__).resolve().parents[1] / "configs"


def open_kwargs(isp_output, output_size=(640, 480)):
    backend = Picamera2Backend(
        width=1640,
        height=1232,
        fps=30,
        isp_output=isp_output,
        output_size=output_size,
    )
    cam = Mock()
    cam.create_video_configuration.side_effect = lambda **opts: opts
    cam.capture_metadata.return_value = {"SensorTimestamp": 1_000_000}
    fake = Mock(return_value=cam)
    with patch("pi.capture.picamera2_backend.time.sleep"):
        backend._open(fake, 0, "left")
    return cam.create_video_configuration.call_args.kwargs


class TestIspOutput(unittest.TestCase):
    def test_old_path_keeps_full_size_main(self):
        kwargs = open_kwargs(False)
        self.assertEqual(kwargs["main"]["size"], (1640, 1232))
        self.assertNotIn("sensor", kwargs)

    def test_isp_path_uses_sensor_1640_and_main_640(self):
        kwargs = open_kwargs(True)
        self.assertEqual(kwargs["main"]["size"], (640, 480))
        self.assertEqual(kwargs["sensor"]["output_size"], (1640, 1232))

    def test_output_cannot_exceed_sensor(self):
        with self.assertRaises(ValueError):
            Picamera2Backend(width=640, height=480, isp_output=True, output_size=(800, 480))

    def test_live_profile_enables_isp_output(self):
        cfg = load_config(CONFIGS / "pi_stream640_live.yaml")
        self.assertTrue(cfg.camera.isp_output)
        self.assertEqual((cfg.camera.width, cfg.camera.height), (1640, 1232))
        self.assertEqual((cfg.stream.width, cfg.stream.height), (640, 480))

    def test_factory_uses_stream_size_as_isp_output(self):
        cfg = load_config(CONFIGS / "pi_stream640_live.yaml")
        with patch("pi.capture.picamera2_backend.Picamera2Backend") as cls:
            build_backend(cfg)
        kwargs = cls.call_args.kwargs
        self.assertTrue(kwargs["isp_output"])
        self.assertEqual(kwargs["output_size"], (640, 480))


if __name__ == "__main__":
    unittest.main()
