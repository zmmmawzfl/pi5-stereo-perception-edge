"""第一天开工清单：双相机 SensorTimestamp 差的基线（不推流、不加控制）。

实机:
    python -m pi.tools.timestamp_baseline --frames 100
    python -m pi.tools.timestamp_baseline --frames 100 --with-control

无相机时自动用合成后端（会明确打印 backend=synthetic，数字仅为链路自检）：
    python -m pi.tools.timestamp_baseline --frames 100 --backend synthetic

输出：中位数 / P25 / P75 / IQR / min / max，并写 baseline.json。
加 --with-control 时，主统计只取后 25% 稳态窗口，另有 ts_diff_ms_all 保留全段（含收敛瞬态）。
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Optional

from pi.capture.factory import build_backend
from pi.capture.picamera2_backend import FrameSkewError
from pi.sync.p_controller import PhaseLockController
from shared.config import load_config
from shared.recording import write_json
from shared.stats import summarize


def _fmt(v: object) -> str:
    if isinstance(v, (int, float)):
        return f"{v:.4f}"
    return "n/a"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SensorTimestamp 差基线（第一天）")
    ap.add_argument("--frames", type=int, default=100)
    ap.add_argument("--backend", default="auto", choices=["auto", "picamera2", "synthetic"])
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--kp", type=float, default=0.05)
    ap.add_argument("--with-control", action="store_true", help="加 P 控制环（默认关闭）")
    ap.add_argument("--out", default="runs/day1_baseline.json")
    args = ap.parse_args(argv)

    try:
        if args.frames < 1:
            raise ValueError("--frames 必须 >= 1")
        if args.fps <= 0:
            raise ValueError("--fps 必须 > 0")
        if not str(args.out).strip():
            raise ValueError("--out 不能为空")
        if args.with_control and not (math.isfinite(args.kp) and 0.0 < args.kp < 1.0):
            raise ValueError("--kp 必须在 (0, 1) 内")
    except ValueError as exc:
        print(f"[timestamp_baseline] 参数错误：{exc}", file=sys.stderr)
        return 2

    try:
        cfg = load_config(None, {"camera.backend": args.backend, "camera.fps": args.fps})
    except (OSError, ValueError) as exc:
        print(f"[timestamp_baseline] 配置错误：{exc}", file=sys.stderr)
        return 2
    backend = None
    ctl = None
    diffs_ms: list[float] = []
    periods: list[int] = []
    bad_pairs = 0
    read_errors = 0
    try:
        backend = build_backend(cfg)
        actual_backend = args.backend
        if actual_backend == "auto":
            name = type(backend).__name__.lower()
            if "synthetic" in name:
                actual_backend = "synthetic"
            elif "picamera2" in name:
                actual_backend = "picamera2"
        if args.with_control:
            # 周期限幅必须围绕当前 fps 的标称周期，否则默认的 30~40ms 会把
            # 15fps（66.7ms）/60fps（16.7ms）等配置直接钳到错误周期。
            nominal_us = 1e6 / args.fps
            min_us = max(1000, int(round(nominal_us * 0.9)))
            max_us = max(min_us + 1, int(round(nominal_us * 1.2)))
            ctl = PhaseLockController(
                kp=args.kp, base_period_us=nominal_us,
                min_frame_us=min_us, max_frame_us=max_us,
            )
        backend.start()
        for i in range(args.frames):
            # 第一天基线要看到“未同步”的真实分布，不能因为超过门限就中断。
            try:
                pair = backend.read(strict=False)
            except StopIteration:
                print("[timestamp_baseline] 回放/采集数据耗尽，提前结束", flush=True)
                break
            except FrameSkewError as exc:
                read_errors += 1
                print(f"[timestamp_baseline] 读取帧对失败：{exc}", file=sys.stderr)
                continue
            if pair is None:
                break
            diffs_ms.append(pair.ts_diff_ns / 1e6)
            if not pair.skew_ok:
                bad_pairs += 1
            if ctl is not None:
                period = ctl.update(pair.ts_left_ns, pair.ts_right_ns)
                backend.set_slave_frame_duration(period)
                periods.append(period)
            if len(diffs_ms) % 25 == 0:
                print(f"  {len(diffs_ms)}/{args.frames}", flush=True)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"[timestamp_baseline] 采集失败：{exc}", file=sys.stderr)
        return 2
    finally:
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass

    if not diffs_ms:
        print("[timestamp_baseline] 没有采到任何帧对", file=sys.stderr)
        return 2
    all_stats = summarize(diffs_ms)
    stats = all_stats
    steady_start = 0
    if ctl is not None:
        # 控制开启后前段是收敛瞬态；主统计只取后 25% 稳态，避免把瞬态混进基线。
        settle = max(1, int(round(len(diffs_ms) * 0.25)))
        steady_start = len(diffs_ms) - settle
        stats = summarize(diffs_ms[steady_start:])
    iqr = (stats["p75"] - stats["p25"]) if stats["n"] >= 2 else 0.0
    print("\n=== SensorTimestamp 差（右 - 左，ms）===")
    if ctl is not None:
        print(f"  [控制稳态：丢弃前 {steady_start} 帧瞬态；全段中位 {_fmt(all_stats['median'])} ms]")
    print(f"  n={stats['n']}  median={_fmt(stats['median'])}  P25={_fmt(stats['p25'])}  "
          f"P75={_fmt(stats['p75'])}  IQR={iqr:.4f}")
    print(f"  min={_fmt(stats['min'])}  max={_fmt(stats['max'])}  "
          f"mean={_fmt(stats['mean'])}  std={_fmt(stats['std'])}")
    if ctl is not None:
        print(f"  控制结束周期={ctl.period_us:.1f} us  (初始 {1e6 / args.fps:.1f} us)")
    if actual_backend != "picamera2":
        print(f"\n注意：当前后端不是真实相机（backend={actual_backend}），数字只用于验证采集/配对/统计链路。")

    payload = {
        "backend": actual_backend,
        "backend_requested": args.backend,
        "frames": len(diffs_ms),
        "frames_requested": args.frames,
        "read_errors": read_errors,
        "with_control": bool(ctl),
        "kp": args.kp if ctl else None,
        "ts_diff_ms": stats,
        "ts_diff_ms_all": all_stats if ctl is not None else None,
        "steady_start_index": steady_start if ctl is not None else None,
        "iqr_ms": iqr,
        "bad_pairs": bad_pairs,
        "periods_us": periods[-10:],
        "per_frame_ms": diffs_ms,
    }
    try:
        write_json(Path(args.out), payload)
    except OSError as exc:
        print(f"[timestamp_baseline] 写 {args.out} 失败：{exc}", file=sys.stderr)
        return 2
    print(f"\n已写入 {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
