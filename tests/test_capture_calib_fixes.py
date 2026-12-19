"""Focus tests for capture_calib resume/legacy/params fixes."""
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
from pi.tools import capture_calib
from pi.tools.capture_calib import detect, downscale, load_recorded, quad_of, refine_full, to_gray
from shared.recording import PairRecorder


def board_image(square=40, width=480, height=360):
    cols, rows = 9, 6
    mx = (width - (cols + 1) * square) // 2
    my = (height - (rows + 1) * square) // 2
    img = np.full((height, width, 3), 255, np.uint8)
    for r in range(rows + 1):
        for c in range(cols + 1):
            if (r + c) % 2 == 0:
                x0, y0 = mx + c * square, my + r * square
                cv2.rectangle(img, (x0, y0), (x0 + square - 1, y0 + square - 1), (0, 0, 0), -1)
    return img


def corners_of(img, scale=0.5):
    g = to_gray(img)
    cl = detect(downscale(g, scale), (9, 6))
    assert cl is not None
    return refine_full(g, cl, scale).reshape(-1, 2).astype(np.float32)


class FakeBackend:
    def __init__(self, frames, width=480, height=360):
        self.frames = list(frames)
        self.width = width
        self.height = height
        self.started = False
        self.closed = False
        self.reads = 0

    def start(self): self.started = True
    def close(self): self.closed = True
    def set_slave_frame_duration(self, period_us): pass

    def read(self):
        if not self.frames:
            raise StopIteration()
        self.reads += 1
        img = self.frames.pop(0)
        return CapturedPair(left=img, right=img, ts_left_ns=1_000, ts_right_ns=1_001_000, seq=0)


class CaptureCalibFixTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "rec"
        self.addCleanup(self._tmp.cleanup)

    def _old_recording(self, rows):
        """rows: list of (pair_id, seq, image_or_None). Creates valid index/frames."""
        rec = PairRecorder(self.root)
        for pair_id, seq, img in rows:
            if img is None:
                img = np.full((360, 480, 3), 255, np.uint8)
            rec.add(img, img, 1_000, 1_001_000, pair_id=pair_id, seq=seq)
        rec.close()

    def _run(self, args, backend):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(capture_calib, "build_backend", return_value=backend):
            with redirect_stdout(out), redirect_stderr(err):
                rc = capture_calib.main(args)
        return rc, out.getvalue(), err.getvalue()

    def test_load_recorded_aligns_rows_with_nulls(self):
        img0 = board_image()
        self._old_recording([(7, 7, img0), (9, 9, None)])
        pts = corners_of(img0)
        (self.root / "capture.json").write_text(
            json.dumps({"corners": [pts.tolist()], "quads": [quad_of(pts, (9, 6)).tolist()]}),
            encoding="utf-8")
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5)
        self.assertEqual(len(corners), 2)
        self.assertEqual(len(quads), 2)
        self.assertIsNotNone(corners[0])
        self.assertIsNone(corners[1])
        self.assertIsNone(quads[1])
        self.assertTrue(any("含全部角点" in n for n in notes))
        self.assertTrue(any("1 行缺帧" in n for n in notes))

    def test_legacy_quads_redetect_and_fallback_to_legacy(self):
        img0 = board_image()
        self._old_recording([(0, 0, img0), (1, 1, None)])
        q0 = quad_of(corners_of(img0), (9, 6))
        q1 = np.array([[100.0, 80.0], [400.0, 80.0], [400.0, 300.0], [100.0, 300.0]], np.float32)
        (self.root / "capture.json").write_text(
            json.dumps({"quads": [q0.tolist(), q1.tolist()]}), encoding="utf-8")
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5)
        self.assertEqual(len(corners), 2)
        self.assertIsNotNone(corners[0])
        self.assertIsNone(corners[1])
        np.testing.assert_allclose(quads[0], q0, atol=2.0)
        np.testing.assert_allclose(quads[1], q1, atol=0.1)
        self.assertTrue(any("重检" in n and "恢复 1" in n for n in notes))
        self.assertTrue(any("保留四角" in n for n in notes))

    def test_malformed_index_raises_value_error(self):
        (self.root / "frames").mkdir(parents=True)
        (self.root / "pairs.jsonl").write_text("not-json\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_recorded(str(self.root), (9, 6), 0.5)

    def test_invalid_cli_params_return_2_before_backend(self):
        bads = [["--pattern", "9"], ["--pattern", "9x1"], ["--scale", "0"],
                ["--scale", "1.5"], ["--min-cells", "0"], ["--min-cells", "10"],
                ["--min-fill", "1.5"], ["--min-move", "-1"], ["--target", "0"],
                ["--attempts", "0"], ["--interval", "-1"], ["--fps", "0"],
                ["--max-skew-ms", "0"], ["--max-skew-ms", "nan"]]
        for bad in bads:
            with self.subTest(bad=bad):
                with patch.object(capture_calib, "build_backend", side_effect=AssertionError("no backend")):
                    with redirect_stderr(io.StringIO()) as err:
                        rc = capture_calib.main(["--out", str(self.root), *bad])
                self.assertEqual(rc, 2)
                self.assertIn("参数错误", err.getvalue())

    def test_resume_continues_seq_from_max_and_keeps_old_frames(self):
        img0 = board_image()
        self._old_recording([(7, 7, img0), (9, 9, None)])
        old_left = (self.root / "frames/000007_left.png").read_bytes()
        old_blank = (self.root / "frames/000009_left.png").read_bytes()
        pts0 = corners_of(img0)
        q0 = quad_of(pts0, (9, 6))
        (self.root / "capture.json").write_text(
            json.dumps({"corners": [pts0.tolist()], "quads": [q0.tolist()]}), encoding="utf-8")
        new_img = board_image(square=34)  # 同尺寸、不同棋盘大小 -> 非重复姿态
        backend = FakeBackend([new_img])
        rc, out, err = self._run(
            ["--out", str(self.root), "--resume", "--backend", "synthetic",
             "--target", "2", "--attempts", "1", "--interval", "0",
             "--min-cells", "1", "--min-fill", "0", "--min-move", "0",
             "--pattern", "9x6", "--scale", "0.5"],
            backend,
        )
        self.assertEqual(rc, 0, msg=out + err)
        self.assertTrue(backend.closed)
        self.assertEqual((self.root / "frames/000007_left.png").read_bytes(), old_left)
        self.assertEqual((self.root / "frames/000009_left.png").read_bytes(), old_blank)
        self.assertTrue((self.root / "frames/000010_left.png").exists())
        records = [json.loads(x) for x in (self.root / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(records), 3)
        self.assertEqual(records[-1]["seq"], 10)
        self.assertEqual(records[-1]["pair_id"], 10)
        self.assertEqual([r["seq"] for r in records[:2]], [7, 9])
        cap = json.loads((self.root / "capture.json").read_text(encoding="utf-8"))
        self.assertEqual(cap["accepted"], 3)
        self.assertEqual(cap["usable_rows"], 2)
        self.assertEqual(cap["resumed_rows"], 2)
        self.assertTrue(cap["resumed"])
        self.assertEqual(cap["image_size"], [480, 360])
        self.assertEqual(len(cap["corners"]), 3)
        self.assertIsNotNone(cap["corners"][0])
        self.assertIsNone(cap["corners"][1])
        self.assertIsNotNone(cap["corners"][2])
        self.assertIsNone(cap["quads"][1])

    def test_resume_rejects_old_frame_size_mismatch(self):
        img0 = board_image()
        self._old_recording([(0, 0, img0)])
        pts0 = corners_of(img0)
        (self.root / "capture.json").write_text(
            json.dumps({"corners": [pts0.tolist()]}), encoding="utf-8")
        before = (self.root / "capture.json").read_text(encoding="utf-8")
        backend = FakeBackend([board_image(width=320, height=240)], width=320, height=240)
        rc, out, err = self._run(
            ["--out", str(self.root), "--resume", "--backend", "synthetic",
             "--attempts", "1", "--interval", "0", "--target", "1"], backend)
        self.assertEqual(rc, 2)
        self.assertIn("不一致", err)
        self.assertTrue(backend.closed)
        self.assertEqual(backend.reads, 0)
        self.assertEqual((self.root / "capture.json").read_text(encoding="utf-8"), before)
        self.assertEqual(len((self.root / "pairs.jsonl").read_text(encoding="utf-8").splitlines()), 1)

    def test_resume_failure_before_new_frames_keeps_capture_json(self):
        img0 = board_image()
        self._old_recording([(0, 0, img0), (1, 1, img0)])
        pts0 = corners_of(img0)
        q0 = quad_of(pts0, (9, 6))
        (self.root / "capture.json").write_text(
            json.dumps({"marker": "keep", "corners": [pts0.tolist(), pts0.tolist()],
                        "quads": [q0.tolist(), q0.tolist()]}),
            encoding="utf-8")
        before_cap = (self.root / "capture.json").read_text(encoding="utf-8")
        before_index = (self.root / "pairs.jsonl").read_text(encoding="utf-8")
        (self.root / "frames/000000_left.png").unlink()
        backend = FakeBackend([board_image(square=34)])
        rc, out, err = self._run(
            ["--out", str(self.root), "--resume", "--backend", "synthetic",
             "--target", "3", "--attempts", "1", "--interval", "0",
             "--min-cells", "1", "--min-fill", "0", "--min-move", "0"],
            backend,
        )
        self.assertEqual(rc, 2)
        self.assertIn("失败", err)
        self.assertNotIn("完成", out)
        self.assertTrue(backend.closed)
        self.assertEqual(backend.reads, 0)
        self.assertEqual((self.root / "capture.json").read_text(encoding="utf-8"), before_cap)
        self.assertEqual((self.root / "pairs.jsonl").read_text(encoding="utf-8"), before_index)

    def test_load_recorded_ignores_cache_when_rotation_changed(self):
        img0 = board_image()
        self._old_recording([(0, 0, img0)])
        rot90 = cv2.rotate(img0, cv2.ROTATE_90_CLOCKWISE)
        pts90 = corners_of(rot90)
        q90 = quad_of(pts90, (9, 6))
        (self.root / "capture.json").write_text(
            json.dumps({"rotation_deg": 90, "corners": [pts90.tolist()],
                        "quads": [q90.tolist()]}),
            encoding="utf-8")
        # 同一旋转：直接信任缓存。
        c90, q90_out, _ = load_recorded(str(self.root), (9, 6), 0.5, rotate=90)
        np.testing.assert_allclose(c90[0], pts90, atol=0.1)
        np.testing.assert_allclose(q90_out[0], q90, atol=0.1)
        # 旋转变化：不能复用 90° 坐标，按 0° 从原始左图重检。
        c0, q0_out, notes = load_recorded(str(self.root), (9, 6), 0.5, rotate=0)
        expect = corners_of(img0)
        self.assertIsNotNone(c0[0])
        np.testing.assert_allclose(c0[0], expect, atol=2.0)
        np.testing.assert_allclose(q0_out[0], quad_of(expect, (9, 6)), atol=2.0)
        self.assertTrue(any("旋转" in n and "重检" in n for n in notes))

    def test_load_recorded_rotation_change_drops_stale_legacy_quad(self):
        blank = np.full((360, 480, 3), 255, np.uint8)
        self._old_recording([(0, 0, blank)])
        q_old = np.array([[100.0, 80.0], [400.0, 80.0], [400.0, 300.0], [100.0, 300.0]], np.float32)
        (self.root / "capture.json").write_text(
            json.dumps({"rotation_deg": 90, "quads": [q_old.tolist()]}), encoding="utf-8")
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5, rotate=0)
        self.assertIsNone(corners[0])
        self.assertIsNone(quads[0])
        self.assertFalse(any("保留四角" in n for n in notes))

    def test_resume_with_new_rotate_redetects_old_rows(self):
        img0 = board_image()
        self._old_recording([(0, 0, img0)])
        rot90 = cv2.rotate(img0, cv2.ROTATE_90_CLOCKWISE)
        pts90 = corners_of(rot90)
        (self.root / "capture.json").write_text(
            json.dumps({"rotation_deg": 90, "corners": [pts90.tolist()],
                        "quads": [quad_of(pts90, (9, 6)).tolist()]}),
            encoding="utf-8")
        backend = FakeBackend([board_image(square=34)])
        rc, out, err = self._run(
            ["--out", str(self.root), "--resume", "--rotate", "0",
             "--backend", "synthetic", "--target", "2", "--attempts", "1",
             "--interval", "0", "--min-cells", "1", "--min-fill", "0",
             "--min-move", "0"],
            backend,
        )
        self.assertEqual(rc, 0, msg=out + err)
        cap = json.loads((self.root / "capture.json").read_text(encoding="utf-8"))
        self.assertEqual(cap["rotation_deg"], 0)
        self.assertEqual(cap["accepted"], 2)
        self.assertEqual(cap["resumed_rows"], 1)
        np.testing.assert_allclose(cap["corners"][0], corners_of(img0).tolist(), atol=2.0)
        self.assertIsNotNone(cap["corners"][1])

    def test_non_resume_refuses_existing_dir_without_overwrite(self):
        img0 = board_image()
        self._old_recording([(0, 0, img0)])
        before_cap = (self.root / "capture.json").read_text(encoding="utf-8") if (self.root / "capture.json").exists() else None
        before = (self.root / "pairs.jsonl").read_text(encoding="utf-8")
        backend = FakeBackend([img0])
        rc, out, err = self._run(
            ["--out", str(self.root), "--backend", "synthetic", "--attempts", "1",
             "--interval", "0", "--target", "1"], backend)
        self.assertEqual(rc, 2)
        self.assertTrue(backend.closed)
        self.assertEqual((self.root / "pairs.jsonl").read_text(encoding="utf-8"), before)
        if before_cap is not None:
            self.assertEqual((self.root / "capture.json").read_text(encoding="utf-8"), before_cap)

    def test_replay_exhaustion_is_reported_not_traceback(self):
        backend = FakeBackend([])
        rc, out, err = self._run(
            ["--out", str(self.root), "--backend", "synthetic", "--attempts", "3",
             "--interval", "0", "--target", "1", "--min-fill", "0"], backend)
        self.assertEqual(rc, 1)
        self.assertIn("耗尽", out)
        self.assertNotIn("Traceback", err)
        self.assertTrue(backend.closed)


if __name__ == "__main__":
    unittest.main()
