"""pi.tools.capture_calib 的检测与方位判定。"""
import unittest

import cv2
import numpy as np

from pi.tools.capture_calib import (
    board_size_px,
    cell_of,
    detect,
    grid_hint,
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
