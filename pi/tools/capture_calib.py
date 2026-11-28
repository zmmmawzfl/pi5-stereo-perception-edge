"""采集标定板帧对：当拍当验，只存两只眼都检出完整棋盘的帧。

标定最怕拍完 20 对、到 PC 上一标定才发现只有 9 对能用 ——
pc.calib.calibrate 会**静默跳过**检不出角点的帧。这个工具在 Pi 上边拍边检测，
只落盘合格帧，并实时告诉你 3x3 画面里还缺哪个方向。
两个硬指标：①角点要铺到 9 格里的 8 格（按检测到的角点算，不是棋盘中心）；
②棋盘长边至少占画面宽度的 35%（板太小，焦距/距离/畸变会互相抵消）。
A3 板（300 mm）在 1640 宽、f~1400 时对应 0.6~0.8 m 的距离。

    python -m pi.tools.capture_calib --out data/recordings/calib_board --target 15

只补拍缺的格子（不会动已存的帧，编号接着往下排）：

    python -m pi.tools.capture_calib --out data/recordings/calib_board --resume

先空跑看流程（合成后端没有棋盘，会被全部跳过）：

    python -m pi.tools.capture_calib --out /tmp/calib --backend synthetic --attempts 3

检测用经典 findChessboardCorners（Pi 上 820x616 约 10 ms，1640x1232 约 0.3 s）。
标定本身用的是 SB 检测器，更慢也更宽容；这里宁可严格 —— 废片重拍一张只要 10 秒，
拿边界片去标定的代价是把整批数据作废。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

import cv2
import numpy as np

from pi.capture.factory import build_backend
from shared.config import load_config
from shared.recording import PairRecorder, write_json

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


_ROTATE_CODES = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def rotate_img(img: np.ndarray, deg: int) -> np.ndarray:
    """顺时针旋转 deg 度（0/90/180/270）。只用于**判断**，落盘的帧仍是原始方向。

    支架侧躺时（传感器相对基线转了 90°，排线朝左右），画面是横的：
    不转正的话「把板挪到左上」会指错方向，覆盖网格也不是你看到的那个 3x3。
    """
    d = int(deg) % 360
    if d == 0:
        return img
    if d not in _ROTATE_CODES:
        raise ValueError(f"旋转角只能是 0/90/180/270，收到 {deg}")
    return cv2.rotate(img, _ROTATE_CODES[d])


def _rotation_from_capture(root: str) -> int:
    p = Path(root) / "capture.json"
    if not p.exists():
        return 0
    try:
        return int(json.loads(p.read_text(encoding="utf-8")).get("rotation_deg", 0) or 0) % 360
    except (OSError, ValueError):
        return 0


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


def refine_full(gray: np.ndarray, corners: np.ndarray, scale: float) -> np.ndarray:
    """把降采样图上的角点搬回原分辨率，并在原图上重做亚像素精化。

    经典检测器在 1640x1232 这种大图上对"板占半幅 + 略微失焦"的帧很挑，降到
    半幅反而稳；但标定要的是原分辨率的亚像素角点。所以：粗检在降采样图上做
    （快、宽容），精化回原图做（准）。
    """
    pts = np.asarray(corners, np.float32).reshape(-1, 1, 2)
    if scale and scale != 1.0:
        pts = pts / float(scale)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-3)
    try:
        pts = cv2.cornerSubPix(gray, pts, (7, 7), (-1, -1), criteria)
    except cv2.error:
        pass
    return pts.astype(np.float32)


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


def board_width_px(quad: np.ndarray) -> float:
    """棋盘长边在画面里的长度（px）：q0-q1 是长边，q2-q3 是对边。"""
    q = np.asarray(quad, np.float64)
    return float(0.5 * (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])))


def corner_cells(corners: np.ndarray, width: int, height: int) -> set[tuple[int, int]]:
    """这一帧的角点落在 3x3 的哪些格（角点法覆盖：一个角伸进画面角落就算数）。"""
    pts = np.asarray(corners, np.float64).reshape(-1, 2)
    return {cell_of(float(x), float(y), width, height) for x, y in pts}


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


def pose_signature(quad: np.ndarray) -> tuple[float, float, float, float]:
    """(中心 x, 中心 y, 边长 px, 朝向角度 0..180)。

    朝向用最外圈「上边」的方向算：板绕光轴转多少度，这个角就转多少度。
    """
    q = np.asarray(quad, np.float64)
    edge = q[1] - q[0]
    angle = float(np.degrees(np.arctan2(edge[1], edge[0])) % 180.0)
    center = q.mean(axis=0)
    return float(center[0]), float(center[1]), board_size_px(q), angle


def redundant(quad: np.ndarray, quads: Sequence[np.ndarray],
              width: int, height: int, size_tol: float = 0.12,
              angle_tol: float = 8.0) -> Optional[str]:
    """同一格 + 同一距离 + 同一倾角 = 白拍一张。返回判重的理由，不重复返回 None。"""
    cx, cy, size, ang = pose_signature(quad)
    col, row = cell_of(cx, cy, width, height)
    for other in quads:
        ocx, ocy, osize, oang = pose_signature(other)
        if cell_of(ocx, ocy, width, height) != (col, row):
            continue
        if abs(size - osize) / max(osize, 1e-9) > size_tol:
            continue
        dang = abs(ang - oang) % 180.0
        if min(dang, 180.0 - dang) > angle_tol:
            continue
        return f"同一格（{CELL_NAMES[row][col]}）、距离和倾角都没变"
    return None


def next_hint(cells: Sequence[Sequence[int]], last_size: Optional[float],
              last_fill: Optional[float] = None, min_fill: float = 0.0) -> str:
    """告诉人下一步把板往哪挪：先解决"板太小"，再补空着的格子。"""
    if last_fill is not None and min_fill > 0 and last_fill < min_fill:
        return (f"先把板拿近：现在只占画面宽度的 {last_fill * 100:.0f}%"
                f"（目标 >= {min_fill * 100:.0f}%），A3 板要横跨半个画面；"
                f"距离约 0.6~0.8 m")
    empty = [(r, c) for r in range(3) for c in range(3) if cells[r][c] == 0]
    if not empty:
        if last_size is None:
            return "9 格都有，可以收工"
        return "9 格都有；再补两张更近/更远的换尺度"
    r, c = empty[0]
    where = CELL_NAMES[r][c]
    far = "更远一点" if (last_size or 0) > 400 else "更近一点"
    hint = f"下一步：把板挪到画面{where}，同时{far}（板要平移+倾斜+换距离）"
    col_empty = [sum(1 for rr in range(3) if cells[rr][cc] == 0) for cc in range(3)]
    best = int(np.argmax(col_empty))
    if col_empty[best] >= 2:
        hint += f"\n      {('左','中','右')[best]}边那一列还空着 {col_empty[best]} 格，先把板整体挪过去"
    return hint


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


def load_recorded(root: str, pattern: tuple[int, int], scale: float, rotate: int = 0
                  ) -> tuple[list[np.ndarray], list[np.ndarray], list[str]]:
    """读已有录制目录，恢复每个已存姿态的角点（--resume 用）。

    优先用上次写进 capture.json 的 corners（不用重新检测）；旧版本只存了四角，
    就当四角用（覆盖按棋盘中心算）；都没有就逐张读左图重检。
    返回 (角点列表, 棋盘四角列表, 给人看的说明)。
    """
    notes: list[str] = []
    index = Path(root) / "pairs.jsonl"
    if not index.exists():
        return [], [], ["这个目录里没有 pairs.jsonl，按新 dir 处理"]

    rows: list[dict] = []
    for line in index.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    need = pattern[0] * pattern[1]
    cached_corners = cached_quads = None
    meta = Path(root) / "capture.json"
    if meta.exists():
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
            cached_corners = data.get("corners")
            cached_quads = data.get("quads")
        except (OSError, json.JSONDecodeError):
            cached_corners = cached_quads = None
    if (isinstance(cached_corners, list) and len(cached_corners) == len(rows)
            and all(isinstance(c, list) and len(c) == need for c in cached_corners)):
        corners_list = [np.asarray(c, np.float32).reshape(-1, 2) for c in cached_corners]
        notes.append(f"从 capture.json 恢复 {len(corners_list)} 个已存姿态（含全部角点）")
        return corners_list, [quad_of(c, pattern) for c in corners_list], notes
    if isinstance(cached_quads, list) and len(cached_quads) == len(rows):
        quads = [np.asarray(q, np.float32).reshape(4, 2) for q in cached_quads]
        notes.append("capture.json 里只有四角（旧版本），覆盖暂按棋盘中心算")
        return [], quads, notes

    corners_list: list[np.ndarray] = []
    missing = 0
    for rec in rows:
        rel = rec.get("left")
        img = cv2.imread(str(Path(root) / rel), cv2.IMREAD_GRAYSCALE) if rel else None
        if img is None:
            missing += 1
            continue
        img = rotate_img(img, rotate)
        corners = detect(downscale(img, scale), pattern)
        if corners is None:
            missing += 1
            continue
        corners = refine_full(img, corners, scale)
        corners_list.append(corners.reshape(-1, 2))
    notes.append(f"从已有 {len(rows)} 对里恢复 {len(corners_list)} 个姿态")
    if missing:
        notes.append(f"{missing} 张读不出角点（缺文件或板出画），续拍时可能重复存同一姿态")
    return corners_list, [quad_of(c, pattern) for c in corners_list], notes


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="采集标定板帧对（当拍当验）")
    ap.add_argument("--out", required=True, help="录制目录")
    ap.add_argument("--target", type=int, default=15, help="合格帧对数目标，默认 15")
    ap.add_argument("--attempts", type=int, default=600,
                    help="最多拍多少次，默认 600（配合 --interval 0.4 约 4 分钟）")
    ap.add_argument("--interval", type=float, default=0.4,
                    help="每次尝试之间至少隔多少秒，默认 0.4：给人留出挪板的时间；0 = 不限速")
    ap.add_argument("--pattern", default="9x6", help="内角点，默认 9x6")
    ap.add_argument("--scale", type=float, default=0.5, help="检测降采样比例，默认 0.5")
    ap.add_argument("--width", type=int, default=1640, help="采集宽度，默认 1640")
    ap.add_argument("--height", type=int, default=1232, help="采集高度，默认 1232")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--backend", default="auto", choices=["auto", "picamera2", "synthetic"])
    ap.add_argument("--jpeg", action="store_true", help="默认 PNG 无损；加此项存 JPEG")
    ap.add_argument("--min-cells", type=int, default=8,
                    help="至少要有几格被覆盖才收工，默认 8（和 PC 端 tools.check_calib 的"
                         " 8/9 要求对齐，9 = 全铺满）；收够 --target 对但格子不够时会继续拍")
    ap.add_argument("--resume", action="store_true",
                    help="接着已有目录继续拍（只补缺的格子，不清空已存的帧）")
    ap.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=None,
                    help="判断覆盖/给提示前把画面顺时针转多少度（支架侧躺、排线朝左右时用 90）。"
                         "落盘的帧仍是原始方向；角度写进 capture.json，标定时自动沿用")
    ap.add_argument("--min-fill", type=float, default=0.35,
                    help="棋盘长边至少占画面宽度的比例，默认 0.35（0 = 不检查）。"
                         "板太小的话焦距/距离/畸变能互相抵消，标出来的参数不可信；"
                         "A3 板在 1640 宽下约占 0.6~0.8 m 距离")
    ap.add_argument("--min-move", type=float, default=20.0,
                    help="与已存任意一帧的棋盘角点平均位移小于这个值（px）就跳过，"
                         "防止静止场景重复存同一姿态；0 = 不检查，默认 20")
    ap.add_argument("--max-skew-ms", type=float, default=1000.0,
                    help="时间戳差上限，默认 1000（棋盘静止，帧同步不影响标定）；"
                         "要卡同步就传 25")
    args = ap.parse_args(argv)

    cols, rows = (int(x) for x in args.pattern.lower().split("x"))
    pattern = (cols, rows)

    rotate = args.rotate
    if rotate is None:
        rotate = _rotation_from_capture(args.out)
        rot_src = "capture.json"
    else:
        rot_src = "--rotate"
    args.rotate = rotate
    eval_w, eval_h = (args.height, args.width) if rotate in (90, 270) else (args.width, args.height)
    if rotate:
        print(f"判断覆盖前把画面顺时针转 {rotate}°（来源：{rot_src}；落盘的帧仍是原始方向）",
              flush=True)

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
    image_format = "jpg" if args.jpeg else "png"
    recorder = PairRecorder(args.out, image_format=image_format)
    sleep = time.sleep
    cells = [[0] * 3 for _ in range(3)]
    attempts = accepted = 0
    left_miss = right_miss = 0
    dupes = 0
    sizes: list[float] = []
    fills: list[float] = []
    quads: list[np.ndarray] = []
    corners_list: list[np.ndarray] = []

    if args.resume:
        corners_list, quads, notes = load_recorded(args.out, pattern, args.scale, rotate)
        for note in notes:
            print("      " + note, flush=True)
        for i, quad in enumerate(quads):
            if i < len(corners_list):
                hits = corner_cells(corners_list[i], eval_w, eval_h)
            else:
                cx, cy = quad.mean(axis=0)
                hits = {cell_of(cx, cy, eval_w, eval_h)}
            for col, row in hits:
                cells[row][col] += 1
            sizes.append(board_size_px(quad))
            fills.append(board_width_px(quad) / max(eval_w, 1))
        accepted = len(quads)
        filled_now = sum(1 for r in range(3) for c in range(3) if cells[r][c] > 0)
        best_now = f"、最大占宽 {max(fills) * 100:.0f}%" if fills else ""
        print(f"      续拍：已有 {accepted} 对、覆盖 {filled_now}/9 格{best_now}；"
              f"还差 {max(args.target - accepted, 0)} 对、"
              f"{max(args.min_cells - filled_now, 0)} 格", flush=True)
        if accepted:
            print_grid(cells)
            print("      " + next_hint(cells, sizes[-1] if sizes else None,
                                         fills[-1] if fills else None, args.min_fill), flush=True)

    print(f"目标 {args.target} 对 / 至少 {args.min_cells} 格 / 板占宽 >= {args.min_fill * 100:.0f}%；"
          f"每 {args.interval:.1f}s 取一帧，最多 {args.attempts} 次。", flush=True)
    print("      开始后请一直移动标定板：平移换格子、前后换大小、倾斜换角度；", flush=True)
    print("      板站着不动只会被当成重复姿态跳过（不会存）。", flush=True)
    backend.start()
    stall = 0
    try:
        while attempts < args.attempts:
            filled_now = sum(1 for r in range(3) for c in range(3) if cells[r][c] > 0)
            fill_ok = args.min_fill <= 0 or (bool(fills) and max(fills) >= args.min_fill)
            if accepted >= args.target and filled_now >= args.min_cells and fill_ok:
                break
            if args.interval > 0:
                sleep(args.interval)
            pair = backend.read()
            attempts += 1
            gl = rotate_img(to_gray(pair.left), args.rotate)
            gr = rotate_img(to_gray(pair.right), args.rotate)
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
                stall += 1
                if stall % 5 == 0:
                    print("      " + next_hint(cells, sizes[-1] if sizes else None,
                                               fills[-1] if fills else None, args.min_fill), flush=True)
                continue

            # 角点搬回原分辨率再做亚像素精化：标定用的就是这套坐标
            cl = refine_full(gl, cl, args.scale)
            cr = refine_full(gr, cr, args.scale)
            # 姿态一律按**左目**算：右目被基线平移了几百像素（视差），拿它定格子会让
            # 「板在画面右侧」被判成中间、左侧的点被判成右边，提示就指错方向了。
            corners_l = np.asarray(cl, np.float64).reshape(-1, 2)
            quad = quad_of(corners_l, pattern)
            why_dup = None
            if args.min_move > 0:
                move = nearest_move(quad, quads)
                if move < args.min_move:
                    why_dup = f"和已存帧几乎同一姿态（角点平均只动 {move:.0f} px，要求 ≥ {args.min_move:.0f}）"
            if why_dup is None:
                why_dup = redundant(quad, quads, gl.shape[1], gl.shape[0])
            if why_dup is not None:
                dupes += 1
                stall += 1
                print(f"[{attempts:3d}] 跳过  {why_dup}", flush=True)
                if stall % 5 == 0:
                    print("      " + next_hint(cells, sizes[-1] if sizes else None,
                                               fills[-1] if fills else None, args.min_fill), flush=True)
                continue
            stall = 0
            size = board_size_px(quad)
            fill = board_width_px(quad) / max(gl.shape[1], 1)
            for col, row in corner_cells(corners_l, gl.shape[1], gl.shape[0]):
                cells[row][col] += 1
            sizes.append(size)
            fills.append(fill)
            quads.append(quad)
            corners_list.append(corners_l)
            recorder.add(pair.left, pair.right, pair.ts_left_ns, pair.ts_right_ns,
                         pair.pair_id, seq=accepted)
            accepted += 1
            print(
                f"[{attempts:3d}] 存   左{len(cl)} 右{len(cr)}  {size:5.0f}px  "
                f"占宽{fill * 100:3.0f}%   已存 {accepted}/{args.target}",
                flush=True,
            )
            filled_after = sum(1 for rr in range(3) for cc in range(3) if cells[rr][cc] > 0)
            if (accepted >= args.target and filled_after >= args.min_cells
                    and (args.min_fill <= 0 or max(fills) >= args.min_fill)):
                print("      收满：对数与格子都够了，停。", flush=True)
                print_grid(cells)
                break
            if accepted % 3 == 0:
                print_grid(cells)
                print("      " + grid_hint(cells), flush=True)
                print("      " + next_hint(cells, size, fill, args.min_fill), flush=True)
    finally:
        backend.close()
        recorder.close()

    print("")
    print_grid(cells)
    print("      " + grid_hint(cells))
    if sizes:
        span = max(sizes) / max(min(sizes), 1e-9)
        print(f"      棋盘尺寸 {min(sizes):.0f}..{max(sizes):.0f} px（跨度 {span:.2f}x）"
              f"、最大占宽 {max(fills) * 100:.0f}%")
    filled = sum(1 for r in range(3) for c in range(3) if cells[r][c] > 0)
    fill_ok = args.min_fill <= 0 or (bool(fills) and max(fills) >= args.min_fill)
    if accepted == 0:
        print("没有合格帧：确认标定板平整、光照均匀、整块板都在画面里。")
    elif accepted < args.target:
        print(f"只收够 {accepted} 对（目标 {args.target}）。")
    elif filled >= args.min_cells and fill_ok:
        print(f"      收工：{accepted} 对、覆盖 {filled}/9 格、最大占宽 {max(fills) * 100:.0f}%、"
              f"尺寸 {min(sizes):.0f}..{max(sizes):.0f} px。")
        print(f"      下一步（在 PC 上）：python -m tools.check_calib --root {args.out}")
    if dupes >= 5:
        print(f"      跳过重复姿态 {dupes} 帧 —— 板要动起来：平移、倾斜、前后远近都要有。")
    if 0 < accepted and (filled < args.min_cells or not fill_ok):
        print("")
        if filled < args.min_cells:
            print(f"      ⚠ 角点只覆盖 {filled}/9 格（要求 ≥ {args.min_cells}），这批图还不够标定。")
        if not fill_ok:
            print(f"      ⚠ 板最大只占画面宽度 {max(fills) * 100:.0f}%（要求 ≥ {args.min_fill * 100:.0f}%）："
                  f"拿近到 0.6~0.8 m，让 300 mm 长边横跨半个画面。")
        print(f"      ⚠ 别删：直接补拍 —— python -m pi.tools.capture_calib "
              f"--out {args.out} --resume")
        print("      ⚠ 移动幅度要大到棋盘角能伸进另一个格子；同一格里换距离/倾角也算新姿态。")
    if right_miss >= 3 and right_miss > 2 * max(left_miss, 1):
        print(f"      右目失败 {right_miss} 次、左目 {left_miss} 次 —— 先查右目对焦/曝光。")

    write_json(
        f"{args.out}/capture.json",
        {
            "attempts": attempts,
            "accepted": accepted,
            "skipped_duplicate": dupes,
            "min_move_px": args.min_move,
            "rotation_deg": int(args.rotate) % 360,
            "interval_s": args.interval,
            "resumed": bool(args.resume),
            "cells_filled": filled,
            "min_cells": args.min_cells,
            "usable": bool(accepted >= min(args.target, 15) and filled >= args.min_cells
                           and (args.min_fill <= 0 or (bool(fills) and max(fills) >= args.min_fill))),
            "min_fill": args.min_fill,
            "fill_pct": {
                "max": round(max(fills) * 100, 1) if fills else 0.0,
            },
            "target": args.target,
            "pattern": list(pattern),
            "cells": cells,
            "size_px": {
                "min": round(min(sizes), 1) if sizes else 0.0,
                "max": round(max(sizes), 1) if sizes else 0.0,
            },
            "left_miss": left_miss,
            "right_miss": right_miss,
            "format": image_format,
            "image_size": [args.width, args.height],
            "image_size_eval": [eval_w, eval_h],
            "quads": [[[round(float(x), 1), round(float(y), 1)] for x, y in np.asarray(q)]
                      for q in quads],
            "corners": [[[round(float(x), 1), round(float(y), 1)] for x, y in np.asarray(c)]
                        for c in corners_list],
        },
    )
    print(f"完成：{accepted} 对 -> {args.out}")
    print("下一步（在 PC 上）：python -m tools.check_calib --root <这个目录> --montage runs/calib_coverage.png")
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main())
