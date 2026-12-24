"""AT8236 双路有刷电机驱动底层实现（Raspberry Pi / lgpio）.

模块分层：
  * `MotorPins` / `At8236Pins`：不可变引脚与反相配置，做 GPIO 范围（0..53）、
    类型、单电机两脚互异与四脚互不重复校验；保留 GPIO 0/1/8-13 的拒绝由上层
    `pi.drive.config` 负责，本层保持通用。
  * `DryRunBackend`：纯记录后端（`is_real=False`），不 import lgpio、不碰 GPIO。
  * `LgpioBackend`：真实后端（`is_real=True`），延迟 import lgpio；构造时不打开
    gpiochip、不占脚；首次写操作才 `gpiochip_open` + `gpio_claim_output`；
    `close()` 停 PWM、释放已 claim 引脚并关闭 handle，幂等。
  * `At8236Driver`：把有符号逻辑占空比映射为 AT8236 真值表，并保证方向切换时
    瞬态不会出现两端同时高。

AT8236 真值表（IN1/IN2 = 逻辑输入；PWM 只施加在活动脚）::

    正转（物理正向）: IN1 = PWM(freq, duty_mag) , IN2 = L
    反转（物理反向）: IN1 = L                    , IN2 = PWM(freq, duty_mag)
    滑行停止        : IN1 = L                    , IN2 = L   (PWM=0)
    刹车停止        : IN1 = H                    , IN2 = H   (PWM=0)

``MotorPins.invert=True`` 时逻辑方向翻转：`set_motor(side, +d)` 实际按反转真值表
输出（IN1=L, IN2=PWM），且返回值也带符号反映实际施加的物理方向（`-min(d, max_duty)`）。
即：返回值 `+` 始终表示“被驱动轮物理正向”（已含 invert）。

固定约定（测试按此固定）：
  * 所有参数/类型/范围校验失败抛 `At8236ConfigError`（同时继承 `ValueError` 与
    `TypeError`，调用方按任一捕获均可）；bool 不被当作数字接受。
  * `set_motor`/`set_motors` 的 duty 超出 -1..1 直接抛异常（不 clamp；上层
    controller 已负责限幅）；deadband 判定为 `abs(duty) < deadband` 时归零，
    `abs(duty) == deadband` 不归零；随后 `magnitude = min(abs(duty), max_duty)`。
  * `set_motor` 非零输出时：先写非活动脚 L，再在活动脚设 PWM；切换到 0 时：先对
    原活动脚发 PWM 0，再把两脚写 L（滑行）。
  * `stop(brake=False)` 两路 IN1=IN2=L（滑行）；`stop(brake=True)` 两路 IN1=IN2=H
    （刹车）；两者都先把原活动脚 PWM 归零，且单脚写失败时仍尽量写其余脚（最后抛首个错误）。
  * 构造 `At8236Driver` 时立即向 backend 写 4 脚 L 进入滑行安全态（不会误刹车/误驱动）；
    对 `LgpioBackend` 而言这会触发首次 open + claim 四脚。
  * 已 `close()` 的 backend 写操作抛 `RuntimeError`；已 `close()` 的 driver 上
    `set_motor`/`set_motors`/`stop` 抛 `RuntimeError`；二者 `close()` 均幂等。
  * 真实 lgpio 的高/低电平函数是 `gpio_write`（没有 `write`）；`LgpioBackend.set_level`
    优先调用假模块提供的 `write`（若存在），否则回退真实 API `gpio_write`。
  * `LgpioBackend.set_pwm` 在 duty==0 时按 lgpio 文档调用 `tx_pwm(handle, gpio, 0, 0)`
    停止软件 PWM；duty>0 时调用 `tx_pwm(handle, gpio, freq_hz, duty*100.0)`。
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Any

__all__ = [
    "At8236ConfigError",
    "At8236Driver",
    "At8236Pins",
    "DryRunBackend",
    "LgpioBackend",
    "MotorPins",
]

GPIO_MIN = 0
GPIO_MAX = 53
PWM_FREQ_MIN = 0.1
PWM_FREQ_MAX = 10000.0
SIDES = ("left", "right")
_BACKEND_METHODS = ("set_pwm", "set_level", "close")


class At8236ConfigError(ValueError, TypeError):
    """参数/类型/范围校验失败.

    同时继承 ValueError 与 TypeError，调用方按任一异常类型捕获都可命中。
    """


# ---------------------------------------------------------------------------
# 校验工具
# ---------------------------------------------------------------------------
def _finite_number(value: Any) -> float | None:
    """非 bool 的有限 int/float 返回 float，否则返回 None。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _validate_gpio(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise At8236ConfigError(
            f"{name} 必须是整数 GPIO 编号（{GPIO_MIN}..{GPIO_MAX}），收到 {value!r}")
    if not (GPIO_MIN <= value <= GPIO_MAX):
        raise At8236ConfigError(
            f"{name} 超出 GPIO 范围 {GPIO_MIN}..{GPIO_MAX}，收到 {value!r}")
    return value


def _validate_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise At8236ConfigError(f"{name} 必须是 bool，收到 {value!r}")
    return value


def _validate_range(value: Any, name: str, *, low: float, high: float,
                    low_inclusive: bool = True,
                    high_inclusive: bool = True) -> float:
    number = _finite_number(value)
    if number is None:
        raise At8236ConfigError(f"{name} 必须是有限数字（非 bool），收到 {value!r}")
    low_ok = number >= low if low_inclusive else number > low
    high_ok = number <= high if high_inclusive else number < high
    if not (low_ok and high_ok):
        left = "[" if low_inclusive else "("
        right = "]" if high_inclusive else ")"
        raise At8236ConfigError(
            f"{name} 必须在 {left}{low:g}, {high:g}{right} 范围内，收到 {value!r}")
    return number


def _validate_frequency(value: Any, name: str = "frequency_hz") -> float:
    return _validate_range(value, name, low=PWM_FREQ_MIN, high=PWM_FREQ_MAX)


def _validate_unit_duty(value: Any, name: str = "duty") -> float:
    return _validate_range(value, name, low=0.0, high=1.0)


def _validate_signed_duty(value: Any, name: str = "duty") -> float:
    return _validate_range(value, name, low=-1.0, high=1.0)


# ---------------------------------------------------------------------------
# 引脚配置
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MotorPins:
    """单路电机两脚配置（AT8236 的 IN1/IN2）.

    ``invert=True`` 表示在驱动层翻转该路方向（逻辑正 -> 物理反转），用于实车轮子
    转向与预期相反时免改接线。GPIO 0/1/8/9/10/11/12/13 的保留校验留给上层 config。
    """

    in1: int
    in2: int
    invert: bool = False

    def __post_init__(self) -> None:
        _validate_gpio(self.in1, "MotorPins.in1")
        _validate_gpio(self.in2, "MotorPins.in2")
        if self.in1 == self.in2:
            raise At8236ConfigError(
                f"MotorPins.in1 与 in2 不能相同（收到 GPIO{self.in1}）")
        _validate_bool(self.invert, "MotorPins.invert")


@dataclass(frozen=True)
class At8236Pins:
    """AT8236 双路电机四脚配置，要求四脚互不重复。"""

    left: MotorPins
    right: MotorPins

    def __post_init__(self) -> None:
        if not isinstance(self.left, MotorPins):
            raise At8236ConfigError(
                f"At8236Pins.left 必须是 MotorPins，收到 {type(self.left).__name__}")
        if not isinstance(self.right, MotorPins):
            raise At8236ConfigError(
                f"At8236Pins.right 必须是 MotorPins，收到 {type(self.right).__name__}")
        seen: dict[int, str] = {}
        for side, motor_pins in (("left", self.left), ("right", self.right)):
            for field in ("in1", "in2"):
                gpio = getattr(motor_pins, field)
                label = f"{side}.{field}"
                if gpio in seen:
                    raise At8236ConfigError(
                        f"GPIO{gpio} 在 {seen[gpio]} 与 {label} 重复；四脚必须互不重复")
                seen[gpio] = label

    @property
    def all_gpios(self) -> tuple[int, int, int, int]:
        """按 (left.in1, left.in2, right.in1, right.in2) 返回四脚。"""
        return (self.left.in1, self.left.in2, self.right.in1, self.right.in2)


# ---------------------------------------------------------------------------
# DryRunBackend
# ---------------------------------------------------------------------------
class DryRunBackend:
    """dry-run 后端：只记录调用，不 import lgpio、不碰任何 GPIO。

    `calls` 为按时间顺序的记录，元素为元组：
      * `("pwm", gpio, frequency_hz, duty)`
      * `("level", gpio, high)`
    """

    is_real = False

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._calls: list[tuple[Any, ...]] = []
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def calls(self) -> list[tuple[Any, ...]]:
        """返回调用记录副本（外部修改不影响内部记录）。"""
        with self._lock:
            return list(self._calls)

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("DryRunBackend 已关闭，不能再执行写操作")

    def set_pwm(self, gpio: int, frequency_hz: float, duty: float) -> None:
        with self._lock:
            self._require_open()
            gpio_i = _validate_gpio(gpio, "gpio")
            freq = _validate_frequency(frequency_hz, "frequency_hz")
            duty_f = _validate_unit_duty(duty, "duty")
            self._calls.append(("pwm", gpio_i, freq, duty_f))

    def set_level(self, gpio: int, high: bool) -> None:
        with self._lock:
            self._require_open()
            gpio_i = _validate_gpio(gpio, "gpio")
            high_b = _validate_bool(high, "high")
            self._calls.append(("level", gpio_i, high_b))

    def close(self) -> None:
        with self._lock:
            self._closed = True


# ---------------------------------------------------------------------------
# LgpioBackend
# ---------------------------------------------------------------------------
class LgpioBackend:
    """真实 lgpio 后端（软件 PWM）.

    * 延迟 import lgpio：只有真正执行 set_pwm/set_level 时才 import 并打开 gpiochip；
      构造本身不 import、不打开设备、不占脚。
    * 首次写某脚时 `gpio_claim_output(handle, gpio, 0)`（默认低电平），已 claim 的脚
      不重复 claim。
    * `set_pwm`：duty>0 -> `tx_pwm(handle, gpio, freq_hz, duty*100.0)`；
      duty==0 -> `tx_pwm(handle, gpio, 0, 0)` 停止该脚 PWM。
    * `set_level`：若该脚此前处于 PWM 状态，先 `tx_pwm(handle, gpio, 0, 0)` 停 PWM，
      再写电平；电平函数优先用模块的 `write`（测试假模块常用），否则用真实
      lgpio 的 `gpio_write`。
    * `close`：停 PWM、`gpio_free` 所有已 claim 脚、`gpiochip_close`，幂等；
      清理过程 best-effort（单步失败不阻断后续步骤，错误记录在 `last_close_error`）。
    * 首次使用路径（open/claim/tx_pwm/write）异常时，不会留下半开的 handle/claim：
      本次刚打开的 handle 会被释放关闭后再抛出异常。
    """

    is_real = True

    def __init__(self, gpiochip: int = 0, *,
                 pwm_frequency_hz: float | None = None,
                 pins: At8236Pins | None = None) -> None:
        if isinstance(gpiochip, bool) or not isinstance(gpiochip, int) or gpiochip < 0:
            raise At8236ConfigError(
                f"gpiochip 必须是 >= 0 的整数，收到 {gpiochip!r}")
        self.gpiochip = gpiochip
        # 仅保留元数据（兼容早期调用方传参）；实际频率由 driver 每次 set_pwm 传入。
        self.pwm_frequency_hz = pwm_frequency_hz
        self.pins = pins
        self._lock = threading.RLock()
        self._module: Any = None
        self._handle: Any = None
        self._opened = False
        self._claimed: set[int] = set()
        self._pwm_gpios: set[int] = set()
        self._closed = False
        self.last_close_error: BaseException | None = None

    # -- 只读诊断属性 -----------------------------------------------------
    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def opened(self) -> bool:
        return self._opened

    @property
    def handle(self) -> Any:
        return self._handle if self._opened else None

    @property
    def claimed_gpios(self) -> frozenset[int]:
        with self._lock:
            return frozenset(self._claimed)

    @property
    def pwm_gpios(self) -> frozenset[int]:
        with self._lock:
            return frozenset(self._pwm_gpios)

    # -- 内部工具 ---------------------------------------------------------
    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("LgpioBackend 已关闭，不能再执行写操作")

    def _get_module(self) -> Any:
        if self._module is not None:
            return self._module
        try:
            import lgpio as module  # 延迟导入：只有真实使用硬件时才 import
        except Exception as exc:  # ImportError / ModuleNotFoundError 等
            raise RuntimeError(
                "lgpio 不可用：真实电机输出需要 Python 包 lgpio（Raspberry Pi OS 可 "
                "sudo apt install python3-lgpio，或 pip install lgpio，并确认运行 "
                "解释器能 import lgpio）。若只需 dry-run 请使用 DryRunBackend。"
                f" 原始错误: {type(exc).__name__}: {exc}"
            ) from exc
        if module is None:
            raise RuntimeError(
                "lgpio 不可用：sys.modules['lgpio'] 为 None（模块被屏蔽）。")
        self._module = module
        return module

    @staticmethod
    def _resolve(module: Any, names: tuple[str, ...], what: str) -> Any:
        for name in names:
            fn = getattr(module, name, None)
            if callable(fn):
                return fn
        raise RuntimeError(
            f"lgpio 模块缺少 {what} 函数（尝试名称: {', '.join(names)}）")

    @staticmethod
    def _optional(module: Any, names: tuple[str, ...]) -> Any | None:
        for name in names:
            fn = getattr(module, name, None)
            if callable(fn):
                return fn
        return None

    @staticmethod
    def _check_rc(rc: Any, what: str) -> None:
        if isinstance(rc, int) and not isinstance(rc, bool) and rc < 0:
            raise RuntimeError(f"lgpio {what} 失败（错误码 {rc}）")

    def _open_handle_locked(self, module: Any) -> None:
        open_fn = self._resolve(module, ("gpiochip_open", "chip_open"),
                                "gpiochip_open")
        try:
            handle = open_fn(self.gpiochip)
        except Exception as exc:
            raise RuntimeError(
                f"lgpio.gpiochip_open({self.gpiochip}) 失败: "
                f"{type(exc).__name__}: {exc}") from exc
        if isinstance(handle, int) and not isinstance(handle, bool) and handle < 0:
            raise RuntimeError(
                f"lgpio.gpiochip_open({self.gpiochip}) 失败（错误码 {handle}）")
        self._handle = handle
        self._opened = True

    def _claim_locked(self, module: Any, gpio: int) -> None:
        claim_fn = self._resolve(module, ("gpio_claim_output", "claim_output"),
                                 "gpio_claim_output")
        try:
            # level=0（初始低电平，滑行安全），lFlags=0
            rc = claim_fn(self._handle, gpio, 0)
        except Exception as exc:
            raise RuntimeError(
                f"lgpio.gpio_claim_output(handle, GPIO{gpio}, 0) 失败: "
                f"{type(exc).__name__}: {exc}") from exc
        self._check_rc(rc, f"gpio_claim_output(GPIO{gpio})")
        self._claimed.add(gpio)

    def _ensure_claim_locked(self, module: Any, gpio: int) -> None:
        if gpio not in self._claimed:
            self._claim_locked(module, gpio)

    def _cleanup_failed_first_use_locked(self, module: Any) -> None:
        """本次调用刚 open 后失败：尽量释放/关闭，避免泄漏 handle。"""
        free_fn = self._optional(module, ("gpio_free", "free"))
        if free_fn is not None:
            for gpio in sorted(self._claimed):
                try:
                    free_fn(self._handle, gpio)
                except Exception:
                    pass
        close_fn = self._optional(module, ("gpiochip_close", "chip_close"))
        if close_fn is not None and self._opened:
            try:
                close_fn(self._handle)
            except Exception:
                pass
        self._claimed.clear()
        self._pwm_gpios.clear()
        self._opened = False
        self._handle = None

    # -- 写接口 -----------------------------------------------------------
    def set_pwm(self, gpio: int, frequency_hz: float, duty: float) -> None:
        with self._lock:
            self._require_open()
            # 先完成全部参数校验，再碰硬件/导入 lgpio
            gpio_i = _validate_gpio(gpio, "gpio")
            freq = _validate_frequency(frequency_hz, "frequency_hz")
            duty_f = _validate_unit_duty(duty, "duty")
            module = self._get_module()
            opened_now = not self._opened
            if opened_now:
                self._open_handle_locked(module)
            try:
                self._ensure_claim_locked(module, gpio_i)
                tx_fn = self._resolve(module, ("tx_pwm", "pwm"), "tx_pwm")
                if duty_f == 0.0:
                    rc = tx_fn(self._handle, gpio_i, 0, 0)
                    self._check_rc(rc, f"tx_pwm(GPIO{gpio_i}, 0, 0)")
                else:
                    rc = tx_fn(self._handle, gpio_i, freq, duty_f * 100.0)
                    self._check_rc(
                        rc,
                        f"tx_pwm(GPIO{gpio_i}, {freq:g}Hz, {duty_f * 100.0:g}%)")
            except BaseException:
                if opened_now:
                    self._cleanup_failed_first_use_locked(module)
                raise
            if duty_f == 0.0:
                self._pwm_gpios.discard(gpio_i)
            else:
                self._pwm_gpios.add(gpio_i)

    def set_level(self, gpio: int, high: bool) -> None:
        with self._lock:
            self._require_open()
            gpio_i = _validate_gpio(gpio, "gpio")
            high_b = _validate_bool(high, "high")
            module = self._get_module()
            opened_now = not self._opened
            if opened_now:
                self._open_handle_locked(module)
            try:
                self._ensure_claim_locked(module, gpio_i)
                # 若该脚之前用于 PWM，先停 PWM 再写电平，避免 PWM 定时器与电平混用
                if gpio_i in self._pwm_gpios:
                    tx_fn = self._resolve(module, ("tx_pwm", "pwm"), "tx_pwm")
                    rc = tx_fn(self._handle, gpio_i, 0, 0)
                    self._check_rc(rc, f"tx_pwm(GPIO{gpio_i}, 0, 0) 停止 PWM")
                    self._pwm_gpios.discard(gpio_i)
                write_fn = self._resolve(module, ("write", "gpio_write"),
                                         "gpio_write/write")
                level = 1 if high_b else 0
                rc = write_fn(self._handle, gpio_i, level)
                self._check_rc(rc, f"gpio_write(GPIO{gpio_i}, {level})")
            except BaseException:
                if opened_now:
                    self._cleanup_failed_first_use_locked(module)
                raise

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            module = self._module
            if not self._opened or module is None:
                # 从未真正使用过：无需 import lgpio，直接幂等结束。
                self._claimed.clear()
                self._pwm_gpios.clear()
                return
            first_error: BaseException | None = None
            tx_fn = self._optional(module, ("tx_pwm", "pwm"))
            if tx_fn is not None:
                for gpio in sorted(self._pwm_gpios):
                    try:
                        tx_fn(self._handle, gpio, 0, 0)
                    except Exception as exc:  # best-effort
                        first_error = first_error or exc
            free_fn = self._optional(module, ("gpio_free", "free"))
            if free_fn is not None:
                for gpio in sorted(self._claimed):
                    try:
                        rc = free_fn(self._handle, gpio)
                        self._check_rc(rc, f"gpio_free(GPIO{gpio})")
                    except Exception as exc:
                        first_error = first_error or exc
            close_fn = self._optional(module, ("gpiochip_close", "chip_close"))
            if close_fn is not None:
                try:
                    rc = close_fn(self._handle)
                    self._check_rc(rc, "gpiochip_close")
                except Exception as exc:
                    first_error = first_error or exc
            self._claimed.clear()
            self._pwm_gpios.clear()
            self._opened = False
            self._handle = None
            self.last_close_error = first_error


# ---------------------------------------------------------------------------
# At8236Driver
# ---------------------------------------------------------------------------
_STATE_COAST = "coast"
_STATE_FORWARD = "forward"
_STATE_REVERSE = "reverse"
_STATE_BRAKE = "brake"


class At8236Driver:
    """AT8236 双路电机驱动器：逻辑有符号 duty -> 真值表引脚/PWM 输出.

    参数：
      * `pins`：`At8236Pins`（四脚 + 每路 invert）。
      * `backend`：需提供 `set_pwm(gpio, frequency_hz, duty)`、
        `set_level(gpio, high)`、`close()`（`DryRunBackend` 或 `LgpioBackend`）。
      * `pwm_frequency_hz` ∈ [0.1, 10000]；`max_duty` ∈ (0, 1]；
        `deadband` ∈ [0, 1)。
    初始化时把四脚写 L 进入滑行安全态（不刹车、不驱动）。
    """

    def __init__(self, pins: At8236Pins, backend: Any, *,
                 pwm_frequency_hz: float = 500.0,
                 max_duty: float = 0.85,
                 deadband: float = 0.0) -> None:
        if not isinstance(pins, At8236Pins):
            raise At8236ConfigError(
                f"pins 必须是 At8236Pins，收到 {type(pins).__name__}")
        if backend is None:
            raise At8236ConfigError("backend 不能为 None")
        missing = [name for name in _BACKEND_METHODS
                   if not callable(getattr(backend, name, None))]
        if missing:
            raise At8236ConfigError(
                f"backend 缺少必要方法: {', '.join(missing)}")
        freq = _validate_frequency(pwm_frequency_hz, "pwm_frequency_hz")
        max_duty_f = _validate_range(
            max_duty, "max_duty", low=0.0, high=1.0,
            low_inclusive=False, high_inclusive=True)
        deadband_f = _validate_range(
            deadband, "deadband", low=0.0, high=1.0,
            low_inclusive=True, high_inclusive=False)
        if getattr(backend, "closed", False):
            raise RuntimeError("backend 已关闭，不能构造 At8236Driver")

        self._pins = pins
        self._backend = backend
        self._pwm_frequency_hz = freq
        self._max_duty = max_duty_f
        self._deadband = deadband_f
        self._lock = threading.RLock()
        self._closed = False
        self._state: dict[str, str] = {"left": _STATE_COAST, "right": _STATE_COAST}
        self._last_output: dict[str, float] = {"left": 0.0, "right": 0.0}
        self._stats: dict[str, int] = {
            "set_motor": 0,
            "set_motors": 0,
            "stop": 0,
            "brake_stops": 0,
            "coast_stops": 0,
            "pwm_commands": 0,
            "close": 0,
        }
        self._enter_safe_state()

    # -- 只读属性 ---------------------------------------------------------
    @property
    def pins(self) -> At8236Pins:
        return self._pins

    @property
    def backend(self) -> Any:
        return self._backend

    @property
    def pwm_frequency_hz(self) -> float:
        return self._pwm_frequency_hz

    @property
    def max_duty(self) -> float:
        return self._max_duty

    @property
    def deadband(self) -> float:
        return self._deadband

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def last_output(self) -> dict[str, float]:
        """最近一次实际施加的物理有符号 duty（已含 invert/限幅/死区）副本。"""
        with self._lock:
            return dict(self._last_output)

    @property
    def states(self) -> dict[str, str]:
        """每侧硬件状态：coast / forward / reverse / brake（诊断用副本）。"""
        with self._lock:
            return dict(self._state)

    def stats(self) -> dict[str, Any]:
        """诊断统计快照（副本）。"""
        with self._lock:
            data: dict[str, Any] = dict(self._stats)
            data["closed"] = self._closed
            data["last_output"] = dict(self._last_output)
            data["states"] = dict(self._state)
            return data

    # -- 内部工具 ---------------------------------------------------------
    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("At8236Driver 已关闭，不能再执行写操作")

    def _enter_safe_state(self) -> None:
        """初始化安全态：四脚写 L（滑行），尽力全部写完，失败则抛首个异常。"""
        first_exc: BaseException | None = None
        for gpio in self._pins.all_gpios:
            try:
                self._backend.set_level(gpio, False)
            except Exception as exc:
                if first_exc is None:
                    first_exc = exc
        self._state = {"left": _STATE_COAST, "right": _STATE_COAST}
        self._last_output = {"left": 0.0, "right": 0.0}
        if first_exc is not None:
            raise first_exc

    def _effective_duty(self, motor_pins: MotorPins, duty: float) -> float:
        """逻辑 duty -> 物理 signed duty（死区 -> 限幅 -> invert 翻转）。"""
        if abs(duty) < self._deadband:
            return 0.0
        magnitude = min(abs(duty), self._max_duty)
        if magnitude == 0.0:
            return 0.0
        signed = magnitude if duty > 0 else -magnitude
        if motor_pins.invert:
            signed = -signed
        return signed

    def _apply_output_locked(self, side: str, effective: float) -> float:
        """按真值表把物理 signed duty 输出到一侧；返回实际施加值。"""
        motor_pins = self._pins.left if side == "left" else self._pins.right
        prev = self._state[side]
        in1, in2 = motor_pins.in1, motor_pins.in2

        if effective == 0.0:
            # duty=0：先对原活动脚发 PWM 0，再把两脚写 L（滑行）
            if prev in (_STATE_FORWARD, _STATE_REVERSE):
                active = in1 if prev == _STATE_FORWARD else in2
                self._backend.set_pwm(active, self._pwm_frequency_hz, 0.0)
                self._stats["pwm_commands"] += 1
            self._backend.set_level(in1, False)
            self._backend.set_level(in2, False)
            self._state[side] = _STATE_COAST
            self._last_output[side] = 0.0
            return 0.0

        magnitude = abs(effective)
        if effective > 0.0:
            # 正转：IN1=PWM, IN2=L
            active, inactive = in1, in2
            target_state = _STATE_FORWARD
        else:
            # 反转：IN1=L, IN2=PWM
            active, inactive = in2, in1
            target_state = _STATE_REVERSE

        # 先确保非活动脚为 L（若它上一状态是 PWM 活动脚，后端会先停 PWM 再写低），
        # 再在活动脚启动 PWM：任何时刻都不会出现 IN1=IN2=H 的瞬态。
        self._backend.set_level(inactive, False)
        self._backend.set_pwm(active, self._pwm_frequency_hz, magnitude)
        self._stats["pwm_commands"] += 1
        self._state[side] = target_state
        self._last_output[side] = effective
        return effective

    def _apply_stop_locked(self, brake: bool) -> None:
        """两路停车：先停原活动脚 PWM，再把目标电平写到两脚；异常时尽力写其余脚。"""
        errors: list[BaseException] = []
        target_level = bool(brake)
        for side in SIDES:
            motor_pins = self._pins.left if side == "left" else self._pins.right
            prev = self._state[side]
            in1, in2 = motor_pins.in1, motor_pins.in2
            if prev in (_STATE_FORWARD, _STATE_REVERSE):
                active = in1 if prev == _STATE_FORWARD else in2
                try:
                    self._backend.set_pwm(active, self._pwm_frequency_hz, 0.0)
                    self._stats["pwm_commands"] += 1
                except Exception as exc:
                    errors.append(exc)
            for gpio in (in1, in2):
                try:
                    self._backend.set_level(gpio, target_level)
                except Exception as exc:
                    errors.append(exc)
            self._state[side] = _STATE_BRAKE if brake else _STATE_COAST
            self._last_output[side] = 0.0
        self._stats["stop"] += 1
        if brake:
            self._stats["brake_stops"] += 1
        else:
            self._stats["coast_stops"] += 1
        if errors:
            raise errors[0]

    # -- 公开写接口 -------------------------------------------------------
    def set_motor(self, side: str, duty: float) -> float:
        """设置单侧电机.

        `side` 仅接受 'left'/'right'；`duty` 必须在 -1..1（越界抛
        `At8236ConfigError`，不 clamp）。返回实际施加的物理有符号 duty：
        含 deadband/max_duty/invert；`+` 表示被驱动轮物理正向。
        """
        with self._lock:
            self._require_open()
            if not isinstance(side, str) or side not in SIDES:
                raise At8236ConfigError(
                    f"side 必须是 'left' 或 'right'，收到 {side!r}")
            duty_f = _validate_signed_duty(duty, "duty")
            self._stats["set_motor"] += 1
            motor_pins = self._pins.left if side == "left" else self._pins.right
            effective = self._effective_duty(motor_pins, duty_f)
            return self._apply_output_locked(side, effective)

    def set_motors(self, left: float, right: float) -> tuple[float, float]:
        """同时设置两侧；先校验完两个输入再写任何硬件。返回实际 (left, right)。"""
        with self._lock:
            self._require_open()
            left_f = _validate_signed_duty(left, "left")
            right_f = _validate_signed_duty(right, "right")
            eff_left = self._effective_duty(self._pins.left, left_f)
            eff_right = self._effective_duty(self._pins.right, right_f)
            self._stats["set_motors"] += 1
            actual_left = self._apply_output_locked("left", eff_left)
            actual_right = self._apply_output_locked("right", eff_right)
            return actual_left, actual_right

    def stop(self, *, brake: bool = False) -> None:
        """两路停止：brake=False 滑行（两 L），brake=True 刹车（两 H）；PWM 均归零.

        单脚写失败时仍尽量写其余脚，最后抛首个异常；close 后调用抛 RuntimeError。
        """
        with self._lock:
            self._require_open()
            _validate_bool(brake, "brake")
            self._apply_stop_locked(brake)
            return None

    def close(self) -> None:
        """先尽力滑行停车，再关闭 backend；幂等。close 后写操作/stop 抛 RuntimeError."""
        with self._lock:
            if self._closed:
                return None
            self._closed = True
            self._stats["close"] += 1
            try:
                self._apply_stop_locked(brake=False)
            except Exception:
                # 停车写失败也继续关闭 backend；close 作为清理路径不因停车失败中断。
                pass
            self._backend.close()
            return None
