"""Only exercise CLI/config resolution; never open a camera or start the publisher."""
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pi import service


class TestServiceJpegQuality(unittest.TestCase):
    def run_cli(self, *args):
        with patch.object(service, "PiService") as svc, redirect_stdout(io.StringIO()):
            self.assertEqual(service.main(list(args)), 0)
            return svc.call_args.args[0]

    def assert_cli_error(self, *args):
        stderr = io.StringIO()
        with patch.object(service, "PiService") as svc, redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as exc:
                service.main(list(args))
            svc.assert_not_called()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("--jpeg-quality", stderr.getvalue())

    def test_override_keeps_production_yaml_and_resize(self):
        profile = Path(__file__).resolve().parents[1] / "configs/pi_stream640.yaml"
        original = profile.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "stream.yaml"
            copy.write_bytes(original)
            for quality in (1, 95, 100, None):
                with self.subTest(quality=quality):
                    flags = [] if quality is None else ["--jpeg-quality", str(quality)]
                    cfg = self.run_cli("--config", str(copy), *flags)
                    self.assertEqual(cfg.stream.jpeg_quality, quality if flags else 90)
                    self.assertEqual(cfg.stream.encoding, "jpeg")
                    self.assertEqual((cfg.camera.width, cfg.camera.height), (1640, 1232))
                    self.assertEqual((cfg.stream.width, cfg.stream.height), (640, 480))
            self.assertEqual(copy.read_bytes(), original)

    def test_effective_encoding_not_just_cli_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "raw.yaml"
            cfg_file.write_text("stream: {encoding: raw_bgr8, jpeg_quality: 83}\n", encoding="utf-8")
            cfg_args = ("--config", str(cfg_file))
            self.assert_cli_error(*cfg_args, "--jpeg-quality", "95")
            self.assert_cli_error("--encoding", "raw_bgr8", "--jpeg-quality", "95")
            self.assertEqual(self.run_cli(*cfg_args).stream.encoding, "raw_bgr8")
            self.assertEqual(self.run_cli(*cfg_args, "--encoding", "jpeg").stream.jpeg_quality, 83)
            self.assertEqual(self.run_cli(*cfg_args, "--encoding", "jpeg", "--jpeg-quality", "95").stream.jpeg_quality, 95)

    def test_reject_invalid_quality_before_service_construction(self):
        for bad in ("0", "101", "2.5", "no"):
            with self.subTest(bad=bad):
                self.assert_cli_error("--jpeg-quality", bad)


if __name__ == "__main__":
    unittest.main()
