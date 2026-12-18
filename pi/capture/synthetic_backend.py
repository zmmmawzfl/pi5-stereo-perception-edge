"""无相机时的采集后端：合成帧 + 可仿真的双相机时间戳。

用途：
  * 摄像头未到货时把 Pi 服务、配对、推流、落盘整条链路跑通；
  * 同步环回归测试：从动相机周期有偏差，不开控制时相位误差线性漂移，
    开控制后被压回目标附近。

图像默认只渲染一次并缓存——同步基线只关心时间戳，不需要每帧新图。
"""
from __future__ import annotations

import time
from typing import Optional

import numpy as np

from shared.synthetic import SyntheticScene, default_scene

from .base import CapturedPair
from .picamera2_backend import FrameSkewError


class SyntheticBackend:
    def __init__(
        self,
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        master_period_us: Optional[float] = None,
        slave_period_us: Optional[float] = None,
        jitter_us: float = 0.10,
        initial_offset_ms: float = 6.0,
        seed: int = 0,
        scene: Optional[SyntheticScene] = None,
        realtime: bool = True,
        max_skew_ms: Optional[float] = None,
    ) -> None:
        try:
            width_i, height_i = int(width), int(height)
            fps_f = float(fps)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"width/height/fps 需为数值，当前 {width!r}/{height!r}/{fps!r}") from exc
        if width_i <= 0 or height_i <= 0:
            raise ValueError(f"width/height 必须为正整数，当前 {width!r}/{height!r}")
        if not np.isfinite(fps_f) or fps_f <= 0:
            raise ValueError(f"fps 必须为正有限值，当前 {fps!r}")
        self.width = width_i
        self.height = height_i
        self.fps = fps
        base = 1e6 / fps_f
        self.master_period_us = float(master_period_us if master_period_us is not None else base)
        self.slave_period_us = float(slave_period_us if slave_period_us is not None else base * 1.008)
        for name, value in (("master_period_us", self.master_period_us),
                            ("slave_period_us", self.slave_period_us)):
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{name} 必须为正有限值，当前 {value!r}")
        self.jitter_us = float(jitter_us)
        if not np.isfinite(self.jitter_us) or self.jitter_us < 0:
            raise ValueError(f"jitter_us 需为非负有限值，当前 {jitter_us!r}")
        self.initial_offset_ms = float(initial_offset_ms)
        if not np.isfinite(self.initial_offset_ms):
            raise ValueError(f"initial_offset_ms 需为有限值，当前 {initial_offset_ms!r}")
        if max_skew_ms is None:
            self.max_skew_ms: Optional[float] = None
        else:
            self.max_skew_ms = float(max_skew_ms)
            if not np.isfinite(self.max_skew_ms) or self.max_skew_ms <= 0:
                raise ValueError(f"max_skew_ms 需为正有限值，当前 {max_skew_ms!r}")
        self._scene = scene or default_scene(width=width_i, height=height_i)
        self._rng = np.random.default_rng(seed)
        self._render: Optional[object] = None
        self._t_master = 1_000_000_000.0
        self._t_slave = self._t_master + self.initial_offset_ms * 1e6
        self._seq = 0
        self._started = False
        # 真实相机 read() 是按帧率阻塞的；不阻塞会让上层（配对、推流队列、skew 统计）
        # 在 2000+ fps 的假数据上得到毫无意义的结论。测试里可以显式关掉。
        self.realtime = bool(realtime)
        self._deadline: Optional[float] = None

    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._render is None:
            self._render = self._scene.render(seed=1)
        self._started = True

    def read(self, strict: bool = True) -> CapturedPair:
        if not self._started:
            self.start()
        assert self._render is not None
        self._pace()
        # 每帧独立抖动：真实 SensorTimestamp 也有 ~0.1ms 量级的抖动
        self._t_master += self.master_period_us * 1000.0 + self._rng.normal(
            0.0, self.jitter_us * 1000.0
        )
        self._t_slave += self.slave_period_us * 1000.0 + self._rng.normal(
            0.0, self.jitter_us * 1000.0
        )
        pair = CapturedPair(
            left=self._render.left.copy(),
            right=self._render.right.copy(),
            ts_left_ns=int(self._t_master),
            ts_right_ns=int(self._t_slave),
            seq=self._seq,
            skew_ok=(
                True if self.max_skew_ms is None
                else abs(int(self._t_slave) - int(self._t_master)) / 1e6 <= self.max_skew_ms
            ),
        )
        if strict and not pair.skew_ok:
            raise FrameSkewError(
                f"合成帧时间戳差 {abs(pair.ts_diff_ns) / 1e6:.2f} ms 超过上限 {self.max_skew_ms:.2f} ms"
            )
        self._seq += 1
        return pair

    def _pace(self) -> None:
        """按主相机周期阻塞，模拟真实相机的 ~fps 出帧节奏。"""
        if not self.realtime:
            return
        now = time.monotonic()
        period_s = self.master_period_us / 1e6
        # 落后超过 0.5 s 说明被暂停过（调试/断点），重新对齐，不补帧
        if self._deadline is None or self._deadline < now - 0.5:
            self._deadline = now
        self._deadline += period_s
        delay = self._deadline - time.monotonic()
        if delay > 0:
            time.sleep(delay)

    def set_slave_frame_duration(self, period_us: int) -> None:
        self.slave_period_us = float(period_us)

    def close(self) -> None:
        self._started = False


class ReplayBackend:
    """把录制目录当作相机回放；时间戳原样取出。"""

    def __init__(self, root: str, loop: bool = False, max_skew_ms: Optional[float] = None) -> None:
        from shared.recording import PairReplay

        self._replay = PairReplay(root)
        self.width = 0
        self.height = 0
        self.fps = 30
        self.loop = loop
        self._iter = None
        self._pending = None
        self._seq = 0
        if max_skew_ms is None:
            self.max_skew_ms: Optional[float] = None
        else:
            self.max_skew_ms = float(max_skew_ms)
            if not np.isfinite(self.max_skew_ms) or self.max_skew_ms <= 0:
                raise ValueError(f"max_skew_ms 需为正有限值，当前 {max_skew_ms!r}")

    def start(self) -> None:
        self._iter = iter(self._replay)
        self._pending = None
        try:
            self._pending = next(self._iter)
        except StopIteration:
            return
        rec, left, _right = self._pending
        self.height, self.width = left.shape[:2]

    def read(self, strict: bool = True) -> CapturedPair:
        if self._iter is None:
            self.start()
        assert self._iter is not None
        if self._pending is not None:
            rec, left, right = self._pending
            self._pending = None
        else:
            try:
                rec, left, right = next(self._iter)
            except StopIteration:
                if not self.loop:
                    raise
                self.start()
                if self._pending is None:
                    raise
                rec, left, right = self._pending
                self._pending = None
        self.height, self.width = left.shape[:2]
        skew_ok = (
            True if self.max_skew_ms is None
            else abs(rec.ts_right_ns - rec.ts_left_ns) / 1e6 <= self.max_skew_ms
        )
        pair = CapturedPair(left, right, rec.ts_left_ns, rec.ts_right_ns, self._seq, skew_ok=skew_ok)
        if strict and not skew_ok:
            raise FrameSkewError(
                f"回放帧时间戳差 {abs(pair.ts_diff_ns) / 1e6:.2f} ms 超过上限 {self.max_skew_ms:.2f} ms"
            )
        self._seq += 1
        return pair

    def set_slave_frame_duration(self, period_us: int) -> None:
        # 回放模式无法改周期
        pass

    def close(self) -> None:
        self._iter = None
        self._pending = None
