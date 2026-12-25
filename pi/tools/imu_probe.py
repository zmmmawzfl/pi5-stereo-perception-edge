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
from pi.imu.icm45686 import FIFO_RECORD_SIZE, Icm45686, Icm45686Config
from pi.imu.synthetic import SyntheticImu
from shared.config import load_config


def _positive(name: str, value: float) -> float:
    if not math.isfinite(float(value)) or float(value) <= 0:
        raise ValueError(f"{name} 必须为正数")
    return float(value)


def _percentile(sorted_values, q: float) -> float:
    """Nearest-rank percentile for an already sorted non-empty list."""
    if q <= 0:
        return float(sorted_values[0])
    if q >= 100:
        return float(sorted_values[-1])
    idx = int(math.ceil(q / 100.0 * len(sorted_values))) - 1
    idx = min(max(idx, 0), len(sorted_values) - 1)
    return float(sorted_values[idx])


def _ms_summary(values_ns):
    """Summarize a list of nanosecond durations/intervals in milliseconds."""
    if not values_ns:
        return None
    v = sorted(float(x) for x in values_ns)

    def ms(x: float) -> float:
        val = round(x / 1e6, 3)
        return 0.0 if val == 0 else val

    return {
        "min": ms(_percentile(v, 0)),
        "p50": ms(_percentile(v, 50)),
        "p95": ms(_percentile(v, 95)),
        "p99": ms(_percentile(v, 99)),
        "p99_9": ms(_percentile(v, 99.9)),
        "max": ms(v[-1]),
    }


def _count_summary(values):
    if not values:
        return None
    v = sorted(int(x) for x in values)
    return {
        "p50": int(_percentile(v, 50)),
        "p95": int(_percentile(v, 95)),
        "max": int(v[-1]),
    }


class _TimedTransport:
    """Wrap a register transport to time each SPI read_regs transaction.

    Pi 5 routes SPI through RP1 over PCIe; under Ethernet/NVMe/USB load, a
    single FIFO-data SPI transaction can grow from microseconds to
    milliseconds even on PREEMPT_RT.  Probe timing therefore separates
    per-transaction SPI duration (here) from scheduler wake-up jitter.
    """

    def __init__(self, inner):
        self._inner = inner
        self.reads = []

    def read_regs(self, reg, length):
        t0 = time.monotonic_ns()
        try:
            return self._inner.read_regs(reg, length)
        finally:
            self.reads.append((int(reg), int(length), time.monotonic_ns() - t0))

    def write_reg(self, reg, value):
        return self._inner.write_reg(reg, value)

    def read_bank(self, address):
        return self._inner.read_bank(address)

    def write_bank(self, address, value):
        return self._inner.write_bank(address, value)

    def close(self):
        return self._inner.close()

    def __getattr__(self, name):
        return getattr(self._inner, name)


