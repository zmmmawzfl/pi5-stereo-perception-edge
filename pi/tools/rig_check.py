"""双目装配体检：拍一对图，量「基线在画面里朝哪、两只模组有没有转反」。

为什么需要：v4 支架的 4 个立柱孔位是 13.25×21 的对称布局，模组只能以 0°
或 180° 装上；如果两只模组面对面装，两个传感器就绕光轴差了 180°，图像一正
一倒 —— 标定和 SGBM 都会失败，但现场看不出来。

做法（2026-11-28 重写）：SIFT 互匹配后，把右图的点按 0°/90°/180°/270° 分别
逆映射回左图坐标，看哪一个假设下 `dy` 最稳定（MAD 最小）。正确假设下两个
相机的极线平行，所有匹配点的 dy 应该挤在一条水平线上，而 dx（视差）随深度
铺开 —— 所以判据是 **dy 的离散度**，不是位移中位数。上一版按「位移中位数 ±3px
聚类」判，在 0.3–0.5 m 近距（视差随深度差几百 px）会只剩 1 个一致点，判不了。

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
ROT_WIN_RATIO = 3.0       # 某个旋转假设的 dy 离散比第二名小这么多倍，才算赢
MAD_TOL_PX = 6.0          # 赢了的假设 dy 离散还大于它，说明两只相机俯仰/滚转对不齐
ROTATIONS = (0, 90, 180, 270)


def match_kp(left: np.ndarray, right: np.ndarray, max_features: int = 4000,
             ratio: float = 0.75) -> Tuple[np.ndarray, np.ndarray]:
    """SIFT + Lowe 比值筛选，返回 (p_left, p_right)，各是 (N,2) 的 float32 数组。"""
    sift = cv2.SIFT_create(max_features)
    k1, d1 = sift.detectAndCompute(left, None)
    k2, d2 = sift.detectAndCompute(right, None)
    if d1 is None or d2 is None or len(k1) < 10 or len(k2) < 10:
        return np.empty((0, 2), np.float32), np.empty((0, 2), np.float32)
    bf = cv2.BFMatcher()
    pairs = bf.knnMatch(d1, d2, k=2)
    good = [a for a, b in pairs if a.distance < ratio * b.distance]
    if not good:
        return np.empty((0, 2), np.float32), np.empty((0, 2), np.float32)
    p1 = np.float32([k1[m.queryIdx].pt for m in good])
    p2 = np.float32([k2[m.trainIdx].pt for m in good])
    return p1, p2


def match_points(left: np.ndarray, right: np.ndarray, max_features: int = 4000,
                 ratio: float = 0.75) -> Tuple[np.ndarray, np.ndarray]:
    """SIFT + Lowe 比值筛选，返回 (dx, dy) = 右图坐标 - 左图坐标。"""
    p1, p2 = match_kp(left, right, max_features, ratio)
    if len(p1) == 0:
        return np.empty(0), np.empty(0)
    return p2[:, 0] - p1[:, 0], p2[:, 1] - p1[:, 1]


def unrotate_right(pts: np.ndarray, angle: int, w: int, h: int) -> np.ndarray:
    """把右图坐标映射回左图坐标：右图若相对左图转了 angle，就反向转回来。

    w/h 是**左图**的宽高（0° 时两图同尺寸）。cv2.rotate 的映射：
      ROTATE_180: (x,y) -> (w-1-x, h-1-y)
      ROTATE_90_CLOCKWISE: (x,y) -> (h-1-y, x)
      ROTATE_90_COUNTERCLOCKWISE: (x,y) -> (y, w-1-x)
    这里要的是逆映射，所以上面每条的逆就是下面写的式子。
    """
    if angle == 0 or len(pts) == 0:
        return pts
    x, y = pts[:, 0], pts[:, 1]
    if angle == 90:
        nx, ny = y, (h - 1) - x
    elif angle == 180:
        nx, ny = (w - 1) - x, (h - 1) - y
    else:
        nx, ny = (w - 1) - y, x
    return np.stack([nx, ny], axis=1).astype(np.float32)


def _med_mad(v: np.ndarray) -> Tuple[float, float]:
    """中位数与稳健离散度（1.4826*MAD，等价于正态下的标准差）。"""
    med = float(np.median(v))
    return med, float(np.median(np.abs(v - med))) * 1.4826


def epipolar_info(p1: np.ndarray, p2: np.ndarray, angle: int, w: int, h: int) -> dict:
    """按某个旋转假设把右图点转回来，统计 dy 的中位/离散、dx 的中位/离散。"""
    q = unrotate_right(p2, angle, w, h)
    if len(q) == 0:
        return {"angle": angle, "n": 0, "n_in": 0, "mdy": None, "dy_spread": None,
                "mdx": None, "dx_spread": None}
    dy = q[:, 1] - p1[:, 1]
    dx = q[:, 0] - p1[:, 0]
    mdy, dy_spread = _med_mad(dy)
    mdx, dx_spread = _med_mad(dx)
    n_in = int(np.count_nonzero(np.abs(dy - mdy) <= 3.0))
    return {"angle": angle, "n": int(len(q)), "n_in": n_in, "mdy": mdy,
            "dy_spread": dy_spread, "mdx": mdx, "dx_spread": dx_spread}


def summarize(left: np.ndarray, right: np.ndarray, max_features: int = 4000) -> dict:
    """判定：视差沿 x / 两模组差 180° / 转了 90° / 极线对不齐 / 点数不足。"""
    h, w = left.shape[:2]
    p1, p2 = match_kp(left, right, max_features)
    n = int(len(p1))
    scores = [epipolar_info(p1, p2, a, w, h) for a in ROTATIONS]
    by_angle = {s["angle"]: s for s in scores}
    s0, s180 = by_angle[0], by_angle[180]

    out = {
        "size": [int(w), int(h)],
        "matches": n,
        "matches_consistent": s0["n_in"],
        "matches_after_rot180": s180["n"],
        "matches_after_rot180_consistent": s180["n_in"],
        "median_dx": s0["mdx"],
        "median_dy": s0["mdy"],
        "dy_spread": s0["dy_spread"],
        "dx_spread": s0["dx_spread"],
        "hypotheses": [
            {"angle": s["angle"], "n_in": s["n_in"],
             "dy_spread": None if s["dy_spread"] is None else round(s["dy_spread"], 3),
             "median_dy": None if s["mdy"] is None else round(s["mdy"], 2)}
            for s in scores
        ],
        "warnings": [],
    }

    if n < MIN_MATCHES:
        out["verdict"] = "too_few_matches"
        out["message"] = (
            "只匹配到 %d 个点，判不了。换一个有纹理的场景（标定板、书架、窗外），"
            "退到 0.8–2 m 再拍；纯色墙面/桌面、镜头贴桌子都不行。" % n
        )
        return out

    ranked = sorted((s for s in scores if s["dy_spread"] is not None),
                    key=lambda s: s["dy_spread"])
    best = ranked[0]
    second = ranked[1] if len(ranked) > 1 else None
    out["best_angle"] = best["angle"]
    out["best_dy_spread"] = round(best["dy_spread"], 3)
    out["median_dx"] = round(best["mdx"], 2)
    out["median_dy"] = round(best["mdy"], 2)
    out["dx_spread"] = round(best["dx_spread"], 2)
    out["dy_spread"] = round(best["dy_spread"], 2)

    if abs(best["mdy"]) > 20.0:
        out["warnings"].append(
            "两只相机的竖直偏移 %.1f px 偏大：支架等高没做好，或一颗螺钉没拧到底导致模组歪了。"
            "标定能吸收，但会吃掉有效行、加大搜索量。" % best["mdy"])

    clear_win = (second is None) or (second["dy_spread"] >= ROT_WIN_RATIO * best["dy_spread"])

    if best["angle"] == 180 and clear_win:
        out["verdict"] = "flipped_180"
        out["message"] = (
            "两只模组的图像差 180°：右图转回 180° 后 dy 离散 %.1f px，原样 %.1f px。"
            "把其中一只模组原地转 180° 重装（两只排线座朝同一侧），让两个传感器的「上」是同一边。"
            % (best["dy_spread"], s0["dy_spread"] if s0["dy_spread"] is not None else float("nan"))
        )
        return out

    if best["angle"] in (90, 270) and clear_win:
        out["verdict"] = "rotated_90"
        out["message"] = (
            "两只模组在支架上互差 90°（右图转 %d° 后 dy 离散 %.1f px）。两只都拆下来，"
            "让排线座朝同一侧、孔距的 13.25 边横着放。" % (best["angle"], best["dy_spread"])
        )
        return out

    if best["n_in"] < MIN_MATCHES:
        out["verdict"] = "too_few_matches"
        out["message"] = (
            "方向这一项没问题（%d° 的 dy 离散 %.1f px，明显优于其它角度），但落在同一条极线上的"
            "点只有 %d 个（原始 %d 个），量不准视差。换成有纹理的静态场景（1–2 m 外的书架、"
            "标定板），把支架放稳再跑。" % (best["angle"], best["dy_spread"], best["n_in"], n)
        )
        return out

    if best["dy_spread"] > MAD_TOL_PX:
        out["verdict"] = "tilted"
        out["message"] = (
            "四个旋转假设都对不齐极线（最好的 %d° 也有 %.1f px 离散）——两只模组不是绕光轴"
            "转的问题，而是俯仰/滚转不一致（缺一角没拧到底、打印件两侧高度不同）。"
            "先目测两张图的水平线，重装一次再测。" % (best["angle"], best["dy_spread"])
        )
        return out

    if best["angle"] == 0:
        parallax_x = max(abs(best["mdx"]), best["dx_spread"])
        if parallax_x >= 0.8:
            out["verdict"] = "baseline_along_x"
            out["message"] = (
                "极线对齐（dy 离散 %.1f px），视差在 x 方向铺开（dx 中位 %.2f px、离散 %.2f px）"
                "——基线方向正确，可以拿去标定。" % (best["dy_spread"], best["mdx"], best["dx_spread"])
            )
        else:
            out["verdict"] = "no_disparity"
            out["message"] = (
                "极线对齐，但测量不到视差（dx 中位 %.2f px、离散 %.2f px）：场景太远或太单调。"
                "退到 0.5–1.5 m 对准有纹理的物体再试。" % (best["mdx"], best["dx_spread"])
            )
        return out

    out["verdict"] = "mixed"
    out["message"] = (
        "旋转假设分辨不出（最好 %d° 的 dy 离散 %.1f px，第二名 %.1f px）——"
        "多半场景太单调，换有纹理的物体再拍。"
        % (best["angle"], best["dy_spread"],
           float("nan") if second is None else second["dy_spread"])
    )
    return out


def annotate(left: np.ndarray, right: np.ndarray, dx: np.ndarray, dy: np.ndarray,
             info: dict) -> np.ndarray:
    """并排两张图 + 结论文字，存成一张 png 方便看。"""
    h, w = left.shape[:2]
    canvas = np.zeros((h + 90, w * 2, 3), np.uint8)
    canvas[90:, :w] = left
    canvas[90:, w:] = right
    cv2.putText(canvas, "L", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
    cv2.putText(canvas, "R", (w + 10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
    txt = "%s  dx=%s  dy=%s  dy_spread=%s  matches=%d" % (
        info["verdict"],
        "n/a" if info["median_dx"] is None else "%.1f" % info["median_dx"],
        "n/a" if info["median_dy"] is None else "%.1f" % info["median_dy"],
        "n/a" if info["dy_spread"] is None else "%.1f" % info["dy_spread"],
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
