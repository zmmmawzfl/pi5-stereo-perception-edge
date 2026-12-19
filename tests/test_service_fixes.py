"""Focus tests for PiService audit fixes: StopIteration, FrameSkewError bounds, signals."""
from __future__ import annotations

import io
import os
import signal
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

from pi import service
from pi.capture.base import CapturedPair
from pi.capture.picamera2_backend import FrameSkewError
from pi.service import PiService
from shared.config import load_config


def make_pair(seq=0, skew_ok=True):
    img = np.zeros((2, 2, 3), np.uint8)
    return CapturedPair(left=img, right=img, ts_left_ns=1_000_000_000,
                        ts_right_ns=1_000_000_000, seq=seq, skew_ok=skew_ok)


class ScriptBackend:
    width, height, fps = 640, 480, 30

    def __init__(self, script=(), repeat_error=False, repeat_bad=False):
        self.script = list(script)
        self.repeat_error = repeat_error
        self.repeat_bad = repeat_bad
        self.calls = 0
        self.closed = False
        self.started = False

    def start(self): self.started = True
    def close(self): self.closed = True
    def set_slave_frame_duration(self, period_us): pass

    def read(self, strict=True):
        self.calls += 1
        if self.repeat_error:
            raise FrameSkewError("camera broken")
        if self.repeat_bad:
            return make_pair(self.calls - 1, skew_ok=False)
        if not self.script:
            return None
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            return item()
        return item


class FakeStats:
    def as_dict(self): return {}


class FakePublisher:
    def __init__(self):
        self.stats = FakeStats()
        self.closed = False
        self.n = 0

    def publish(self, pair): self.n += 1
    def close(self): self.closed = True


