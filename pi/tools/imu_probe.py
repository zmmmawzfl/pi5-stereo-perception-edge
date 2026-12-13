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
import time

from pi.imu.icm45686 import Icm45686, Icm45686Config
from pi.imu.synthetic import SyntheticImu
from shared.config import load_config


def _build(args: argparse.Namespace):
    cfg = load_config(args.config)
    backend = args.backend or cfg.imu.backend
    if backend == "synthetic":
        return SyntheticImu(odr_hz=args.odr_hz or cfg.imu.odr_hz)
    if backend == "icm45686":
        return Icm45686.open_spi(
            bus=args.spi_bus if args.spi_bus is not None else cfg.imu.spi_bus,
            cs=args.spi_cs if args.spi_cs is not None else cfg.imu.spi_cs,
            speed_hz=args.speed_hz or cfg.imu.spi_speed_hz,
            config=Icm45686Config(
                odr_hz=args.odr_hz or cfg.imu.odr_hz,
                accel_range_g=cfg.imu.accel_range_g,
                gyro_range_dps=cfg.imu.gyro_range_dps,
                max_fifo_records=cfg.imu.max_fifo_records,
            ),
        )
    if backend in ("none", ""):
        raise SystemExit("imu.backend=none；用 --backend synthetic/icm45686")
    raise SystemExit(f"未知 backend: {backend}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="IMU probe (ICM-45686 / synthetic)")
    ap.add_argument("--config", default="configs/default.yaml")
    ap.add_argument("--backend", choices=("synthetic", "icm45686"), default=None)
    ap.add_argument("--spi-bus", type=int, default=None)
    ap.add_argument("--spi-cs", type=int, default=None)
    ap.add_argument("--speed-hz", type=int, default=None)
    ap.add_argument("--odr-hz", type=int, default=None)
    ap.add_argument("--seconds", type=float, default=2.0)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    samples = []
    imu = _build(args)
    try:
        imu.start()
        end = time.monotonic() + max(0.1, args.seconds)
        while time.monotonic() < end:
            batch = imu.read()
            samples.extend(batch)
            if not batch:
                time.sleep(0.001)
    finally:
        imu.stop()

    info = imu.info()
    summary = {
        "info": info.to_dict(),
        "samples": len(samples),
        "first": samples[0].to_dict() if samples else None,
        "last": samples[-1].to_dict() if samples else None,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"{info.name}: who_am_i={info.who_am_i} odr={info.odr_hz:g} Hz")
        print(f"samples={len(samples)} / {args.seconds:g} s")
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
