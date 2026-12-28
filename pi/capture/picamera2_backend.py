"""Picamera2 双实例后端（实机路径）。

注意：
  * 两块 IMX219 必须都出现在 `rpicam-hello --list-cameras` 中，且 CSI 排线
    方向正确——"只能看到一个相机"九成是排线/overlay 问题，不是代码问题；
  * 每个相机独立 `Picamera2(i)`，`buffer_count>=3` 降低丢帧；
  * SensorTimestamp 与帧内容在同一 request 上取出，不能用"读图时刻"代替；
  * FrameDurationLimits 同时设置 min/max 才能锁定周期，单独设 min 无效。

2026-12-04 优化：左右各用一个采集线程持续 `capture_request`，主线程按
SensorTimestamp 选最近的一对。旧实现"先左后右"串行取帧，右目天然晚
20~50 ms；同步环只能靠改周期慢慢追，启动要 20 s 以上，且偶发漏帧会把
相位重新拉开。改成双线程后，配对不再依赖请求顺序，启动即可选到最近帧。
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from time import monotonic, sleep
from typing import Any, Deque, Dict, Optional, Sequence

import numpy as np

from .base import CapturedPair


class CameraOpenError(RuntimeError):
    pass


class FrameSkewError(RuntimeError):
    pass


def _boot_ns() -> int:
    """与 SensorTimestamp 同域的时钟；没有 CLOCK_BOOTTIME 的测试环境退回 monotonic。"""
    try:
        return int(time.clock_gettime_ns(time.CLOCK_BOOTTIME))
    except (AttributeError, OSError):
        return int(time.monotonic_ns())


def _pick_metadata(meta: Dict[str, Any]) -> Dict[str, Any]:
    keys = (
        "ExposureTime", "AnalogueGain", "DigitalGain", "Lux",
        "FrameDuration", "ColourGains", "SensorTimestamp",
    )
    return {k: meta.get(k) for k in keys if k in meta}


def _owned_capture_array(req: Any) -> np.ndarray:
    """取 request 的 main 数组，避免重复拷贝。

    picamera2 的 ``CompletedRequest.make_array`` 已经返回独立拷贝（连续时
    ``np.copy``，非连续时 ``np.ascontiguousarray``）；旧代码再 ``.copy()`` 一次
    是纯冗余（真机 640x480 约 0.29 ms/帧）。这里仅在遇到不拥有数据/非连续的
    实现时补一次拷贝，保持 request.release() 后帧数据安全且 C 连续。
    """
    image = req.make_array("main")
    if not image.flags.owndata or not image.flags.c_contiguous:
        image = image.copy()
    return image


@dataclass
class _Frame:
    image: np.ndarray
    ts_ns: int
    req_start_ns: int = 0
    req_done_ns: int = 0
    ready_ns: int = 0
    meta: Optional[Dict[str, Any]] = None


class Picamera2Backend:
    def __init__(
        self,
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        buffer_count: int = 3,
        left_index: int = 0,
        right_index: int = 1,
        max_skew_ms: Optional[float] = None,
        awb_gains: Optional[Sequence[float]] = None,
        scaler_crop: Optional[Sequence[int]] = None,
        exposure_time_us: Optional[int] = None,
        analogue_gain: Optional[float] = None,
        retries: int = 10,
        warmup_frames: int = 8,
        isp_output: bool = False,
        output_size: Optional[Sequence[int]] = None,
        sync_mode: str = "p_controller",
        sync_frames: int = 100,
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
        self.isp_output = bool(isp_output)
        if output_size is None:
            output_size = (width_i, height_i)
        if len(output_size) != 2 or min(int(v) for v in output_size) <= 0:
            raise ValueError(f"output_size 必须是两个正整数，当前 {output_size!r}")
        self.output_size = (int(output_size[0]), int(output_size[1]))
        if self.isp_output and (self.output_size[0] > width_i or self.output_size[1] > height_i):
            raise ValueError(
                f"ISP 输出 {self.output_size} 不能大于 sensor 采集 {width_i}x{height_i}"
            )
        self.fps = fps
        self.buffer_count = max(3, int(buffer_count))
        self.left_index = int(left_index)
        self.right_index = int(right_index)
        if self.left_index == self.right_index:
            raise ValueError("left_index 与 right_index 不能相同")
        if max_skew_ms is None:
            self.max_skew_ms = 0.75 * 1000.0 / fps_f
        else:
            try:
                skew_ms = float(max_skew_ms)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"max_skew_ms 必须为正有限值，当前 {max_skew_ms!r}") from exc
            if not np.isfinite(skew_ms) or skew_ms <= 0:
                raise ValueError(f"max_skew_ms 必须为正有限值，当前 {max_skew_ms!r}")
            self.max_skew_ms = skew_ms
        # 两路给同一组 ColourGains：AWB 只跟自己画面的内容走，左右内容不同就会各调各的
        if awb_gains is not None:
            gains = tuple(float(v) for v in awb_gains)
            if len(gains) != 2 or any((not np.isfinite(v)) or v <= 0 for v in gains):
                raise ValueError(f"awb_gains 需为两个正有限值 [红, 蓝]，当前 {awb_gains!r}")
            self.awb_gains = gains
        else:
            self.awb_gains = None
        if scaler_crop is not None:
            crop = tuple(int(v) for v in scaler_crop)
            if (
                len(crop) != 4
                or crop[0] < 0 or crop[1] < 0 or crop[2] <= 0 or crop[3] <= 0
                or crop[0] + crop[2] > width_i or crop[1] + crop[3] > height_i
            ):
                raise ValueError(
                    f"scaler_crop 需为 sensor 范围内的 [x>=0,y>=0,w>0,h>0]（{width_i}x{height_i}），当前 {scaler_crop!r}"
                )
            self.scaler_crop = crop
        else:
            self.scaler_crop = None
        self.exposure_time_us = None if exposure_time_us is None else int(exposure_time_us)
        self.analogue_gain = None if analogue_gain is None else float(analogue_gain)
        if (self.exposure_time_us is None) != (self.analogue_gain is None):
            raise ValueError("exposure_time_us 和 analogue_gain 必须同时设置")
        if self.exposure_time_us is not None:
            if self.exposure_time_us <= 0 or self.analogue_gain <= 0:
                raise ValueError("exposure_time_us / analogue_gain 必须 >0")
            if self.exposure_time_us > 1_000_000.0 / fps_f:
                raise ValueError("exposure_time_us 超过当前 fps 的帧周期")
        self.retries = int(retries)
        if self.retries < 1:
            raise ValueError(f"retries 必须 >= 1，当前 {retries!r}")
        self.warmup_frames = int(warmup_frames)
        if self.warmup_frames < 0:
            raise ValueError(f"warmup_frames 不能为负，当前 {warmup_frames!r}")
        mode = str(sync_mode).strip().lower()
        if mode not in ("p_controller", "libcamera"):
            raise ValueError("sync_mode 只能是 p_controller 或 libcamera")
        if isinstance(sync_frames, bool) or not isinstance(sync_frames, int):
            raise ValueError("sync_frames 必须是整数")
        if not 100 <= sync_frames <= 100_000:
            raise ValueError("sync_frames 必须在 100..100000")
        self._sync_mode = mode
        self._sync_frames = sync_frames
        self._left: Any = None
        self._right: Any = None
        self._seq = 0
        self._frame_us = max(1, int(round(1e6 / fps_f)))
        self._started = False

        self._cond = threading.Condition()
        self._queues: Dict[str, Deque[_Frame]] = {"left": deque(), "right": deque()}
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._capture_error: Optional[BaseException] = None
        self._max_queue = 4
        self.capture_dropped = 0
        self.align_dropped = 0

    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._started and any(t.is_alive() for t in self._threads):
            return  # 已启动：幂等，不重新 open 覆盖相机/泄漏线程
        if self._started or self._threads or self._left is not None or self._right is not None:
            self.close()
        try:
            from picamera2 import Picamera2
        except ImportError as exc:  # pragma: no cover - 仅实机
            raise CameraOpenError(
                "缺少 picamera2：请用 Raspberry Pi OS 64-bit Bookworm 的系统 Python，"
                "并安装 python3-picamera2"
            ) from exc

        self._stop.clear()
        self._capture_error = None
        with self._cond:
            for q in self._queues.values():
                q.clear()
        try:
            self._left = self._open(Picamera2, self.left_index, "left")
            self._right = self._open(Picamera2, self.right_index, "right")
            # 两台相机不是同时 start 的，先丢弃若干对让 AE/帧周期进入稳态。
            # 这段仍用串行直取，避免线程启动前队列里堆满启动瞬态。
            for _ in range(max(0, self.warmup_frames)):
                self._grab_direct()
            self._threads = [t for t in self._threads if t.is_alive()]
            self._start_threads()
            self._started = True
        except BaseException:
            self.close()
            raise

    def _open(self, Picamera2, index: int, side: str):
        cam = Picamera2(index)
        try:
            controls = {
                # 锁定帧周期是同步的前提；曝光默认由 AE 在周期内调整，手动时下面覆盖
                "FrameDurationLimits": (self._frame_us, self._frame_us),
            }
            if self._sync_mode == "libcamera":
                # 左目/ cam0 作定时 Server，右目/ cam1 作 Client；由 libcamera 对齐帧边界。
                controls["SyncMode"] = 1 if side == "left" else 2
                controls["SyncFrames"] = self._sync_frames
            if self.awb_gains is not None:
                # 关掉自动白平衡，两路用同一组增益，左右颜色才可比
                controls["AwbEnable"] = False
                controls["ColourGains"] = self.awb_gains
            if self.scaler_crop is not None:
                controls["ScalerCrop"] = self.scaler_crop
            controls.update(self._exposure_controls())
            # 旧路径：main=1640，再由发布端缩到 640。
            # ISP 路径：sensor 仍出 1640 全视场，main 直接由 ISP 出 640，Python 不再 resize。
            main_size = self.output_size if self.isp_output else (self.width, self.height)
            extra = {"sensor": {"output_size": (self.width, self.height)}} if self.isp_output else {}
            config = cam.create_video_configuration(
                # libcamera 的 RGB888 在 Pi 内存中是 B,G,R；make_array 不换序。
                main={"size": main_size, "format": "RGB888"},
                buffer_count=self.buffer_count,
                controls=controls,
                **extra,
            )
            cam.configure(config)
            cam.start()
            # 等第一帧，避免 read 时 metadata 为空
            time.sleep(0.2)
            meta = cam.capture_metadata()
            if "SensorTimestamp" not in meta:
                raise CameraOpenError(f"{side} 相机 metadata 没有 SensorTimestamp")
            return cam
        except BaseException:
            try:
                cam.close()
            except Exception:
                pass
            raise

    def _exposure_controls(self) -> Dict[str, Any]:
        """固定曝光/增益的控制项；None 表示继续用 AE。"""
        if self.exposure_time_us is None:
            return {}
        # 固定曝光/增益前必须关 AE；否则 libcamera 会在下一帧覆盖。
        return {
            "AeEnable": False,
            "ExposureTime": self.exposure_time_us,
            "AnalogueGain": self.analogue_gain,
        }

    def _start_threads(self) -> None:
        self._threads = [t for t in self._threads if t.is_alive()]
        if self._threads:
            return
        for side, cam in (("left", self._left), ("right", self._right)):
            t = threading.Thread(
                target=self._capture_loop,
                args=(side, cam),
                name=f"pi-capture-{side}",
                daemon=True,
            )
            t.start()
            self._threads.append(t)

    def _capture_loop(self, side: str, cam: Any) -> None:
        try:
            while not self._stop.is_set():
                req_start = _boot_ns()
                req = cam.capture_request()
                req_done = _boot_ns()
                try:
                    image = _owned_capture_array(req)
                    metadata = req.get_metadata()
                    ts_ns = int(metadata["SensorTimestamp"])
                finally:
                    req.release()
                ready = _boot_ns()
                with self._cond:
                    q = self._queues[side]
                    q.append(_Frame(image, ts_ns, req_start, req_done, ready, _pick_metadata(metadata)))
                    while len(q) > self._max_queue:
                        q.popleft()
                        self.capture_dropped += 1
                    self._cond.notify_all()
                # 实机 capture_request 会阻塞到下一帧；测试替身会立刻返回。
                # 这里让出 1 ms，避免替身把 CPU/GIL 打满导致主线程饿死。
                sleep(0.001)
        except BaseException as exc:  # pragma: no cover - 仅实机异常路径
            with self._cond:
                self._capture_error = exc
                self._stop.set()
                self._cond.notify_all()

    # ------------------------------------------------------------------ #
    def read(self, strict: bool = True) -> CapturedPair:
        if self._left is None or self._right is None:
            self.start()
        last_pair: Optional[CapturedPair] = None
        attempts = max(1, self.retries) if strict else 1
        for _ in range(attempts):
            if self._stop.is_set() and last_pair is None:
                break
            select_start = _boot_ns()
            pair = self._next_pair()
            if pair is None:
                if self._stop.is_set():
                    break
                continue
            pair.capture["select_ms"] = max(0.0, (_boot_ns() - select_start) / 1e6)
            last_pair = pair
            pair.skew_ok = abs(pair.ts_diff_ns) / 1e6 <= self.max_skew_ms
            if pair.skew_ok:
                pair.seq = self._seq
                self._seq += 1
                return pair
            if self._stop.is_set():
                break
        if last_pair is None:
            if self._stop.is_set():
                raise FrameSkewError("采集已停止，未拿到完整帧对")
            raise FrameSkewError(
                f"在重试/超时上限内未拿到时间戳差 <= {self.max_skew_ms:.2f} ms 的完整帧对；"
                "请检查相机是否出帧、同步环、USB/CSI 带宽与散热降频"
            )
        if strict:
            last_skew = abs(last_pair.ts_diff_ns) / 1e6
            raise FrameSkewError(
                f"左右帧时间戳差 {last_skew:.2f} ms 超过上限 {self.max_skew_ms:.2f} ms；"
                "请检查同步环、USB/CSI 带宽与散热降频"
            )
        # 非严格模式（单次尝试）：有完整对就返回；坏对（skew_ok=False）交给服务驱动
        # 同步环但不发布/录制。超时/无完整对仍抛 FrameSkewError，不返回 None。
        last_pair.seq = self._seq
        self._seq += 1
        return last_pair

    def _next_pair(self) -> Optional[CapturedPair]:
        """从两个队列里选时间戳最近的一对；窗口内找不到就丢掉更旧的一侧。"""
        max_ns = int(self.max_skew_ms * 1e6)
        candidate: Optional[tuple[_Frame, _Frame, int]] = None
        deadline = monotonic() + 2.0
        with self._cond:
            while True:
                if self._capture_error is not None:
                    raise FrameSkewError(f"采集线程异常: {self._capture_error}")
                if self._stop.is_set():
                    return None
                ql, qr = self._queues["left"], self._queues["right"]
                if ql and qr:
                    left, right = ql[0], qr[0]
                    skew_ns = right.ts_ns - left.ts_ns
                    if candidate is None or abs(skew_ns) < abs(candidate[2]):
                        candidate = (left, right, skew_ns)
                    if abs(skew_ns) <= max_ns:
                        ql.popleft()
                        qr.popleft()
                        self.align_dropped = 0
                        return self._make_pair(left, right)
                    # 丢更旧的一侧，等另一侧追上来；旧实现无法做到这一点。
                    if skew_ns > 0:
                        ql.popleft()
                    else:
                        qr.popleft()
                    self.align_dropped += 1
                    # 已经丢了几帧还没进窗口：把候选坏对交回服务，避免饿死。
                    if self.align_dropped >= 4 and candidate is not None:
                        old_l, old_r, _ = candidate
                        self.align_dropped = 0
                        return self._make_pair(old_l, old_r)
                    continue
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=min(remaining, 0.5))

    def _make_pair(self, left: _Frame, right: _Frame) -> CapturedPair:
        now = _boot_ns()
        capture: Dict[str, float] = {}
        for side, frame in (("left", left), ("right", right)):
            if frame.req_start_ns and frame.req_done_ns and frame.ready_ns:
                capture[f"{side}_request_ms"] = (frame.req_done_ns - frame.req_start_ns) / 1e6
                capture[f"{side}_copy_ms"] = (frame.ready_ns - frame.req_done_ns) / 1e6
                capture[f"{side}_queue_ms"] = max(0.0, (now - frame.ready_ns) / 1e6)
            capture[f"{side}_sensor_age_ms"] = max(0.0, (now - frame.ts_ns) / 1e6)
        return CapturedPair(
            left=left.image,
            right=right.image,
            ts_left_ns=left.ts_ns,
            ts_right_ns=right.ts_ns,
            seq=-1,
            capture=capture,
            meta={"left": left.meta or {}, "right": right.meta or {}},
        )

    def _grab_direct(self) -> CapturedPair:
        """启动预热用：不经过队列，按旧顺序直接取一对。"""
        assert self._left is not None and self._right is not None
        req_start_l = _boot_ns()
        req_l = self._left.capture_request()
        req_done_l = _boot_ns()
        try:
            left = _owned_capture_array(req_l)
            meta_l = req_l.get_metadata()
            ts_l = int(meta_l["SensorTimestamp"])
        finally:
            req_l.release()
        ready_l = _boot_ns()

        req_start_r = _boot_ns()
        req_r = self._right.capture_request()
        req_done_r = _boot_ns()
        try:
            right = _owned_capture_array(req_r)
            meta_r = req_r.get_metadata()
            ts_r = int(meta_r["SensorTimestamp"])
        finally:
            req_r.release()
        ready_r = _boot_ns()

        return self._make_pair(
            _Frame(left, ts_l, req_start_l, req_done_l, ready_l, _pick_metadata(meta_l)),
            _Frame(right, ts_r, req_start_r, req_done_r, ready_r, _pick_metadata(meta_r)),
        )

    def set_slave_frame_duration(self, period_us: int) -> None:
        """同步环输出：只改从动相机（右目）的帧周期。"""
        if self._right is None:
            return
        base = 1e6 / float(self.fps)
        period_us = int(np.clip(period_us, int(0.8 * base), int(1.2 * base)))
        self._right.set_controls({"FrameDurationLimits": (period_us, period_us)})

    def close(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        for cam in (self._left, self._right):
            if cam is not None:
                try:
                    cam.stop()
                except Exception:
                    pass
        threads = list(self._threads)
        deadline = monotonic() + 2.0
        for t in threads:
            if t is threading.current_thread():
                continue
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            t.join(timeout=remaining)
        # 只回收已退出线程；仍存活的线程保留引用，避免 start()/close() 丢失后
        # 继续访问已 close 的相机却无法感知。
        self._threads = [t for t in threads if t.is_alive()]
        for cam in (self._left, self._right):
            if cam is not None:
                try:
                    cam.close()
                except Exception:
                    pass
        self._left = self._right = None
        self._started = False
