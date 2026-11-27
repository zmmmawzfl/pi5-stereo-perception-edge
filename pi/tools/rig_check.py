"""双目装配体检：拍一对图，量「基线在画面里朝哪、两只模组有没有转反」。

为什么需要：v4 支架的 4 个立柱孔位是 13.25×21 的对称布局，模组只能以 0°
或 180° 装上；如果两只模组一个排线朝内、一个朝内（面对面），两个传感器就
绕光轴差了 180°，图像一正一倒 —— 标定和 SGBM 都会失败，但现场看不出来。

做法：同一对图分别和「右图原样」「右图转 180°」做 SIFT 匹配，比较好匹配数；
再统计位移中位数，判断视差落在 x 还是 y。

用法：
    python -m pi.tools.rig_check                     # 1640x1232，拍 120 帧取最好的一对
    python -m pi.tools.rig_check --frames 200 --out runs/rig_check
    python -m pi.tools.rig_check --ignore-skew       # 静态场景下不看时间戳差
"""
from __future__ import annotations

import argparse
import json
import os
import time
from typing import Optional, Tuple

import cv2
import numpy as np

from pi.capture.factory import build_backend
from shared.config import load_config


MIN_MATCHES = 30          # 少于这个数就认为「场景没纹理 / 太近」
ROT_WIN_RATIO = 3.0       # 转 180° 后好匹配数比原样多这么多倍，就判定装反了


def match_points(left: np.ndarray, right: np.ndarray, max_features: int = 4000,
                 ratio: float = 0.75) -> Tuple[np.ndarray, np.ndarray]:
    """SIFT + Lowe 比值筛选，返回 (dx, dy) = 右图坐标 - 左图坐标。"""
    sift = cv2.SIFT_create(max_features)
    k1, d1 = sift.detectAndCompute(left, None)
    k2, d2 = sift.detectAndCompute(right, None)
    if d1 is None or d2 is None or len(k1) < 10 or len(k2) < 10:
        return np.empty(0), np.empty(0)
    bf = cv2.BFMatcher()
    pairs = bf.knnMatch(d1, d2, k=2)
    good = [a for a, b in pairs if a.distance < ratio * b.distance]
    if not good:
        return np.empty(0), np.empty(0)
    dx = np.array([k2[m.trainIdx].pt[0] - k1[m.queryIdx].pt[0] for m in good])
    dy = np.array([k2[m.trainIdx].pt[1] - k1[m.queryIdx].pt[1] for m in good])
    return dx, dy


def inliers(dx: np.ndarray, dy: np.ndarray, tol: float = 3.0):
    """按位移中位数取一致的点：返回 (一致点数, dx 中位, dy 中位)。

    纯噪声或自相似纹理也能凑出几百对「匹配」，但位移散得到处都是；
    先用中位数 ±tol 圈出真正一致的那一簇，再判断视差方向才可靠。
    """
    if len(dx) == 0:
        return 0, None, None
    mdx, mdy = float(np.median(dx)), float(np.median(dy))
    for _ in range(2):
        keep = (np.abs(dx - mdx) <= tol) & (np.abs(dy - mdy) <= tol)
        if keep.sum() == 0:
            return 0, mdx, mdy
        mdx, mdy = float(np.median(dx[keep])), float(np.median(dy[keep]))
    keep = (np.abs(dx - mdx) <= tol) & (np.abs(dy - mdy) <= tol)
    return int(keep.sum()), mdx, mdy


