"""霍尔编码器只读实时监视器（手动转轮/拔线诊断用）。

只读 GPIO（内部上拉），不驱动电机、不修改配置。每 --interval 秒打印各候选
GPIO 的区间边沿数与累计数；结束时输出汇总并可选写 JSON。

典型用法：
    .venv/bin/python -m pi.tools.encoder_watch --seconds 180 \
        --out runs/encoder_watch/result.json

注意：手动转轮时边沿计数只用于判断“哪组引脚/哪根线在动”，不做方向解码。
"""
from __future__ import annotations

import argparse
import json
import math
import signal
import sys
import time
from pathlib import Path
from typing import Callable, Dict, Mapping, Optional, Sequence

PREFIX = "[encoder-watch]"

# 当前需要观察的候选编码器 GPIO：上次实测的 4 路 + 配置预留的 2 路。
DEFAULT_GPIOS = (16, 19, 20, 21, 26, 27)
DEFAULT_SECONDS = 120.0
DEFAULT_INTERVAL = 0.5
MAX_GPIO = 27

# 物理排针脚号（仅用于显示，避免用户区分不了 BCM/物理脚）。
PHYSICAL_PIN = {
    16: 36,
    19: 35,
    20: 38,
    21: 40,
    26: 37,
    27: 13,
}

# 图例：说明每个脚当前对应的线/通道（线色以实测记录为准）。
PIN_NOTES = {
    16: "A 通道绿线(B) 实测；目标 Pin40",
    19: "B 通道黄线(A) 实测；目标 Pin37",
    20: "A 通道黄线(A)；配置 A 通道 A 预留",
    21: "配置 A 通道 B 预留",
    26: "配置 B 通道 A 预留",
    27: "B 通道绿线(B)；配置 B 通道 B 预留",
}


def gpio_label(pin: int) -> str:
    physical = PHYSICAL_PIN.get(pin)
    return f"GPIO{pin}(Pin{physical})" if physical is not None else f"GPIO{pin}"


def parse_gpio_list(raw: str) -> tuple[int, ...]:
    """解析逗号分隔的 GPIO 列表；拒绝空项、非整数、越界和重复。"""
    text = str(raw).strip()
    if not text:
        raise ValueError("GPIO 列表不能为空")
    out: list[int] = []
    for item in text.split(","):
        token = item.strip()
        if not token:
            raise ValueError("GPIO 列表存在空项")
        try:
            pin = int(token, 10)
        except ValueError as exc:
            raise ValueError(f"GPIO 必须是十进制整数: {token!r}") from exc
        if pin < 0 or pin > MAX_GPIO:
            raise ValueError(f"GPIO 超出 0..{MAX_GPIO}: {pin}")
        if pin in out:
            raise ValueError(f"GPIO 重复: {pin}")
        out.append(pin)
    return tuple(out)


class EdgeCounter:
    """按 GPIO 统计电平跳变（区间计数 + 累计计数 + 首次/末次活动时间）。"""

    def __init__(self, pins: Sequence[int], initial_levels: Mapping[int, int]):
        self.pins = tuple(pins)
        self._last: Dict[int, int] = {}
        for pin in self.pins:
            if pin not in initial_levels:
                raise KeyError(f"缺少 GPIO{pin} 的初始电平")
            level = initial_levels[pin]
            if level not in (0, 1):
                raise ValueError(f"GPIO{pin} 初始电平必须是 0/1: {level!r}")
            self._last[pin] = int(level)
        self.total: Dict[int, int] = {pin: 0 for pin in self.pins}
        self.interval: Dict[int, int] = {pin: 0 for pin in self.pins}
        self.first_change_s: Dict[int, Optional[float]] = {pin: None for pin in self.pins}
        self.last_change_s: Dict[int, Optional[float]] = {pin: None for pin in self.pins}

    def observe(self, pin: int, level: int, elapsed_s: float) -> bool:
        """记录一次采样；电平变化返回 True 并累计，否则 False。"""
        if pin not in self._last:
            raise KeyError(f"未监视 GPIO{pin}")
        if level not in (0, 1):
            raise ValueError(f"GPIO{pin} 电平必须是 0/1: {level!r}")
        if level == self._last[pin]:
            return False
        self._last[pin] = level
        self.total[pin] += 1
        self.interval[pin] += 1
        if self.first_change_s[pin] is None:
            self.first_change_s[pin] = elapsed_s
        self.last_change_s[pin] = elapsed_s
        return True

    def reset_interval(self) -> None:
        for pin in self.pins:
            self.interval[pin] = 0

    def levels(self) -> Dict[int, int]:
        return dict(self._last)


