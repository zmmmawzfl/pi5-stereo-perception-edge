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
import math
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

import cv2
import numpy as np

from pi.capture.factory import build_backend
from pi.capture.picamera2_backend import FrameSkewError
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
                  ) -> tuple[list[Optional[np.ndarray]], list[Optional[np.ndarray]], list[str]]:
    """读已有录制目录，按 pairs.jsonl 行恢复角点/四角（--resume 用）。

    返回列表与 pairs.jsonl 行**一一对齐**，缺失处为 None：
    - capture.json 里该行有完整角点：直接用；
    - 旧版只有四角（或角点不完整）：逐张读左图重检；检不到时保留旧四角作覆盖判断；
    - 都没有：逐张读左图重检；仍失败则记 None。
    返回 (角点列表, 棋盘四角列表, 给人看的说明)。
    """
    root_p = Path(root)
    index_path = root_p / "pairs.jsonl"
    records: list[dict] = []
    notes: list[str] = []
    if index_path.exists():
        try:
            lines = index_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise ValueError(f"读取 pairs.jsonl 失败：{exc}") from exc
        for lineno, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"pairs.jsonl 第 {lineno} 行不是合法 JSON：{exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"pairs.jsonl 第 {lineno} 行不是 JSON 对象")
            records.append(obj)
    nrows = len(records)
    if nrows == 0:
        return [], [], ["没有已有录制索引，从头开始"]
    cols, rows_n = pattern
    need = cols * rows_n

    capture: dict = {}
    cap_path = root_p / "capture.json"
    if cap_path.exists():
        try:
            obj = json.loads(cap_path.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                capture = obj
        except (OSError, ValueError) as exc:
            notes.append(f"capture.json 无法解析（{exc}），忽略缓存")
    cached_corners = capture.get("corners")
    if not isinstance(cached_corners, list):
        cached_corners = None
    cached_quads = capture.get("quads")
    if not isinstance(cached_quads, list):
        cached_quads = None

    # 缓存角点/四角是相对旋转后画面的坐标；如果本次 --rotate 与录制时不一致，
    # 旧几何坐标不能复用，必须按新方向从原始左图重检（旧四角也不能兜底）。
    stored_rotation = _rotation_from_capture(root)
    requested_rotation = int(rotate) % 360
    if (cached_corners is not None or cached_quads is not None) and stored_rotation != requested_rotation:
        notes.append(
            f"capture.json 记录的旋转 {stored_rotation}° 与本次 --rotate {requested_rotation}° "
            "不一致，忽略缓存并按新方向重检"
        )
        cached_corners = None
        cached_quads = None

    def corner_array(raw: object) -> Optional[np.ndarray]:
        if raw is None:
            return None
        try:
            arr = np.asarray(raw, dtype=np.float64)
            if arr.size != need * 2:
                return None
            arr = arr.reshape(-1, 2)
            if not np.isfinite(arr).all():
                return None
            return arr.astype(np.float32)
        except (TypeError, ValueError):
            return None

    def quad_array(raw: object) -> Optional[np.ndarray]:
        if raw is None:
            return None
        try:
            arr = np.asarray(raw, dtype=np.float64)
            if arr.shape != (4, 2) or not np.isfinite(arr).all():
                return None
            return arr.astype(np.float32)
        except (TypeError, ValueError):
            return None

    corners_out: list[Optional[np.ndarray]] = [None] * nrows
    quads_out: list[Optional[np.ndarray]] = [None] * nrows
    from_cache = redetected = legacy_only = missing = 0
    legacy_input = cached_quads is not None and cached_corners is None
    for i, rec in enumerate(records):
        c = corner_array(cached_corners[i]) if cached_corners is not None and i < len(cached_corners) else None
        qc = quad_array(cached_quads[i]) if cached_quads is not None and i < len(cached_quads) else None
        if c is not None:
            corners_out[i] = c
            quads_out[i] = qc if qc is not None else quad_of(c, pattern)
            from_cache += 1
            continue
        left_rel = rec.get("left") if isinstance(rec, dict) else None
        img = None
        if isinstance(left_rel, str):
            img = cv2.imread(str(root_p / left_rel), cv2.IMREAD_GRAYSCALE)
        detected: Optional[np.ndarray] = None
        if img is not None:
            try:
                g = rotate_img(to_gray(img), rotate)
                cl = detect(downscale(g, scale), pattern)
                if cl is not None:
                    cand = refine_full(g, cl, scale).reshape(-1, 2).astype(np.float32)
                    if cand.shape == (need, 2) and np.isfinite(cand).all():
                        detected = cand
            except (cv2.error, ValueError):
                detected = None
        if detected is not None:
            corners_out[i] = detected
            quads_out[i] = quad_of(detected, pattern)
            redetected += 1
            continue
        if qc is not None:
            quads_out[i] = qc
            legacy_only += 1
        else:
            missing += 1

    if from_cache:
        notes.append(f"capture.json 含全部角点，恢复 {from_cache} 个姿态")
    if redetected:
        if legacy_input:
            notes.append(f"旧版只有四角：逐张重检左图，恢复 {redetected} 个姿态")
        else:
            notes.append(f"从旧帧逐张重检角点，恢复 {redetected} 个姿态")
    if legacy_only:
        notes.append(f"{legacy_only} 行旧版只有四角且无法重检，保留四角（corners 记 null）")
    if missing:
        notes.append(f"{missing} 行缺帧或检不到角点（corners/quads 记 null）")
    return corners_out, quads_out, notes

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
    # ---- 参数校验：早失败，避免开了相机/写了目录才发现参数错 ----
    try:
        raw_pattern = str(args.pattern).strip().lower().replace("×", "x")
        parts = raw_pattern.split("x")
        if len(parts) != 2:
            raise ValueError("--pattern 需为 CxR（例如 9x6）")
        cols, rows = int(parts[0]), int(parts[1])
        if cols < 2 or rows < 2:
            raise ValueError("--pattern 每边至少 2 个角点")
        if not math.isfinite(args.scale) or not (0.0 < args.scale <= 1.0):
            raise ValueError("--scale 必须在 (0, 1] 内")
        if args.width <= 0 or args.height <= 0:
            raise ValueError("--width/--height 必须 > 0")
        if args.fps <= 0:
            raise ValueError("--fps 必须 > 0")
        if args.target < 1:
            raise ValueError("--target 必须 >= 1")
        if args.attempts < 1:
            raise ValueError("--attempts 必须 >= 1")
        if not math.isfinite(args.interval) or args.interval < 0:
            raise ValueError("--interval 必须 >= 0")
        if not (1 <= args.min_cells <= 9):
            raise ValueError("--min-cells 必须在 1..9 内")
        if not math.isfinite(args.min_fill) or not (0.0 <= args.min_fill <= 1.0):
            raise ValueError("--min-fill 必须在 0..1 内")
        if not math.isfinite(args.min_move) or args.min_move < 0:
            raise ValueError("--min-move 必须 >= 0")
        if not math.isfinite(args.max_skew_ms) or args.max_skew_ms <= 0:
            raise ValueError("--max-skew-ms 必须为正数")
    except (ValueError, TypeError) as exc:
        print(f"[capture_calib] 参数错误：{exc}", file=sys.stderr)
        return 2
    pattern = (cols, rows)

    rotate = args.rotate
    if rotate is None:
        rotate = _rotation_from_capture(args.out)
        rot_src = "capture.json"
    else:
        rot_src = "--rotate"
    try:
        args.rotate = int(rotate) % 360
    except (TypeError, ValueError):
        args.rotate = 0
    if args.rotate not in (0, 90, 180, 270):
        print(f"[capture_calib] 参数错误：旋转角只能是 0/90/180/270，收到 {rotate}", file=sys.stderr)
        return 2

    try:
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
    except (OSError, ValueError) as exc:
        print(f"[capture_calib] 配置错误：{exc}", file=sys.stderr)
        return 2

    image_format = "jpg" if args.jpeg else "png"
    cells = [[0] * 3 for _ in range(3)]
    attempts = accepted = 0
    left_miss = right_miss = 0
    dupes = 0
    sizes: list[float] = []
    fills: list[float] = []
    quads: list[Optional[np.ndarray]] = []
    corners_list: list[Optional[np.ndarray]] = []
    usable_rows = 0
    resumed_rows = 0
    frame_w, frame_h = int(args.width), int(args.height)
    eval_w, eval_h = frame_w, frame_h
    backend = None
    recorder = None
    error: Optional[BaseException] = None
    interrupted = False
    try:
        backend = build_backend(cfg)
        backend.start()
        actual_w = int(getattr(backend, "width", 0) or 0)
        actual_h = int(getattr(backend, "height", 0) or 0)
        if actual_w > 0 and actual_h > 0:
            frame_w, frame_h = actual_w, actual_h
        eval_w, eval_h = (frame_h, frame_w) if args.rotate in (90, 270) else (frame_w, frame_h)
        if args.rotate:
            print(f"判断覆盖前把画面顺时针转 {args.rotate}°（来源：{rot_src}；落盘的帧仍是原始方向）",
                  flush=True)

        if args.resume:
            old_size = _recorded_image_size(args.out)
            if old_size is not None and old_size != (frame_w, frame_h):
                print(
                    f"[capture_calib] 旧录制尺寸 {old_size[0]}x{old_size[1]} 与当前帧 "
                    f"{frame_w}x{frame_h} 不一致；拒绝混用不同分辨率，请换 --out 或保持同分辨率",
                    file=sys.stderr,
                )
                return 2
            corners_list, quads, notes = load_recorded(args.out, pattern, args.scale, args.rotate)
            for note in notes:
                print("      " + note, flush=True)
            resumed_rows = len(quads)
            for i, quad in enumerate(quads):
                c = corners_list[i] if i < len(corners_list) else None
                if quad is None:
                    continue
                if c is not None and np.asarray(c).size == cols * rows * 2:
                    hits = corner_cells(c, eval_w, eval_h)
                else:
                    cx, cy = np.asarray(quad, np.float64).mean(axis=0)
                    hits = {cell_of(float(cx), float(cy), eval_w, eval_h)}
                for col, row in hits:
                    cells[row][col] += 1
                sizes.append(board_size_px(quad))
                fills.append(board_width_px(quad) / max(eval_w, 1))
                usable_rows += 1
            accepted = resumed_rows
            filled_now = sum(1 for r in range(3) for c in range(3) if cells[r][c] > 0)
            best_now = f"、最大占宽 {max(fills) * 100:.0f}%" if fills else ""
            print(f"      续拍：已有 {accepted} 行（可用 {usable_rows}）、覆盖 {filled_now}/9 格{best_now}；"
                  f"还差 {max(args.target - usable_rows, 0)} 对、"
                  f"{max(args.min_cells - filled_now, 0)} 格", flush=True)
            if accepted:
                print_grid(cells)
                print("      " + next_hint(cells, sizes[-1] if sizes else None,
                                             fills[-1] if fills else None, args.min_fill), flush=True)

        recorder = PairRecorder(args.out, image_format=image_format, resume=bool(args.resume))
        print(f"目标 {args.target} 对 / 至少 {args.min_cells} 格 / 板占宽 >= {args.min_fill * 100:.0f}%；"
              f"每 {args.interval:.1f}s 取一帧，最多 {args.attempts} 次。", flush=True)
        print("      开始后请一直移动标定板：平移换格子、前后换大小、倾斜换角度；", flush=True)
        print("      板站着不动只会被当成重复姿态跳过（不会存）。", flush=True)
        stall = 0
        while attempts < args.attempts:
            filled_now = sum(1 for r in range(3) for c in range(3) if cells[r][c] > 0)
            fill_ok = args.min_fill <= 0 or (bool(fills) and max(fills) >= args.min_fill)
            if usable_rows >= args.target and filled_now >= args.min_cells and fill_ok:
                break
            if args.interval > 0:
                time.sleep(args.interval)
            try:
                pair = backend.read()
            except StopIteration:
                print("      回放数据已耗尽，结束采集", flush=True)
                break
            except FrameSkewError as exc:
                attempts += 1
                stall += 1
                print(f"[{attempts:3d}] 跳过  时间戳超限：{exc}", flush=True)
                if stall % 5 == 0:
                    print("      " + next_hint(cells, sizes[-1] if sizes else None,
                                               fills[-1] if fills else None, args.min_fill), flush=True)
                continue
            attempts += 1
            gl = rotate_img(to_gray(pair.left), args.rotate)
            gr = rotate_img(to_gray(pair.right), args.rotate)
            w = int(gl.shape[1])
            h = int(gl.shape[0])
            if (w, h) != (eval_w, eval_h):
                raise ValueError(
                    f"第 {attempts} 帧尺寸 {w}x{h} 与录制尺寸 {eval_w}x{eval_h} 不一致，拒绝混用"
                )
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
            quads_valid = [q for q in quads if q is not None]
            why_dup = None
            if args.min_move > 0:
                move = nearest_move(quad, quads_valid)
                if move < args.min_move:
                    why_dup = f"和已存帧几乎同一姿态（角点平均只动 {move:.0f} px，要求 ≥ {args.min_move:.0f}）"
            if why_dup is None:
                why_dup = redundant(quad, quads_valid, w, h)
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
            fill = board_width_px(quad) / max(w, 1)
            # 自适应 seq/pair_id 由 PairRecorder 负责（resume 时从已有最大号+1 续）；
            # 不能传 backend 的 pair_id 或 len(quads)，否则会与旧索引冲突/覆盖旧帧。
            recorder.add(pair.left, pair.right, pair.ts_left_ns, pair.ts_right_ns,
                         pair_id=None, seq=None)
            for col, row in corner_cells(corners_l, w, h):
                cells[row][col] += 1
            sizes.append(size)
            fills.append(fill)
            quads.append(quad)
            corners_list.append(corners_l)
            accepted += 1
            usable_rows += 1
            print(
                f"[{attempts:3d}] 存   左{len(cl)} 右{len(cr)}  {size:5.0f}px  "
                f"占宽{fill * 100:3.0f}%   已存 {usable_rows}/{args.target}",
                flush=True,
            )
            filled_after = sum(1 for rr in range(3) for cc in range(3) if cells[rr][cc] > 0)
            if (usable_rows >= args.target and filled_after >= args.min_cells
                    and (args.min_fill <= 0 or max(fills) >= args.min_fill)):
                print("      收满：对数与格子都够了，停。", flush=True)
                print_grid(cells)
                break
            if usable_rows % 3 == 0:
                print_grid(cells)
                print("      " + grid_hint(cells), flush=True)
                print("      " + next_hint(cells, size, fill, args.min_fill), flush=True)
    except KeyboardInterrupt:
        interrupted = True
        print(f"      收到中断：已保存 {usable_rows} 对（总行 {len(quads)}）", flush=True)
    except (OSError, ValueError, RuntimeError, cv2.error) as exc:
        error = exc
        print(f"[capture_calib] 失败：{exc}", file=sys.stderr)
    finally:
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass
        if recorder is not None:
            try:
                recorder.close()
            except Exception:
                pass
    # 续拍目录在真正写入任何新帧前就失败（例如旧帧缺失/损坏、PairRecorder 拒绝
    # 复用）时，磁盘内容没有变化：保留原 capture.json，不要用本次摘要覆盖它。
    if error is not None and accepted == resumed_rows:
        if resumed_rows:
            print("      未新增帧，保留原 capture.json 不变", file=sys.stderr)
        return 2

    print("")
    print_grid(cells)
    print("      " + grid_hint(cells))
    if sizes:
        span = max(sizes) / max(min(sizes), 1e-9)
        print(f"      棋盘尺寸 {min(sizes):.0f}..{max(sizes):.0f} px（跨度 {span:.2f}x）"
              f"、最大占宽 {max(fills) * 100:.0f}%")
    filled = sum(1 for r in range(3) for c in range(3) if cells[r][c] > 0)
    fill_ok = args.min_fill <= 0 or (bool(fills) and max(fills) >= args.min_fill)
    if usable_rows == 0:
        print("没有合格帧：确认标定板平整、光照均匀、整块板都在画面里。")
    elif usable_rows < args.target:
        print(f"只收够 {usable_rows} 对可用（目标 {args.target}；总行 {accepted}）。")
    elif filled >= args.min_cells and fill_ok:
        print(f"      收工：{usable_rows} 对、覆盖 {filled}/9 格、最大占宽 {max(fills) * 100:.0f}%、"
              f"尺寸 {min(sizes):.0f}..{max(sizes):.0f} px。")
        print(f"      下一步（在 PC 上）：python -m tools.check_calib --root {args.out}")
    if dupes >= 5:
        print(f"      跳过重复姿态 {dupes} 帧 —— 板要动起来：平移、倾斜、前后远近都要有。")
    if 0 < usable_rows and (filled < args.min_cells or not fill_ok):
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

    quads_json = [None if q is None else
                  [[round(float(x), 1), round(float(y), 1)] for x, y in np.asarray(q)]
                  for q in quads]
    corners_json = [None if c is None else
                    [[round(float(x), 1), round(float(y), 1)] for x, y in np.asarray(c)]
                    for c in corners_list]
    usable = bool(usable_rows >= min(args.target, 15) and filled >= args.min_cells and fill_ok)
    write_json(
        f"{args.out}/capture.json",
        {
            "attempts": attempts,
            "accepted": accepted,
            "usable_rows": usable_rows,
            "resumed_rows": resumed_rows,
            "skipped_duplicate": dupes,
            "min_move_px": args.min_move,
            "rotation_deg": int(args.rotate) % 360,
            "interval_s": args.interval,
            "resumed": bool(args.resume),
            "cells_filled": filled,
            "min_cells": args.min_cells,
            "usable": usable,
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
            "image_size": [int(frame_w), int(frame_h)],
            "image_size_eval": [int(eval_w), int(eval_h)],
            "quads": quads_json,
            "corners": corners_json,
        },
    )
    print(f"完成：{usable_rows} 对可用（总行 {accepted}） -> {args.out}")
    print("下一步（在 PC 上）：python -m tools.check_calib --root <这个目录> --montage runs/calib_coverage.png")
    if error is not None:
        return 2
    return 0 if usable_rows else 1


def _recorded_image_size(root: str) -> Optional[tuple[int, int]]:
    """返回已有录制左图的实际 (宽, 高)；优先读首张可读帧，退回 capture.json 的 image_size。"""
    root_p = Path(root)
    index_path = root_p / "pairs.jsonl"
    if index_path.exists():
        try:
            for line in index_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    break
                rel = obj.get("left") if isinstance(obj, dict) else None
                if isinstance(rel, str):
                    img = cv2.imread(str(root_p / rel), cv2.IMREAD_GRAYSCALE)
                    if img is not None:
                        return int(img.shape[1]), int(img.shape[0])
        except OSError:
            pass
    cap_path = root_p / "capture.json"
    if cap_path.exists():
        try:
            obj = json.loads(cap_path.read_text(encoding="utf-8"))
            sz = obj.get("image_size") if isinstance(obj, dict) else None
            if isinstance(sz, (list, tuple)) and len(sz) == 2:
                w, h = int(sz[0]), int(sz[1])
                if w > 0 and h > 0:
                    return w, h
        except (OSError, ValueError, TypeError):
            pass
    return None


if __name__ == "__main__":
    sys.exit(main())
