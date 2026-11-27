"""双目装配体检：拍一对图，量「基线在画面里朝哪、两只模组有没有互差 90°/180°」。

为什么需要：v4 支架的 4 个立柱孔位是 13.25×21 的对称布局，模组只能以 0°
或 180° 装上；如果两只模组面对面装，两个传感器就绕光轴差了 180°，图像一正
一倒 —— 标定和 SGBM 都会失败，但现场看不出来。

做法（2026-11-28 第二版）：SIFT 互匹配后，把右图的点按 0°/90°/180°/270° 分别
逆映射回左图坐标，看哪个假设下**垂直于基线那一轴的离散**最小。

为什么是「垂直那一轴」：基线上的位移（视差）本来就随深度铺开几百 px，不能拿来
判对齐；真正该接近常数的是另一轴。而且**整机一起侧放 90° 时基线在画面里是竖直
的**（实测：棋盘四角 dx≈10 px、dy≈83 px）——这时基线沿 y、垂直轴是 x，判据要
跟着换轴。上一版只看 dy，遇到侧放的支架会误报「装歪了」。

阈值按画面尺寸缩放：垂直轴离散 > 0.6% 只警告，> 2% 才判 tilted 要重装 ——
真机上两只模组差零点几度是打印公差，标定吸收得掉，不该劝用户拆机重装。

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
ROT_WIN_RATIO = 3.0       # 某个旋转假设的垂直轴离散比第二名小这么多倍，才算赢
RESID_WARN_FRAC = 0.006   # 垂直轴离散 > 画面（该轴）尺寸的 0.6% → 警告「两只不平行」
RESID_FAIL_FRAC = 0.020   # > 2% 才算真的装歪了（要重装）
OFFSET_WARN_FRAC = 0.030  # 垂直轴偏移中位 > 该轴尺寸的 3% → 警告「等高没做好」
DEFAULT_PIXEL_UM = 2.24   # IMX219 在 1640x1232（2x2 binning）下的像元边长，用于 px→mm
FLAT_SCENE_PX = 0.8       # 两轴离散都小于它 → 场景没有前后景，基线方向只能靠中位猜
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
    """按某个旋转假设把右图点转回来，统计两轴的位移中位/离散，并算垂直轴残差。"""
    q = unrotate_right(p2, angle, w, h)
    if len(q) == 0:
        return {"angle": angle, "n": 0, "n_in": 0, "mdx": None, "dx_spread": None,
                "mdy": None, "dy_spread": None, "resid": None, "axis": None}
    dx = q[:, 0] - p1[:, 0]
    dy = q[:, 1] - p1[:, 1]
    mdx, dx_spread = _med_mad(dx)
    mdy, dy_spread = _med_mad(dy)
    # 基线轴就是位移**随深度变化**的那一轴（离散大）；固定偏移不算视差。
    # 场景没有前后景时两轴离散都接近 0，那时只能退化成比中位。
    flat = max(dx_spread, dy_spread) < FLAT_SCENE_PX
    if flat:
        axis = "x" if abs(mdx) >= abs(mdy) else "y"
    else:
        axis = "x" if dx_spread >= dy_spread else "y"
    resid = dy_spread if axis == "x" else dx_spread
    n_in = int(np.count_nonzero(np.abs(dy - mdy) <= 3.0))
    return {"angle": angle, "n": int(len(q)), "n_in": n_in, "mdx": mdx,
            "dx_spread": dx_spread, "mdy": mdy, "dy_spread": dy_spread,
            "resid": resid, "axis": axis, "flat": bool(flat)}


def summarize(left: np.ndarray, right: np.ndarray, max_features: int = 4000,
              pixel_um: float = DEFAULT_PIXEL_UM) -> dict:
    """判定：基线方向 / 两模组互差 180°/90° / 垂直轴对不齐 / 点数不足。"""
    h, w = left.shape[:2]
    p1, p2 = match_kp(left, right, max_features)
    n = int(len(p1))
    scores = [epipolar_info(p1, p2, a, w, h) for a in ROTATIONS]
    by_angle = {s["angle"]: s for s in scores}
    s0 = by_angle[0]

    out = {
        "size": [int(w), int(h)],
        "matches": n,
        "hypotheses": [
            {"angle": s["angle"], "axis": s["axis"],
             "resid": None if s["resid"] is None else round(s["resid"], 3),
             "dx_spread": None if s["dx_spread"] is None else round(s["dx_spread"], 3),
             "dy_spread": None if s["dy_spread"] is None else round(s["dy_spread"], 3),
             "median_dx": None if s["mdx"] is None else round(s["mdx"], 2),
             "median_dy": None if s["mdy"] is None else round(s["mdy"], 2)}
            for s in scores
        ],
        "warnings": [],
        "pixel_um": pixel_um,
    }

    if n < MIN_MATCHES:
        out["verdict"] = "too_few_matches"
        out["message"] = (
            "只匹配到 %d 个点，判不了。换一个有纹理的场景（标定板、书架、窗外），"
            "退到 0.8–2 m 再拍；纯色墙面/桌面、镜头贴桌子都不行。" % n
        )
        return out

    ranked = sorted((s for s in scores if s["resid"] is not None),
                    key=lambda s: s["resid"])
    best = ranked[0]
    second = ranked[1] if len(ranked) > 1 else None
    axis = best["axis"]
    perp_dim = h if axis == "x" else w          # 垂直轴在画面里的尺寸
    perp_med = best["mdy"] if axis == "x" else best["mdx"]
    disp_med = best["mdx"] if axis == "x" else best["mdy"]
    disp_spread = best["dx_spread"] if axis == "x" else best["dy_spread"]
    warn_px = RESID_WARN_FRAC * perp_dim
    fail_px = RESID_FAIL_FRAC * perp_dim

    out.update({
        "best_angle": best["angle"],
        "baseline_axis": axis,
        "epipolar_resid": round(best["resid"], 2),
        "epipolar_resid_frac": round(best["resid"] / perp_dim, 4),
        "resid_warn_px": round(warn_px, 2),
        "resid_fail_px": round(fail_px, 2),
        "median_dx": round(best["mdx"], 2),
        "median_dy": round(best["mdy"], 2),
        "dx_spread": round(best["dx_spread"], 2),
        "dy_spread": round(best["dy_spread"], 2),
        "disparity_px": round(max(abs(disp_med), disp_spread), 2),
        "perp_offset_px": round(perp_med, 2),
    })

    clear_win = (second is None) or (second["resid"] >= ROT_WIN_RATIO * best["resid"])

    if best["angle"] == 180 and clear_win:
        out["verdict"] = "flipped_180"
        out["message"] = (
            "两只模组的图像互差 180°（右图转回 180° 后垂直轴离散 %.1f px，原样 %.1f px）。"
            "把其中一只模组原地转 180° 重装（两只排线座朝同一侧），让两个传感器的「上」是同一边。"
            % (best["resid"], s0["resid"] if s0["resid"] is not None else float("nan"))
        )
        return out

    if best["angle"] in (90, 270) and clear_win:
        out["verdict"] = "rotated_90"
        out["message"] = (
            "两只模组在支架上互差 %d°（右图转回后垂直轴离散 %.1f px）。两只都拆下来，"
            "让排线座朝同一侧、孔距的 13.25 边横着放。" % (best["angle"], best["resid"])
        )
        return out

    if best["resid"] > fail_px:
        out["verdict"] = "tilted"
        out["message"] = (
            "四个旋转假设都对不齐极线（最好的 %d° 也有 %.1f px 垂直轴离散，超过该轴尺寸的 %.1f%%）"
            "——不是绕光轴转的问题，而是两只模组的俯仰/滚转差得太多（缺一角没拧到底、打印件"
            "两侧高度不同、立板翘了）。先目测两张图的同一水平线，重装一次再测。"
            % (best["angle"], best["resid"], 100.0 * RESID_FAIL_FRAC)
        )
        return out

    if best.get("flat"):
        out["warnings"].append(
            "场景没有前后景（两轴离散都小于 %.1f px），基线方向只能靠位移中位判断，"
            "有可能把「固定偏移」当成视差。要确证请换一个有远近层次的场景（斜着的书架、"
            "桌面 + 远处墙面）。" % FLAT_SCENE_PX)

    # 指向：垂直轴的偏移换算成 mm，只在超过 3% 时提一句（标定能吸收）
    perp_mm = abs(perp_med) * pixel_um / 1000.0
    if abs(perp_med) > OFFSET_WARN_FRAC * perp_dim:
        out["warnings"].append(
            "垂直轴（%s 方向）有 %.1f px 的固定偏移（≈ %.2f mm，按像元 %.2f µm 折算）："
            "相当于两只模组一边高一边低。标定会把它吸收掉，不用重装，只损失一点有效画面。"
            % (axis, perp_med, perp_mm, pixel_um))
    if warn_px < best["resid"] <= fail_px:
        out["warnings"].append(
            "极线不算严格平行：%s 方向离散 %.1f px（该轴尺寸的 %.1f%%）。这是两只模组之间"
            "零点几度的差，标定能吸收，达不到要重装的程度。"
            % (axis, best["resid"], 100.0 * best["resid"] / perp_dim))

    disp = max(abs(disp_med), disp_spread)
    if disp < 0.8:
        out["verdict"] = "no_disparity"
        out["message"] = (
            "极线对齐（%s 方向离散 %.1f px），但量不到视差（基线方向位移中位 %.2f px、离散 %.2f px）"
            "：场景太远或太单调。退到 0.5–1.5 m 对准有纹理的物体再试。" % (axis, best["resid"], disp_med, disp_spread)
        )
        return out

    if axis == "x":
        out["verdict"] = "baseline_along_x"
        out["message"] = (
            "极线对齐（y 方向离散 %.1f px），视差沿 x 铺开（中位 %.2f px、离散 %.2f px）——"
            "基线方向正确，可以拿去标定。" % (best["resid"], disp_med, disp_spread)
        )
        return out

    out["verdict"] = "baseline_along_y"
    out["message"] = (
        "极线对齐（x 方向离散 %.1f px），但视差沿 **y** 铺开（中位 %.2f px、离散 %.2f px）——"
        "说明整套支架（两只一起）侧转了 90°，不是装反、也不需要拆模组。标定照样成立，"
        "只是校正后的图像相对世界是躺倒的。想让画面直立，把支架整体立起来再测一次即可。"
        % (best["resid"], disp_med, disp_spread)
    )
    return out


def _detect_board(gray: np.ndarray, pattern: Tuple[int, int], scale: float = 0.5):
    """经典棋盘检测（半分辨率，1640x1232 约 0.3 s）。返回 (corners(N,2) 全分辨率坐标, 缩放比)。"""
    flags = (cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE
             | cv2.CALIB_CB_FAST_CHECK)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, corners = cv2.findChessboardCorners(small, pattern, flags=flags)
    if not ok or corners is None or len(corners) != pattern[0] * pattern[1]:
        return None, scale
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-3)
    corners = cv2.cornerSubPix(small, corners, (5, 5), (-1, -1), crit)
    return corners.reshape(-1, 2).astype(np.float32) / scale, scale


def board_baseline(left: np.ndarray, right: np.ndarray, pattern: Tuple[int, int],
                   square_mm: float, nominal_mm: float = 80.0) -> dict:
    """用画面里的标定板反推基线长度：已知方格边长，两块板的视差就能换算成毫米。

    原理：长边 8 格 = 8*square_mm，在左图里量出它有多少像素 (L_px)，四角的视差中位 d
    满足 d = B * L_px / (8*square_mm)，于是 B = d * 8*square_mm / L_px
    —— 与焦距、距离都无关。这是「打印件基线是不是真的 80 mm」的独立体检。
    """
    gl = left if left.ndim == 2 else cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    gr = right if right.ndim == 2 else cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
    cl, _ = _detect_board(gl, pattern)
    cr, _ = _detect_board(gr, pattern)
    if cl is None or cr is None:
        return {"found": False,
                "why": "左/右至少有一只没检出完整棋盘" if cl is None or cr is None else ""}
    long_px = float(np.linalg.norm(cl[pattern[0] - 1] - cl[0]))     # 沿 9 那一轴 8 格
    if long_px < 20:
        return {"found": False, "why": "棋盘太小（%.0f px），离远点再测" % long_px}
    d = float(np.median(np.linalg.norm(cr - cl, axis=1)))
    baseline_mm = d * 8.0 * square_mm / long_px
    return {"found": True, "board_long_px": round(long_px, 1), "disparity_px": round(d, 2),
            "baseline_mm": round(baseline_mm, 1), "nominal_mm": nominal_mm,
            "ratio": round(baseline_mm / nominal_mm, 3) if nominal_mm else None}


def annotate(left: np.ndarray, right: np.ndarray, dx: np.ndarray, dy: np.ndarray,
             info: dict) -> np.ndarray:
    """并排两张图 + 结论文字，存成一张 png 方便看。"""
    h, w = left.shape[:2]
    canvas = np.zeros((h + 90, w * 2, 3), np.uint8)
    canvas[90:, :w] = left
    canvas[90:, w:] = right
    cv2.putText(canvas, "L", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
    cv2.putText(canvas, "R", (w + 10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 2)
    txt = "%s  axis=%s  dx=%s  dy=%s  resid=%s  matches=%d" % (
        info["verdict"],
        info.get("baseline_axis", "n/a"),
        "n/a" if info["median_dx"] is None else "%.1f" % info["median_dx"],
        "n/a" if info["median_dy"] is None else "%.1f" % info["median_dy"],
        "n/a" if info.get("epipolar_resid") is None else "%.1f" % info["epipolar_resid"],
        info["matches"],
    )
    cv2.putText(canvas, txt, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return canvas


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="双目装配体检：基线方向 / 模组是否装反")
    ap.add_argument("--backend", default="picamera2")
    ap.add_argument("--width", type=int, default=1640)
    ap.add_argument("--height", type=int, default=1232)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--max-skew-ms", type=float, default=1.0,
                    help="只挑时间戳差小于它的那一对；静态场景可以加 --ignore-skew")
    ap.add_argument("--ignore-skew", action="store_true")
    ap.add_argument("--max-features", type=int, default=4000)
    ap.add_argument("--pixel-um", type=float, default=DEFAULT_PIXEL_UM,
                    help="像元边长（µm），只用于把 px 换算成 mm；1640x1232 默认 2.24")
    ap.add_argument("--board", default="9x6",
                    help="画面里有标定板就填内角点数（默认 9x6），顺便反推基线；none 跳过")
    ap.add_argument("--square-mm", type=float, default=30.0)
    ap.add_argument("--nominal-baseline-mm", type=float, default=80.0)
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
    info = summarize(left, right, args.max_features, args.pixel_um)
    if args.board and args.board.lower() != "none":
        pat = tuple(int(v) for v in args.board.lower().split("x"))
        info["board"] = board_baseline(left, right, pat, args.square_mm,
                                       args.nominal_baseline_mm)
        if info["board"].get("found"):
            ratio = info["board"]["ratio"]
            if ratio is not None and abs(ratio - 1.0) > 0.25:
                info["warnings"].append(
                    "用画面里的标定板反推出的基线是 %.1f mm（标称 %.0f mm，差 %+.0f%%）："
                    "打印件缩放不对、或者两块板没装到 80 mm 的孔位。标定前先查这个。"
                    % (info["board"]["baseline_mm"], args.nominal_baseline_mm,
                       100.0 * (ratio - 1.0)))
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
    return 0 if info["verdict"] in ("baseline_along_x", "baseline_along_y") else 1


if __name__ == "__main__":
    raise SystemExit(main())
