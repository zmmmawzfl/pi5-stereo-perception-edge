"""Pi 侧控制回传接收端：PULL 收 /cmd_vel 的 ZMQ 副本，做格式校验和看门狗。

这是链路验收工具，不是电机驱动；真实底盘应在这里替换成"校验后写 PWM/CAN"，
并保留同样的超时停车语义。默认只打印，不输出任何硬件动作。

安全边界（明确风险）：
  * 协议是明文 JSON、无认证/加密/防重放；默认只 bind 127.0.0.1（仅本机/SSH 隧道）。
    要在隔离实验网直连时显式传 --bind tcp://0.0.0.0:5560，并自行承担风险；
  * seq 做重复检测（与上一条相同则拒收），但允许回退以兼容 Host bridge 重启；
  * 看门狗到点只打印/记日志，不产生硬件动作；接底盘时必须替换成写零指令。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from typing import Optional, Union

PROTOCOL_VERSION = 1


def _strict_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} 必须是数值，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} 必须是有限数，收到 {value!r}")
    return number


def _strict_seq(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"seq 必须是非负整数，收到 {value!r}")
    return value


def _limit(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} 必须是数值，收到 {value!r}")
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise ValueError(f"{name} 必须是有限非负数，收到 {value!r}")
    return number


def validate_cmd(payload: Union[bytes, bytearray, str], max_linear: float,
                 max_angular: float) -> dict:
    lim_lin = _limit(max_linear, "max_linear")
    lim_ang = _limit(max_angular, "max_angular")
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = bytes(payload).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"不是 UTF-8 文本: {exc}") from exc
    if not isinstance(payload, str):
        raise ValueError(f"payload 必须是 bytes 或 str，收到 {type(payload).__name__}")
    try:
        data = json.loads(payload)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"协议消息必须是 JSON 对象: {data!r}")
    version = data.get("v")
    if isinstance(version, bool) or not isinstance(version, int) or version != PROTOCOL_VERSION:
        raise ValueError(f"协议版本不匹配: {data!r}")
    try:
        linear = _strict_number(data["lin"], "lin")
        angular = _strict_number(data["ang"], "ang")
        stamp = _strict_number(data["stamp"], "stamp")
        seq = _strict_seq(data.get("seq", 0))
    except KeyError:
        raise ValueError(f"控制字段缺失或类型错误: {data!r}") from None
    except ValueError as exc:
        raise ValueError(f"控制字段缺失或类型错误: {data!r}（{exc}）") from exc
    if abs(linear) > lim_lin or abs(angular) > lim_ang:
        raise ValueError(f"超速指令 lin={linear} ang={angular}（上限 {lim_lin}/{lim_ang}）")
    return {"linear": linear, "angular": angular, "stamp": stamp, "seq": seq}


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Pi 控制回传接收端（只校验/记录）")
    ap.add_argument("--bind", default="tcp://127.0.0.1:5560",
                    help="PULL bind 地址；默认仅本机。直连实验网需显式 tcp://0.0.0.0:5560（明文无认证）")
    ap.add_argument("--timeout", type=float, default=0.6,
                    help="超过该秒数没有指令就打印停车；0=关闭看门狗（危险，仅调试）")
    ap.add_argument("--max-linear", type=float, default=0.6)
    ap.add_argument("--max-angular", type=float, default=1.5)
    ap.add_argument("--log", default=None, help="可选 JSONL 记录路径")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="运行多少秒后退出；0=一直运行")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if "://" not in args.bind or not args.bind.strip():
        ap.error("--bind 需形如 tcp://127.0.0.1:5560")
    if not math.isfinite(args.timeout) or args.timeout < 0.0:
        ap.error("--timeout 必须是有限非负数（0=关闭看门狗）")
    for name in ("max_linear", "max_angular"):
        value = getattr(args, name)
        if not math.isfinite(value) or value < 0.0:
            ap.error(f"--{name.replace('_', '-')} 必须是有限非负数")
    if not math.isfinite(args.duration) or args.duration < 0.0:
        ap.error("--duration 必须是有限非负数（0=一直运行）")
    return args


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        import zmq
    except ImportError as exc:
        print(f"需要 pyzmq: {exc}", file=sys.stderr)
        return 2

    if args.timeout == 0.0:
        print(
            "[cmd-vel-sink] 警告: --timeout 0 已关闭看门狗；控制链路异常/退出时不会自动停车",
            file=sys.stderr,
            flush=True,
        )
    host = args.bind.split("://", 1)[1].rsplit(":", 1)[0] if "://" in args.bind else ""
    if host in ("*", "0.0.0.0", "::", "[::]"):
        print(
            "[cmd-vel-sink] 警告: 监听所有网卡且协议为明文无认证；"
            "仅限隔离实验网，默认建议 127.0.0.1 或 SSH 隧道",
            file=sys.stderr,
            flush=True,
        )

    log_file = None
    if args.log:
        try:
            log_file = open(args.log, "a", encoding="utf-8")
        except OSError as exc:
            print(f"[cmd-vel-sink] 无法打开日志 {args.log}: {exc}", file=sys.stderr)
            return 2

    context = zmq.Context.instance()
    socket = context.socket(zmq.PULL)
    socket.setsockopt(zmq.RCVHWM, 1)
    try:
        socket.bind(args.bind)
    except zmq.ZMQError as exc:
        print(f"[cmd-vel-sink] 无法 bind {args.bind}: {exc}", file=sys.stderr)
        socket.close(0)
        if log_file is not None:
            log_file.close()
        return 2
    poller = zmq.Poller()
    poller.register(socket, zmq.POLLIN)
    last_cmd: Optional[float] = None
    last_seq: Optional[int] = None
    stopped = False
    received = 0
    rejected = 0
    seq_regressions = 0
    start = time.monotonic()
    if not args.quiet:
        print(f"[cmd-vel-sink] bind {args.bind}, timeout={args.timeout}s", flush=True)
    try:
        while True:
            now = time.monotonic()
            if args.duration and now - start >= args.duration:
                break
            wait_ms = 100
            if args.duration:
                wait_ms = min(wait_ms, max(1, int((args.duration - (now - start)) * 1000)))
            if (last_cmd is not None and not stopped
                    and args.timeout > 0.0):
                wait_ms = min(wait_ms, max(1, int((args.timeout - (now - last_cmd)) * 1000)))
            events = dict(poller.poll(wait_ms))
            now = time.monotonic()
            if socket in events:
                try:
                    cmd = validate_cmd(socket.recv(), args.max_linear, args.max_angular)
                except ValueError as exc:
                    rejected += 1
                    if not args.quiet:
                        print(f"[cmd-vel-sink] reject: {exc}", flush=True)
                else:
                    if last_seq is not None and cmd["seq"] == last_seq:
                        rejected += 1
                        if not args.quiet:
                            print(
                                f"[cmd-vel-sink] reject: 重复 seq={cmd['seq']}（疑似重放/重复包）",
                                flush=True,
                            )
                        continue
                    if last_seq is not None and cmd["seq"] < last_seq:
                        # 允许：Host bridge 重启后 seq 从 1 重新计数。
                        seq_regressions += 1
                    last_seq = cmd["seq"]
                    received += 1
                    last_cmd = now
                    stopped = False
                    if log_file is not None:
                        log_file.write(json.dumps(
                            {"ts": now, **cmd}, separators=(",", ":")
                        ) + "\n")
                        log_file.flush()
                    if not args.quiet:
                        print(
                            f"[cmd-vel-sink] lin={cmd['linear']:.3f} "
                            f"ang={cmd['angular']:.3f} seq={cmd['seq']} "
                            f"rx={now:.3f}",
                            flush=True,
                        )
            if (last_cmd is not None and not stopped
                    and args.timeout > 0.0 and now - last_cmd > args.timeout):
                stopped = True
                if not args.quiet:
                    # 只提示；接真实底盘时这里必须替换成写零 PWM/CAN。
                    print("[cmd-vel-sink] WATCHDOG stop (no cmd)", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        socket.close(0)
        if log_file is not None:
            log_file.close()
    if not args.quiet:
        extra = f" seq_regressions={seq_regressions}" if seq_regressions else ""
        print(
            f"[cmd-vel-sink] received={received} rejected={rejected}{extra}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