def format_interval(elapsed_s: float, interval_counts: Mapping[int, int],
                    total_counts: Mapping[int, int], pins: Sequence[int]) -> str:
    parts = [f"{pin}={int(interval_counts.get(pin, 0))}/{int(total_counts.get(pin, 0))}"
             for pin in pins]
    active = [str(pin) for pin in pins if int(interval_counts.get(pin, 0)) > 0]
    active_text = ",".join(active) if active else "-"
    return (f"[{elapsed_s:6.2f}s] 区间/累计: " + " ".join(parts)
            + f" | 活动: {active_text}")


def format_summary(pins: Sequence[int], total_counts: Mapping[int, int],
                   first_change_s: Mapping[int, Optional[float]],
                   last_change_s: Mapping[int, Optional[float]],
                   elapsed_s: float) -> str:
    active = [pin for pin in pins if int(total_counts.get(pin, 0)) > 0]
    active_text = ", ".join(gpio_label(p) for p in active) if active else "无"
    parts = [f"{gpio_label(pin)}={int(total_counts.get(pin, 0))}" for pin in pins]
    lines = [
        f"{PREFIX} DONE elapsed={elapsed_s:.2f}s 总边沿: " + " ".join(parts),
        f"{PREFIX} 活动脚: {active_text}",
    ]
    detail = []
    for pin in active:
        first = first_change_s.get(pin)
        last = last_change_s.get(pin)
        if first is not None and last is not None:
            detail.append(f"{gpio_label(pin)} 首次={first:.2f}s 末次={last:.2f}s")
    if detail:
        lines.append(f"{PREFIX} " + "; ".join(detail))
    return "\n".join(lines)


def build_summary(pins: Sequence[int], counter: EdgeCounter, elapsed_s: float,
                  requested_seconds: float, stopped_by_signal: bool) -> dict:
    active = [pin for pin in pins if counter.total.get(pin, 0) > 0]
    return {
        "tool": "encoder_watch",
        "requested_seconds": requested_seconds,
        "elapsed_s": round(float(elapsed_s), 3),
        "pins": list(pins),
        "counts": {str(pin): int(counter.total.get(pin, 0)) for pin in pins},
        "active_pins": active,
        "first_change_s": {str(pin): counter.first_change_s.get(pin) for pin in pins},
        "last_change_s": {str(pin): counter.last_change_s.get(pin) for pin in pins},
        "stopped_by_signal": bool(stopped_by_signal),
    }


def monitor_pins(pins: Sequence[int], seconds: float, interval: float,
                 read_pin: Callable[[int], int], *,
                 clock: Callable[[], float] = time.monotonic,
                 stop_flag: Optional[list[bool]] = None,
                 emit: Optional[Callable[[str], None]] = None,
                 started_at: Optional[str] = None) -> dict:
    """轮询监视主循环（可在测试中注入 read_pin/clock/emit）。"""
    if emit is None:
        emit = lambda msg: print(msg, flush=True)
    if stop_flag is None:
        stop_flag = [False]

    def _stopped() -> bool:
        return bool(stop_flag[0])

    t0 = clock()
    initial = {pin: read_pin(pin) for pin in pins}
    counter = EdgeCounter(pins, initial)
    next_print = interval
    elapsed = 0.0
    while True:
        now = clock()
        elapsed = max(0.0, now - t0)
        if _stopped() or elapsed >= seconds:
            break
        for pin in pins:
            level = read_pin(pin)
            counter.observe(pin, level, elapsed)
        if elapsed >= next_print:
            emit(format_interval(elapsed, counter.interval, counter.total, pins))
            counter.reset_interval()
            next_print += interval
            if next_print <= elapsed:
                next_print = elapsed + interval
    # 若最后一次打印之后还有未打印的区间，补一行，便于观察停止前活动。
    if any(counter.interval.get(pin, 0) > 0 for pin in pins) and not _stopped():
        emit(format_interval(elapsed, counter.interval, counter.total, pins))
        counter.reset_interval()
    summary = build_summary(pins, counter, elapsed, seconds, _stopped())
    summary["started_at"] = started_at
    emit(format_summary(pins, counter.total, counter.first_change_s,
                        counter.last_change_s, elapsed))
    return summary