def summarize_spi_reads(transactions):
    """Summarize per-read_regs SPI transactions: (reg, length, duration_ns)."""
    if not transactions:
        return None
    fifo_data = []
    fifo_count = []
    other = []
    for reg, length, duration_ns in transactions:
        item = (int(length), int(duration_ns))
        if int(reg) == 0x14:
            fifo_data.append(item)
        elif int(reg) == 0x12:
            fifo_count.append(item)
        else:
            other.append(item)

    def block(items, is_data=False):
        if not items:
            return None
        out = {
            "count": len(items),
            "duration_ms": _ms_summary([d for _, d in items]),
        }
        if is_data:
            out["records_total"] = sum(length // FIFO_RECORD_SIZE for length, _ in items)
            out["records_max"] = max(length // FIFO_RECORD_SIZE for length, _ in items)
        else:
            out["bytes_max"] = max(length for length, _ in items)
        return out

    return {
        "total_reads": len(transactions),
        "fifo_data": block(fifo_data, is_data=True),
        "fifo_count": block(fifo_count),
        "other": block(other),
    }


def summarize_timing(loop_starts_ns, read_durations_ns, batch_sizes,
                     start_ns, end_ns, samples, period_ns=0, odr_hz=None,
                     spi_reads=None):
    """Summarize probe loop/read/FIFO timing for bring-up and RT A/B tests.

    All statistics are computed from already-collected values; the function is
    pure so jitter output can be tested without a real IMU.
    """
    elapsed_ns = max(1, int(end_ns) - int(start_ns))
    elapsed_s = elapsed_ns / 1e9
    intervals_ns = [b - a for a, b in zip(loop_starts_ns, loop_starts_ns[1:])]
    timing = {
        "loops": len(loop_starts_ns),
        "samples": len(samples),
        "elapsed_s": round(elapsed_s, 4),
        "effective_rate_hz": round(len(samples) / elapsed_s, 2),
        "period_ms": round(period_ns / 1e6, 3) if period_ns else None,
        "loop_interval_ms": _ms_summary(intervals_ns),
        "read_duration_ms": _ms_summary(read_durations_ns),
        "batch_size": _count_summary(batch_sizes),
    }
    if intervals_ns and period_ns:
        jitter_ns = [x - period_ns for x in intervals_ns]
        jitter = _ms_summary(jitter_ns) or {}
        jitter["over_1_5x_period"] = sum(1 for x in intervals_ns if x > 1.5 * period_ns)
        jitter["over_2x_period"] = sum(1 for x in intervals_ns if x > 2 * period_ns)
        timing["sleep_jitter_ms"] = jitter
    host_ts = [int(s.timestamp_ns) for s in samples]
    if len(host_ts) >= 2:
        deltas = [b - a for a, b in zip(host_ts, host_ts[1:])]
        sample_ts = {
            "host_span_ms": round((host_ts[-1] - host_ts[0]) / 1e6, 3),
            "max_gap_ms": round(max(deltas) / 1e6, 3),
        }
        if odr_hz:
            nominal_ns = 1e9 / float(odr_hz)
            sample_ts["gaps_over_1_5x_odr"] = sum(
                1 for d in deltas if d > 1.5 * nominal_ns
            )
        timing["sample_timestamp"] = sample_ts
    raw_ts = [int(s.sensor_timestamp) for s in samples if s.sensor_timestamp is not None]
    if len(raw_ts) >= 2:
        raw_deltas = [((b - a) & 0xFFFF) for a, b in zip(raw_ts, raw_ts[1:])]
        timing["sensor_timestamp"] = {
            "samples": len(raw_ts),
            "samples_total": len(samples),
            "effective_ratio": round(len(raw_ts) / len(samples), 4) if samples else 0.0,
            "delta_raw_min": int(min(raw_deltas)),
            "delta_raw_p50": int(_percentile(sorted(raw_deltas), 50)),
            "delta_raw_max": int(max(raw_deltas)),
            "zero_delta_count": sum(1 for d in raw_deltas if d == 0),
            "wrap_count": sum(1 for a, b in zip(raw_ts, raw_ts[1:]) if b < a),
        }
    if spi_reads:
        timing["spi_reads"] = spi_reads
    return timing


def format_timing(timing) -> str:
    if not timing:
        return ""

    def fmt(block) -> str:
        if not block:
            return "n/a"
        return (
            f"p50={block['p50']:.3f} p95={block['p95']:.3f} "
            f"p99={block['p99']:.3f} p99.9={block['p99_9']:.3f} max={block['max']:.3f}"
        )

    lines = [
        f"timing: loops={timing['loops']} samples={timing['samples']} "
        f"elapsed={timing['elapsed_s']:g}s rate={timing['effective_rate_hz']:g} Hz "
        f"period_ms={timing['period_ms']}",
        "  loop_interval_ms: " + fmt(timing.get("loop_interval_ms")),
    ]
    jitter = timing.get("sleep_jitter_ms")
    if jitter:
        lines.append(
            "  sleep_jitter_ms: " + fmt(jitter)
            + f" over_1.5x={jitter['over_1_5x_period']} over_2x={jitter['over_2x_period']}"
        )
    lines.append("  read_duration_ms: " + fmt(timing.get("read_duration_ms")))
    batch = timing.get("batch_size")
    if batch:
        lines.append(
            f"  batch_size: p50={batch['p50']} p95={batch['p95']} max={batch['max']}"
        )
    sample_ts = timing.get("sample_timestamp")
    if sample_ts:
        extra = ""
        if "gaps_over_1_5x_odr" in sample_ts:
            extra = f" gaps_over_1.5x_odr={sample_ts['gaps_over_1_5x_odr']}"
        lines.append(
            f"  sample_timestamp: span={sample_ts['host_span_ms']:.3f} ms "
            f"max_gap={sample_ts['max_gap_ms']:.3f} ms{extra}"
        )
    raw = timing.get("sensor_timestamp")
    if raw:
        lines.append(
            f"  sensor_timestamp: samples={raw['samples']} "
            f"effective={raw['samples']}/{raw['samples_total']} "
            f"delta_raw p50={raw['delta_raw_p50']} min={raw['delta_raw_min']} "
            f"max={raw['delta_raw_max']} zero={raw['zero_delta_count']} "
            f"wrap={raw['wrap_count']}"
        )
    spi = timing.get("spi_reads")
    if spi:
        lines.append(f"  spi_reads: total={spi['total_reads']} (per read_regs transaction)")
        for key, label in (("fifo_data", "spi_fifo_data"), ("fifo_count", "spi_fifo_count"),
                           ("other", "spi_other")):
            blk = spi.get(key)
            if not blk:
                continue
            if key == "fifo_data":
                extra = (f" records_max={blk['records_max']} "
                         f"records_total={blk['records_total']}")
            else:
                extra = f" bytes_max={blk['bytes_max']}"
            lines.append(f"  {label}: count={blk['count']}{extra} "
                         + fmt(blk["duration_ms"]))
    return "\n".join(lines)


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
        max_fifo = (args.max_fifo_records if args.max_fifo_records is not None
                    else cfg.imu.max_fifo_records)
        return Icm45686.open_spi(
            bus=int(bus),
            cs=int(cs),
            speed_hz=int(speed),
            config=Icm45686Config(
                odr_hz=int(odr),
                accel_range_g=cfg.imu.accel_range_g,
                gyro_range_dps=cfg.imu.gyro_range_dps,
                max_fifo_records=max_fifo,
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
    ap.add_argument("--max-fifo-records", type=int, default=None,
                    help="单次 FIFO_DATA SPI 事务的最大记录数（1..128；默认取配置 64）")
    ap.add_argument("--seconds", type=float, default=2.0)
    ap.add_argument("--max-samples", type=int, default=200_000,
                    help="样本数安全上限，避免长时间/高频采集内存无限增长")
    ap.add_argument("--period-ms", type=float, default=0.0,
                    help="轮询周期（毫秒）；0=不定周期；建议 2–10 用于抖动测量")
    ap.add_argument("--stats", action="store_true",
                    help="输出循环间隔/读取耗时/睡眠抖动/FIFO 统计，用于评估 RT 内核")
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
        if args.max_fifo_records is not None and not (1 <= args.max_fifo_records <= 128):
            raise ValueError("--max-fifo-records 必须在 1..128 内")
        if (not math.isfinite(float(args.period_ms))
                or args.period_ms < 0 or args.period_ms > 1000):
            raise ValueError("--period-ms 必须在 0..1000 内（0=不定周期）")
    except ValueError as exc:
        print(f"[imu_probe] 参数错误：{exc}", file=sys.stderr)
        return 2

    imu = None
    samples = []
    error: Exception | None = None
    loop_starts_ns = []
    read_durations_ns = []
    batch_sizes = []
    start_ns = 0
    end_ns = 0
    timed_transport = None
    try:
        imu = _build(args)
        imu.start()
        if args.stats and hasattr(imu, "transport"):
            timed_transport = _TimedTransport(imu.transport)
            imu.transport = timed_transport
        period_ns = int(round(args.period_ms * 1e6)) if args.period_ms > 0 else 0
        start_ns = time.monotonic_ns()
        end_ns = start_ns
        deadline_ns = start_ns + period_ns if period_ns else 0
        end = time.monotonic() + args.seconds
        while time.monotonic() < end and len(samples) < args.max_samples:
            if period_ns:
                now_ns = time.monotonic_ns()
                if deadline_ns > now_ns:
                    time.sleep((deadline_ns - now_ns) / 1e9)
                elif now_ns - deadline_ns > period_ns:
                    deadline_ns = now_ns
            t0_ns = time.monotonic_ns()
            batch = imu.read()
            t1_ns = time.monotonic_ns()
            loop_starts_ns.append(t0_ns)
            read_durations_ns.append(t1_ns - t0_ns)
            batch_sizes.append(len(batch))
            remaining = args.max_samples - len(samples)
            samples.extend(batch[:remaining])
            if len(samples) >= args.max_samples:
                break
            if period_ns:
                deadline_ns += period_ns
            elif not batch:
                time.sleep(0.001)
        end_ns = time.monotonic_ns()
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
                "header_errors", "short_reads", "truncated_reads", "max_fifo_count",
                "timestamp_fallback_batches"):
        if hasattr(imu, key):
            fifo_stats[key] = getattr(imu, key)
    timing = None
    if args.stats:
        spi_summary = summarize_spi_reads(timed_transport.reads) if timed_transport is not None else None
        timing = summarize_timing(
            loop_starts_ns, read_durations_ns, batch_sizes,
            start_ns, end_ns, samples,
            period_ns=(int(round(args.period_ms * 1e6)) if args.period_ms > 0 else 0),
            odr_hz=info.odr_hz,
            spi_reads=spi_summary,
        )
    summary = {
        "info": info.to_dict(),
        "samples": len(samples),
        "seconds": args.seconds,
        "max_samples": args.max_samples,
        "truncated": len(samples) >= args.max_samples,
        "fifo": fifo_stats or None,
        "timing": timing,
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
        if timing is not None:
            print(format_timing(timing))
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
