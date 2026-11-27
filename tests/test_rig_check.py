"""pi.tools.rig_check 的判定逻辑：用合成图模拟「基线沿 x / 装反 / 转 90° / 没纹理」。

合成图不能只是「整幅平移一个常量」——真实立体对里视差随深度变化，这也是上一版
按位移中位数聚类会失效的原因。这里用「横向分带、每带位移不同」造出有视差的图对。
"""
import os
import subprocess
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pi.tools.rig_check import (annotate, board_baseline, match_points,  # noqa: E402
                                summarize, unrotate_right)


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


def stereo_pair(img: np.ndarray, disps, dy=0.0) -> np.ndarray:
    """按横向分带造右图：每一带的水平位移是 disps[i]（模拟不同深度）。

    dy 可以是一个常数（两只模组等高），也可以是逐带的列表（模拟俯仰/滚转不一致）。
    """
    h, w = img.shape[:2]
    out = np.empty_like(img)
    n = len(disps)
    dys = list(dy) if isinstance(dy, (list, tuple)) else [dy] * n
    for i, dx in enumerate(disps):
        y0, y1 = i * h // n, (i + 1) * h // n
        m = np.float32([[1, 0, dx], [0, 1, dys[i]]])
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
        self.assertEqual(info["baseline_axis"], "x")
        self.assertAlmostEqual(info["median_dx"], -12, delta=4.0)
        self.assertLess(info["epipolar_resid"], 0.006 * 240)

    def test_baseline_along_y_means_rig_on_its_side(self):
        # 整套支架侧放 90°：两只模组彼此没问题，但视差落在画面的 y 轴上
        left = np.ascontiguousarray(np.transpose(self.left, (1, 0, 2)))
        right = np.ascontiguousarray(np.transpose(self.right, (1, 0, 2)))
        info = summarize(left, right)
        self.assertEqual(info["verdict"], "baseline_along_y", info)
        self.assertEqual(info["baseline_axis"], "y")
        self.assertAlmostEqual(info["median_dy"], -12, delta=4.0)

    def test_vertical_offset_still_baseline_along_x(self):
        # 真实 rig 上两只模组等高没做好时，垂直轴偏移会是个大常数；不该因此误判方向
        info = summarize(self.left, stereo_pair(self.left, [-6, -12, -20], dy=30))
        self.assertEqual(info["verdict"], "baseline_along_x", info)
        self.assertAlmostEqual(info["perp_offset_px"], 30, delta=3.0)
        self.assertTrue(info["warnings"], info)

    def test_small_tilt_only_warns(self):
        # 3 px 离散在 240 高的画面上是 1.25%：超过 0.6% 只警告，不判倾斜
        right = stereo_pair(self.left, [-6, -12, -20], dy=[0, 3, 6])
        info = summarize(self.left, right)
        self.assertEqual(info["verdict"], "baseline_along_x", info)
        self.assertTrue(any("极线不算严格平行" in w for w in info["warnings"]), info)

    def test_large_tilt_needs_reinstall(self):
        # 10 px 在 240 高上是 4.2%，超过 2% 的容忍 → 判倾斜
        right = stereo_pair(self.left, [-6, -12, -20], dy=[0, 10, 20])
        info = summarize(self.left, right)
        self.assertEqual(info["verdict"], "tilted", info)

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

    def test_annotate_survives_too_few_matches(self):
        # 回归：summarize 早退时没有 median_dx/dy，拼图曾在这里 KeyError 崩掉
        flat = np.full((240, 360, 3), 128, np.uint8)
        info = summarize(flat, flat)
        dx, dy = match_points(flat, flat)
        canvas = annotate(flat, flat, dx, dy, info)
        self.assertEqual(canvas.shape[0], 240 + 90)

    def test_same_image_has_no_disparity(self):
        info = summarize(self.left, self.left.copy())
        self.assertIn(info["verdict"], ("no_disparity", "mixed"), info)


def checkerboard(square_mm: float = 30.0, ppm: float = 2.0) -> np.ndarray:
    """画一块 10x7 格（内角点 9x6）的棋盘，ppm = 每毫米多少像素。"""
    cols, rows = 10, 7
    side = int(square_mm * ppm)
    img = np.full((rows * side, cols * side, 3), 255, np.uint8)
    for r in range(rows):
        for c in range(cols):
            if (r + c) % 2 == 0:
                img[r * side:(r + 1) * side, c * side:(c + 1) * side] = 0
    return cv2.GaussianBlur(img, (3, 3), 0)


class BoardBaselineTest(unittest.TestCase):
    def test_recovers_baseline_from_known_board(self):
        # 60 px 一个方格、平移 24 px -> B = 24 * 8*30 / 480 = 12 mm
        left = checkerboard()
        right = np.roll(left, 24, axis=1)
        info = board_baseline(left, right, (9, 6), 30.0, nominal_mm=80.0)
        self.assertTrue(info["found"], info)
        self.assertAlmostEqual(info["baseline_mm"], 12.0, delta=0.5)
        self.assertAlmostEqual(info["board_long_px"], 480.0, delta=2.0)

    def test_no_board(self):
        flat = np.full((240, 320, 3), 128, np.uint8)
        self.assertFalse(board_baseline(flat, flat, (9, 6), 30.0)["found"])


class CliTest(unittest.TestCase):
    def test_module_is_runnable(self):
        # 曾经整份重写时漏掉 __main__ 入口，python -m 静默什么都不做（exit 0、无输出）
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run([sys.executable, "-m", "pi.tools.rig_check", "--help"],
                             cwd=root, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--board", out.stdout)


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
