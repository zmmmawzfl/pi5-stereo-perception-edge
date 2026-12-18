"""pi.tools.capture_calib 的检测与方位判定。"""
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from pi.tools.capture_calib import (
    _rotation_from_capture,
    board_size_px,
    board_width_px,
    cell_of,
    corner_cells,
    detect,
    downscale,
    grid_hint,
    load_recorded,
    nearest_move,
    next_hint,
    pose_signature,
    quad_of,
    redundant,
    rotate_img,
    to_gray,
)


def quad(center=(820.0, 616.0), size=300.0, angle_deg=0.0):
    """一个轴对齐/旋转过的正方形四角，顺序同 quad_of（上左、上右、下右、下左）。"""
    half = size / 2.0
    base = np.array([[-half, -half], [half, -half], [half, half], [-half, half]], np.float64)
    t = np.radians(angle_deg)
    rot = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]], np.float64)
    return base @ rot.T + np.asarray(center, np.float64)


def draw_board(cols=9, rows=6, square=40, margin=40):
    """画一张 cols x rows 内角点的棋盘（10x7 格），四周留白。"""
    w = (cols + 1) * square + 2 * margin
    h = (rows + 1) * square + 2 * margin
    img = np.full((h, w, 3), 255, np.uint8)
    for r in range(rows + 1):
        for c in range(cols + 1):
            if (r + c) % 2 == 0:
                x0, y0 = margin + c * square, margin + r * square
                cv2.rectangle(img, (x0, y0), (x0 + square - 1, y0 + square - 1), (0, 0, 0), -1)
    return img


class TestNearestMove(unittest.TestCase):
    """静止场景反复按快门会存进同一姿态；用角点平均位移挡掉。"""

    def setUp(self):
        self.quad = np.array([[10.0, 10.0], [90.0, 10.0], [90.0, 70.0], [10.0, 70.0]], np.float32)

    def test_empty_means_inf(self):
        self.assertEqual(nearest_move(self.quad, []), float("inf"))

    def test_same_pose_is_zero(self):
        self.assertAlmostEqual(nearest_move(self.quad, [self.quad]), 0.0, places=6)

    def test_shift_is_measured_in_pixels(self):
        moved = self.quad + np.array([6.0, 8.0], np.float32)   # 每点位移 10 px
        self.assertAlmostEqual(nearest_move(moved, [self.quad]), 10.0, places=3)

    def test_closest_of_many_wins(self):
        near = self.quad + np.array([5.0, 0.0], np.float32)    # 每点位移 5 px
        far = self.quad + np.array([300.0, 0.0], np.float32)
        self.assertAlmostEqual(nearest_move(self.quad, [far, near]), 5.0, places=3)

    def test_scaled_pose_counts_as_different(self):
        zoom = self.quad * 2.0   # 同一位置拉近一倍，角点平均位移 70+ px，远大于 20
        self.assertGreater(nearest_move(zoom, [self.quad]), 20.0)


