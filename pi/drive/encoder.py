"""A/B 正交编码器软解码（纯逻辑，不依赖 lgpio）与轮询采样循环。

- QuadratureDecoder：两相 2-bit 状态机，四倍频计数（A/B 每次有效跳变 ±1）。
  正向序列 00 → 01 → 11 → 10 → 00；invert/swap 可纠正实机方向。
  两位同时变化（跳两格）记为 invalid、不计方向。
- monitor_encoders：可注入 read_pin/clock 的轮询循环（测试无需硬件）。
  CLI 见 pi.tools.encoder_read；当前仅只读计数，不驱动电机、不进闭环。
"""

from __future__ import annotations

import time
from typing import Callable, Optional

# (a<<1)|b -> 正向序列中的序号（00→01→11→10→00）
_SEQ_INDEX = (0, 1, 3, 2)


class QuadratureDecoder:
    """单个 A/B 正交编码器的四倍频解码器。"""

    __slots__ = ("invert", "swap", "_a", "_b", "count", "valid_edges", "invalid")

    def __init__(self, a: int = 0, b: int = 0, *, invert: bool = False,
                 swap: bool = False) -> None:
        if a not in (0, 1) or b not in (0, 1):
            raise ValueError(f"A/B 电平必须是 0/1: {a!r}, {b!r}")
        self.invert = bool(invert)
        self.swap = bool(swap)
        self._a = int(a)
        self._b = int(b)
        self.count = 0
        self.valid_edges = 0
        self.invalid = 0

    def _index(self, a: int, b: int) -> int:
        if self.swap:
            a, b = b, a
        return _SEQ_INDEX[(a << 1) | b]

    def update(self, a: int, b: int) -> int:
        """喂入当前 A/B 电平，返回本步 ±1/0。"""
        if a not in (0, 1) or b not in (0, 1):
            raise ValueError(f"A/B 电平必须是 0/1: {a!r}, {b!r}")
        if a == self._a and b == self._b:
            return 0
        delta = (self._index(a, b) - self._index(self._a, self._b)) & 3
        self._a, self._b = int(a), int(b)
        if delta == 2:  # 两位同时变化：非法跳变
            self.invalid += 1
            return 0
        step = 1 if delta == 1 else -1
        if self.invert:
            step = -step
        self.count += step
        self.valid_edges += 1
        return step

    def reset(self) -> None:
        self.count = 0
        self.valid_edges = 0
        self.invalid = 0


def _direction(count: int) -> str:
    if count > 0:
        return "forward"
    if count < 0:
        return "reverse"
    return "idle"


def _side_summary(decoder: QuadratureDecoder, elapsed_s: float,
                  counts_per_rev: Optional[float] = None) -> dict:
    elapsed = max(float(elapsed_s), 1e-9)
    cps = decoder.count / elapsed
    out = {
        "count": decoder.count,
        "valid_edges": decoder.valid_edges,
        "invalid": decoder.invalid,
        "direction": _direction(decoder.count),
        "counts_per_s": round(cps, 3),
    }
    if counts_per_rev is not None:
        if counts_per_rev <= 0:
            raise ValueError("counts_per_rev 必须 > 0")
        rev_s = cps / float(counts_per_rev)
        out["counts_per_rev"] = float(counts_per_rev)
        out["rev_per_s"] = round(rev_s, 5)
        out["rpm"] = round(rev_s * 60.0, 3)
    return out


def format_interval_line(elapsed_s: float, left: QuadratureDecoder,
                         right: QuadratureDecoder) -> str:
    return (f"[{elapsed_s:6.2f}s] L {left.count:+d} (invalid {left.invalid}) "
            f"R {right.count:+d} (invalid {right.invalid})")


def monitor_encoders(left_pins, right_pins, seconds: float, interval: float,
                     read_pin: Callable[[int], int], *,
                     clock: Callable[[], float] = time.monotonic,
                     stop_flag: Optional[list] = None,
                     emit: Optional[Callable[[str], None]] = None,
                     left_invert: bool = False, right_invert: bool = False,
                     left_cpr: Optional[float] = None,
                     right_cpr: Optional[float] = None,
                     started_at: Optional[str] = None) -> dict:
    """轮询读取两路 A/B 计数，返回可 JSON 序列化的汇总。

    left_pins/right_pins 各为 (a, b)；四个引脚必须互不相同。
    read_pin(pin) -> 0/1 与 clock() -> 秒 都可注入（单测无需 lgpio）。
    """
    left_pins = tuple(int(p) for p in left_pins)
    right_pins = tuple(int(p) for p in right_pins)
    if len(left_pins) != 2 or len(right_pins) != 2:
        raise ValueError("left/right 各需要 (a, b) 两个 GPIO")
    if len(set(left_pins + right_pins)) != 4:
        raise ValueError("左/右编码器 GPIO 不得重复")
    if emit is None:
        emit = lambda msg: print(msg, flush=True)
    if stop_flag is None:
        stop_flag = [False]

    t0 = clock()
    left = QuadratureDecoder(read_pin(left_pins[0]), read_pin(left_pins[1]),
                             invert=left_invert)
    right = QuadratureDecoder(read_pin(right_pins[0]), read_pin(right_pins[1]),
                              invert=right_invert)

    def _sample() -> None:
        left.update(read_pin(left_pins[0]), read_pin(left_pins[1]))
        right.update(read_pin(right_pins[0]), read_pin(right_pins[1]))

    last_report = t0
    elapsed = 0.0
    while True:
        now = clock()
        elapsed = max(0.0, now - t0)
        if stop_flag[0] or elapsed >= seconds:
            break
        _sample()
        if now - last_report >= interval:
            emit(format_interval_line(elapsed, left, right))
            last_report = now
    _sample()  # 收尾再采一次，避免漏掉最后一跳

    summary = {
        "tool": "encoder_read",
        "requested_seconds": float(seconds),
        "elapsed_s": round(elapsed, 3),
        "left": _side_summary(left, elapsed, left_cpr),
        "right": _side_summary(right, elapsed, right_cpr),
        "stopped_by_signal": bool(stop_flag[0]),
        "started_at": started_at,
    }
    emit(f"L count={left.count:+d} invalid={left.invalid} | "
         f"R count={right.count:+d} invalid={right.invalid}")
    return summary
