"""pi.tools.rig_check 的判定逻辑：用合成图模拟「基线沿 x / 沿 y / 装反 / 没纹理」。"""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pi.tools.rig_check import match_points, summarize  # noqa: E402


def textured(seed: int = 3, w: int = 360, h: int = 240) -> np.ndarray:
    """随机色块 + 圆点：像真实场景一样有独一无二的角点，转 180° 后认不出来。"""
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


def shifted(img: np.ndarray, dx: float, dy: float) -> np.ndarray:
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT)


class SummarizeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = textured()

    def test_baseline_along_x(self):
        info = summarize(self.left, shifted(self.left, -9, 0))
        self.assertEqual(info["verdict"], "baseline_along_x", info)
        self.assertAlmostEqual(info["median_dx"], -9, delta=1.0)

    def test_baseline_along_y(self):
        info = summarize(self.left, shifted(self.left, 0, -7))
        self.assertEqual(info["verdict"], "baseline_along_y", info)
        self.assertAlmostEqual(info["median_dy"], -7, delta=1.0)

    def test_flipped_180(self):
        info = summarize(self.left, cv2.rotate(self.left, cv2.ROTATE_180))
        self.assertEqual(info["verdict"], "flipped_180", info)
        self.assertGreaterEqual(info["matches_after_rot180"], info["matches"])

    def test_no_texture(self):
        flat = np.full((240, 360, 3), 128, np.uint8)
        info = summarize(flat, flat)
        self.assertEqual(info["verdict"], "too_few_matches", info)
        self.assertEqual(len(match_points(flat, flat)[0]), 0)

    def test_same_image_has_no_disparity(self):
        info = summarize(self.left, self.left.copy())
        self.assertIn(info["verdict"], ("no_disparity", "mixed"), info)


if __name__ == "__main__":
    unittest.main()
