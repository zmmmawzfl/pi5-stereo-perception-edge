"""采集标定板帧对：当拍当验，只存两只眼都检出完整棋盘的帧。

标定最怕拍完 20 对、到 PC 上一标定才发现只有 9 对能用 ——
pc.calib.calibrate 会**静默跳过**检不出角点的帧。这个工具在 Pi 上边拍边检测，
只落盘合格帧，并实时告诉你 3x3 画面里还缺哪个方向：

    python -m pi.tools.capture_calib --out data/recordings/calib_board --target 15

先空跑看流程（合成后端没有棋盘，会被全部跳过）：

    python -m pi.tools.capture_calib --out /tmp/calib --backend synthetic --attempts 3

检测用经典 findChessboardCorners（Pi 上 820x616 约 10 ms，1640x1232 约 0.3 s）。
标定本身用的是 SB 检测器，更慢也更宽容；这里宁可严格 —— 废片重拍一张只要 10 秒，
拿边界片去标定的代价是把整批数据作废。
"""
from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

import cv2
import numpy as np

from pi.capture.factory import build_backend
from pi.stream.publisher import FilePublisher
from shared.config import load_config
from shared.recording import write_json

CLASSIC_FLAGS = (
    cv2.CALIB_CB_ADAPTIVE_THRESH
    | cv2.CALIB_CB_NORMALIZE_IMAGE
    | cv2.CALIB_CB_FAST_CHECK
)
CELL_NAMES = (
    ("左上", "中上", "右上"),
    ("左中", "正中", "右中"),
    ("左下", "中下", "右下"),
)


def to_gray(img: np.ndarray) -> np.ndarray:
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def downscale(gray: np.ndarray, scale: float) -> np.ndarray:
    if not scale or scale == 1.0:
        return gray
    size = (max(int(gray.shape[1] * scale), 40), max(int(gray.shape[0] * scale), 40))
    return cv2.resize(gray, size, interpolation=cv2.INTER_AREA)


def detect(gray: np.ndarray, pattern: tuple[int, int]) -> Optional[np.ndarray]:
    """返回 (N,1,2) float32 角点，检不全就返回 None。"""
    found, corners = cv2.findChessboardCorners(gray, pattern, flags=CLASSIC_FLAGS)
    if not found or corners is None or len(corners) != pattern[0] * pattern[1]:
        return None
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-3)
    corners = cv2.cornerSubPix(gray, corners, (5, 5), (-1, -1), criteria)
    return corners.astype(np.float32)


def quad_of(corners: np.ndarray, pattern: tuple[int, int]) -> np.ndarray:
    """棋盘最外圈四角。"""
    cols, rows = pattern
    pts = np.asarray(corners, np.float32).reshape(-1, 2)
    return pts[[0, cols - 1, cols * rows - 1, cols * (rows - 1)]]


def board_size_px(quad: np.ndarray) -> float:
    q = np.asarray(quad, np.float64)
    x, y = q[:, 0], q[:, 1]
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    return float(np.sqrt(max(area, 1e-9)))


def nearest_move(quad: np.ndarray, quads: Sequence[np.ndarray]) -> float:
    """这一帧的棋盘四角，离已存所有帧最近的那个姿态有多远（角点平均位移，px）。

    没有已存帧时返回 inf。静止场景下反复按快门会存进一堆同一个姿态的帧，
    标定时它们只能提供同一个方程，等于白拍 —— 用这个距离挡掉。
    """
    if not quads:
        return float("inf")
    q = np.asarray(quad, np.float64)
    best = float("inf")
    for other in quads:
        d = float(np.mean(np.linalg.norm(q - np.asarray(other, np.float64), axis=1)))
        best = min(best, d)
    return best


def cell_of(cx: float, cy: float, width: int, height: int) -> tuple[int, int]:
    """棋盘中心落在 3x3 的哪一格，返回 (列, 行)，行 0 = 上。"""
    col = min(max(int(cx / (width / 3.0)), 0), 2)
    row = min(max(int(cy / (height / 3.0)), 0), 2)
    return col, row


def grid_hint(cells: Sequence[Sequence[int]]) -> str:
    empty = [CELL_NAMES[r][c] for r in range(3) for c in range(3) if cells[r][c] == 0]
    if not empty:
        return "9 格都有，可以收工"
    return "还空着：" + "、".join(empty)


