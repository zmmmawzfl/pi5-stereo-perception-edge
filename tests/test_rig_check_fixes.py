"""Focus tests for rig_check fixes: frames_used, skew, replay, board baseline."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from pi.capture.base import CapturedPair
from pi.tools import rig_check
from pi.tools.rig_check import _clear_win, board_baseline, main


def textured(seed=3, w=360, h=240):
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), 40, np.uint8)
    for _ in range(45):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        bw, bh = int(rng.integers(12, 48)), int(rng.integers(12, 48))
        color = tuple(int(c) for c in rng.integers(60, 255, 3))
        if rng.random() < 0.5:
            cv2.rectangle(img, (x, y), (x + bw, y + bh), color, -1)
        else:
            cv2.circle(img, (x, y), max(6, bw // 2), color, -1)
    return cv2.GaussianBlur(img, (3, 3), 0)


def stereo_pair(img, disps):
    h, w = img.shape[:2]
    out = np.empty_like(img)
    n = len(disps)
    for i, dx in enumerate(disps):
        y0, y1 = i * h // n, (i + 1) * h // n
        m = np.float32([[1, 0, dx], [0, 1, 0]])
        out[y0:y1] = cv2.warpAffine(img[y0:y1], m, (w, y1 - y0), borderMode=cv2.BORDER_REFLECT)
    return out


def board_img(cells_cols=10, cells_rows=7, square=40, margin=40):
    w = cells_cols * square + 2 * margin
    h = cells_rows * square + 2 * margin
    img = np.full((h, w, 3), 255, np.uint8)
    for r in range(cells_rows):
        for c in range(cells_cols):
            if (r + c) % 2 == 0:
                x0, y0 = margin + c * square, margin + r * square
                cv2.rectangle(img, (x0, y0), (x0 + square - 1, y0 + square - 1), (0, 0, 0), -1)
    return cv2.GaussianBlur(img, (3, 3), 0)


def pair_at(skew_ms, left, right, seq=0):
    return CapturedPair(left=left, right=right, ts_left_ns=0,
                        ts_right_ns=int(skew_ms * 1_000_000), seq=seq)


class FakeBackend:
    def __init__(self, pairs):
        self.pairs = list(pairs)
        self.closed = False
        self.calls = 0

    def start(self): pass
    def close(self): self.closed = True

    def read(self, strict=True):
        self.calls += 1
        if not self.pairs:
            raise StopIteration()
        item = self.pairs.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class RigCheckFixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = textured()
        cls.right = stereo_pair(cls.left, [-6, -12, -20])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = str(Path(self._tmp.name) / "out")
        self.addCleanup(self._tmp.cleanup)

    def _run(self, extra, backend, with_replay=False):
        args = ["--backend", "synthetic", "--out", self.out, "--board", "none"] + extra
        out, err = io.StringIO(), io.StringIO()
        if with_replay:
            args = ["--backend", "replay"] + [a for a in args if a not in ("--backend", "synthetic")]
        with patch.object(rig_check, "build_backend", return_value=backend) as factory:
            with redirect_stdout(out), redirect_stderr(err):
                rc = main(args)
        return rc, out.getvalue(), err.getvalue(), factory

    def _info(self):
        return json.loads((Path(self.out) / "rig_check.json").read_text(encoding="utf-8"))

    def test_frames_used_is_actual_not_requested(self):
        backend = FakeBackend([
            pair_at(5.0, self.left, self.right, 0),
            pair_at(2.0, self.left, self.right, 1),
            pair_at(4.0, self.left, self.right, 2),
        ])
        rc, out, err, _ = self._run(["--frames", "10", "--max-skew-ms", "3"], backend)
        self.assertEqual(rc, 0, out + err)
        info = self._info()
        self.assertEqual(info["frames_used"], 2)
        self.assertEqual(info["frames_requested"], 10)
        self.assertEqual(info["skew_ms"], 2.0)
        self.assertEqual(backend.calls, 2)
        self.assertTrue(backend.closed)

    def test_skew_above_max_fails_without_output(self):
        backend = FakeBackend([
            pair_at(5.0, self.left, self.right, 0),
            pair_at(6.0, self.left, self.right, 1),
        ])
        rc, out, err, _ = self._run(["--frames", "2", "--max-skew-ms", "1"], backend)
        self.assertEqual(rc, 2)
        self.assertIn("超过", err)
        self.assertIn("--ignore-skew", err)
        self.assertFalse((Path(self.out) / "rig_check.json").exists())
        self.assertEqual(backend.calls, 2)
        self.assertTrue(backend.closed)

    def test_ignore_skew_picks_min_skew_not_last(self):
        backend = FakeBackend([
            pair_at(9.0, self.left, self.right, 0),
            pair_at(2.0, self.left, self.right, 1),
            pair_at(5.0, self.left, self.right, 2),
        ])
        rc, out, err, _ = self._run(
            ["--frames", "3", "--max-skew-ms", "1", "--ignore-skew"], backend)
        self.assertEqual(rc, 0, out + err)
        info = self._info()
        self.assertEqual(info["frames_used"], 3)
        self.assertEqual(info["skew_ms"], 2.0)
        self.assertTrue(info["ignore_skew"])
        self.assertEqual(backend.calls, 3)

    def test_cv_error_reported_without_traceback(self):
        backend = FakeBackend([cv2.error("decode boom")])
        rc, out, err, _ = self._run(["--frames", "1"], backend)
        self.assertEqual(rc, 2)
        self.assertIn("采集失败", err)
        self.assertNotIn("Traceback", err)
        self.assertTrue(backend.closed)

    def test_replay_dir_is_passed_to_factory(self):
        backend = FakeBackend([pair_at(0.5, self.left, self.right, 0)])
        replay_dir = str(Path(self._tmp.name) / "rec")
        rc, out, err, factory = self._run(
            ["--frames", "1", "--max-skew-ms", "1", "--replay-dir", replay_dir],
            backend, with_replay=True)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(factory.call_args.kwargs.get("replay_root"), replay_dir)

    def test_replay_without_dir_is_rejected(self):
        backend = FakeBackend([])
        with patch.object(rig_check, "build_backend", side_effect=AssertionError("no backend")):
            with redirect_stderr(io.StringIO()) as err:
                rc = main(["--backend", "replay", "--out", self.out])
        self.assertEqual(rc, 2)
        self.assertIn("replay-dir", err.getvalue())

    def test_invalid_params_return_2(self):
        bads = [["--frames", "0"], ["--width", "0"], ["--height", "0"],
                ["--fps", "0"], ["--max-skew-ms", "0"], ["--max-features", "0"],
                ["--pixel-um", "0"], ["--square-mm", "0"],
                ["--nominal-baseline-mm", "0"], ["--board", "9"],
                ["--board", "9x1"], ["--out", ""]]
        for bad in bads:
            with self.subTest(bad=bad):
                with patch.object(rig_check, "build_backend", side_effect=AssertionError("no backend")):
                    with redirect_stderr(io.StringIO()) as err:
                        rc = main(["--out", self.out] + bad)
                self.assertEqual(rc, 2)
                self.assertIn("参数错误", err.getvalue())

    def test_clear_win_handles_zero_residual(self):
        self.assertFalse(_clear_win({"resid": 0.0}, {"resid": 0.0}))
        self.assertTrue(_clear_win({"resid": 0.0}, {"resid": 0.2}))
        self.assertTrue(_clear_win({"resid": 0.0}, None))
        self.assertTrue(_clear_win({"resid": 0.1}, {"resid": 0.4}))
        self.assertFalse(_clear_win({"resid": 0.1}, {"resid": 0.2}))


class BoardBaselineFixTest(unittest.TestCase):
    def test_vertical_offset_not_counted_with_x_axis(self):
        left = board_img()
        right = np.roll(np.roll(left, 16, axis=1), 30, axis=0)
        # 60 px 方格？square=30mm，40px/格 -> 8 格=320px，d=16 -> B=16*8*30/320=12mm
        info = board_baseline(left, right, (9, 6), 30.0, nominal_mm=80.0, axis="x")
        self.assertTrue(info["found"], info)
        self.assertEqual(info["disparity_axis"], "x")
        self.assertEqual(info["long_cells"], 8)
        self.assertAlmostEqual(info["board_long_px"], 320.0, delta=3.0)
        self.assertAlmostEqual(info["disparity_px"], 16.0, delta=1.0)
        self.assertAlmostEqual(info["baseline_mm"], 12.0, delta=0.8)

    def test_pattern_generalization_7x5_uses_six_cells(self):
        left = board_img(cells_cols=8, cells_rows=6, square=40, margin=40)
        right = np.roll(left, 21, axis=1)
        info = board_baseline(left, right, (7, 5), 40.0, nominal_mm=21.0)
        self.assertTrue(info["found"], info)
        self.assertEqual(info["long_cells"], 6)
        self.assertAlmostEqual(info["board_long_px"], 240.0, delta=3.0)
        self.assertAlmostEqual(info["baseline_mm"], 21.0, delta=0.8)

    def test_invalid_board_inputs_rejected(self):
        flat = np.full((240, 320, 3), 128, np.uint8)
        self.assertFalse(board_baseline(flat, flat, (1, 6), 30.0)["found"])
        self.assertFalse(board_baseline(flat, flat, (9, 6), 0.0)["found"])
        self.assertFalse(board_baseline(flat, flat, (9, 6), 30.0, axis="z")["found"])


if __name__ == "__main__":
    unittest.main()