def summarize(left: np.ndarray, right: np.ndarray, max_features: int = 4000) -> dict:
    """判定：视差沿 x / 沿 y / 两模组差 180° / 点数不足。"""
    h, w = left.shape[:2]
    dx, dy = match_points(left, right, max_features)
    n = int(len(dx))
    n_in, mdx, mdy = inliers(dx, dy)

    dxr, dyr = match_points(left, cv2.rotate(right, cv2.ROTATE_180), max_features)
    n_rot_in, rdx, rdy = inliers(dxr, dyr)

    out = {
        "size": [int(w), int(h)],
        "matches": n,
        "matches_consistent": n_in,
        "matches_after_rot180": int(len(dxr)),
        "matches_after_rot180_consistent": n_rot_in,
        "median_dx": mdx,
        "median_dy": mdy,
    }

    if n_rot_in >= MIN_MATCHES and n_rot_in >= ROT_WIN_RATIO * max(n_in, 1):
        out["verdict"] = "flipped_180"
        out["message"] = (
            "两只模组的图像差 180°：右图转 180° 后有 %d 个一致匹配，原样只有 %d 个。"
            "多半是一只模组排线朝内、另一只也朝内，装成了面对面。立体匹配和标定都会失败："
            "把其中一只模组原地转 180° 重装，让两只传感器的「上」是同一边。"
            % (n_rot_in, n_in)
        )
        return out

    if n_in < MIN_MATCHES:
        out["verdict"] = "too_few_matches"
        out["message"] = (
            "一致的匹配点只有 %d 个（原始 %d 个），判不了。换一个有纹理的远景"
            "（标定板、书架、窗外），退到 0.8–2 m 再拍；纯色墙面/桌面不行。" % (n_in, n)
        )
        return out

    assert mdx is not None and mdy is not None
    if abs(mdx) >= 0.8 and abs(mdx) >= 2.0 * abs(mdy):
        out["verdict"] = "baseline_along_x"
        out["message"] = (
            "视差沿图像 x 轴（dx 中位 %.2f px，dy 中位 %.2f px，一致 %d 点）——"
            "基线方向正确，可以拿去标定。" % (mdx, mdy, n_in)
        )
    elif abs(mdy) >= 0.8 and abs(mdy) >= 2.0 * abs(mdx):
        out["verdict"] = "baseline_along_y"
        out["message"] = (
            "视差主要沿图像 y 轴（dy 中位 %.2f px，dx 中位 %.2f px，一致 %d 点）——"
            "说明模组在支架上被转了 90°（v4 支架把 21 mm 孔距竖着装，就是这样）。"
            "标定能吸收这个旋转，但输出的图是躺倒的、SGBM 的搜索方向也会跟着变，"
            "建议先确认这是你要的姿态。" % (mdy, mdx, n_in)
        )
    elif abs(mdx) < 0.8 and abs(mdy) < 0.8:
        out["verdict"] = "no_disparity"
        out["message"] = (
            "几乎测不到视差（dx=%.2f, dy=%.2f px）：场景可能太远，或者镜头被挡住。"
            "退到 0.5–1.5 m 对准有纹理的物体再试。" % (mdx, mdy)
        )
    else:
        out["verdict"] = "mixed"
        out["message"] = (
            "位移既不沿 x 也不沿 y（dx=%.2f, dy=%.2f px）——两只模组可能有相对倾斜"
            "（不是纯绕光轴转），或者支架两侧高度不一致。先肉眼比对两张图的水平线。"
            % (mdx, mdy)
        )
    return out
def annotate(left: np.ndarray, right: np.ndarray, dx: np.ndarray, dy: np.ndarray,
             info: dict) -> np.ndarray:
    """并排两张图 + 匹配连线 + 结论文字，存成一张 png 方便看。"""
    h, w = left.shape[:2]
    canvas = np.zeros((h + 90, w * 2, 3), np.uint8)
    canvas[90:, :w] = left
    canvas[90:, w:] = right
    cv2.putText(canvas, "L", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
    cv2.putText(canvas, "R", (w + 10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
    txt = "%s  dx=%s  dy=%s  matches=%d" % (
        info["verdict"],
        "n/a" if info["median_dx"] is None else "%.1f" % info["median_dx"],
        "n/a" if info["median_dy"] is None else "%.1f" % info["median_dy"],
        info["matches"],
    )
    cv2.putText(canvas, txt, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return canvas


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="双目装配体检：视差方向 / 模组是否装反")
    ap.add_argument("--backend", default="picamera2")
    ap.add_argument("--width", type=int, default=1640)
    ap.add_argument("--height", type=int, default=1232)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--max-skew-ms", type=float, default=1.0,
                    help="只挑时间戳差小于它的那一对；静态场景可以加 --ignore-skew")
    ap.add_argument("--ignore-skew", action="store_true")
    ap.add_argument("--max-features", type=int, default=4000)
    ap.add_argument("--out", default="runs/rig_check")
    args = ap.parse_args(argv)

    cfg = load_config(None, {
        "camera.backend": args.backend,
        "camera.width": args.width,
        "camera.height": args.height,
        "camera.fps": args.fps,
    })
    backend = build_backend(cfg)
    backend.start()
    best, best_skew = None, 1e18
    t0 = time.time()
    try:
        for _ in range(max(1, args.frames)):
            pair = backend.read(strict=False)
            skew = abs(pair.ts_diff_ns) / 1e6
            if args.ignore_skew:
                best, best_skew = pair, skew
            elif skew < best_skew:
                best, best_skew = pair, skew
            if best_skew <= args.max_skew_ms:
                break
    finally:
        backend.close()

    if best is None:
        print("没拍到帧"); return 2
    os.makedirs(args.out, exist_ok=True)
    left, right = best.left, best.right     # Picamera2 给的是 BGR888，直接用

    dx, dy = match_points(left, right, args.max_features)
    info = summarize(left, right, args.max_features)
    info["skew_ms"] = round(best_skew, 3)
    info["frames_used"] = args.frames
    info["elapsed_s"] = round(time.time() - t0, 2)
    info["out"] = args.out

    cv2.imwrite(os.path.join(args.out, "left.png"), left)
    cv2.imwrite(os.path.join(args.out, "right.png"), right)
    cv2.imwrite(os.path.join(args.out, "montage.png"), annotate(left, right, dx, dy, info))
    with open(os.path.join(args.out, "rig_check.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)

    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info["verdict"] == "baseline_along_x" else 1


if __name__ == "__main__":
    raise SystemExit(main())
