"""Focus tests for Edge shared/config.py validation fixes."""
from __future__ import annotations

import unittest
from pathlib import Path

from shared.config import (
    AppConfig,
    CalibConfig,
    CameraConfig,
    MotionConfig,
    ObjectConfig,
    ProofConfig,
    SgbmConfig,
    StreamConfig,
    SyncConfig,
    TemporalConfig,
    _construct,
    _deep_update,
    load_config,
)

ROOT = Path(__file__).resolve().parents[1]


class CameraConfigFixTest(unittest.TestCase):
    def test_invalid_camera_values(self):
        bads = [
            {"camera.width": 0}, {"camera.width": -1}, {"camera.height": 0},
            {"camera.fps": 0}, {"camera.fps": -5}, {"camera.buffer_count": 0},
            {"camera.backend": "bogus"}, {"camera.max_skew_ms": 0},
            {"camera.max_skew_ms": -1}, {"camera.max_skew_ms": float("nan")},
            {"camera.awb_gains": [1.2]}, {"camera.awb_gains": [1.2, 0]},
            {"camera.awb_gains": [float("nan"), 1.0]},
            {"camera.left_index": -1}, {"camera.right_index": 0},
            {"camera.scaler_crop": [0, 0, 641, 480]},
            {"camera.scaler_crop": [0, 0, 640, 481]},
            {"camera.scaler_crop": [10, 10, 640, 470]},
            {"camera.exposure_time_us": 30000, "camera.analogue_gain": float("nan")},
        ]
        for overrides in bads:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    load_config(None, overrides)

    def test_valid_camera_overrides(self):
        cfg = load_config(None, {
            "camera.backend": "PICAMERA2",
            "camera.width": 1640, "camera.height": 1232,
            "camera.fps": 15, "camera.buffer_count": 4,
            "camera.max_skew_ms": 1000.0,
            "camera.awb_gains": [1.5, 2.0],
            "camera.left_index": 0, "camera.right_index": 1,
            "camera.scaler_crop": [10, 10, 630, 470],
        })
        cam = cfg.camera
        self.assertEqual(cam.backend, "picamera2")
        self.assertEqual((cam.width, cam.height, cam.fps, cam.buffer_count), (1640, 1232, 15, 4))
        self.assertEqual(cam.max_skew_ms, 1000.0)
        self.assertEqual(cam.awb_gains, [1.5, 2.0])
        self.assertEqual(cam.scaler_crop, [10, 10, 630, 470])


class SyncConfigFixTest(unittest.TestCase):
    def test_invalid_sync_values(self):
        bads = [
            {"sync.kp": 0.0}, {"sync.kp": 1.0}, {"sync.kp": float("nan")},
            {"sync.max_step_us": 0}, {"sync.max_step_us": -5},
            {"sync.min_frame_us": 0}, {"sync.min_frame_us": 40000, "sync.max_frame_us": 40000},
            {"sync.min_frame_us": 50000, "sync.max_frame_us": 40000},
            {"sync.target_offset_ns": "x"},
        ]
        for overrides in bads:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    load_config(None, overrides)

    def test_valid_sync_overrides(self):
        cfg = load_config(None, {"sync.min_frame_us": 31667, "sync.max_frame_us": 34667,
                                "sync.kp": 0.08, "sync.max_step_us": 250})
        self.assertEqual((cfg.sync.min_frame_us, cfg.sync.max_frame_us), (31667, 34667))
        self.assertEqual(cfg.sync.kp, 0.08)
        self.assertEqual(cfg.sync.max_step_us, 250)


class StreamConfigFixTest(unittest.TestCase):
    def test_invalid_stream_values(self):
        bads = [
            {"stream.transport": "http"},
            {"stream.transport": "zmq", "stream.endpoint": ""},
            {"stream.transport": "zmq", "stream.endpoint": None},
            {"stream.raw_max_pairs": -1},
            {"stream.h264_bitrate_kbps": 0},
            {"stream.h264_bitrate_kbps": -10},
        ]
        for overrides in bads:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    load_config(None, overrides)

    def test_valid_stream_values(self):
        cfg = load_config(None, {"stream.transport": "ZMQ", "stream.endpoint": "tcp://x:1",
                                "stream.raw_max_pairs": 5, "stream.h264_bitrate_kbps": 4000})
        self.assertEqual(cfg.stream.transport, "zmq")
        self.assertEqual(cfg.stream.raw_max_pairs, 5)
        cfg2 = load_config(None, {"stream.transport": "none", "stream.endpoint": ""})
        self.assertEqual(cfg2.stream.transport, "none")
        cfg3 = load_config(None, {"stream.transport": "file", "stream.endpoint": ""})
        self.assertEqual(cfg3.stream.transport, "file")


class CalibConfigFixTest(unittest.TestCase):
    def test_invalid_calib_values(self):
        bads = [{"calib.pattern_cols": 1}, {"calib.pattern_rows": 1},
                {"calib.square_mm": 0}, {"calib.square_mm": -1},
                {"calib.square_mm": float("nan")}, {"calib.min_views": 0},
                {"calib.calib_path": ""}]
        for overrides in bads:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    load_config(None, overrides)
        cfg = load_config(None, {"calib.pattern_cols": 7, "calib.pattern_rows": 5,
                                "calib.square_mm": 40.0, "calib.min_views": 3})
        self.assertEqual((cfg.calib.pattern_cols, cfg.calib.pattern_rows), (7, 5))
        self.assertEqual(cfg.calib.min_views, 3)


