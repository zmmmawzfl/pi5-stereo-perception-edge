"""只读编码器读数：四倍频计数 / 方向 / invalid / 可选 rpm。

读取 configs/drive/motor_at8236.yaml 的 encoders：left a/b=20/21、right a/b=26/27。
只 claim input + 内部上拉，不驱动电机、不经过驱动/控制器；不需要 --enable。

用法：
    .venv/bin/python -m pi.tools.encoder_read --seconds 10 --out runs/encoder_read.json
    .venv/bin/python -m pi.tools.encoder_read --left-invert --seconds 10   # 方向反了再加
    .venv/bin/python -m pi.tools.encoder_read --left-cpr 44 --right-cpr 44  # 可选 rpm 换算

方向约定：正向序列 00→01→11→10→00 时 count 每次 +1（A 超前 B 的常见接法）。
若实机方向相反用 --left-invert/--right-invert 翻转；不写会保留 raw 符号。
"""

from __future__ import annotations

import argparse
import json
import math
import signal
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

from pi.drive.config import DEFAULT_CONFIG_PATH, DriveConfigError, load_drive_config
from pi.drive.encoder import monitor_encoders

PREFIX = "[encoder-read]"


def _positive_seconds(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"必须是数值: {raw!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("必须是 >0 的有限数值")
    return value


def _optional_positive(raw: str) -> float:
    value = _positive_seconds(raw)
    return value


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="encoder_read",
        description="只读正交编码器读取（四倍频计数/方向/invalid；不驱动电机）。",
    )
    ap.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    ap.add_argument("--seconds", type=_positive_seconds, default=10.0)
    ap.add_argument("--interval", type=_positive_seconds, default=1.0)
    ap.add_argument("--out", default=None, help="结束时写 JSON 汇总（可选）")
    ap.add_argument("--left-invert", action="store_true", help="翻转左轮计数方向")
    ap.add_argument("--right-invert", action="store_true", help="翻转右轮计数方向")
    ap.add_argument("--left-cpr", type=_optional_positive, default=None,
                    help="左轮每转四倍频计数（可选，换算 rpm）")
    ap.add_argument("--right-cpr", type=_optional_positive, default=None,
                    help="右轮每转四倍频计数（可选，换算 rpm）")
    return ap


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def write_summary_json(path: str, summary: dict) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(dict(summary), ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(target)
    return target


def _run_lgpio(args: argparse.Namespace, left_pins, right_pins,
               stop_flag: list) -> int:
    try:
        import lgpio  # type: ignore
    except Exception as exc:
        print(f"{PREFIX} 无法导入 lgpio: {exc}", file=sys.stderr)
        return 2
    handle = None
    claimed: list[int] = []
    try:
        handle = lgpio.gpiochip_open(0)
        for pin in tuple(left_pins) + tuple(right_pins):
            lgpio.gpio_claim_input(handle, pin, lgpio.SET_PULL_UP)
            claimed.append(pin)

        def read_pin(pin: int) -> int:
            level = lgpio.gpio_read(handle, pin)
            if level < 0:
                raise RuntimeError(f"读取 GPIO{pin} 失败: {level}")
            return int(level)

        print(f"{PREFIX} READY 只读：left a/b={left_pins[0]}/{left_pins[1]} "
              f"right a/b={right_pins[0]}/{right_pins[1]}（内部上拉，不驱动电机）",
              flush=True)
        summary = monitor_encoders(
            left_pins, right_pins, args.seconds, args.interval, read_pin,
            stop_flag=stop_flag, left_invert=args.left_invert,
            right_invert=args.right_invert, left_cpr=args.left_cpr,
            right_cpr=args.right_cpr,
            started_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        )
        if args.out:
            target = write_summary_json(args.out, summary)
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
    try:
        cfg = load_drive_config(args.config)
    except (DriveConfigError, OSError) as exc:
        print(f"{PREFIX} 配置错误: {exc}", file=sys.stderr)
        return 2
    if cfg.encoders is None:
        print(f"{PREFIX} 配置里没有 drive.encoders: {args.config}", file=sys.stderr)
        return 2
    left_pins = (cfg.encoders.left.a, cfg.encoders.left.b)
    right_pins = (cfg.encoders.right.a, cfg.encoders.right.b)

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
        return _run_lgpio(args, left_pins, right_pins, stop_flag)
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
