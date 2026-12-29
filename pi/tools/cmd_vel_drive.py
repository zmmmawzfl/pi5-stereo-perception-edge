"""Pi 侧真实底盘入口：ZMQ PULL 收 /cmd_vel（JSON）→ AT8236 双路电机差速驱动。

替代 pi/tools/cmd_vel_sink.py 的链路验收角色，保留同一套协议/看门狗语义：
  * 协议 v1 JSON {v, lin, ang, stamp, seq}，复用 cmd_vel_sink.validate_cmd；
  * 默认只 bind 127.0.0.1:5560（仅本机/SSH 隧道）；跨机需显式 --bind tcp://0.0.0.0:5560 并自担明文无认证风险；
  * seq 去重（与上一条相同拒收），允许回退以兼容 Host bridge 重启；
  * 看门狗超时自动滑行停车并打印 WATCHDOG stop 一次；
  * 指令限幅默认取配置 max_linear_mps/max_angular_rps（底盘保守值 0.35 m/s、1.2 rad/s）。

安全边界（三重联锁，详见 docs/motor_drive.md）：
  * 默认配置 backend: dry + enable_motors: false：纯 dry-run，不构造 lgpio、不碰 GPIO；
  * 真实输出必须同时满足：生效 backend == lgpio（--backend lgpio 或 YAML backend: lgpio）、
    YAML enable_motors: true、命令行显式 --enable；任一缺失 exit 2（不初始化 lgpio）；
  * 任何退出路径（正常结束/--duration/SIGINT/SIGTERM/异常/看门狗）都会 controller.stop() + close() 滑行停车；
  * 不修改 /boot/firmware/config.txt；不使用 RPi.GPIO；保留 GPIO 0/1/8-13 禁止配置。
"""
from __future__ import annotations

import argparse
import json
import math
import signal
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, TextIO

from pi.drive.at8236 import (
    At8236Driver,
    At8236Pins,
    DryRunBackend,
    LgpioBackend,
    MotorPins,
)
from pi.drive.config import (
    DEFAULT_CONFIG_PATH,
    DriveConfig,
    DriveConfigError,
    apply_overrides,
    load_drive_config,
    resolve_runtime_mode,
)
from pi.drive.controller import ControllerConfig, MotorController
from pi.drive.diff_drive import DriveGeometry
from pi.tools.cmd_vel_sink import validate_cmd

PREFIX = "[cmd-vel-drive]"
DEFAULT_BIND = "tcp://127.0.0.1:5560"
POLL_MS = 50


@dataclass
class LoopStats:
    """主循环计数（与 cmd_vel_sink 对齐，另加看门狗次数）。"""

    received: int = 0
    rejected: int = 0
    timeouts: int = 0
    seq_regressions: int = 0


def _is_wildcard_bind(bind: str) -> bool:
    host = bind.split("://", 1)[1].rsplit(":", 1)[0] if "://" in bind else ""
    return host in ("*", "0.0.0.0", "::", "[::]")


def _startup_warnings(args: argparse.Namespace, cfg: DriveConfig) -> list[str]:
    """与 --quiet 无关、始终输出到 stderr 的安全警告。"""
    warnings: list[str] = []
    if cfg.timeout_s == 0.0:
        warnings.append(
            f"{PREFIX} 警告: --timeout 0 已关闭看门狗；控制链路异常/Host 退出时不会自动停车")
    if _is_wildcard_bind(args.bind):
        warnings.append(
            f"{PREFIX} 警告: 监听所有网卡且协议为明文无认证；仅限隔离实验网，默认建议 127.0.0.1 或 SSH 隧道")
    if args.duration == 0.0:
        pass  # 0=一直运行，正常用法，无需警告
    return warnings


