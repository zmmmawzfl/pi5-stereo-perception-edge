"""Probe the IMU transport and print sample statistics.

Examples:
    python -m pi.tools.imu_probe --backend synthetic --seconds 1
    python -m pi.tools.imu_probe --backend icm45686 --spi-bus 0 --spi-cs 0

The ICM-45686 path is experimental until the board is wired and the first
WHO_AM_I/FIFO checks pass; synthetic is the offline smoke path.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time

from pi.imu.base import ImuError
from pi.imu.icm45686 import Icm45686, Icm45686Config
from pi.imu.synthetic import SyntheticImu
from shared.config import load_config


def _positive(name: str, value: float) -> float:
    if not math.isfinite(float(value)) or float(value) <= 0:
        raise ValueError(f"{name} 必须为正数")
    return float(value)


def _build(args: argparse.Namespace):
    cfg = load_config(args.config)
    if args.backend is None and not cfg.imu.enabled:
        raise ValueError("IMU 未启用（imu.enabled=false）；请显式 --backend synthetic/icm45686")
    backend = args.backend if args.backend is not None else cfg.imu.backend
    odr = args.odr_hz if args.odr_hz is not None else cfg.imu.odr_hz
    if int(odr) not in (3200, 6400):
        raise ValueError("--odr-hz 只能是 3200 或 6400")
    if backend == "synthetic":
        return SyntheticImu(odr_hz=int(odr))
    if backend == "icm45686":
        bus = args.spi_bus if args.spi_bus is not None else cfg.imu.spi_bus
        cs = args.spi_cs if args.spi_cs is not None else cfg.imu.spi_cs
        speed = args.speed_hz if args.speed_hz is not None else cfg.imu.spi_speed_hz
        if int(bus) < 0 or int(cs) < 0:
            raise ValueError("--spi-bus/--spi-cs 不能为负")
        _positive("--speed-hz", speed)
        return Icm45686.open_spi(
            bus=int(bus),
            cs=int(cs),
            speed_hz=int(speed),
            config=Icm45686Config(
                odr_hz=int(odr),
                accel_range_g=cfg.imu.accel_range_g,
                gyro_range_dps=cfg.imu.gyro_range_dps,
                max_fifo_records=cfg.imu.max_fifo_records,
            ),
        )
    if backend in ("none", ""):
        raise ValueError("imu.backend=none；用 --backend synthetic/icm45686")
    raise ValueError(f"未知 backend: {backend}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="IMU probe (ICM-45686 / synthetic)")
    ap.add_argument("--config", default="configs/default.yaml")
    ap.add_argument("--backend", choices=("synthetic", "icm45686"), default=None)
    ap.add_argument("--spi-bus", type=int, default=None)
    ap.add_argument("--spi-cs", type=int, default=None)
    ap.add_argument("--speed-hz", type=int, default=None)
    ap.add_argument("--odr-hz", type=int, default=None)
    ap.add_argument("--seconds", type=float, default=2.0)
    ap.add_argument("--max-samples", type=int, default=200_000,
                    help="样本数安全上限，避免长时间/高频采集内存无限增长")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        _positive("--seconds", args.seconds)
        if args.max_samples < 1:
            raise ValueError("--max-samples 必须 >= 1")
        if args.odr_hz is not None and int(args.odr_hz) not in (3200, 6400):
            raise ValueError("--odr-hz 只能是 3200 或 6400")
        if args.spi_bus is not None and args.spi_bus < 0:
            raise ValueError("--spi-bus 不能为负")
        if args.spi_cs is not None and args.spi_cs < 0:
            raise ValueError("--spi-cs 不能为负")
        if args.speed_hz is not None:
            _positive("--speed-hz", args.speed_hz)
    except ValueError as exc:
        print(f"[imu_probe] 参数错误：{exc}", file=sys.stderr)
        return 2

    imu = None
    samples = []
    error: Exception | None = None
    try:
        imu = _build(args)
        imu.start()
        end = time.monotonic() + args.seconds
        while time.monotonic() < end and len(samples) < args.max_samples:
            batch = imu.read()
            remaining = args.max_samples - len(samples)
            samples.extend(batch[:remaining])
            if len(samples) >= args.max_samples:
                break
            if not batch:
                time.sleep(0.001)
    except (OSError, ValueError, RuntimeError, ImuError) as exc:
        error = exc
        print(f"[imu_probe] 失败：{exc}", file=sys.stderr)
    finally:
        if imu is not None:
            try:
                imu.stop()
            except Exception:
                pass
    if error is not None or imu is None:
        return 2

    info = imu.info()
    fifo_stats = {}
    for key in ("backlog_events", "max_backlog_records", "overflow_events",
                "header_errors", "short_reads", "truncated_reads", "max_fifo_count"):
        if hasattr(imu, key):
            fifo_stats[key] = getattr(imu, key)
    summary = {
        "info": info.to_dict(),
        "samples": len(samples),
        "seconds": args.seconds,
        "max_samples": args.max_samples,
        "truncated": len(samples) >= args.max_samples,
        "fifo": fifo_stats or None,
        "first": samples[0].to_dict() if samples else None,
        "last": samples[-1].to_dict() if samples else None,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"{info.name}: who_am_i={info.who_am_i} odr={info.odr_hz:g} Hz")
        print(f"samples={len(samples)} / {args.seconds:g} s" +
              (f" (达到 --max-samples={args.max_samples} 上限)" if summary["truncated"] else ""))
        if fifo_stats:
            print("fifo: " + " ".join(f"{k}={v}" for k, v in fifo_stats.items()))
        if samples:
            s = samples[-1]
            print(
                "last accel(m/s^2)="
                f"({s.accel_mps2[0]:+.3f}, {s.accel_mps2[1]:+.3f}, {s.accel_mps2[2]:+.3f}) "
                "gyro(rad/s)="
                f"({s.gyro_rad_s[0]:+.4f}, {s.gyro_rad_s[1]:+.4f}, {s.gyro_rad_s[2]:+.4f})"
            )
    return 0 if samples else 2


if __name__ == "__main__":
    raise SystemExit(main())
