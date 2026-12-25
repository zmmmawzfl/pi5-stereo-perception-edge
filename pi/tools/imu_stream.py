"""Stream Pi-side IMU samples to the Host over ZMQ PUB (protocol v1).

Run from the repository root::

    .venv/bin/python -m pi.tools.imu_stream --backend synthetic --odr-hz 1000 \
        --rate-hz 200 --bind tcp://0.0.0.0:5561

Logs go to stderr; a single JSON stats summary is printed to stdout on exit.
See ``pi/imu/stream.py`` for the wire protocol and rate/stride rules.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import signal
import sys
import threading
import time
from typing import Any, Callable, Optional, Sequence

from pi.imu.base import ImuBackend, ImuError, ImuInfo
from pi.imu.factory import build_imu
from pi.imu.stream import (
    DEFAULT_BIND,
    DEFAULT_LOOP_SLEEP_S,
    DEFAULT_RATE_HZ,
    DEFAULT_STATS_EVERY_S,
    ImuStreamError,
    ImuStreamPublisher,
    StreamStats,
    compute_stride,
    fifo_health,
    should_publish,
    summarize_ms,
    validate_rate_hz,
)
from shared.config import load_config


@dataclass
class _StreamPlan:
    imu: ImuBackend
    info: ImuInfo
    source: str
    odr_hz: float
    rate_hz: float
    stride: int
    rate_hz_actual: float
    backend: str


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m pi.tools.imu_stream",
        description=(
            "把 Pi 侧 IMU 样本按协议 v1 通过 ZMQ PUB 发布给 Host"
            "（默认 tcp://0.0.0.0:5561，每样本一条 single-part UTF-8 JSON）"
        ),
    )
    parser.add_argument(
        "--config", default="configs/default.yaml",
        help="共享配置 YAML（默认 configs/default.yaml）",
    )
    parser.add_argument(
        "--backend", choices=("synthetic", "icm45686"), default=None,
        help="覆盖 imu.backend；默认取配置（配置未启用时必须显式指定）",
    )
    parser.add_argument("--spi-bus", type=int, default=None, help="SPI bus（默认取配置）")
    parser.add_argument("--spi-cs", type=int, default=None, help="SPI chip select（默认取配置）")
    parser.add_argument("--speed-hz", type=int, default=None, help="SPI 时钟 Hz（默认取配置）")
    parser.add_argument(
        "--odr-hz", type=int, default=None,
        help="覆盖 imu.odr_hz（icm45686 仅支持 3200/6400）",
    )
    parser.add_argument(
        "--max-fifo-records", type=int, default=None,
        help="单次 FIFO 读取上限 1..128（默认取配置）",
    )
    parser.add_argument(
        "--bind", default=DEFAULT_BIND,
        help=f"ZMQ PUB bind 地址（默认 {DEFAULT_BIND}；测试可用 tcp://127.0.0.1:*）",
    )
    parser.add_argument(
        "--rate-hz", type=float, default=DEFAULT_RATE_HZ,
        help=(
            "目标发布速率 Hz：1..1000；0 或 >=odr_hz 表示全发（默认 200）。"
            "实际速率 = odr_hz / stride，stride = max(1, round(odr_hz/rate_hz))"
        ),
    )
    parser.add_argument(
        "--stats-every", type=float, default=DEFAULT_STATS_EVERY_S,
        help="周期统计日志间隔秒；0 关闭（默认 5）",
    )
    parser.add_argument(
        "--duration-s", type=float, default=0.0,
        help="运行时长秒；0 表示一直运行（默认 0）",
    )
    return parser


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    return _build_parser().parse_args(argv)


def _validate_nonneg_float(name: str, value: Any) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数值：{value!r}") from exc
    if not math.isfinite(out) or out < 0:
        raise ValueError(f"{name} 必须是有限非负数：{value!r}")
    return out


def _build(args: argparse.Namespace) -> _StreamPlan:
    """Resolve config/CLI overrides, build the backend and compute stride."""
    cfg = load_config(args.config)
    backend = args.backend
    if backend is None:
        if not cfg.imu.enabled:
            raise ValueError(
                "IMU 未启用（imu.enabled=false）；请显式 --backend synthetic/icm45686，"
                "或在配置中启用 imu"
            )
        backend = cfg.imu.backend
        if backend in ("none", ""):
            raise ValueError("imu.backend=none；请显式 --backend synthetic/icm45686")
    if backend not in ("synthetic", "icm45686"):
        raise ValueError(f"未知 backend：{backend!r}（可选 synthetic/icm45686）")

    odr_hz = int(args.odr_hz if args.odr_hz is not None else cfg.imu.odr_hz)
    if odr_hz <= 0:
        raise ValueError(f"--odr-hz 必须 >0：{odr_hz}")
    if backend == "icm45686" and odr_hz not in (3200, 6400):
        raise ValueError("--backend icm45686 时 --odr-hz 只能是 3200 或 6400")

    spi_bus = int(args.spi_bus if args.spi_bus is not None else cfg.imu.spi_bus)
    spi_cs = int(args.spi_cs if args.spi_cs is not None else cfg.imu.spi_cs)
    if spi_bus < 0 or spi_cs < 0:
        raise ValueError("--spi-bus / --spi-cs 不能为负")
    speed_hz = int(args.speed_hz if args.speed_hz is not None else cfg.imu.spi_speed_hz)
    if not 100_000 <= speed_hz <= 24_000_000:
        raise ValueError("--speed-hz 必须在 100k..24M 内")
    max_fifo = int(
        args.max_fifo_records
        if args.max_fifo_records is not None
        else cfg.imu.max_fifo_records,
    )
    if not 1 <= max_fifo <= 128:
        raise ValueError("--max-fifo-records 必须在 1..128 内")

    _validate_nonneg_float("--duration-s", args.duration_s)
    _validate_nonneg_float("--stats-every", args.stats_every)
    if not isinstance(args.bind, str) or not args.bind.strip():
        raise ValueError("--bind 不能为空")
    rate_hz = validate_rate_hz(args.rate_hz, odr_hz)

    overrides = {
        "imu.enabled": True,
        "imu.backend": backend,
        "imu.odr_hz": odr_hz,
        "imu.spi_bus": spi_bus,
        "imu.spi_cs": spi_cs,
        "imu.spi_speed_hz": speed_hz,
        "imu.max_fifo_records": max_fifo,
    }
    cfg = load_config(args.config, overrides=overrides)
    imu = build_imu(cfg)
    if imu is None:
        raise ValueError("build_imu 返回 None（imu.enabled=false？）")
    try:
        info = imu.info()
        source = str(info.name).strip() if info.name else backend
        if not source:
            source = backend
        info_odr = float(info.odr_hz)
        if not math.isfinite(info_odr) or info_odr <= 0:
            raise ValueError(f"backend 报告非法 odr_hz：{info.odr_hz!r}")
        if info_odr != float(odr_hz):
            validate_rate_hz(rate_hz, info_odr)
        stride = compute_stride(info_odr, rate_hz)
    except Exception:
        try:
            imu.stop()
        except Exception:
            pass
        raise
    return _StreamPlan(
        imu=imu,
        info=info,
        source=source,
        odr_hz=info_odr,
        rate_hz=rate_hz,
        stride=stride,
        rate_hz_actual=info_odr / stride,
        backend=backend,
    )


def _install_stop_handlers(
    stop_event: threading.Event, signal_state: dict[str, Any]
) -> dict[int, Any]:
    """Install SIGINT/SIGTERM handlers that set ``stop_event``."""
    previous: dict[int, Any] = {}

    def _handler(signum: int, _frame: Any) -> None:
        try:
            name = signal.Signals(signum).name
        except ValueError:
            name = str(signum)
        signal_state["signal"] = name
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous[sig] = signal.getsignal(sig)
            signal.signal(sig, _handler)
        except (ValueError, OSError):
            previous.pop(sig, None)
    return previous


def _restore_stop_handlers(previous: dict[int, Any]) -> None:
    for sig, handler in previous.items():
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            pass


def _signal_stop_reason(signal_state: dict[str, Any]) -> str:
    name = signal_state.get("signal")
    return f"signal:{name}" if name else "signal"


def _format_stats_line(
    elapsed_s: float,
    stats: StreamStats,
    pub: Optional[ImuStreamPublisher],
    fifo: dict[str, int],
) -> str:
    loop = summarize_ms(stats.loop_intervals_ms)
    parts = [
        f"t={elapsed_s:.1f}s",
        f"read={stats.samples_read}",
        f"pub={stats.samples_published}",
        f"filtered={stats.samples_filtered}",
        f"dropped={stats.samples_dropped}",
    ]
    if pub is not None:
        parts.append(f"send_drop={pub.send_dropped}")
        parts.append(f"err={pub.encode_errors + pub.send_errors}")
    if loop["p50"] is not None:
        parts.append(
            f"loop_ms(p50={loop['p50']:.2f},p95={loop['p95']:.2f},max={loop['max']:.2f})"
        )
    if fifo:
        parts.append("fifo(" + ",".join(f"{k}={v}" for k, v in fifo.items()) + ")")
    return " ".join(parts)


def _run_loop(
    *,
    plan: _StreamPlan,
    pub: ImuStreamPublisher,
    stats: StreamStats,
    stop_event: threading.Event,
    signal_state: dict[str, Any],
    duration_s: float,
    stats_every: float,
    loop_sleep_s: float,
    log: Callable[[str], None],
) -> tuple[int, str, Optional[str]]:
    """Read → filter → publish until duration/signal/error; return status."""
    started = time.monotonic()
    last_stats = started
    last_iter_start = started
    stop_reason = "unknown"
    exit_code = 0
    error: Optional[str] = None
    while True:
        if stop_event.is_set():
            stop_reason = _signal_stop_reason(signal_state)
            break
        iter_start = time.monotonic()
        try:
            samples = list(plan.imu.read())
        except (ImuError, OSError, ValueError, RuntimeError) as exc:
            error = f"读取失败：{type(exc).__name__}: {exc}"
            log(error)
            exit_code = 1
            stop_reason = "error"
            break
        read_done = time.monotonic()
        stats.batches += 1
        stats.samples_read += len(samples)
        if not samples:
            stats.empty_reads += 1
        else:
            for sample in samples:
                if not should_publish(sample.seq, plan.stride):
                    stats.samples_filtered += 1
                    continue
                try:
                    sent = pub.publish(sample, source=plan.source, odr_hz=plan.odr_hz)
                except ImuStreamError as exc:
                    error = f"发布失败：{exc}"
                    log(error)
                    exit_code = 1
                    stop_reason = "error"
                    break
                if sent:
                    stats.samples_published += 1
            if exit_code != 0:
                break
        now = time.monotonic()
        stats.record_read_duration((read_done - iter_start) * 1000.0)
        stats.record_loop_interval((now - last_iter_start) * 1000.0)
        last_iter_start = now
        if stats_every > 0 and now - last_stats >= stats_every:
            log(_format_stats_line(now - started, stats, pub, fifo_health(plan.imu)))
            last_stats = now
        if stop_event.is_set():
            stop_reason = _signal_stop_reason(signal_state)
            break
        if duration_s > 0 and now - started >= duration_s:
            stop_reason = "duration"
            break
        remaining = loop_sleep_s - (time.monotonic() - iter_start)
        if remaining > 0:
            stop_event.wait(remaining)
    return exit_code, stop_reason, error


def _build_summary(
    *,
    plan: _StreamPlan,
    stats: StreamStats,
    pub: Optional[ImuStreamPublisher],
    elapsed_s: float,
    stop_reason: str,
    exit_code: int,
    error: Optional[str],
    bind: str,
    endpoint: Optional[str],
    fifo: dict[str, int],
) -> dict[str, Any]:
    return {
        "ok": exit_code == 0,
        "exit_code": exit_code,
        "stop_reason": stop_reason,
        "elapsed_s": round(elapsed_s, 3),
        "bind": bind,
        "endpoint": endpoint or bind,
        "backend": plan.backend,
        "source": plan.source,
        "odr_hz": plan.odr_hz,
        "rate_hz_requested": plan.rate_hz,
        "stride": plan.stride,
        "rate_hz_actual": round(plan.rate_hz_actual, 3),
        "samples_read": stats.samples_read,
        "samples_published": stats.samples_published,
        "samples_filtered": stats.samples_filtered,
        "samples_dropped": stats.samples_dropped,
        "send_dropped": pub.send_dropped if pub else 0,
        "encode_errors": pub.encode_errors if pub else 0,
        "send_errors": pub.send_errors if pub else 0,
        "bytes_sent": pub.bytes_sent if pub else 0,
        "batches": stats.batches,
        "empty_reads": stats.empty_reads,
        "loop_interval_ms": summarize_ms(stats.loop_intervals_ms),
        "read_ms": summarize_ms(stats.read_durations_ms),
        "fifo": fifo or None,
        "imu": plan.info.to_dict(),
        "last_error": pub.last_error if pub else None,
        "error": error,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    try:
        plan = _build(args)
    except (ValueError, OSError, ImuError, RuntimeError) as exc:
        print(f"[imu_stream] 参数/配置错误：{exc}", file=sys.stderr, flush=True)
        return 2

    stop_event = threading.Event()
    signal_state: dict[str, Any] = {"signal": None}
    previous_handlers = _install_stop_handlers(stop_event, signal_state)
    stats = StreamStats()
    pub: Optional[ImuStreamPublisher] = None
    exit_code = 0
    stop_reason = "unknown"
    error: Optional[str] = None
    started = time.monotonic()
    bind = args.bind
    endpoint: Optional[str] = None
    fifo: dict[str, int] = {}

    def log(message: str) -> None:
        print(f"[imu_stream] {message}", file=sys.stderr, flush=True)

    try:
        # Bind ZMQ before starting the sensor. Creating the PUB socket can take
        # ~80 ms on this Pi; if the IMU were already filling its 128-record
        # (40 ms) FIFO during that window, the very first read would see a full
        # FIFO and report a spurious startup overflow.
        try:
            pub = ImuStreamPublisher(bind)
        except (ImuStreamError, OSError, RuntimeError) as exc:
            error = f"ZMQ 绑定失败：{exc}"
            log(error)
            exit_code = 2
            stop_reason = "startup_error"
            return exit_code
        endpoint = pub.endpoint
        try:
            plan.imu.start()
        except (ImuError, OSError, ValueError, RuntimeError) as exc:
            error = f"IMU 启动失败：{type(exc).__name__}: {exc}"
            log(error)
            exit_code = 2
            stop_reason = "startup_error"
            return exit_code
        log(
            f"backend={plan.backend} source={plan.source} odr_hz={plan.odr_hz:g} "
            f"rate_hz={plan.rate_hz:g} stride={plan.stride} "
            f"actual_hz={plan.rate_hz_actual:.3f}"
        )
        log(f"已绑定 {endpoint}；按 Ctrl-C 或 SIGTERM 停止")
        exit_code, stop_reason, error = _run_loop(
            plan=plan,
            pub=pub,
            stats=stats,
            stop_event=stop_event,
            signal_state=signal_state,
            duration_s=float(args.duration_s),
            stats_every=float(args.stats_every),
            loop_sleep_s=DEFAULT_LOOP_SLEEP_S,
            log=log,
        )
        return exit_code
    except KeyboardInterrupt:
        stop_reason = "keyboard_interrupt"
        exit_code = 0
        return exit_code
    except Exception as exc:
        error = f"未预期错误：{type(exc).__name__}: {exc}"
        log(error)
        exit_code = 1
        stop_reason = "error"
        return exit_code
    finally:
        try:
            fifo = fifo_health(plan.imu)
        except Exception:
            fifo = {}
        try:
            plan.imu.stop()
        except Exception as exc:
            log(f"停止 IMU 时出错：{type(exc).__name__}: {exc}")
        if pub is not None:
            try:
                pub.close()
            except Exception as exc:
                log(f"关闭 ZMQ 时出错：{type(exc).__name__}: {exc}")
        _restore_stop_handlers(previous_handlers)
        elapsed_s = time.monotonic() - started
        summary = _build_summary(
            plan=plan,
            stats=stats,
            pub=pub,
            elapsed_s=elapsed_s,
            stop_reason=stop_reason,
            exit_code=exit_code,
            error=error,
            bind=bind,
            endpoint=endpoint,
            fifo=fifo,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
