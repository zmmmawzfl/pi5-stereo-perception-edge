"""Focus tests for capture backend audit fixes (no real cameras)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from pi.capture.factory import build_backend
from pi.capture.picamera2_backend import FrameSkewError, Picamera2Backend, _Frame
from pi.capture.synthetic_backend import ReplayBackend, SyntheticBackend
from shared.config import load_config


class FakeCam:
    def __init__(self):
        self.stopped = False
        self.closed = False
        self.controls = []

    def stop(self): self.stopped = True
    def close(self): self.closed = True
    def set_controls(self, c): self.controls.append(c)


class DummyThread:
    def __init__(self, stay_alive=False):
        self.alive = True
        self.stay_alive = stay_alive
    def is_alive(self): return self.alive
    def join(self, timeout=None):
        if not self.stay_alive:
            self.alive = False


class TestPicamera2Fixes(unittest.TestCase):
    def test_invalid_parameters(self):
        bad = [
            dict(fps=0), dict(fps=-1), dict(fps=float("nan")),
            dict(width=0), dict(height=-1),
            dict(left_index=1, right_index=1),
            dict(awb_gains=(1.2,)), dict(awb_gains=(1.2, 0.0)),
            dict(max_skew_ms=0), dict(max_skew_ms=float("inf")),
            dict(scaler_crop=(0, 0, 0, 480)), dict(scaler_crop=(-1, 0, 10, 10)),
            dict(scaler_crop=(0, 0, 641, 100)),
            dict(retries=0), dict(warmup_frames=-1),
        ]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                base = dict(width=640, height=480, fps=30)
                base.update(kw)
                Picamera2Backend(**base)

    def _backend(self, **kw):
        b = Picamera2Backend(width=2, height=2, fps=15, warmup_frames=0, **kw)
        b._left, b._right, b._started = FakeCam(), FakeCam(), True
        self.addCleanup(b.close)
        return b

    def _pair(self, skew_ms=20.0):
        img = np.zeros((2, 2, 3), np.uint8)
        return _Frame(img, 0), _Frame(img, int(skew_ms * 1e6))

    def test_strict_false_returns_bad_pair_strict_raises(self):
        b = self._backend(max_skew_ms=10, retries=2)
        l, r = self._pair(20.0)
        with mock.patch.object(b, "_next_pair", return_value=b._make_pair(l, r)):
            pair = b.read(strict=False)
        self.assertFalse(pair.skew_ok)
        self.assertEqual(pair.seq, 0)
        l2, r2 = self._pair(20.0)
        with mock.patch.object(b, "_next_pair", return_value=b._make_pair(l2, r2)) as nxt:
            with self.assertRaises(FrameSkewError) as ctx:
                b.read(strict=True)
        self.assertEqual(nxt.call_count, 2)
        self.assertIn("超过上限", str(ctx.exception))
        self.assertEqual(b._seq, 1)

    def test_timeout_messages_are_explicit(self):
        b = self._backend(max_skew_ms=10, retries=3)
        with mock.patch.object(b, "_next_pair", return_value=None) as nxt:
            with self.assertRaises(FrameSkewError) as ctx:
                b.read(strict=False)
        self.assertEqual(nxt.call_count, 1)
        self.assertIn("未拿到", str(ctx.exception))
        self.assertNotIn("nan", str(ctx.exception))
        with mock.patch.object(b, "_next_pair", return_value=None) as nxt:
            with self.assertRaises(FrameSkewError) as ctx2:
                b.read(strict=True)
        self.assertEqual(nxt.call_count, 3)
        self.assertNotIn("nan", str(ctx2.exception))

    def test_stop_is_checked_before_waiting(self):
        b = self._backend()
        b._stop.set()
        t0 = time.monotonic()
        self.assertIsNone(b._next_pair())
        self.assertLess(time.monotonic() - t0, 0.2)
        with self.assertRaises(FrameSkewError) as ctx:
            b.read(strict=True)
        self.assertIn("停止", str(ctx.exception))

    def test_close_wakes_next_pair_and_does_not_block(self):
        b = self._backend()
        result = {}
        def worker():
            try:
                result["pair"] = b._next_pair()
            except BaseException as exc:
                result["err"] = exc
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        time.sleep(0.15)
        t0 = time.monotonic()
        b.close()
        elapsed = time.monotonic() - t0
        t.join(timeout=2.0)
        self.assertFalse(t.is_alive())
        self.assertLess(elapsed, 1.5)
        self.assertIsNone(result.get("pair"))
        self.assertNotIn("err", result)

    def test_close_keeps_alive_thread_reference(self):
        b = Picamera2Backend(width=2, height=2, fps=15, warmup_frames=0)
        d = DummyThread(stay_alive=True)
        b._threads = [d]
        b._started = True
        b.close()
        self.assertIn(d, b._threads)
        self.assertFalse(b._started)
        d.alive = False  # cleanup

    def test_start_is_idempotent_and_restartable(self):
        b = Picamera2Backend(width=2, height=2, fps=15, warmup_frames=0)
        cams = []
        def fake_open(P, index, side):
            c = FakeCam(); cams.append(c); return c
        def fake_threads():
            b._threads.append(DummyThread())
        fake_picamera2 = SimpleNamespace(Picamera2=lambda index: None)
        with mock.patch.dict(sys.modules, {"picamera2": fake_picamera2}), \
             mock.patch.object(b, "_open", side_effect=fake_open), \
             mock.patch.object(b, "_start_threads", side_effect=fake_threads):
            b.start()
            self.assertEqual(len(cams), 2)
            b.start()  # 已运行：幂等
            self.assertEqual(len(cams), 2)
            b.close()
            self.assertFalse(b._started)
            b.start()  # close 后可重启
            self.assertEqual(len(cams), 4)
            b.close()

    def test_capture_loop_error_sets_stop_and_read_raises(self):
        b = self._backend()
        cam = mock.Mock()
        cam.capture_request.side_effect = RuntimeError("boom")
        b._capture_loop("left", cam)
        self.assertTrue(b._stop.is_set())
        self.assertIsInstance(b._capture_error, RuntimeError)
        with self.assertRaises(FrameSkewError) as ctx:
            b._next_pair()
        self.assertIn("采集线程异常", str(ctx.exception))


class TestSyntheticReplayFixes(unittest.TestCase):
    def test_synthetic_validation(self):
        for kw in (dict(fps=0), dict(width=0), dict(master_period_us=0),
                   dict(slave_period_us=-1), dict(jitter_us=-1), dict(max_skew_ms=0)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                base = dict(width=16, height=12, fps=30, realtime=False)
                base.update(kw)
                SyntheticBackend(**base)

    def test_synthetic_skew_and_strict(self):
        b = SyntheticBackend(width=16, height=12, fps=100, master_period_us=10_000,
                             slave_period_us=10_000, jitter_us=0.0, initial_offset_ms=20.0,
                             realtime=False, max_skew_ms=10.0)
        p = b.read(strict=False)
        self.assertFalse(p.skew_ok)
        self.assertAlmostEqual(abs(p.ts_diff_ns) / 1e6, 20.0, places=3)
        with self.assertRaises(FrameSkewError):
            b.read(strict=True)
        # 默认 max_skew_ms=None 保持原行为（skew_ok=True）
        b2 = SyntheticBackend(width=16, height=12, fps=100, realtime=False)
        self.assertTrue(b2.read().skew_ok)

    def _make_replay(self, root: Path, diffs_ms=(20.0, 20.0)):
        frames = root / "frames"
        frames.mkdir(parents=True)
        lines = []
        img = np.zeros((12, 16, 3), np.uint8)
        for i, d in enumerate(diffs_ms):
            cv2.imwrite(str(frames / f"{i:06d}_left.png"), img)
            cv2.imwrite(str(frames / f"{i:06d}_right.png"), img)
            lines.append(json.dumps({
                "pair_id": i, "seq": i,
                "ts_left_ns": 1_000_000_000 + i * 100_000_000,
                "ts_right_ns": 1_000_000_000 + i * 100_000_000 + int(d * 1e6),
                "left": f"frames/{i:06d}_left.png",
                "right": f"frames/{i:06d}_right.png",
            }))
        (root / "pairs.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_replay_width_initial_seq_skew_strict(self):
        with tempfile.TemporaryDirectory() as d:
            self._make_replay(Path(d))
            rb = ReplayBackend(d, max_skew_ms=10.0)
            self.assertEqual((rb.width, rb.height), (0, 0))
            rb.start()
            self.assertEqual((rb.width, rb.height), (16, 12))
            p0 = rb.read(strict=False)
            self.assertFalse(p0.skew_ok)
            self.assertEqual(p0.seq, 0)
            p1 = rb.read(strict=False)
            self.assertEqual(p1.seq, 1)
            with self.assertRaises(StopIteration):
                rb.read(strict=False)
            rb2 = ReplayBackend(d, max_skew_ms=10.0)
            with self.assertRaises(FrameSkewError):
                rb2.read(strict=True)
            rb3 = ReplayBackend(d)
            p = rb3.read()
            self.assertTrue(p.skew_ok)
            self.assertEqual(p.seq, 0)

    def test_replay_loop_and_empty(self):
        with tempfile.TemporaryDirectory() as d:
            self._make_replay(Path(d), diffs_ms=(0.0,))
            rb = ReplayBackend(d, loop=True)
            self.assertEqual(rb.read().seq, 0)
            self.assertEqual(rb.read().seq, 1)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "frames").mkdir()
            (Path(d) / "pairs.jsonl").write_text("", encoding="utf-8")
            rb = ReplayBackend(d)
            rb.start()
            self.assertEqual((rb.width, rb.height), (0, 0))
            with self.assertRaises(StopIteration):
                rb.read(strict=False)

    def test_factory_scene_validation_and_max_skew(self):
        cfg = load_config(None, {"camera.backend": "synthetic", "camera.width": 32,
                                 "camera.height": 24, "camera.fps": 100,
                                 "camera.max_skew_ms": 5.0, "scene.jitter_us": 0.0})
        b = build_backend(cfg)
        self.assertIsInstance(b, SyntheticBackend)
        self.assertEqual(b.max_skew_ms, 5.0)
        self.assertFalse(b.read(strict=False).skew_ok)  # 默认初始偏移 6ms > 5ms
        b.close()
        bad = load_config(None, {"camera.backend": "synthetic", "scene.bogus": 1})
        with self.assertRaises(ValueError):
            build_backend(bad)
        bad2 = load_config(None, {"camera.backend": "synthetic", "scene.scene": {"x": 1}})
        with self.assertRaises(ValueError):
            build_backend(bad2)


if __name__ == "__main__":
    unittest.main()