class TestDiversity(unittest.TestCase):
    """「同一格 + 同一距离 + 同一倾角」要被判重，否则板不动也能收满。"""

    W, H = 1640, 1232

    def test_same_pose_is_redundant(self):
        q = quad()
        self.assertIsNotNone(redundant(q, [q], self.W, self.H))

    def test_small_size_change_is_still_redundant(self):
        self.assertIsNotNone(redundant(quad(size=310), [quad(size=300)], self.W, self.H))

    def test_pitch_change_passes(self):
        self.assertIsNone(redundant(quad(angle_deg=20), [quad()], self.W, self.H))

    def test_distance_change_passes(self):
        self.assertIsNone(redundant(quad(size=420), [quad(size=300)], self.W, self.H))

    def test_other_cell_passes(self):
        self.assertIsNone(redundant(quad(center=(300, 300)), [quad()], self.W, self.H))

    def test_pose_signature_angle(self):
        _, _, size, ang = pose_signature(quad(size=200, angle_deg=0))
        self.assertAlmostEqual(size, 200.0, places=3)
        self.assertAlmostEqual(ang, 0.0, places=3)
        self.assertAlmostEqual(pose_signature(quad(angle_deg=90))[3], 90.0, places=3)

    def test_next_hint_points_at_empty_cell(self):
        cells = [[0, 0, 0], [0, 1, 0], [0, 0, 0]]
        self.assertIn("左上", next_hint(cells, 300))
        full = [[1] * 3 for _ in range(3)]
        self.assertIn("9 格都有", next_hint(full, 300))

    def test_next_hint_calls_out_empty_column(self):
        cells = [[1, 1, 0], [1, 1, 0], [0, 0, 0]]
        hint = next_hint(cells, 300)
        self.assertIn("右边那一列还空着 3 格", hint)

    def test_next_hint_asks_to_move_closer_first(self):
        cells = [[1, 1, 1], [1, 1, 1], [1, 1, 0]]
        hint = next_hint(cells, 300, last_fill=0.18, min_fill=0.35)
        self.assertIn("拿近", hint)
        self.assertIn("18%", hint)
        # 已经够大就不再提距离
        self.assertNotIn("拿近", next_hint(cells, 300, last_fill=0.5, min_fill=0.35))