def _format_summary(args: argparse.Namespace, cfg: DriveConfig, armed: bool,
                    backend: str) -> str:
    pins = cfg.pins
    geom = cfg.geometry
    mode_text = (
        "真实输出（LgpioBackend 软件 PWM）" if armed
        else "dry-run（不初始化 lgpio、不输出真实 PWM，仅 DryRunBackend 记录逻辑/引脚值）"
    )
    return "\n".join([
        f"{PREFIX} config={args.config}",
        f"{PREFIX} backend={backend} armed={armed} mode={mode_text}",
        (f"{PREFIX} bind={args.bind} timeout={cfg.timeout_s:g}s "
         f"max_linear={cfg.max_linear_mps:g}m/s max_angular={cfg.max_angular_rps:g}rad/s "
         f"ramp_s={cfg.ramp_s:g} max_duty={cfg.max_duty:g} "
         f"pwm_frequency={cfg.pwm_frequency_hz:g}Hz deadband={cfg.deadband:g}"),
        (f"{PREFIX} pins: left(in1={pins.left.in1},in2={pins.left.in2}) "
         f"right(in1={pins.right.in1},in2={pins.right.in2}) "
         f"invert(left={cfg.left_invert},right={cfg.right_invert})"),
        (f"{PREFIX} geometry(需按实车实测): wheel_radius={geom.wheel_radius_m:g}m "
         f"track_width={geom.track_width_m:g}m max_wheel_speed={geom.max_wheel_speed_mps:g}m/s"),
    ])


def _add_range_check(ap: argparse.ArgumentParser, value: Optional[float], flag: str,
                     *, low: Optional[float] = None, high: Optional[float] = None,
                     low_inclusive: bool = True, high_inclusive: bool = True,
                     message: str = "") -> None:
    if value is None:
        return
    if not math.isfinite(value):
        ap.error(f"{flag} 必须是有限数值")
    if low is not None:
        if (low_inclusive and value < low) or (not low_inclusive and value <= low):
            ap.error(message or f"{flag} 必须 >= {low}")
    if high is not None:
        if (high_inclusive and value > high) or (not high_inclusive and value >= high):
            ap.error(message or f"{flag} 必须 <= {high}")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Pi 侧真实底盘入口：ZMQ PULL 收 /cmd_vel → AT8236 双路电机（默认 dry-run）")
    ap.add_argument("--config", default=DEFAULT_CONFIG_PATH,
                    help="电机 YAML 配置路径（默认 configs/drive/motor_at8236.yaml）")
    ap.add_argument("--bind", default=DEFAULT_BIND,
                    help="PULL bind 地址；默认仅本机。直连实验网需显式 tcp://0.0.0.0:5560（明文无认证）")
    ap.add_argument("--backend", choices=("dry", "lgpio"), default=None,
                    help="覆盖配置 backend；默认取配置（dry）")
    ap.add_argument("--enable", action="store_true",
                    help="真实输出必须显式给出；还需 backend=lgpio 且 YAML enable_motors: true")
    ap.add_argument("--max-duty", type=float, default=None,
                    help="覆盖配置 max_duty（0 < v <= 1）")
    ap.add_argument("--pwm-frequency-hz", type=float, default=None,
                    help="覆盖配置 pwm_frequency_hz（0.1..10000）")
    ap.add_argument("--timeout", type=float, default=None,
                    help="覆盖配置 timeout_s（>=0；0=关闭看门狗，危险，仅调试）")
    ap.add_argument("--max-linear", type=float, default=None,
                    help="覆盖配置 max_linear_mps（>0）")
    ap.add_argument("--max-angular", type=float, default=None,
                    help="覆盖配置 max_angular_rps（>0）")
    ap.add_argument("--ramp-s", type=float, default=None,
                    help="覆盖配置 ramp_s（>=0；0=不限制）")
    ap.add_argument("--left-invert", action="store_true", default=None,
                    help="覆盖 left_invert=true（只能打开；关闭请改 YAML）")
    ap.add_argument("--right-invert", action="store_true", default=None,
                    help="覆盖 right_invert=true（只能打开；关闭请改 YAML）")
    ap.add_argument("--log", default=None, help="可选 JSONL 记录路径")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="运行多少秒后正常退出并停车；0=一直运行")
    ap.add_argument("--quiet", action="store_true", help="静默（安全警告/错误仍输出到 stderr）")
    args = ap.parse_args(argv)

    if not isinstance(args.bind, str) or "://" not in args.bind or not args.bind.strip():
        ap.error("--bind 需形如 tcp://127.0.0.1:5560")
    _add_range_check(ap, args.max_duty, "--max-duty", low=0.0, high=1.0,
                     low_inclusive=False, message="--max-duty 必须满足 0 < max_duty <= 1")
    _add_range_check(ap, args.pwm_frequency_hz, "--pwm-frequency-hz", low=0.1, high=10000.0,
                     message="--pwm-frequency-hz 必须在 0.1..10000 Hz 范围内")
    _add_range_check(ap, args.timeout, "--timeout", low=0.0,
                     message="--timeout 必须是有限非负数（0=关闭看门狗）")
    _add_range_check(ap, args.max_linear, "--max-linear", low=0.0, low_inclusive=False,
                     message="--max-linear 必须是有限正数")
    _add_range_check(ap, args.max_angular, "--max-angular", low=0.0, low_inclusive=False,
                     message="--max-angular 必须是有限正数")
    _add_range_check(ap, args.ramp_s, "--ramp-s", low=0.0,
                     message="--ramp-s 必须是有限非负数")
    _add_range_check(ap, args.duration, "--duration", low=0.0,
                     message="--duration 必须是有限非负数（0=一直运行）")
    return args