class SgbmConfigFixTest(unittest.TestCase):
    def test_invalid_sgbm_values(self):
        bads = [{"sgbm.min_disparity": -1}, {"sgbm.min_disparity": 96},
                {"sgbm.min_disparity": 128}, {"sgbm.min_disparity": "x"},
                {"sgbm.min_disparity": 16, "sgbm.scale": 0.5},
                {"sgbm.min_depth_m": float("nan")},
                {"sgbm.wls_lambda": float("inf")},
                {"sgbm.scale": float("nan")}]
        for overrides in bads:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    load_config(None, overrides)
        cfg = load_config(None, {"sgbm.min_disparity": 16, "sgbm.num_disparities": 96})
        self.assertEqual(cfg.sgbm.min_disparity, 16)


class ConstructAndMergeFixTest(unittest.TestCase):
    def test_construct_rejects_non_mapping(self):
        with self.assertRaises(ValueError):
            _construct(AppConfig, None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            _construct(AppConfig, {"camera": None})  # type: ignore[dict-item]
        with self.assertRaises(ValueError):
            load_config(None, {"camera": "oops"})

    def test_deep_update_rejects_intermediate_non_mapping(self):
        with self.assertRaises(ValueError):
            _deep_update({"camera": "oops"}, ["camera", "fps"], 30)
        with self.assertRaises(ValueError):
            load_config(None, {"camera": "oops", "camera.fps": 30})
        target: dict = {}
        _deep_update(target, ["camera", "fps"], 15)
        self.assertEqual(target, {"camera": {"fps": 15}})

    def test_override_order_does_not_hide_scalar_conflict(self):
        with self.assertRaises(ValueError) as cm:
            load_config(None, {"camera.fps": 30, "camera": "oops"})
        self.assertIn("camera", str(cm.exception))
        with self.assertRaises(ValueError):
            _deep_update({}, [], 1)

    def test_explicit_yaml_null_is_rejected_but_empty_and_comments_keep_defaults(self):
        def load_text(text):
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
                f.write(text)
                p = Path(f.name)
            try:
                return load_config(p)
            finally:
                p.unlink(missing_ok=True)

        for text in ("objects: null\n", "objects: []\n", "objects: 5\n",
                     "camera: 5\n", "[]\n", "null\n", "~\n", '"scalar"\n'):
            with self.subTest(text=text):
                with self.assertRaises(ValueError) as cm:
                    load_text(text)
                msg = str(cm.exception)
                self.assertTrue("映射" in msg or "顶层" in msg, msg)
        self.assertEqual(load_text("").camera.width, 640)
        self.assertEqual(load_text("# only comment\n").camera.width, 640)

    def test_malformed_yaml_and_json_raise_value_error(self):
        import tempfile
        for suffix, text in ((".yaml", "camera: [\n"), (".json", "{bad")):
            with self.subTest(suffix=suffix):
                with tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False) as f:
                    f.write(text)
                    p = Path(f.name)
                try:
                    with self.assertRaises(ValueError):
                        load_config(p)
                finally:
                    p.unlink(missing_ok=True)

    def test_all_shipped_configs_load(self):
        files = sorted((ROOT / "configs").glob("*.yaml"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(config=path.name):
                cfg = load_config(path)
                self.assertIsInstance(cfg, AppConfig)
                self.assertEqual(cfg.camera.backend,
                                 str(cfg.camera.backend).lower())


class BoolParsingFixTest(unittest.TestCase):
    def test_quoted_bool_strings_are_parsed_explicitly(self):
        self.assertFalse(load_config(None, {"temporal.enabled": "false"}).temporal.enabled)
        self.assertFalse(load_config(None, {"motion.enabled": "false"}).motion.enabled)
        self.assertTrue(load_config(None, {"temporal.enabled": "true"}).temporal.enabled)
        self.assertFalse(load_config(None, {"sgbm.subpixel": "0"}).sgbm.subpixel)
        self.assertFalse(load_config(None, {"camera.isp_output": "off"}).camera.isp_output)
        self.assertFalse(load_config(None, {"calib.clahe": "no"}).calib.clahe)
        self.assertFalse(load_config(None, {"proof.enabled": "false"}).proof.enabled)
        self.assertFalse(load_config(None, {"sync.enabled": "false"}).sync.enabled)
        self.assertFalse(load_config(None, {"objects.drop_unreliable": "false"}).objects.drop_unreliable)

    def test_direct_dataclass_bool_parsing(self):
        self.assertFalse(TemporalConfig(enabled="false").enabled)
        self.assertFalse(MotionConfig(enabled="off").enabled)
        self.assertFalse(CameraConfig(isp_output="0").isp_output)
        self.assertFalse(CalibConfig(clahe="no").clahe)
        self.assertFalse(ProofConfig(enabled="false").enabled)
        self.assertFalse(SyncConfig(enabled="false").enabled)
        self.assertFalse(SgbmConfig(fuse_texture_gate="false").fuse_texture_gate)
        self.assertFalse(SgbmConfig(subpixel="false").subpixel)
        self.assertFalse(ObjectConfig(snap_bottom="false").snap_bottom)

    def test_invalid_bool_string_rejected(self):
        with self.assertRaises(ValueError):
            load_config(None, {"temporal.enabled": "maybe"})
        with self.assertRaises(ValueError):
            TemporalConfig(enabled="maybe")
        with self.assertRaises(ValueError):
            ObjectConfig(drop_unreliable="maybe")


if __name__ == "__main__":
    unittest.main()