class ServiceFixTest(unittest.TestCase):
    def _service(self, backend, sync=False):
        cfg = load_config(None, {"sync.enabled": sync, "camera.fps": 30})
        pub = FakePublisher()
        patcher = patch("pi.service.build_backend", return_value=backend)
        patcher2 = patch("pi.service.build_publisher", return_value=pub)
        patcher.start(); patcher2.start()
        self.addCleanup(patcher.stop); self.addCleanup(patcher2.stop)
        return PiService(cfg), pub

    def test_stop_iteration_is_normal_end(self):
        backend = ScriptBackend([make_pair(0), StopIteration(), make_pair(1)])
        svc, pub = self._service(backend)
        with redirect_stdout(io.StringIO()):
            report = svc.run(max_frames=5)
        self.assertEqual(report["pairs"], 1)
        self.assertTrue(backend.closed)
        self.assertTrue(pub.closed)

    def test_frames_and_duration_zero_do_nothing(self):
        for kw in (dict(max_frames=0), dict(duration_s=0.0)):
            with self.subTest(kw=kw):
                backend = ScriptBackend([make_pair(0)])
                svc, pub = self._service(backend)
                with redirect_stdout(io.StringIO()):
                    report = svc.run(**kw)
                self.assertEqual(report["pairs"], 0)
                self.assertEqual(backend.calls, 0)
                self.assertTrue(backend.closed)
                self.assertTrue(pub.closed)

    def test_persistent_skew_respects_max_frames(self):
        backend = ScriptBackend(repeat_error=True)
        svc, pub = self._service(backend)
        t0 = time.monotonic()
        with redirect_stdout(io.StringIO()):
            report = svc.run(max_frames=3)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(backend.calls, 3)
        self.assertEqual(report["pairs"], 0)
        self.assertTrue(backend.closed)
        self.assertTrue(pub.closed)

    def test_persistent_skew_respects_duration(self):
        backend = ScriptBackend(repeat_error=True)
        svc, pub = self._service(backend)
        t0 = time.monotonic()
        with redirect_stdout(io.StringIO()):
            report = svc.run(duration_s=0.15)
        elapsed = time.monotonic() - t0
        self.assertGreaterEqual(elapsed, 0.14)
        self.assertLess(elapsed, 1.5)
        self.assertGreaterEqual(backend.calls, 2)
        self.assertEqual(report["pairs"], 0)
        self.assertTrue(backend.closed)

    def test_transient_skew_recovers(self):
        backend = ScriptBackend([FrameSkewError("glitch"), make_pair(0), None])
        svc, pub = self._service(backend)
        with redirect_stdout(io.StringIO()):
            report = svc.run(max_frames=1)
        self.assertEqual(report["pairs"], 1)
        self.assertEqual(backend.calls, 2)

    def test_bad_skew_pair_dropped_not_published(self):
        backend = ScriptBackend([make_pair(0, skew_ok=False), None])
        svc, pub = self._service(backend)
        with redirect_stdout(io.StringIO()):
            report = svc.run(max_frames=5)
        self.assertEqual(report["dropped"], 1)
        self.assertEqual(report["pairs"], 0)
        self.assertEqual(pub.n, 0)

    def test_persistent_bad_pairs_respects_max_frames(self):
        backend = ScriptBackend(repeat_bad=True)
        svc, pub = self._service(backend)
        t0 = time.monotonic()
        with redirect_stdout(io.StringIO()) as out:
            report = svc.run(max_frames=2)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(backend.calls, 3)
        self.assertEqual(report["pairs"], 0)
        self.assertEqual(report["dropped"], 3)
        self.assertEqual(pub.n, 0)
        self.assertTrue(backend.closed)
        self.assertTrue(pub.closed)
        self.assertIn("坏对", out.getvalue())

    def test_persistent_bad_pairs_with_sync_budget_is_larger(self):
        backend = ScriptBackend(repeat_bad=True)
        svc, pub = self._service(backend, sync=True)
        t0 = time.monotonic()
        with redirect_stdout(io.StringIO()) as out:
            report = svc.run(max_frames=2)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(backend.calls, 100)
        self.assertEqual(report["pairs"], 0)
        self.assertEqual(report["dropped"], 100)
        self.assertEqual(pub.n, 0)
        self.assertTrue(backend.closed)
        self.assertIn("坏对", out.getvalue())

    def test_persistent_bad_pairs_respects_duration(self):
        backend = ScriptBackend(repeat_bad=True)
        svc, pub = self._service(backend)
        t0 = time.monotonic()
        with redirect_stdout(io.StringIO()):
            report = svc.run(duration_s=0.15)
        elapsed = time.monotonic() - t0
        self.assertGreaterEqual(elapsed, 0.14)
        self.assertLess(elapsed, 1.5)
        self.assertGreaterEqual(report["dropped"], 1)
        self.assertEqual(report["pairs"], 0)
        self.assertTrue(backend.closed)

    def test_bad_pair_streak_resets_after_good_pair(self):
        script = [make_pair(i, skew_ok=False) for i in range(40)] + [make_pair(40)]
        backend = ScriptBackend(script)
        svc, pub = self._service(backend, sync=True)
        with redirect_stdout(io.StringIO()):
            report = svc.run(max_frames=1)
        self.assertEqual(report["dropped"], 40)
        self.assertEqual(report["pairs"], 1)
        self.assertEqual(pub.n, 1)

    def test_sigterm_stops_and_finally_runs(self):
        if threading.current_thread() is not threading.main_thread():
            self.skipTest("signals need main thread")
        counter = {"n": 0}
        def next_pair():
            time.sleep(0.005)
            counter["n"] += 1
            return make_pair(counter["n"])
        backend = ScriptBackend([next_pair] * 100000)
        svc, pub = self._service(backend)
        prev = signal.getsignal(signal.SIGTERM)
        timer = threading.Timer(0.15, lambda: os.kill(os.getpid(), signal.SIGTERM))
        timer.daemon = True
        timer.start()
        try:
            t0 = time.monotonic()
            with redirect_stdout(io.StringIO()):
                report = svc.run()
            elapsed = time.monotonic() - t0
        finally:
            timer.cancel()
        self.assertLess(elapsed, 2.0)
        self.assertGreaterEqual(report["pairs"], 1)
        self.assertTrue(backend.closed)
        self.assertTrue(pub.closed)
        self.assertEqual(signal.getsignal(signal.SIGTERM), prev)

    def test_on_signal_sets_stop(self):
        svc, _ = self._service(ScriptBackend())
        with redirect_stdout(io.StringIO()):
            svc._on_signal(signal.SIGINT, None)
        self.assertTrue(svc._stop)


class ServiceCliFixTest(unittest.TestCase):
    def _run_cli(self, *args):
        with patch.object(service, "PiService") as cls, redirect_stdout(io.StringIO()):
            svc = cls.return_value
            svc.run.return_value = {}
            rc = service.main(list(args))
            return rc, cls

    def test_bad_awb_frames_duration_rejected(self):
        for bad in (("--awb-gains", "1.2"), ("--awb-gains", "1.2,0"),
                    ("--awb-gains", "a,b"), ("--frames", "0"),
                    ("--duration", "0"), ("--duration", "-1")):
            with self.subTest(bad=bad), redirect_stderr(io.StringIO()) as err:
                with patch.object(service, "PiService") as cls:
                    with self.assertRaises(SystemExit) as exc:
                        service.main(list(bad))
                    cls.assert_not_called()
            self.assertEqual(exc.exception.code, 2)

    def test_valid_awb_passed_to_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "cfg.yaml"
            cfg.write_text("stream: {encoding: jpeg}\n", encoding="utf-8")
            rc, cls = self._run_cli("--config", str(cfg), "--awb-gains", "1.2,2.0", "--frames", "1")
            self.assertEqual(rc, 0)
            cfg_arg = cls.call_args.args[0]
            self.assertEqual(cfg_arg.camera.awb_gains, [1.2, 2.0])


if __name__ == "__main__":
    unittest.main()
