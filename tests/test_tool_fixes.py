"""Focus tests for timestamp_baseline, imu_probe, and p_controller input bounds."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

from pi.capture.base import CapturedPair
from pi.imu.base import ImuError, ImuInfo, ImuSample
from pi.sync.p_controller import PhaseLockController, simulate_sync
from pi.tools import imu_probe, timestamp_baseline


def _pair(skew_ms, seq=0, skew_ok=True):
    img = np.zeros((2, 2, 3), np.uint8)
    return CapturedPair(left=img, right=img, ts_left_ns=0,
                        ts_right_ns=int(skew_ms * 1_000_000), seq=seq, skew_ok=skew_ok)


class FakeBackend:
    def __init__(self, pairs):
        self.pairs = list(pairs)
        self.closed = False
        self.periods = []

    def start(self): pass
    def close(self): self.closed = True
    def set_slave_frame_duration(self, period_us): self.periods.append(period_us)

    def read(self, strict=True):
        if not self.pairs:
            raise StopIteration()
        item = self.pairs.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class SyntheticBackend(FakeBackend):
    """同名类，让 auto 后端识别为 synthetic。"""


class TimestampBaselineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name) / "baseline.json"
        self.addCleanup(self._tmp.cleanup)

    def _run(self, backend, extra=(), backend_arg="auto"):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(timestamp_baseline, "build_backend", return_value=backend) as factory:
            with redirect_stdout(out), redirect_stderr(err):
                rc = timestamp_baseline.main(["--backend", backend_arg, "--out", str(self.out), *extra])
        return rc, out.getvalue(), err.getvalue(), factory

    def test_auto_backend_is_reported_as_actual(self):
        backend = SyntheticBackend([_pair(6.0, 0), _pair(7.0, 1)])
        rc, out, err, _ = self._run(backend, ["--frames", "2"])
        self.assertEqual(rc, 0, out + err)
        report = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(report["backend"], "synthetic")
        self.assertEqual(report["backend_requested"], "auto")
        self.assertEqual(report["frames"], 2)
        self.assertEqual(report["ts_diff_ms"]["median"], 6.5)
        self.assertIn("backend=synthetic", out)
        self.assertIn("不是真实相机", out)
        self.assertTrue(backend.closed)

    def test_frames_zero_and_bad_fps_rejected(self):
        for extra in (("--frames", "0"), ("--fps", "0")):
            with self.subTest(extra=extra):
                with patch.object(timestamp_baseline, "build_backend", side_effect=AssertionError("no")):
                    with redirect_stderr(io.StringIO()) as err:
                        rc = timestamp_baseline.main(["--out", str(self.out), *extra])
                self.assertEqual(rc, 2)
                self.assertIn("参数错误", err.getvalue())

    def test_no_pairs_returns_2_without_crash(self):
        backend = SyntheticBackend([])
        rc, out, err, _ = self._run(backend, ["--frames", "3"])
        self.assertEqual(rc, 2)
        self.assertIn("没有采到", err)
        self.assertTrue(backend.closed)

    def test_control_reports_steady_state_and_full_window(self):
        offsets = [6.0, 5.0, 4.0, 3.0, 2.0, 1.0, 0.5, 0.2]
        backend = SyntheticBackend([_pair(o, i) for i, o in enumerate(offsets)])
        rc, out, err, _ = self._run(
            backend, ["--frames", "8", "--with-control", "--kp", "0.05"])
        self.assertEqual(rc, 0, out + err)
        report = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertTrue(report["with_control"])
        self.assertEqual(report["ts_diff_ms"]["n"], 2)
        self.assertEqual(report["ts_diff_ms_all"]["n"], 8)
        self.assertEqual(report["steady_start_index"], 6)
        self.assertAlmostEqual(report["ts_diff_ms"]["median"], 0.35, places=6)
        self.assertAlmostEqual(report["ts_diff_ms_all"]["median"], 2.5, places=6)
        self.assertEqual(len(backend.periods), 8)
        self.assertIn("控制稳态", out)

    def test_control_bounds_follow_fps(self):
        backend = SyntheticBackend([_pair(0.0, 0), _pair(0.0, 1), _pair(0.0, 2)])
        rc, out, err, _ = self._run(
            backend, ["--frames", "3", "--fps", "15", "--with-control"])
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(backend.periods, [66667, 66667, 66667])
        # 误差很大时也只应钳到围绕标称周期的合理上下限，而不是默认的 40ms。
        backend2 = SyntheticBackend([_pair(100.0, 0)])
        rc2, out2, err2, _ = self._run(
            backend2, ["--frames", "1", "--fps", "15", "--with-control"])
        self.assertEqual(rc2, 0, out2 + err2)
        self.assertTrue(60000 <= backend2.periods[0] <= 80000)

    def test_bad_skew_pairs_counted_and_read_errors_skipped(self):
        from pi.capture.picamera2_backend import FrameSkewError
        backend = SyntheticBackend([
            FrameSkewError("timeout"),
            _pair(8.0, 0, skew_ok=False),
            _pair(2.0, 1, skew_ok=True),
        ])
        rc, out, err, _ = self._run(backend, ["--frames", "3"])
        self.assertEqual(rc, 0, out + err)
        report = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(report["read_errors"], 1)
        self.assertEqual(report["bad_pairs"], 1)
        self.assertEqual(report["frames"], 2)


class FakeImu:
    def __init__(self):
        self.started = False
        self.stopped = False
        self.calls = 0
        self.info_obj = ImuInfo(name="fake", who_am_i=0xE9, odr_hz=3200.0,
                                accel_range_g=32.0, gyro_range_dps=4000.0,
                                timestamp_source="test")
        self.backlog_events = 2
        self.overflow_events = 1

    def start(self): self.started = True
    def stop(self): self.stopped = True
    def info(self): return self.info_obj

    def read(self):
        self.calls += 1
        if self.calls > 2:
            raise ImuError("boom")
        return [ImuSample(timestamp_ns=1, accel_mps2=(0, 0, 0), gyro_rad_s=(0, 0, 0),
                          temperature_c=25.0, seq=self.calls, sensor_timestamp=0)]


class ImuProbeFixTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self._tmp.name) / "cfg.yaml"
        self.cfg.write_text("imu:\n  enabled: false\n", encoding="utf-8")
        self.addCleanup(self._tmp.cleanup)

    def _run(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = imu_probe.main(args)
        return rc, out.getvalue(), err.getvalue()

    def test_disabled_config_requires_explicit_backend(self):
        rc, out, err = self._run(["--config", str(self.cfg), "--seconds", "0.05"])
        self.assertEqual(rc, 2)
        self.assertIn("未启用", err)

    def test_synthetic_smoke_with_sample_cap(self):
        cfg = Path(self._tmp.name) / "cfg2.yaml"
        cfg.write_text("imu:\n  enabled: false\n", encoding="utf-8")
        rc, out, err = self._run(["--config", str(cfg), "--backend", "synthetic",
                                  "--seconds", "0.05", "--max-samples", "10", "--json"])
        self.assertEqual(rc, 0, out + err)
        summary = json.loads(out)
        self.assertEqual(summary["samples"], 10)
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["max_samples"], 10)
        self.assertIsNone(summary["fifo"])

    def test_invalid_params_rejected_before_build(self):
        bads = [["--seconds", "0"], ["--seconds", "nan"], ["--max-samples", "0"],
                ["--odr-hz", "1000"], ["--speed-hz", "0"], ["--spi-bus", "-1"]]
        for bad in bads:
            with self.subTest(bad=bad):
                with patch.object(imu_probe, "_build", side_effect=AssertionError("no")):
                    with redirect_stderr(io.StringIO()) as err:
                        rc = imu_probe.main(["--config", str(self.cfg), *bad])
                self.assertEqual(rc, 2)
                self.assertIn("参数错误", err.getvalue())

    def test_fifo_stats_and_read_error(self):
        fake = FakeImu()
        with patch.object(imu_probe, "_build", return_value=fake):
            rc, out, err = self._run(["--seconds", "0.2", "--json"])
        self.assertEqual(rc, 2)
        self.assertIn("boom", err)
        self.assertTrue(fake.stopped)

    def test_build_runtime_error_reported_without_traceback(self):
        with patch.object(imu_probe, "_build", side_effect=RuntimeError("spidev open failed")):
            rc, out, err = self._run(["--seconds", "0.05"])
        self.assertEqual(rc, 2)
        self.assertIn("spidev open failed", err)
        self.assertNotIn("Traceback", err)

    def test_fifo_stats_reported_on_success(self):
        fake = FakeImu()
        def reads():
            return [ImuSample(timestamp_ns=1, accel_mps2=(0, 0, 0), gyro_rad_s=(0, 0, 0),
                              temperature_c=25.0, seq=0, sensor_timestamp=0)]
        fake.read = reads
        with patch.object(imu_probe, "_build", return_value=fake):
            rc, out, err = self._run(["--seconds", "0.2", "--json"])
        self.assertEqual(rc, 0, out + err)
        summary = json.loads(out)
        self.assertEqual(summary["fifo"]["backlog_events"], 2)
        self.assertEqual(summary["fifo"]["overflow_events"], 1)
        self.assertTrue(fake.stopped)


class ControllerBoundsTest(unittest.TestCase):
    def test_invalid_controller_params(self):
        for kw in ({"kp": 0.0}, {"kp": 1.0}, {"kp": float("nan")},
                   {"min_frame_us": 0}, {"min_frame_us": -1},
                   {"min_frame_us": 40000, "max_frame_us": 40000},
                   {"max_step_us": 0}, {"max_step_us": -5},
                   {"base_period_us": 0}, {"base_period_us": float("inf")}):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    PhaseLockController(**kw)

    def test_invalid_simulation_params(self):
        for kw in ({"n_frames": 0}, {"jitter_us": -1},
                   {"settle_frac": 0.0}, {"settle_frac": 1.5},
                   {"control_from": -1}, {"master_period_us": 0},
                   {"slave_period_us": -1}, {"initial_offset_ms": float("nan")}):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    simulate_sync(**kw)

    def test_simulation_still_converges(self):
        res = simulate_sync(n_frames=120, control_from=20)
        self.assertLess(abs(res.stats["after"]["median"]), 1.0)


if __name__ == "__main__":
    unittest.main()
