"""Pi 端常驻服务：采集 → 同步环 → 推流/落盘。"""
from __future__ import annotations

import argparse
import math
import signal
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Optional

from pi.capture.base import CapturedPair
from pi.capture.picamera2_backend import FrameSkewError
from pi.capture.factory import build_backend
from pi.diagnostics import decode_throttled, read_throttled
from pi.stream.publisher import build_publisher
from pi.sync.p_controller import PhaseLockController
from shared.config import AppConfig, config_to_dict, load_config
from shared.recording import now_tag, write_json
from shared.stats import summarize


class PiService:
    def __init__(self, cfg: AppConfig, record_root: Optional[str] = None, replay_root: Optional[str] = None):
        self.cfg = cfg
        self.backend = build_backend(cfg, replay_root)
        self.publisher = build_publisher(cfg.stream, record_root)
        # libcamera SyncMode 由驱动在帧级对齐，ctl=None 不再逐对改周期。
        self._sync_active = bool(cfg.sync.enabled)
        self.ctl = (
            PhaseLockController(
                kp=cfg.sync.kp,
                target_offset_ns=cfg.sync.target_offset_ns,
                min_frame_us=cfg.sync.min_frame_us,
                max_frame_us=cfg.sync.max_frame_us,
                max_step_us=cfg.sync.max_step_us,
                base_period_us=1e6 / float(cfg.camera.fps),
            )
            if cfg.sync.enabled and cfg.sync.mode == "p_controller"
            else None
        )
        # 诊断统计只保留最近约两分钟（30 fps）；长期运行不能无限长。
        self._diag = lambda: deque(maxlen=4096)
        self.stats = {
            "frames": 0, "pairs": 0, "dropped": 0,
            "skew_ms": self._diag(), "periods_us": self._diag(),
            "capture": {}, "control_call_ms": self._diag(), "control_next_pair_ms": self._diag(),
            "exposure_us": self._diag(), "gain": self._diag(), "lux": self._diag(), "frame_duration_us": self._diag(),
        }
        self._control_set_ns: Optional[int] = None
        # 电源/降频状态：树莓派 5 供电不足时会掉压降频甚至关机，记下来便于归因。
        self.power = {"throttled": None, "labels": []}
        self._stop = False

    def _on_signal(self, signum, _frame) -> None:
        """SIGTERM/SIGINT：置停止标志，让 run() 正常退出并走 finally 收尾/写报告。"""
        self._stop = True
        try:
            name = signal.Signals(signum).name
        except ValueError:
            name = str(signum)
        print(f"\n[pi] 收到 {name}，正在收尾", flush=True)

    # ------------------------------------------------------------------ #
    def check_power(self) -> None:
        """采样 vcgencmd get_throttled；新出现的告警位打印一次。"""
        bits = read_throttled()
        if bits is None:
            return
        self.power["throttled"] = f"0x{bits:x}"
        for label in decode_throttled(bits):
            if label in self.power["labels"]:
                continue
            self.power["labels"].append(label)
            print(
                f"[pi] 电源/降频警告: {label}（get_throttled={self.power['throttled']}）",
                flush=True,
            )

    def run(self, max_frames: Optional[int] = None, duration_s: Optional[float] = None) -> dict:
        self._stop = False
        prev_handlers = {}
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, signal.SIGINT):
                try:
                    prev_handlers[sig] = signal.getsignal(sig)
                    signal.signal(sig, self._on_signal)
                except (ValueError, OSError):
                    pass
        error_streak = 0
        error_since: Optional[float] = None
        bad_streak = 0
        bad_since: Optional[float] = None
        try:
            self.backend.start()
            self.check_power()
            t_start = time.time()
            last_report = t_start
            while not self._stop:
                if max_frames is not None and self.stats["pairs"] >= max_frames:
                    break
                if duration_s is not None and time.time() - t_start >= duration_s:
                    break
                try:
                    pair = self.backend.read(strict=False)
                except StopIteration:
                    print("[pi] 回放数据已耗尽，正常结束", flush=True)
                    break
                except FrameSkewError as exc:
                    # 采集线程短暂超时/异常不能让整个服务退出；但必须仍然尊重
                    # _stop / duration / max_frames，并在持续失败时有限退出。
                    now = time.time()
                    error_streak += 1
                    if error_since is None:
                        error_since = now
                    print(f"[pi] 采集暂不可用（连续 {error_streak} 次）: {exc}", flush=True)
                    if self._stop:
                        break
                    if duration_s is not None and now - t_start >= duration_s:
                        break
                    # 允许少量瞬时错误重试（即使 --frames 很小）；持续失败时按
                    # max_frames 或固定预算有限退出，避免服务卡死。
                    error_budget = 100 if max_frames is None else max(3, int(max_frames))
                    if error_streak >= error_budget:
                        print(
                            f"[pi] 连续 {error_streak} 次采集失败（预算 {error_budget}），结束",
                            flush=True,
                        )
                        break
                    if now - error_since >= 10.0:
                        print(
                            f"[pi] 采集持续失败 {error_streak} 次/{now - error_since:.1f}s，结束",
                            flush=True,
                        )
                        break
                    time.sleep(0.05)
                    continue
                if pair is None:
                    break
                error_streak = 0
                error_since = None
                self.stats["skew_ms"].append(pair.ts_diff_ns / 1e6)
                capture_stats = self.stats["capture"]
                for key, value in pair.capture.items():
                    if key in ("enqueue_ns",) or not isinstance(value, (int, float)):
                        continue
                    # 旧写法 setdefault(key, self._diag()) 每对每字段都会先构造一个
                    # 新 deque 再丢弃（实机每对 8 个）；仅在首次出现时创建，语义不变。
                    series = capture_stats.get(key)
                    if series is None:
                        series = self._diag()
                        capture_stats[key] = series
                    series.append(float(value))
                for side in ("left", "right"):
                    meta = pair.meta.get(side, {}) if pair.meta else {}
                    for src, dst in (("ExposureTime", "exposure_us"), ("AnalogueGain", "gain"),
                                     ("Lux", "lux"), ("FrameDuration", "frame_duration_us")):
                        value = meta.get(src)
                        if isinstance(value, (int, float)):
                            self.stats[dst].append(float(value))
                if self._control_set_ns is not None:
                    self.stats["control_next_pair_ms"].append(
                        (time.monotonic_ns() - self._control_set_ns) / 1e6
                    )
                    self._control_set_ns = None

                if self.ctl is not None:
                    period = self.ctl.update(pair.ts_left_ns, pair.ts_right_ns)
                    t_ctl = time.perf_counter_ns()
                    self.backend.set_slave_frame_duration(period)
                    self.stats["control_call_ms"].append((time.perf_counter_ns() - t_ctl) / 1e6)
                    self._control_set_ns = time.monotonic_ns()
                    self.stats["periods_us"].append(period)

                if not pair.skew_ok:
                    # 坏对不发布，但它的时间戳已经喂给同步环；等环收敛后再计数。
                    self.stats["dropped"] += 1
                    now = time.time()
                    bad_streak += 1
                    if bad_since is None:
                        bad_since = now
                    if self._stop:
                        break
                    if duration_s is not None and now - t_start >= duration_s:
                        break
                    # 同步环收敛期间会连续丢弃坏对（合成数据 ~36 帧）；但持续坏对
                    # 说明同步或相机异常，必须有界退出，不能无限丢弃。开启同步时
                    # 给足收敛预算；未开同步则沿用错误路径的小预算。指定 --duration
                    # 时由时长本身兜底（再加下方 10s 上限），避免快速回放/合成源
                    # 瞬间耗尽计数预算而提前结束。
                    if duration_s is None:
                        if self._sync_active:
                            bad_budget = 100 if max_frames is None else max(100, int(max_frames))
                        else:
                            bad_budget = 100 if max_frames is None else max(3, int(max_frames))
                        if bad_streak >= bad_budget:
                            print(
                                f"[pi] 连续 {bad_streak} 个坏对（预算 {bad_budget}），结束",
                                flush=True,
                            )
                            break
                    if now - bad_since >= 10.0:
                        print(
                            f"[pi] 持续坏对 {bad_streak} 个/{now - bad_since:.1f}s，结束",
                            flush=True,
                        )
                        break
                    continue

                self.publisher.publish(pair)
                self.stats["pairs"] += 1
                self.stats["frames"] += 2
                bad_streak = 0
                bad_since = None

                if max_frames is not None and self.stats["pairs"] >= max_frames:
                    break
                now = time.time()
                if duration_s is not None and now - t_start >= duration_s:
                    break
                if now - last_report >= 5.0:
                    last_report = now
                    self.check_power()
                    elapsed = now - t_start
                    print(
                        f"[pi] {self.stats['pairs']} 对 / {elapsed:.1f}s "
                        f"({self.stats['pairs'] / max(elapsed, 1e-6):.1f} fps) "
                        f"skew_med={summarize(self.stats['skew_ms'])['median']:.3f}ms",
                        flush=True,
                    )
        except KeyboardInterrupt:
            print("\n[pi] 收到中断，正在收尾", flush=True)
        finally:
            self.backend.close()
            self.publisher.close()
            for sig, handler in prev_handlers.items():
                try:
                    signal.signal(sig, handler)
                except (ValueError, OSError):
                    pass

        report = {
            "pairs": self.stats["pairs"],
            "frames": self.stats["frames"],
            "dropped": self.stats["dropped"],
            "skew_ms": summarize(self.stats["skew_ms"]),
            "period_us": summarize(self.stats["periods_us"]),
            "publisher": self.publisher.stats.as_dict() if hasattr(self.publisher, "stats") else {},
            "capture": {k: summarize(v) for k, v in self.stats["capture"].items()},
            "control": {
                "call_ms": summarize(self.stats["control_call_ms"]),
                "next_pair_ms": summarize(self.stats["control_next_pair_ms"]),
            },
            "metadata": {
                "exposure_us": summarize(self.stats["exposure_us"]),
                "analogue_gain": summarize(self.stats["gain"]),
                "lux": summarize(self.stats["lux"]),
                "frame_duration_us": summarize(self.stats["frame_duration_us"]),
            },
            "power": dict(self.power),
        }
        return report


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Pi 5 双目采集 + 同步 + 推流服务")
    ap.add_argument("--config", default=None)
    ap.add_argument("--backend", default=None, choices=["auto", "picamera2", "synthetic", "replay"])
    ap.add_argument("--encoding", default=None, choices=["jpeg", "raw_bgr8"],
                    help="视频载荷编码；raw_bgr8 用于链路评估/无损调试")
    ap.add_argument("--jpeg-quality", type=int, metavar="1..100",
                    help="仅覆盖本次 JPEG 推流质量（整数 1..100）；不指定则沿用配置")
    ap.add_argument("--replay-root", default=None)
    ap.add_argument("--record-root", default=None, help="无损落盘目录（PNG）")
    ap.add_argument("--frames", type=int, default=None)
    ap.add_argument("--duration", type=float, default=None, help="运行秒数")
    ap.add_argument("--no-sync", action="store_true")
    ap.add_argument("--sync-mode", default=None, choices=["p_controller", "libcamera"],
                    help="同步模式：p_controller（默认，逐对调右目周期）或 libcamera（SyncMode 帧级对齐）")
    ap.add_argument("--sync-frames", type=int, default=None, metavar="100..100000",
                    help="libcamera SyncMode 的 SyncFrames 参数（默认 100）")
    ap.add_argument("--no-stream", action="store_true")
    ap.add_argument("--out", default=None, help="服务统计 JSON 输出")
    ap.add_argument("--awb-gains", default=None, metavar="R,B",
                    help="固定白平衡增益（如 1.19,2.08）；不给则两台相机各跑各的 AWB")
    args = ap.parse_args(argv)
    if args.config is None:
        default_cfg = Path("configs/pi_stream640_live.yaml")
        if default_cfg.is_file():
            args.config = str(default_cfg)

    overrides = {}
    if args.backend:
        overrides["camera.backend"] = args.backend
    if args.no_sync:
        overrides["sync.enabled"] = False
    if args.sync_mode:
        overrides["sync.mode"] = args.sync_mode
    if args.sync_frames is not None:
        if not 100 <= args.sync_frames <= 100_000:
            ap.error("--sync-frames 必须在 100..100000")
        overrides["sync.sync_frames"] = args.sync_frames
    if args.no_stream:
        overrides["stream.transport"] = "none"
    if args.encoding:
        overrides["stream.encoding"] = args.encoding
    if args.jpeg_quality is not None:
        if not 1 <= args.jpeg_quality <= 100:
            ap.error("--jpeg-quality 必须是 1..100 的整数")
        overrides["stream.jpeg_quality"] = args.jpeg_quality
    if args.frames is not None and args.frames < 1:
        ap.error("--frames 必须 >= 1")
    if args.duration is not None and (not math.isfinite(args.duration) or args.duration <= 0):
        ap.error("--duration 必须 > 0")
    if args.awb_gains:
        try:
            gains = [float(v) for v in args.awb_gains.split(",")]
        except ValueError:
            ap.error("--awb-gains 要写成 R,B，例如 1.19,2.08")
        if len(gains) != 2 or any((not math.isfinite(v)) or v <= 0 for v in gains):
            ap.error("--awb-gains 需要两个正数 R,B，例如 1.19,2.08")
        overrides["camera.awb_gains"] = gains
    cfg = load_config(args.config, overrides)
    if args.jpeg_quality is not None and cfg.stream.encoding != "jpeg":
        ap.error("--jpeg-quality 仅适用于 stream.encoding=jpeg")

    svc = PiService(cfg, record_root=args.record_root, replay_root=args.replay_root)
    report = svc.run(max_frames=args.frames, duration_s=args.duration)
    print(report)

    if args.out:
        write_json(args.out, {"report": report, "config": config_to_dict(cfg)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