class TestResume(unittest.TestCase):
    """--resume 要从已有目录恢复姿态，否则会重复存同一格。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_frame(self, img, seq=0):
        (self.root / "frames").mkdir(exist_ok=True)
        rel = f"frames/{seq:06d}_left.png"
        cv2.imwrite(str(self.root / rel), img)
        with open(self.root / "pairs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"seq": seq, "left": rel, "right": rel}) + "\n")

    def test_detects_poses_from_saved_frames(self):
        self._write_frame(draw_board())
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5)
        self.assertEqual(len(quads), 1)
        self.assertEqual(quads[0].shape, (4, 2))
        self.assertEqual(len(corners), 1)
        self.assertEqual(corners[0].shape, (54, 2))
        self.assertTrue(any("恢复 1" in n for n in notes))

    def test_uses_cached_corners_when_available(self):
        self._write_frame(draw_board())
        img = cv2.imread(str(self.root / "frames/000000_left.png"), cv2.IMREAD_GRAYSCALE)
        pts = detect(to_gray(img), (9, 6)).reshape(-1, 2).tolist()
        (self.root / "capture.json").write_text(
            json.dumps({"corners": [pts]}), encoding="utf-8")
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5)
        self.assertEqual(len(corners), 1)
        self.assertEqual(len(quads), 1)
        self.assertTrue(any("含全部角点" in n for n in notes))

    def test_cached_quads_only_redetects_left_image(self):
        # 旧版只有四角：逐张重检左图恢复完整角点（不再返回空 corners）。
        self._write_frame(draw_board())
        cached = quad().reshape(1, 4, 2).tolist()
        (self.root / "capture.json").write_text(
            json.dumps({"quads": cached}), encoding="utf-8")
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5)
        self.assertEqual(len(corners), 1)
        self.assertIsNotNone(corners[0])
        self.assertEqual(corners[0].shape, (54, 2))
        self.assertEqual(len(quads), 1)
        self.assertIsNotNone(quads[0])
        self.assertEqual(quads[0].shape, (4, 2))
        self.assertTrue(any("重检" in n and "恢复 1" in n for n in notes))

    def test_empty_dir_is_not_an_error(self):
        corners, quads, notes = load_recorded(str(self.root), (9, 6), 0.5)
        self.assertEqual((corners, quads), ([], []))
        self.assertTrue(notes)


class TestRotation(unittest.TestCase):
    """支架侧躺时按 90° 判断覆盖：只转"判断用的灰图"，落盘的帧仍是原始方向。"""

    def test_rotate_img_quarter_turns(self):
        img = np.arange(4 * 6 * 3, dtype=np.uint8).reshape(4, 6, 3)
        self.assertIs(rotate_img(img, 0), img)
        np.testing.assert_array_equal(rotate_img(img, 90), cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE))
        np.testing.assert_array_equal(rotate_img(img, 270), cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE))
        with self.assertRaises(ValueError):
            rotate_img(img, 45)

    def test_corner_cells_transpose_after_rotation(self):
        # 画面转 90° 后，左右两列变成上下两行：覆盖网格必须跟着换，否则提示指错方向
        img = draw_board()
        gray = to_gray(img)
        corners = detect(downscale(gray, 0.5), (9, 6))
        self.assertIsNotNone(corners)
        corners = corners.reshape(-1, 2) * 2.0
        h, w = gray.shape
        before = corner_cells(corners, w, h)
        rot = rotate_img(gray, 90)
        # 顺时针 90°：(x, y) -> (h-1-y, x)，网格跟着转：(c, r) -> (r, 2-c)
        rc = np.stack([(h - 1) - corners[:, 1], corners[:, 0]], axis=1)
        after = corner_cells(rc, rot.shape[1], rot.shape[0])
        self.assertEqual(after, {(r, 2 - c) for c, r in before})

    def test_rotation_from_capture_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(_rotation_from_capture(tmp), 0)
            (Path(tmp) / "capture.json").write_text(json.dumps({"rotation_deg": 90}))
            self.assertEqual(_rotation_from_capture(tmp), 90)
            (Path(tmp) / "capture.json").write_text("not json")
            self.assertEqual(_rotation_from_capture(tmp), 0)


class TestDetect(unittest.TestCase):
    def test_finds_all_corners(self):
        img = draw_board()
        corners = detect(to_gray(img), (9, 6))
        self.assertIsNotNone(corners)
        self.assertEqual(len(corners), 54)

    def test_blank_returns_none(self):
        blank = np.full((480, 640, 3), 200, np.uint8)
        self.assertIsNone(detect(to_gray(blank), (9, 6)))

    def test_quad_corners(self):
        img = draw_board()
        corners = detect(to_gray(img), (9, 6))
        quad = quad_of(corners, (9, 6))
        self.assertEqual(quad.shape, (4, 2))
        # 9x6 内角点 -> 内角点围成的外框 8x5 格 = 320x200 px
        self.assertAlmostEqual(board_size_px(quad), np.sqrt(320.0 * 200.0), delta=8.0)


class TestCornerCoverage(unittest.TestCase):
    def test_board_width_uses_long_edges(self):
        q = np.array([[0, 0], [320, 0], [320, 200], [0, 200]], float)
        self.assertAlmostEqual(board_width_px(q), 320.0)

    def test_corner_cells_reach_edges(self):
        # 板很大、一个角伸进画面右下：按角点要算到右下格
        corners = np.array([[150, 120], [299, 239], [280, 20], [20, 20]], float)
        cells = corner_cells(corners, 300, 240)
        self.assertIn((2, 2), cells)
        self.assertIn((0, 0), cells)
        self.assertIn((1, 1), cells)


class TestCells(unittest.TestCase):
    def test_cell_of(self):
        self.assertEqual(cell_of(10, 10, 300, 240), (0, 0))
        self.assertEqual(cell_of(150, 120, 300, 240), (1, 1))
        self.assertEqual(cell_of(299, 239, 300, 240), (2, 2))

    def test_grid_hint_names(self):
        empty = [[0] * 3 for _ in range(3)]
        self.assertIn("左上", grid_hint(empty))
        self.assertIn("右下", grid_hint(empty))
        empty[1][1] = 2
        self.assertNotIn("正中", grid_hint(empty))

    def test_grid_hint_done(self):
        full = [[1] * 3 for _ in range(3)]
        self.assertIn("收工", grid_hint(full))


if __name__ == "__main__":
    unittest.main()
