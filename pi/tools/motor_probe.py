"""AT8236 单/双电机安全探针：直接给指定一侧（或两侧）施加有符号占空比若干秒。

用途：新底盘首次上电/架空测试，验证电源、共地、接线、方向、使能与 PWM 频率；
不经过 ZMQ/Host，也不做差速混控。默认 dry-run（DryRunBackend，不碰 GPIO），
真实输出必须同时满足三重联锁（与 cmd_vel_drive 一致）：
  1. 生效 backend == lgpio（--backend lgpio 或 YAML backend: lgpio）；
  2. YAML enable_motors: true；
  3. 命令行显式 --enable。
任一缺失 exit 2（且不会构造 LgpioBackend）。

方向/反相：--duty 是有符号逻辑占空比（-1..1；正=IN1 PWM 正转，负=反转）。
配置 left_invert/right_invert 通过 MotorPins.invert 在驱动层生效（探针不经过几何/混控层，
避免两层反相叠加）；打印的 applied duty 是驱动层返回的实际物理有符号占空比。
--ramp-s > 0 时在探针窗口内从 0 线性软启动到目标（slew=1/ramp_s 满量程/秒）。

安全：任何退出路径（正常结束/--seconds 到点/SIGINT/SIGTERM/异常）都会 driver.stop()
（双 L 滑行 + PWM=0）+ driver.close()；不修改 /boot/firmware/config.txt；不使用 RPi.GPIO。
"""
from __future__ import annotations

import argparse
import math
import signal
import sys
import threading
import time
from typing import Callable, Optional

from pi.drive.at8236 import At8236Driver, At8236Pins, DryRunBackend, LgpioBackend, MotorPins
from pi.drive.config import (
    DEFAULT_CONFIG_PATH,
    DriveConfig,
    DriveConfigError,
    apply_overrides,
    load_drive_config,
    resolve_runtime_mode,
)

PREFIX = "[motor-probe]"
PROBE_STEP_S = 0.05
SECONDS_MIN = 0.0
SECONDS_MAX = 30.0