def print_grid(cells: Sequence[Sequence[int]]) -> None:
    for r in range(3):
        print("      " + "".join(("●" if cells[r][c] else "·") + "  " for c in range(3)))


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="采集标定板帧对（当拍当验）")
    ap.add_argument("--out", required=True, help="录制目录")
    ap.add_argument("--target", type=int, default=15, help="合格帧对数目标，默认 15")
    ap.add_argument("--attempts", type=int, default=120, help="最多拍多少次，默认 120")
    ap.add_argument("--pattern", default="9x6", help="内角点，默认 9x6")
    ap.add_argument("--scale", type=float, default=0.5, help="检测降采样比例，默认 0.5")
    ap.add_argument("--width", type=int, default=1640, help="采集宽度，默认 1640")
    ap.add_argument("--height", type=int, default=1232, help="采集高度，默认 1232")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--backend", default="auto", choices=["auto", "picamera2", "synthetic"])
    ap.add_argument("--jpeg", action="store_true", help="默认 PNG 无损；加此项存 JPEG")
    ap.add_argument("--min-move", type=float, default=20.0,
                    help="与已存任意一帧的棋盘角点平均位移小于这个值（px）就跳过，"
                         "防止静止场景重复存同一姿态；0 = 不检查，默认 20")
    ap.add_argument("--max-skew-ms", type=float, default=1000.0,
                    help="时间戳差上限，默认 1000（棋盘静止，帧同步不影响标定）；"
                         "要卡同步就传 25")
    args = ap.parse_args(argv)

    cols, rows = (int(x) for x in args.pattern.lower().split("x"))
    pattern = (cols, rows)

    cfg = load_config(
        None,
        {
            "camera.backend": args.backend,
            "camera.fps": args.fps,
            "camera.width": args.width,
            "camera.height": args.height,
            "camera.max_skew_ms": args.max_skew_ms,
        },
    )
    backend = build_backend(cfg)
    pub = FilePublisher(args.out, image_format="jpg" if args.jpeg else "png")
    cells = [[0] * 3 for _ in range(3)]
    attempts = accepted = 0
    left_miss = right_miss = 0
    dupes = 0
    sizes: list[float] = []
    quads: list[np.ndarray] = []

    backend.start()
    try:
        while accepted < args.target and attempts < args.attempts:
            pair = backend.read()
            attempts += 1
            gl = to_gray(pair.left)
            gr = to_gray(pair.right)
            cl = detect(downscale(gl, args.scale), pattern)
            cr = detect(downscale(gr, args.scale), pattern)
            if cl is None or cr is None:
                why = []
                if cl is None:
                    why.append("左目未检出")
                    left_miss += 1
                if cr is None:
                    why.append("右目未检出")
                    right_miss += 1
                print(f"[{attempts:3d}] 跳过  {' / '.join(why)}", flush=True)
                continue

            inv = 1.0 / args.scale if args.scale else 1.0
            quad = quad_of(cr, pattern) * inv
            if args.min_move > 0:
                move = nearest_move(quad, quads)
                if move < args.min_move:
                    dupes += 1
                    print(
                        f"[{attempts:3d}] 跳过  和已存帧几乎同一姿态"
                        f"（角点平均只动 {move:.0f} px，要求 ≥ {args.min_move:.0f}）",
                        flush=True,
                    )
                    continue
            size = board_size_px(quad)
            cx, cy = quad.mean(axis=0)
            col, row = cell_of(cx, cy, gl.shape[1], gl.shape[0])
            cells[row][col] += 1
            sizes.append(size)
            quads.append(quad)
            pub.publish(pair)
            accepted += 1
            print(
                f"[{attempts:3d}] 存   左{len(cl)} 右{len(cr)}  {size:5.0f}px  "
                f"{CELL_NAMES[row][col]}   已存 {accepted}/{args.target}",
                flush=True,
            )
            if accepted % 3 == 0:
                print_grid(cells)
                print("      " + grid_hint(cells), flush=True)
    finally:
        backend.close()
        pub.close()

    print("")
    print_grid(cells)
    print("      " + grid_hint(cells))
    if sizes:
        span = max(sizes) / max(min(sizes), 1e-9)
        print(f"      棋盘尺寸 {min(sizes):.0f}..{max(sizes):.0f} px（跨度 {span:.2f}x）")
    if accepted == 0:
        print("没有合格帧：确认标定板平整、光照均匀、整块板都在画面里。")
    elif accepted < args.target:
        print(f"只收够 {accepted} 对（目标 {args.target}）。")
    if dupes >= 5:
        print(f"      跳过重复姿态 {dupes} 帧 —— 板要动起来：平移、倾斜、前后远近都要有。")
    if right_miss >= 3 and right_miss > 2 * max(left_miss, 1):
        print(f"      右目失败 {right_miss} 次、左目 {left_miss} 次 —— 先查右目对焦/曝光。")

    write_json(
        f"{args.out}/capture.json",
        {
            "attempts": attempts,
            "accepted": accepted,
            "skipped_duplicate": dupes,
            "min_move_px": args.min_move,
            "target": args.target,
            "pattern": list(pattern),
            "cells": cells,
            "size_px": {
                "min": round(min(sizes), 1) if sizes else 0.0,
                "max": round(max(sizes), 1) if sizes else 0.0,
            },
            "left_miss": left_miss,
            "right_miss": right_miss,
            "format": "jpg" if args.jpeg else "png",
            "image_size": [args.width, args.height],
        },
    )
    print(f"完成：{accepted} 对 -> {args.out}")
    print("下一步（在 PC 上）：python -m tools.check_calib --root <这个目录> --montage runs/calib_coverage.png")
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main())
