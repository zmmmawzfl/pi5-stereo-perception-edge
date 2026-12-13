"""Pi 侧控制回传接收端：PULL 收 /cmd_vel 的 ZMQ 副本，做格式校验和看门狗。

这是链路验收工具，不是电机驱动；真实底盘应在这里替换成"校验后写 PWM/CAN"，
并保留同样的超时停车语义。默认只打印，不输出任何硬件动作。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from typing import Optional, Union

PROTOCOL_VERSION = 1


def validate_cmd(payload: Union[bytes, bytearray, str], max_linear: float,
                 max_angular: float) -> dict:
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8")
    try:
        data = json.loads(payload)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("v") != PROTOCOL_VERSION:
        raise ValueError(f"协议版本不匹配: {data!r}")
    try:
        linear = float(data["lin"])
        angular = float(data["ang"])
        stamp = float(data["stamp"])
        seq = int(data.get("seq", 0))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"控制字段缺失或类型错误: {data!r}") from exc
    if not (math.isfinite(linear) and math.isfinite(angular) and math.isfinite(stamp)):
        raise ValueError(f"控制字段必须是有限数: {data!r}")
    if abs(linear) > max_linear or abs(angular) > max_angular:
        raise ValueError(f"超速指令 lin={linear} ang={angular}")
    return {"linear": linear, "angular": angular, "stamp": stamp, "seq": seq}


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Pi 控制回传接收端（只校验/记录）")
    ap.add_argument("--bind", default="tcp://*:5560", help="PULL bind 地址")
    ap.add_argument("--timeout", type=float, default=0.6,
                    help="超过该秒数没有指令就打印停车；0=关闭看门狗")
    ap.add_argument("--max-linear", type=float, default=0.6)
    ap.add_argument("--max-angular", type=float, default=1.5)
    ap.add_argument("--log", default=None, help="可选 JSONL 记录路径")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="运行多少秒后退出；0=一直运行")
    ap.add_argument("--quiet", action="store_true")
    return ap.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        import zmq
    except ImportError as exc:
        print(f"需要 pyzmq: {exc}", file=sys.stderr)
        return 2

    context = zmq.Context.instance()
    socket = context.socket(zmq.PULL)
    socket.setsockopt(zmq.RCVHWM, 1)
    socket.bind(args.bind)
    poller = zmq.Poller()
    poller.register(socket, zmq.POLLIN)
    log_file = open(args.log, "a", encoding="utf-8") if args.log else None
    last_cmd: Optional[float] = None
    stopped = False
    received = 0
    rejected = 0
    start = time.monotonic()
    if not args.quiet:
        print(f"[cmd-vel-sink] bind {args.bind}, timeout={args.timeout}s", flush=True)
    try:
        while True:
            if args.duration and time.monotonic() - start >= args.duration:
                break
            events = dict(poller.poll(100))
            now = time.monotonic()
            if socket in events:
                try:
                    cmd = validate_cmd(socket.recv(), args.max_linear, args.max_angular)
                except ValueError as exc:
                    rejected += 1
                    if not args.quiet:
                        print(f"[cmd-vel-sink] reject: {exc}", flush=True)
                else:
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
                    print("[cmd-vel-sink] WATCHDOG stop (no cmd)", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        socket.close(0)
        if log_file is not None:
            log_file.close()
    if not args.quiet:
        print(f"[cmd-vel-sink] received={received} rejected={rejected}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