def _format_summary(args: argparse.Namespace, cfg: DriveConfig, armed: bool,
                    backend: str, duty: float) -> str:
    pins = cfg.pins
    mode_text = (
        "真实输出（LgpioBackend 软件 PWM）" if armed
        else "dry-run（不初始化 lgpio、不输出真实 PWM，仅 DryRunBackend 记录逻辑/引脚值）"
    )
    return "\n".join([
        f"{PREFIX} config={args.config}",
        f"{PREFIX} backend={backend} armed={armed} mode={mode_text}",
        (f"{PREFIX} side={args.side} logical_duty={duty:+.3f} seconds={args.seconds:g} "
         f"ramp_s={cfg.ramp_s:g} max_duty={cfg.max_duty:g} "
         f"pwm_frequency={cfg.pwm_frequency_hz:g}Hz deadband={cfg.deadband:g}"),
        (f"{PREFIX} pins: left(in1={pins.left.in1},in2={pins.left.in2},invert={cfg.left_invert}) "
         f"right(in1={pins.right.in1},in2={pins.right.in2},invert={cfg.right_invert})"),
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
        description="AT8236 单/双电机安全探针（默认 dry-run；真实输出需 --backend lgpio + --enable + YAML enable_motors: true）")
    ap.add_argument("--config", default=DEFAULT_CONFIG_PATH,
                    help="电机 YAML 配置路径（默认 configs/drive/motor_at8236.yaml）")
    ap.add_argument("--side", choices=("left", "right", "both"), default="left",
                    help="测试哪一侧；默认 left（单轮更保守）")
    ap.add_argument("--duty", type=float, default=0.15,
                    help="有符号逻辑占空比 -1..1；正=IN1 PWM 正转，负=反转；默认 0.15 保守")
    ap.add_argument("--seconds", type=float, default=2.0,
                    help="持续时间 0..30 秒；0=不输出 PWM，仅初始化/校验后立即停车")
    ap.add_argument("--backend", choices=("dry", "lgpio"), default=None,
                    help="覆盖配置 backend；默认取配置（dry）")
    ap.add_argument("--enable", action="store_true",
                    help="真实输出必须显式给出；还需 backend=lgpio 且 YAML enable_motors: true")
    ap.add_argument("--pwm-frequency-hz", type=float, default=None,
                    help="覆盖配置 pwm_frequency_hz（0.1..10000）")
    ap.add_argument("--max-duty", type=float, default=None,
                    help="覆盖配置 max_duty（0 < v <= 1）")
    ap.add_argument("--ramp-s", type=float, default=None,
                    help="覆盖配置 ramp_s（>=0；>0 时探针窗口内线性软启动）")
    ap.add_argument("--quiet", action="store_true", help="静默（安全警告/错误仍输出到 stderr）")
    args = ap.parse_args(argv)

    _add_range_check(ap, args.duty, "--duty", low=-1.0, high=1.0,
                     message="--duty 必须在 -1..1 范围内（有符号；正=正转，负=反转）")
    _add_range_check(ap, args.seconds, "--seconds", low=SECONDS_MIN, high=SECONDS_MAX,
                     message=f"--seconds 必须在 {SECONDS_MIN:g}..{SECONDS_MAX:g} 秒范围内")
    _add_range_check(ap, args.pwm_frequency_hz, "--pwm-frequency-hz", low=0.1, high=10000.0,
                     message="--pwm-frequency-hz 必须在 0.1..10000 Hz 范围内")
    _add_range_check(ap, args.max_duty, "--max-duty", low=0.0, high=1.0,
                     low_inclusive=False, message="--max-duty 必须满足 0 < max_duty <= 1")
    _add_range_check(ap, args.ramp_s, "--ramp-s", low=0.0,
                     message="--ramp-s 必须是有限非负数")
    return args


def _apply_motors(driver, side: str, left_duty: float, right_duty: float):
    """按 side 只驱动选中侧；返回 (left, right) 物理 applied duty（驱动层已处理反相/限幅/死区）。"""
    if side == "both":
        applied = driver.set_motors(left_duty, right_duty)
        return float(applied[0]), float(applied[1])
    if side == "left":
        return float(driver.set_motor("left", left_duty)), 0.0
    if side == "right":
        return 0.0, float(driver.set_motor("right", right_duty))
    raise ValueError(f"未知 side: {side!r}")


def probe_duty(
    driver,
    *,
    side: str,
    duty: float,
    seconds: float,
    ramp_s: float,
    clock: Optional[Callable[[], float]] = None,
    sleep: Optional[Callable[[float], None]] = None,
    step_s: float = PROBE_STEP_S,
    stop_requested: Optional[Callable[[], bool]] = None,
):
    """按 side 施加有符号逻辑 duty 共 seconds 秒；返回最后实际下发的 (left, right) 物理 duty。

    seconds<=0：不输出 PWM，直接返回 (0.0, 0.0)（避免零时长脉冲毛刺）。
    ramp_s<=0：立即到目标并保持 seconds；ramp_s>0：从 0 线性软启动到目标（slew=1/ramp_s 满量程/秒），
    若 seconds < ramp_s 则结束时尚未到目标，绝不超调。
    sleep 按 <= step_s 分片，便于 SIGINT/SIGTERM 置停止标志后 50ms 内退出。
    """
    clock = time.monotonic if clock is None else clock
    sleep = time.sleep if sleep is None else sleep
    stop_requested = (lambda: False) if stop_requested is None else stop_requested
    if side not in ("left", "right", "both"):
        raise ValueError(f"未知 side: {side!r}")
    left_target = float(duty) if side in ("left", "both") else 0.0
    right_target = float(duty) if side in ("right", "both") else 0.0
    if seconds <= 0.0:
        return 0.0, 0.0
    start = clock()
    if ramp_s <= 0.0:
        applied = _apply_motors(driver, side, left_target, right_target)
        deadline = start + seconds
        while not stop_requested():
            remaining = deadline - clock()
            if remaining <= 0.0:
                break
            sleep(min(step_s, remaining))
        return applied
    applied = (0.0, 0.0)
    while True:
        if stop_requested():
            break
        elapsed = clock() - start
        fraction = min(1.0, elapsed / ramp_s) if elapsed > 0.0 else 0.0
        applied = _apply_motors(driver, side, left_target * fraction, right_target * fraction)
        if elapsed >= seconds:
            break
        sleep(min(step_s, seconds - elapsed))
    return applied


def _build_driver(cfg: DriveConfig, *, armed: bool):
    """构造 pins → backend → driver；失败时清理已创建资源并抛出。"""
    pins = At8236Pins(
        left=MotorPins(in1=cfg.pins.left.in1, in2=cfg.pins.left.in2, invert=cfg.left_invert),
        right=MotorPins(in1=cfg.pins.right.in1, in2=cfg.pins.right.in2, invert=cfg.right_invert),
    )
    backend = None
    driver = None
    try:
        backend = LgpioBackend(gpiochip=0) if armed else DryRunBackend()
        driver = At8236Driver(
            pins, backend,
            pwm_frequency_hz=cfg.pwm_frequency_hz,
            max_duty=cfg.max_duty,
            deadband=cfg.deadband,
        )
    except BaseException:
        _cleanup_driver(driver, backend)
        raise
    return backend, driver, pins


def _cleanup_driver(driver, backend, *, prefix: str = PREFIX) -> None:
    """退出兜底：driver.stop()（滑行）→ driver.close() → backend.close()；异常不外抛。"""
    driver_ok = False
    if driver is not None:
        try:
            driver.stop()
        except Exception as exc:
            print(f"{prefix} 警告: driver.stop 失败: {exc}", file=sys.stderr, flush=True)
        try:
            driver.close()
            driver_ok = True
        except Exception as exc:
            print(f"{prefix} 警告: driver.close 失败: {exc}", file=sys.stderr, flush=True)
    if backend is not None and (not driver_ok or not getattr(backend, "closed", False)):
        try:
            backend.close()
        except Exception as exc:
            print(f"{prefix} 警告: backend.close 失败: {exc}", file=sys.stderr, flush=True)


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
        )
        mode = resolve_runtime_mode(cfg, enable=args.enable)
    except DriveConfigError as exc:
        print(f"{PREFIX} 配置/参数错误: {exc}", file=sys.stderr, flush=True)
        return 2

    duty = float(args.duty)
    ramp_s = cfg.ramp_s
    if mode.armed:
        print(
            f"{PREFIX} 警告: 真实输出已启用（backend=lgpio, armed=True）；请确认轮子悬空/模块架空、"
            "急停可达、电池 VM 5–17V、VCC 3.3V 与共地已接好；seconds 到点或 SIGINT/SIGTERM 会自动滑行停车",
            file=sys.stderr, flush=True)
    if abs(duty) > cfg.max_duty + 1e-12:
        print(
            f"{PREFIX} 警告: |--duty|={abs(duty):.3f} 超过 max_duty={cfg.max_duty:g}；"
            "驱动层会限幅，实际 applied 以打印/返回为准",
            file=sys.stderr, flush=True)
    if ramp_s > 0.0 and args.seconds > 0.0 and ramp_s > args.seconds:
        print(
            f"{PREFIX} 警告: ramp_s={ramp_s:g}s > seconds={args.seconds:g}s；"
            "探针结束前不会达到目标占空比（不超调）",
            file=sys.stderr, flush=True)
    if not args.quiet:
        print(_format_summary(args, cfg, mode.armed, mode.backend, duty), flush=True)

    stop_event = threading.Event()
    installed_handlers = _install_stop_handlers(stop_event)
    backend = None
    driver = None
    applied = (0.0, 0.0)
    elapsed = 0.0
    interrupted = False
    try:
        try:
            backend, driver, _pins = _build_driver(cfg, armed=mode.armed)
        except KeyboardInterrupt:
            print(f"{PREFIX} 初始化被中断，已清理", file=sys.stderr, flush=True)
            return 0
        except Exception as exc:
            print(
                f"{PREFIX} 初始化失败（backend={mode.backend}）: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr, flush=True)
            return 2

        if args.seconds <= 0.0:
            if not args.quiet:
                print(f"{PREFIX} seconds=0：不输出 PWM，仅初始化/校验后立即停车", flush=True)
        else:
            if not args.quiet:
                print(
                    f"{PREFIX} 开始: side={args.side} logical_duty={duty:+.3f} "
                    f"seconds={args.seconds:g} ramp_s={ramp_s:g}",
                    flush=True)
            started = time.monotonic()
            try:
                applied = probe_duty(
                    driver,
                    side=args.side,
                    duty=duty,
                    seconds=args.seconds,
                    ramp_s=ramp_s,
                    clock=time.monotonic,
                    sleep=time.sleep,
                    stop_requested=stop_event.is_set,
                )
            except KeyboardInterrupt:
                interrupted = True
                # At8236Driver 暴露 last_output（{"left": x, "right": y} 物理有符号 duty）。
                last = getattr(driver, "last_output", None)
                if isinstance(last, dict):
                    applied = (float(last.get("left", 0.0)), float(last.get("right", 0.0)))
            elapsed = time.monotonic() - started
        if stop_event.is_set():
            interrupted = True
        if interrupted and not args.quiet:
            print(f"{PREFIX} 中断: 提前结束并滑行停车（elapsed={elapsed:.2f}s）", flush=True)
        if not args.quiet:
            print(
                f"{PREFIX} applied duty: left={applied[0]:+.3f} right={applied[1]:+.3f} "
                f"(physical pin-layer; logical_duty={duty:+.3f}, side={args.side}, "
                f"invert left={cfg.left_invert} right={cfg.right_invert})",
                flush=True)
        return 0
    finally:
        # 最优先：任何退出路径都滑行停车并关闭资源。
        _cleanup_driver(driver, backend)
        _restore_stop_handlers(installed_handlers)
        if not args.quiet:
            print(f"{PREFIX} stop: coast（双 L 滑行 + PWM=0）; elapsed={elapsed:.2f}s",
                  flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