def _positive_seconds(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是数值: {raw!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("必须是 >0 的有限数值")
    return value


def _positive_interval(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是数值: {raw!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("必须是 >0 的有限数值")
    return value


def _gpio_arg(raw: str) -> tuple[int, ...]:
    try:
        return parse_gpio_list(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="encoder_watch",
        description="只读监视候选霍尔编码器 GPIO 的边沿计数（手动转轮/拔线诊断）。",
    )
    ap.add_argument("--seconds", type=_positive_seconds, default=DEFAULT_SECONDS,
                    help=f"运行时长（秒，>0，默认 {DEFAULT_SECONDS:g}）")
    ap.add_argument("--interval", type=_positive_interval, default=DEFAULT_INTERVAL,
                    help=f"打印间隔（秒，>0，默认 {DEFAULT_INTERVAL:g}）")
    ap.add_argument("--gpios", type=_gpio_arg, default=DEFAULT_GPIOS,
                    help="逗号分隔 GPIO 列表（0..27，默认 16,19,20,21,26,27）")
    ap.add_argument("--out", default=None, help="结束时写 JSON 汇总的路径（可选）")
    return ap


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def write_summary_json(path: str, summary: Mapping[str, object]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(dict(summary), ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(target)
    return target


def _run_lgpio(pins: Sequence[int], seconds: float, interval: float,
               out_path: Optional[str], stop_flag: list[bool]) -> int:
    try:
        import lgpio  # type: ignore
    except Exception as exc:
        print(f"{PREFIX} 无法导入 lgpio: {exc}", file=sys.stderr)
        return 2

    handle = None
    claimed: list[int] = []
    try:
        handle = lgpio.gpiochip_open(0)
        for pin in pins:
            try:
                lgpio.gpio_claim_input(handle, pin, lgpio.SET_PULL_UP)
            except Exception as exc:
                print(f"{PREFIX} 占用 GPIO{pin} 失败: {exc}", file=sys.stderr)
                return 2
            claimed.append(pin)

        def read_pin(pin: int) -> int:
            level = lgpio.gpio_read(handle, pin)
            if level < 0:
                raise RuntimeError(f"读取 GPIO{pin} 失败: {level}")
            return int(level)

        print(f"{PREFIX} READY 只读监视 {len(pins)} 路（内部上拉）：", flush=True)
        for pin in pins:
            note = PIN_NOTES.get(pin, "")
            suffix = f" {note}" if note else ""
            print(f"{PREFIX}   {gpio_label(pin)}{suffix}", flush=True)
        print(f"{PREFIX} seconds={seconds:g} interval={interval:g}s；不驱动电机；"
              f"手动转轮/拔线即可观察计数。", flush=True)
        started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        summary = monitor_pins(pins, seconds, interval, read_pin,
                               stop_flag=stop_flag, started_at=started_at)
        if out_path:
            target = write_summary_json(out_path, summary)
            print(f"{PREFIX} 汇总已写入 {target}", flush=True)
        return 0
    finally:
        for pin in claimed:
            try:
                lgpio.gpio_free(handle, pin)
            except Exception:
                pass
        if handle is not None:
            try:
                lgpio.gpiochip_close(handle)
            except Exception:
                pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    stop_flag = [False]

    def _handle(signum, frame):
        stop_flag[0] = True

    previous = {}
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous[sig] = signal.getsignal(sig)
            signal.signal(sig, _handle)
        except (ValueError, OSError):
            pass
    try:
        return _run_lgpio(args.gpios, args.seconds, args.interval, args.out, stop_flag)
    except KeyboardInterrupt:
        return 130
    finally:
        for sig, handler in previous.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    sys.exit(main())