def _build_stack(cfg: DriveConfig, *, armed: bool):
    """按配置构造 backend → driver → controller；失败时清理已创建资源并抛出。"""
    pins = At8236Pins(
        left=MotorPins(in1=cfg.pins.left.in1, in2=cfg.pins.left.in2, invert=cfg.left_invert),
        right=MotorPins(in1=cfg.pins.right.in1, in2=cfg.pins.right.in2, invert=cfg.right_invert),
    )
    geometry = DriveGeometry(
        wheel_radius_m=cfg.geometry.wheel_radius_m,
        track_width_m=cfg.geometry.track_width_m,
        max_wheel_speed_mps=cfg.geometry.max_wheel_speed_mps,
        max_linear_mps=cfg.max_linear_mps,
        max_angular_rps=cfg.max_angular_rps,
        max_duty=cfg.max_duty,
        deadband=cfg.deadband,
    )
    controller_config = ControllerConfig(
        timeout_s=cfg.timeout_s,
        max_linear_mps=cfg.max_linear_mps,
        max_angular_rps=cfg.max_angular_rps,
        ramp_s=cfg.ramp_s,
    )
    backend = None
    driver = None
    controller = None
    try:
        if armed:
            backend = LgpioBackend(gpiochip=0)
        else:
            backend = DryRunBackend()
        driver = At8236Driver(
            pins, backend,
            pwm_frequency_hz=cfg.pwm_frequency_hz,
            max_duty=cfg.max_duty,
            deadband=cfg.deadband,
        )
        controller = MotorController(driver, geometry, controller_config)
    except BaseException:
        _cleanup_stack(controller, driver, backend)
        raise
    return backend, driver, controller, pins, geometry


def _cleanup_stack(controller, driver, backend, *, prefix: str = PREFIX) -> None:
    """任何退出路径的兜底停车/关闭：先 stop（默认滑行）再 close；清理异常不外抛。"""
    controller_ok = False
    if controller is not None:
        try:
            controller.stop()
        except Exception as exc:
            print(f"{prefix} 警告: controller.stop 失败: {exc}", file=sys.stderr, flush=True)
        try:
            controller.close()
            controller_ok = True
        except Exception as exc:
            print(f"{prefix} 警告: controller.close 失败: {exc}", file=sys.stderr, flush=True)
    if not controller_ok and driver is not None:
        try:
            driver.stop()
        except Exception as exc:
            print(f"{prefix} 警告: driver.stop 失败: {exc}", file=sys.stderr, flush=True)
        try:
            driver.close()
        except Exception as exc:
            print(f"{prefix} 警告: driver.close 失败: {exc}", file=sys.stderr, flush=True)
    if backend is not None and not getattr(backend, "closed", False):
        try:
            backend.close()
        except Exception as exc:
            print(f"{prefix} 警告: backend.close 失败: {exc}", file=sys.stderr, flush=True)


