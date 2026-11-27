"""pi.tools.rig_check 的判定逻辑：用合成图模拟「基线沿 x / 装反 / 转 90° / 没纹理」。

合成图不能只是「整幅平移一个常量」——真实立体对里视差随深度变化，这也是上一版
按位移中位数聚类会失效的原因。这里用「横向分带、每带位移不同」造出有视差的图对。
"""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pi.tools.rig_check import match_points, summarize, unrotate_right  # noqa: E402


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


def stereo_pair(img: np.ndarray, disps, dy: float = 0.0) -> np.ndarray:
    """按横向分带造右图：每一带的水平位移是 disps[i]（模拟不同深度）。"""
    h, w = img.shape[:2]
    out = np.empty_like(img)
    n = len(disps)
    for i, dx in enumerate(disps):
        y0, y1 = i * h // n, (i + 1) * h // n
        m = np.float32([[1, 0, dx], [0, 1, dy]])
        out[y0:y1] = cv2.warpAffine(img[y0:y1], m, (w, y1 - y0),
                                    borderMode=cv2.BORDER_REFLECT)
    return out


class SummarizeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.left = textured()
        cls.right = stereo_pair(cls.left, [-6, -12, -20])

    def test_baseline_along_x(self):
        info = summarize(self.left, self.right)
        self.assertEqual(info["verdict"], "baseline_along_x", info)
        self.assertAlmostEqual(info["median_dx"], -12, delta=4.0)
        self.assertLess(info["dy_spread"], 6.0)

    def test_vertical_offset_still_baseline_along_x(self):
        # 真实 rig 上两只模组俯仰不一致时，dy 中位会是个大常数；不该因此误判方向
        info = summarize(self.left, stereo_pair(self.left, [-6, -12, -20], dy=30))
        self.assertEqual(info["verdict"], "baseline_along_x", info)
        self.assertAlmostEqual(info["median_dy"], 30, delta=3.0)
        self.assertTrue(info["warnings"], info)

    def test_flipped_180(self):
        right = cv2.rotate(self.right, cv2.ROTATE_180)
        info = summarize(self.left, right)
        self.assertEqual(info["verdict"], "flipped_180", info)
        self.assertEqual(info["best_angle"], 180)

    def test_rotated_90(self):
        right = cv2.rotate(self.right, cv2.ROTATE_90_CLOCKWISE)
        info = summarize(self.left, right)
        self.assertEqual(info["verdict"], "rotated_90", info)

    def test_no_texture(self):
        flat = np.full((240, 360, 3), 128, np.uint8)
        info = summarize(flat, flat)
        self.assertEqual(info["verdict"], "too_few_matches", info)
        self.assertEqual(len(match_points(flat, flat)[0]), 0)

    def test_same_image_has_no_disparity(self):
        info = summarize(self.left, self.left.copy())
        self.assertIn(info["verdict"], ("no_disparity", "mixed"), info)


class UnrotateTest(unittest.TestCase):
    def test_roundtrip_matches_cv2_rotate(self):
        """右图 = 左图转 angle 后，把右图的点转回来应该等于左图的点。"""
        img = textured()
        h, w = img.shape[:2]
        pts = np.float32([[10, 20], [100, 30], [w - 5, h - 8]])
        cases = {
            90: cv2.ROTATE_90_CLOCKWISE,
            180: cv2.ROTATE_180,
            270: cv2.ROTATE_90_COUNTERCLOCKWISE,
        }
        for angle, code in cases.items():
            rot = cv2.rotate(img, code)
            # 同一个点在旋转后画布里的坐标（与 cv2.rotate 的像素映射一致）
            stacked = np.concatenate([pts, np.ones((len(pts), 1), np.float32)], axis=1)
            if angle == 90:      # (x,y) -> (h-1-y, x)
                m = np.float32([[0, -1, h - 1], [1, 0, 0]])
            elif angle == 180:   # (x,y) -> (w-1-x, h-1-y)
                m = np.float32([[-1, 0, w - 1], [0, -1, h - 1]])
            else:                # 270 CW 逆 = (x,y) -> (y, w-1-x)
                m = np.float32([[0, 1, 0], [-1, 0, w - 1]])
            moved = (stacked @ m.T).astype(np.float32)
            # 只用像素映射对拍：rot 的形状要与 moved 落在画布内一致
            self.assertTrue(np.all(moved[:, 0] >= 0) and np.all(moved[:, 0] < rot.shape[1]))
            self.assertTrue(np.all(moved[:, 1] >= 0) and np.all(moved[:, 1] < rot.shape[0]))
            back = unrotate_right(moved, angle, w, h)
            np.testing.assert_allclose(back, pts, atol=0.01)


if __name__ == "__main__":
    unittest.main()
