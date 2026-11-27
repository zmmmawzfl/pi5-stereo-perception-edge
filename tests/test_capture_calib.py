"""pi.tools.capture_calib 的检测与方位判定。"""
import unittest

import cv2
import numpy as np

from pi.tools.capture_calib import (
    board_size_px,
    cell_of,
    detect,
    grid_hint,
    nearest_move,
    quad_of,
    to_gray,
)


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