def run_drive_loop(
    controller,
    socket,
    poller,
    *,
    max_linear: float,
    max_angular: float,
    timeout_s: float,
    duration_s: float = 0.0,
    clock: Callable[[], float] = time.monotonic,
    stop_requested: Optional[Callable[[], bool]] = None,
    log_file: Optional[TextIO] = None,
    quiet: bool = False,
    emit: Callable[[str], None] = print,
    poll_ms: int = POLL_MS,
) -> LoopStats:
    """主循环：PULL 消息 → validate_cmd → apply_command → tick → 记录 → 看门狗。

    Controller 语义（与 pi/drive/controller.py 对齐）：apply_command 只记录目标与时间，
    不写硬件；tick 负责看门狗停车、斜坡、clamp+mix 并写 driver，返回本拍
    (left_duty, right_duty)。因此日志/打印在 tick 之后，记录实际下发的轮端占空比；
    看门狗由 tick 停车，本循环负责检测超时并只打印/计数一次。
    可注入 controller / socket / poller / clock / stop_requested / emit，便于无硬件确定性测试。
    不负责关闭 socket/controller（由调用方 finally 统一 stop+close）。
    """
    stats = LoopStats()
    stop_requested = (lambda: False) if stop_requested is None else stop_requested
    last_seq: Optional[int] = None
    last_cmd_at: Optional[float] = None
    watchdog_latched = False
    start = clock()
    while True:
        if stop_requested():
            break
        now = clock()
        if duration_s and now - start >= duration_s:
            break
        wait_ms = poll_ms
        if duration_s:
            wait_ms = min(wait_ms, max(1, int((duration_s - (now - start)) * 1000)))
        if last_cmd_at is not None and timeout_s > 0.0 and not watchdog_latched:
            remaining = timeout_s - (now - last_cmd_at)
            if remaining > 0.0:
                # 向上取整且至少等 1ms，避免 remaining<1ms 时 poll(0) 空转（也便于假时钟测试）。
                wait_ms = min(wait_ms, max(1, int(math.ceil(remaining * 1000.0))))
        try:
            events = dict(poller.poll(wait_ms))
        except Exception:
            if stop_requested():
                break
            raise
        now = clock()
        accepted = None
        if socket in events:
            try:
                raw = socket.recv()
            except Exception:
                if stop_requested():
                    break
                raise
            try:
                cmd = validate_cmd(raw, max_linear, max_angular)
            except ValueError as exc:
                stats.rejected += 1
                if not quiet:
                    emit(f"{PREFIX} reject: {exc}")
            else:
                if last_seq is not None and cmd["seq"] == last_seq:
                    stats.rejected += 1
                    if not quiet:
                        emit(f"{PREFIX} reject: 重复 seq={cmd['seq']}（疑似重放/重复包）")
                else:
                    if last_seq is not None and cmd["seq"] < last_seq:
                        # 允许：Host bridge 重启后 seq 从 1 重新计数。
                        stats.seq_regressions += 1
                    try:
                        controller.apply_command(
                            cmd["linear"], cmd["angular"], now=now)
                    except ValueError as exc:
                        stats.rejected += 1
                        if not quiet:
                            emit(f"{PREFIX} reject: {exc}")
                    else:
                        last_seq = cmd["seq"]
                        last_cmd_at = now
                        watchdog_latched = False
                        stats.received += 1
                        accepted = cmd
        # 每轮 tick：看门狗/斜坡/混控/写 driver 都在这里发生；返回本拍实际 duty。
        tick_result = controller.tick(now=now)
        if isinstance(tick_result, (tuple, list)) and len(tick_result) == 2:
            left_duty, right_duty = float(tick_result[0]), float(tick_result[1])
        else:
            # 兼容 tick 返回 bool 的旧契约：从 last_duty 读取当前值。
            last_duty = getattr(controller, "last_duty", (0.0, 0.0))
            try:
                left_duty, right_duty = float(last_duty[0]), float(last_duty[1])
            except Exception:
                left_duty, right_duty = 0.0, 0.0
        deadline_passed = (
            last_cmd_at is not None and timeout_s > 0.0
            and (now - last_cmd_at) > timeout_s
        )
        if deadline_passed and not watchdog_latched:
            watchdog_latched = True
            stats.timeouts += 1
            # tick 已负责看门狗滑行停车；若仍读到非零 duty，兜底再 stop 一次。
            if abs(left_duty) > 1e-9 or abs(right_duty) > 1e-9:
                try:
                    controller.stop()
                except Exception:
                    pass
                left_duty, right_duty = 0.0, 0.0
            if not quiet:
                emit(f"{PREFIX} WATCHDOG stop (no cmd > {timeout_s:g}s)")
        if accepted is not None:
            if log_file is not None:
                log_file.write(json.dumps({
                    "ts": now,
                    "lin": accepted["linear"],
                    "ang": accepted["angular"],
                    "seq": accepted["seq"],
                    "left_duty": left_duty,
                    "right_duty": right_duty,
                }, separators=(",", ":")) + "\n")
                log_file.flush()
            if not quiet:
                emit(
                    f"{PREFIX} lin={accepted['linear']:.3f} "
                    f"ang={accepted['angular']:.3f} seq={accepted['seq']} "
                    f"left_duty={left_duty:.3f} right_duty={right_duty:.3f}")
    return stats


def _install_stop_handlers(stop_event: threading.Event) -> dict:
    """SIGINT/SIGTERM 只置停止标志；非主线程调用时跳过。返回原 handler 以便恢复。"""
    installed: dict = {}
    if threading.current_thread() is not threading.main_thread():
        return installed

    def _handler(signum, frame):  # noqa: ARG001
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            installed[sig] = signal.getsignal(sig)
            signal.signal(sig, _handler)
        except (ValueError, OSError):
            pass
    return installed


def _restore_stop_handlers(installed: dict) -> None:
    for sig, handler in installed.items():
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            pass


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        cfg = load_drive_config(args.config)
        cfg = apply_overrides(
            cfg,
            backend=args.backend,
            pwm_frequency_hz=args.pwm_frequency_hz,
            max_duty=args.max_duty,
            ramp_s=args.ramp_s,
            timeout_s=args.timeout,
            max_linear_mps=args.max_linear,
            max_angular_rps=args.max_angular,
            left_invert=args.left_invert,
            right_invert=args.right_invert,
        )
        mode = resolve_runtime_mode(cfg, enable=args.enable)
    except DriveConfigError as exc:
        print(f"{PREFIX} 配置/参数错误: {exc}", file=sys.stderr, flush=True)
        return 2

    for warning in _startup_warnings(args, cfg):
        print(warning, file=sys.stderr, flush=True)
    if mode.armed:
        print(
            f"{PREFIX} 警告: 真实输出已启用（backend=lgpio, armed=True）；请确认轮子悬空/模块架空、"
            "急停可达、电池 VM 5–17V、VCC 3.3V 与共地已接好；退出/超时会自动滑行停车",
            file=sys.stderr, flush=True)
    if not args.quiet:
        print(_format_summary(args, cfg, mode.armed, mode.backend), flush=True)

    try:
        import zmq
    except ImportError as exc:
        print(f"{PREFIX} 需要 pyzmq: {exc}", file=sys.stderr, flush=True)
        return 2

    stop_event = threading.Event()
    installed_handlers = _install_stop_handlers(stop_event)
    backend = None
    driver = None
    controller = None
    socket = None
    log_file = None
    stats = LoopStats()
    ran_loop = False
    rc = 0
    try:
        try:
            backend, driver, controller, _pins, _geometry = _build_stack(
                cfg, armed=mode.armed)
        except KeyboardInterrupt:
            print(f"{PREFIX} 初始化被中断，已清理", file=sys.stderr, flush=True)
            return 0
        except Exception as exc:
            print(
                f"{PREFIX} 初始化失败（backend={mode.backend}）: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr, flush=True)
            return 2

        if args.log:
            try:
                log_file = open(args.log, "a", encoding="utf-8")
            except OSError as exc:
                print(f"{PREFIX} 无法打开日志 {args.log}: {exc}",
                      file=sys.stderr, flush=True)
                return 2

        context = zmq.Context.instance()
        socket = context.socket(zmq.PULL)
        socket.setsockopt(zmq.RCVHWM, 1)
        try:
            socket.bind(args.bind)
        except zmq.ZMQError as exc:
            print(f"{PREFIX} 无法 bind {args.bind}: {exc}",
                  file=sys.stderr, flush=True)
            return 2
        poller = zmq.Poller()
        poller.register(socket, zmq.POLLIN)

        ran_loop = True
        try:
            stats = run_drive_loop(
                controller,
                socket,
                poller,
                max_linear=cfg.max_linear_mps,
                max_angular=cfg.max_angular_rps,
                timeout_s=cfg.timeout_s,
                duration_s=args.duration,
                clock=time.monotonic,
                stop_requested=stop_event.is_set,
                log_file=log_file,
                quiet=args.quiet,
                emit=lambda message: print(message, flush=True),
                poll_ms=POLL_MS,
            )
        except KeyboardInterrupt:
            pass
        except Exception as exc:
            print(f"{PREFIX} 运行错误: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
            rc = 2
        return rc
    finally:
        # 最优先：任何退出路径都把电机滑行停车并关闭资源。
        _cleanup_stack(controller, driver, backend)
        if socket is not None:
            try:
                socket.close(0)
            except Exception:
                pass
        if log_file is not None:
            try:
                log_file.close()
            except Exception:
                pass
        _restore_stop_handlers(installed_handlers)
        if ran_loop and not args.quiet:
            print(
                f"{PREFIX} received={stats.received} rejected={stats.rejected} "
                f"timeouts={stats.timeouts} seq_regressions={stats.seq_regressions}",
                flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
