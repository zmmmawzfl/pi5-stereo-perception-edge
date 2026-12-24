"""pi.drive.at8236 底层驱动测试：AT8236 真值表、方向切换瞬态、dry-run/lgpio 后端.

全部测试不触碰真实 GPIO/电机：
  * autouse fixture 把 sys.modules['lgpio'] 置 None，任何未注入假模块的 import 都会失败；
  * lgpio 相关测试注入测试内假模块（FakeLgpio / FakeLgpioRealApi），只记录调用；
  * 驱动层测试使用 DryRunBackend 或 FakeBackend。
"""

from __future__ import annotations

import math
import sys
from dataclasses import FrozenInstanceError

import pytest

from pi.drive.at8236 import (
    At8236ConfigError,
    At8236Driver,
    At8236Pins,
    DryRunBackend,
    LgpioBackend,
    MotorPins,
)

LEFT = MotorPins(in1=17, in2=18)
RIGHT = MotorPins(in1=22, in2=23)
PINS = At8236Pins(left=LEFT, right=RIGHT)
INV_PINS = At8236Pins(
    left=MotorPins(in1=17, in2=18, invert=True),
    right=MotorPins(in1=22, in2=23, invert=True),
)


# ---------------------------------------------------------------------------
# 夹具：默认屏蔽真实 lgpio
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _block_real_lgpio(monkeypatch):
    monkeypatch.setitem(sys.modules, "lgpio", None)


# ---------------------------------------------------------------------------
# 假 lgpio 模块
# ---------------------------------------------------------------------------
class _FakeLgpioCommon:
    def __init__(self, handle=7, *, open_exc=None, claim_exc=None, tx_exc=None,
                 write_exc=None, claim_rc=0, tx_rc=0, write_rc=0,
                 free_rc=0, close_rc=0):
        self.handle = handle
        self.open_exc = open_exc
        self.claim_exc = claim_exc
        self.tx_exc = tx_exc
        self.write_exc = write_exc
        self.claim_rc = claim_rc
        self.tx_rc = tx_rc
        self.write_rc = write_rc
        self.free_rc = free_rc
        self.close_rc = close_rc
        self.events: list[tuple] = []

    def _rc(self, value, exc):
        if exc is not None:
            raise exc
        return value

    def gpiochip_open(self, gpiochip):
        self.events.append(("open", gpiochip))
        if self.open_exc is not None:
            raise self.open_exc
        return self.handle

    def gpio_claim_output(self, handle, gpio, level=0, lFlags=0):
        self.events.append(("claim", handle, gpio, level, lFlags))
        return self._rc(self.claim_rc, self.claim_exc)

    def tx_pwm(self, handle, gpio, pwm_frequency, pwm_duty_cycle,
               pulse_offset=0, pulse_cycles=0):
        self.events.append(("tx_pwm", handle, gpio, pwm_frequency, pwm_duty_cycle))
        return self._rc(self.tx_rc, self.tx_exc)

    def gpio_free(self, handle, gpio):
        self.events.append(("free", handle, gpio))
        return self.free_rc

    def gpiochip_close(self, handle):
        self.events.append(("close", handle))
        return self.close_rc

    def _write_impl(self, handle, gpio, level, event_name):
        self.events.append((event_name, handle, gpio, level))
        return self._rc(self.write_rc, self.write_exc)


class FakeLgpio(_FakeLgpioCommon):
    """只提供 write 的假模块（lead 约定接口）。"""

    def write(self, handle, gpio, level):
        return self._write_impl(handle, gpio, level, "write")


class FakeLgpioRealApi(_FakeLgpioCommon):
    """只提供真实 lgpio 的 gpio_write（无 write）的假模块。"""

    def gpio_write(self, handle, gpio, level):
        return self._write_impl(handle, gpio, level, "gpio_write")


class FakeLgpioBoth(_FakeLgpioCommon):
    """同时提供 write 与 gpio_write，用于验证优先用 write。"""

    def write(self, handle, gpio, level):
        return self._write_impl(handle, gpio, level, "write")

    def gpio_write(self, handle, gpio, level):
        return self._write_impl(handle, gpio, level, "gpio_write")


# ---------------------------------------------------------------------------
# 假 backend（驱动层失败注入）
# ---------------------------------------------------------------------------
class FakeBackend:
    is_real = False

    def __init__(self, *, fail=None, fail_once=None):
        self.calls: list[tuple] = []
        self.levels: dict[int, bool] = {}
        self.pwms: dict[int, tuple[float, float]] = {}
        self.closed = False
        self.close_calls = 0
        self.fail = dict(fail or {})
        self.fail_once = dict(fail_once or {})

    def _maybe_fail(self, method: str, gpio: int) -> None:
        key = (method, gpio)
        if key in self.fail_once:
            raise self.fail_once.pop(key)
        if key in self.fail:
            raise self.fail[key]
        wildcard = (method, "*")
        if wildcard in self.fail:
            raise self.fail[wildcard]

    def set_pwm(self, gpio: int, frequency_hz: float, duty: float) -> None:
        self.calls.append(("pwm", gpio, frequency_hz, duty))
        self._maybe_fail("set_pwm", gpio)
        self.pwms[gpio] = (frequency_hz, duty)

    def set_level(self, gpio: int, high: bool) -> None:
        self.calls.append(("level", gpio, high))
        self._maybe_fail("set_level", gpio)
        self.levels[gpio] = high

    def close(self) -> None:
        self.close_calls += 1
        self.closed = True


# ---------------------------------------------------------------------------
# 状态回放辅助
# ---------------------------------------------------------------------------
def final_modes(calls, pins=None) -> dict[int, str]:
    """按调用历史回放每脚最终模式：'H' / 'L' / 'PWM'（duty>0）。"""
    pins = pins or PINS
    modes = {gpio: "L" for gpio in pins.all_gpios}
    for call in calls:
        if call[0] == "level":
            _, gpio, high = call
            modes[gpio] = "H" if high else "L"
        elif call[0] == "pwm":
            _, gpio, _freq, duty = call
            modes[gpio] = "PWM" if duty > 0.0 else "L"
    return modes


def assert_no_both_high(calls, pins=None) -> None:
    """逐步回放，断言任一时刻同一电机的 IN1/IN2 不会同时处于高/驱动状态。"""
    pins = pins or PINS
    modes = {gpio: "L" for gpio in pins.all_gpios}
    for call in calls:
        if call[0] == "level":
            _, gpio, high = call
            modes[gpio] = "H" if high else "L"
        elif call[0] == "pwm":
            _, gpio, _freq, duty = call
            modes[gpio] = "PWM" if duty > 0.0 else "L"
        for motor in (pins.left, pins.right):
            in1_active = modes[motor.in1] in ("H", "PWM")
            in2_active = modes[motor.in2] in ("H", "PWM")
            assert not (in1_active and in2_active), (
                f"出现 IN1/IN2 同时高/驱动瞬态：{call!r}，当前状态 {modes}")


def lgpio_events_as_calls(events) -> list[tuple]:
    """把假 lgpio 事件流折算成与 DryRunBackend 相同的调用记录。"""
    calls: list[tuple] = []
    for ev in events:
        kind = ev[0]
        if kind == "claim":
            calls.append(("level", ev[2], False))  # claim_output 初始低电平
        elif kind == "tx_pwm":
            calls.append(("pwm", ev[2], ev[3], ev[4] / 100.0))
        elif kind in ("write", "gpio_write"):
            calls.append(("level", ev[2], bool(ev[3])))
    return calls


def assert_coast(backend, pins=None) -> None:
    """backend 当前应处于两路滑行：四脚 L 且无有效 PWM。"""
    pins = pins or PINS
    for gpio in pins.all_gpios:
        assert backend.levels.get(gpio) is False
    for _gpio, (_freq, duty) in backend.pwms.items():
        assert duty == 0.0


def assert_brake(backend, pins=None) -> None:
    pins = pins or PINS
    for gpio in pins.all_gpios:
        assert backend.levels.get(gpio) is True
    for _gpio, (_freq, duty) in backend.pwms.items():
        assert duty == 0.0


# ===========================================================================
# 1. 引脚配置校验
# ===========================================================================
def test_motor_pins_valid_defaults():
    pins = MotorPins(in1=17, in2=18)
    assert pins.in1 == 17 and pins.in2 == 18 and pins.invert is False
    assert MotorPins(in1=0, in2=53, invert=True).invert is True
    assert At8236Pins(left=LEFT, right=RIGHT).all_gpios == (17, 18, 22, 23)


def test_motor_pins_frozen():
    pins = MotorPins(in1=17, in2=18)
    with pytest.raises(FrozenInstanceError):
        pins.in1 = 19  # type: ignore[misc]


@pytest.mark.parametrize("kwargs", [
    {"in1": -1, "in2": 18},
    {"in1": 17, "in2": 54},
    {"in1": 17, "in2": 17},
    {"in1": True, "in2": 18},
    {"in1": 17, "in2": False},
    {"in1": 17.0, "in2": 18},
    {"in1": "17", "in2": 18},
    {"in1": None, "in2": 18},
    {"in1": 17, "in2": 18, "invert": 1},
    {"in1": 17, "in2": 18, "invert": 0},
    {"in1": 17, "in2": 18, "invert": "true"},
    {"in1": 17, "in2": 18, "invert": None},
])
def test_motor_pins_invalid(kwargs):
    with pytest.raises(At8236ConfigError) as excinfo:
        MotorPins(**kwargs)
    assert isinstance(excinfo.value, ValueError)
    assert isinstance(excinfo.value, TypeError)


def test_at8236_pins_duplicate_and_type_errors():
    with pytest.raises(At8236ConfigError):
        At8236Pins(left=MotorPins(17, 18), right=MotorPins(18, 23))
    with pytest.raises(At8236ConfigError):
        At8236Pins(left=MotorPins(17, 18), right=MotorPins(22, 17))
    with pytest.raises(At8236ConfigError):
        At8236Pins(left=MotorPins(17, 18), right=MotorPins(17, 18))
    with pytest.raises(At8236ConfigError):
        At8236Pins(left=(17, 18), right=RIGHT)  # type: ignore[arg-type]
    with pytest.raises(At8236ConfigError):
        At8236Pins(left=LEFT, right=None)  # type: ignore[arg-type]
    # 四脚互异且允许通用范围（保留脚由上层 config 拒绝）
    weird = At8236Pins(left=MotorPins(0, 1), right=MotorPins(8, 9))
    assert weird.all_gpios == (0, 1, 8, 9)


# ===========================================================================
# 2. DryRunBackend
# ===========================================================================
def test_dry_run_records_calls_and_close():
    backend = DryRunBackend()
    assert backend.is_real is False
    assert backend.closed is False
    assert backend.calls == []
    backend.set_pwm(17, 500, 0.5)
    backend.set_pwm(18, 1000.0, 0.0)
    backend.set_level(22, True)
    backend.set_level(23, False)
    calls = backend.calls
    assert calls == [
        ("pwm", 17, 500.0, 0.5),
        ("pwm", 18, 1000.0, 0.0),
        ("level", 22, True),
        ("level", 23, False),
    ]
    # calls 返回副本，外部修改不影响内部
    calls.append(("junk",))
    assert len(backend.calls) == 4
    backend.close()
    backend.close()
    assert backend.closed is True
    snapshot = backend.calls
    with pytest.raises(RuntimeError):
        backend.set_pwm(17, 500.0, 0.5)
    with pytest.raises(RuntimeError):
        backend.set_level(17, True)
    assert backend.calls == snapshot


@pytest.mark.parametrize("args", [
    (54, 500.0, 0.5),
    (-1, 500.0, 0.5),
    (True, 500.0, 0.5),
    (17.0, 500.0, 0.5),
    (17, 0.0, 0.5),
    (17, 0.09, 0.5),
    (17, 10000.01, 0.5),
    (17, math.nan, 0.5),
    (17, math.inf, 0.5),
    (17, True, 0.5),
    (17, "500", 0.5),
    (17, 500.0, -0.01),
    (17, 500.0, 1.01),
    (17, 500.0, math.nan),
    (17, 500.0, True),
    (17, 500.0, "0.5"),
])
def test_dry_run_set_pwm_validation(args):
    backend = DryRunBackend()
    with pytest.raises(At8236ConfigError):
        backend.set_pwm(*args)
    assert backend.calls == []


@pytest.mark.parametrize("args", [
    (54, True), (-1, False), (True, True), (17.0, True), (17, 1),
    (17, 0), (17, "high"), (17, None),
])
def test_dry_run_set_level_validation(args):
    backend = DryRunBackend()
    with pytest.raises(At8236ConfigError):
        backend.set_level(*args)
    assert backend.calls == []


def test_dry_run_accepts_boundaries():
    backend = DryRunBackend()
    backend.set_pwm(0, 0.1, 0.0)
    backend.set_pwm(53, 10000.0, 1.0)
    assert len(backend.calls) == 2


# ===========================================================================
# 3. LgpioBackend
# ===========================================================================
def test_lgpio_constructor_lazy_and_metadata():
    # sys.modules['lgpio'] 被 autouse 置 None：构造不得 import lgpio
    backend = LgpioBackend()
    assert backend.is_real is True
    assert backend.gpiochip == 0
    assert backend.closed is False and backend.opened is False and backend.handle is None
    assert backend.claimed_gpios == frozenset()
    assert backend.pwm_gpios == frozenset()
    # 可选关键字兼容不触发硬件
    backend2 = LgpioBackend(gpiochip=1, pwm_frequency_hz=500.0, pins=PINS)
    assert backend2.gpiochip == 1
    assert backend2.pwm_frequency_hz == 500.0 and backend2.pins == PINS
    # 从未使用即 close：不 import、不报错、幂等
    backend.close()
    backend.close()
    assert backend.closed is True and backend.opened is False


@pytest.mark.parametrize("gpiochip", [-1, True, False, 1.5, "0", None])
def test_lgpio_invalid_gpiochip(gpiochip):
    with pytest.raises(At8236ConfigError):
        LgpioBackend(gpiochip=gpiochip)


def test_lgpio_set_pwm_claim_and_tx(monkeypatch):
    fake = FakeLgpio(handle=7)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_pwm(17, 500.0, 0.5)
    assert fake.events == [
        ("open", 0),
        ("claim", 7, 17, 0, 0),
        ("tx_pwm", 7, 17, 500.0, 50.0),
    ]
    assert backend.opened is True and backend.handle == 7
    assert backend.claimed_gpios == frozenset({17})
    assert backend.pwm_gpios == frozenset({17})
    # 同脚再次 set_pwm：不重复 claim/open
    backend.set_pwm(17, 500.0, 0.25)
    assert fake.events[-1] == ("tx_pwm", 7, 17, 500.0, 25.0)
    assert sum(1 for ev in fake.events if ev[0] == "open") == 1
    assert sum(1 for ev in fake.events if ev[0] == "claim") == 1
    # 新脚自动 claim
    backend.set_pwm(18, 1000.0, 1.0)
    assert fake.events[-2:] == [
        ("claim", 7, 18, 0, 0),
        ("tx_pwm", 7, 18, 1000.0, 100.0),
    ]
    assert backend.claimed_gpios == frozenset({17, 18})
    assert backend.pwm_gpios == frozenset({17, 18})


def test_lgpio_set_pwm_zero_stops_pwm(monkeypatch):
    fake = FakeLgpio(handle=5)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_pwm(17, 500.0, 0.0)
    assert fake.events == [
        ("open", 0),
        ("claim", 5, 17, 0, 0),
        ("tx_pwm", 5, 17, 0, 0),
    ]
    assert backend.claimed_gpios == frozenset({17})
    assert backend.pwm_gpios == frozenset()
    # 先启 PWM，再 duty=0 -> 发 tx_pwm(0,0)，退出 pwm 集合
    backend.set_pwm(17, 500.0, 0.5)
    assert backend.pwm_gpios == frozenset({17})
    backend.set_pwm(17, 500.0, 0.0)
    assert fake.events[-1] == ("tx_pwm", 5, 17, 0, 0)
    assert backend.pwm_gpios == frozenset()


def test_lgpio_set_level_uses_write_and_claims(monkeypatch):
    fake = FakeLgpio(handle=3)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_level(22, True)
    assert fake.events == [
        ("open", 0),
        ("claim", 3, 22, 0, 0),
        ("write", 3, 22, 1),
    ]
    backend.set_level(22, False)
    assert fake.events[-1] == ("write", 3, 22, 0)
    assert backend.claimed_gpios == frozenset({22})
    assert backend.pwm_gpios == frozenset()


def test_lgpio_set_level_on_pwm_pin_stops_pwm_first(monkeypatch):
    fake = FakeLgpio(handle=9)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_pwm(17, 500.0, 0.5)
    backend.set_level(17, True)
    assert fake.events[-2:] == [
        ("tx_pwm", 9, 17, 0, 0),
        ("write", 9, 17, 1),
    ]
    assert backend.pwm_gpios == frozenset()
    assert backend.claimed_gpios == frozenset({17})
    # 之后再次 set_level 不再发 tx_pwm
    count = len(fake.events)
    backend.set_level(17, False)
    assert fake.events[count:] == [("write", 9, 17, 0)]


def test_lgpio_set_level_fallback_to_gpio_write(monkeypatch):
    fake = FakeLgpioRealApi(handle=4)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_level(22, True)
    assert fake.events == [
        ("open", 0),
        ("claim", 4, 22, 0, 0),
        ("gpio_write", 4, 22, 1),
    ]
    backend.set_level(22, False)
    assert fake.events[-1] == ("gpio_write", 4, 22, 0)


def test_lgpio_prefers_write_when_both_present(monkeypatch):
    fake = FakeLgpioBoth(handle=2)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_level(17, True)
    assert fake.events[-1] == ("write", 2, 17, 1)
    assert not any(ev[0] == "gpio_write" for ev in fake.events)


def test_lgpio_open_error_and_negative_handle(monkeypatch):
    fake = FakeLgpio(open_exc=OSError("no gpiochip"))
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    with pytest.raises(RuntimeError, match="gpiochip_open"):
        backend.set_pwm(17, 500.0, 0.5)
    assert backend.opened is False and backend.handle is None
    assert backend.claimed_gpios == frozenset()
    assert fake.events == [("open", 0)]

    fake_neg = FakeLgpio(handle=-1)
    monkeypatch.setitem(sys.modules, "lgpio", fake_neg)
    backend2 = LgpioBackend()
    with pytest.raises(RuntimeError, match="错误码 -1"):
        backend2.set_level(17, False)
    assert backend2.opened is False and backend2.handle is None


def test_lgpio_claim_failure_releases_handle(monkeypatch):
    fake = FakeLgpio(handle=7, claim_rc=-1)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    with pytest.raises(RuntimeError, match="gpio_claim_output"):
        backend.set_pwm(17, 500.0, 0.5)
    assert fake.events == [
        ("open", 0),
        ("claim", 7, 17, 0, 0),
        ("close", 7),
    ]
    assert backend.opened is False and backend.handle is None
    assert backend.claimed_gpios == frozenset()

    fake_exc = FakeLgpio(handle=8, claim_exc=OSError("busy"))
    monkeypatch.setitem(sys.modules, "lgpio", fake_exc)
    backend2 = LgpioBackend()
    with pytest.raises(RuntimeError, match="gpio_claim_output"):
        backend2.set_level(18, True)
    assert backend2.opened is False
    assert fake_exc.events[-1] == ("close", 8)


def test_lgpio_tx_failure_cleans_up_then_retry_works(monkeypatch):
    fake = FakeLgpio(handle=7, tx_rc=-3)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    with pytest.raises(RuntimeError, match="tx_pwm"):
        backend.set_pwm(17, 500.0, 0.5)
    assert fake.events[-2:] == [("free", 7, 17), ("close", 7)]
    assert backend.opened is False and backend.handle is None
    assert backend.claimed_gpios == frozenset()
    assert backend.pwm_gpios == frozenset()

    # 故障解除后重试：重新 open/claim 并成功
    fake.tx_rc = 0
    backend.set_pwm(17, 500.0, 0.5)
    assert backend.opened is True and backend.handle == 7
    assert backend.claimed_gpios == frozenset({17})
    assert backend.pwm_gpios == frozenset({17})
    assert fake.events[-1] == ("tx_pwm", 7, 17, 500.0, 50.0)


def test_lgpio_write_failure_cleans_up(monkeypatch):
    fake = FakeLgpio(handle=7, write_rc=-4)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    with pytest.raises(RuntimeError, match="gpio_write"):
        backend.set_level(17, True)
    assert fake.events[-2:] == [("free", 7, 17), ("close", 7)]
    assert backend.opened is False and backend.claimed_gpios == frozenset()


def test_lgpio_invalid_args_do_not_touch_hardware(monkeypatch):
    fake = FakeLgpio(handle=7)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    bad_calls = [
        ("pwm", (54, 500.0, 0.5)),
        ("pwm", (-1, 500.0, 0.5)),
        ("pwm", (True, 500.0, 0.5)),
        ("pwm", (17, 0.0, 0.5)),
        ("pwm", (17, 10000.01, 0.5)),
        ("pwm", (17, 500.0, 1.5)),
        ("pwm", (17, 500.0, True)),
        ("level", (54, True)),
        ("level", (17, 1)),
        ("level", (17, "1")),
    ]
    for kind, args in bad_calls:
        with pytest.raises(At8236ConfigError):
            if kind == "pwm":
                backend.set_pwm(*args)
            else:
                backend.set_level(*args)
    assert fake.events == []
    assert backend.opened is False and backend.closed is False


def test_lgpio_no_lgpio_module_raises_clear_runtime_error(monkeypatch):
    # autouse 已把 sys.modules['lgpio'] 置 None
    backend = LgpioBackend()
    with pytest.raises(RuntimeError) as excinfo:
        backend.set_pwm(17, 500.0, 0.5)
    text = str(excinfo.value)
    assert "lgpio" in text and "DryRunBackend" in text
    assert backend.opened is False and backend.claimed_gpios == frozenset()
    with pytest.raises(RuntimeError, match="lgpio"):
        backend.set_level(17, True)
    assert backend.opened is False
    # 参数非法时先报参数错误（不尝试 import）
    with pytest.raises(At8236ConfigError):
        backend.set_pwm(17, 500.0, 2.0)
    # 从未使用可正常 close
    backend.close()
    assert backend.closed is True


def test_lgpio_close_releases_claims_and_is_idempotent(monkeypatch):
    fake = FakeLgpio(handle=7)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_pwm(17, 500.0, 0.5)
    backend.set_level(18, True)
    backend.set_level(22, True)
    assert backend.pwm_gpios == frozenset({17})
    count = len(fake.events)
    backend.close()
    assert fake.events[count:] == [
        ("tx_pwm", 7, 17, 0, 0),
        ("free", 7, 17),
        ("free", 7, 18),
        ("free", 7, 22),
        ("close", 7),
    ]
    assert backend.closed is True
    assert backend.opened is False and backend.handle is None
    assert backend.claimed_gpios == frozenset() and backend.pwm_gpios == frozenset()
    assert backend.last_close_error is None
    # 幂等：再次 close 不再产生调用
    backend.close()
    assert len(fake.events) == count + 5
    # close 后写操作 RuntimeError 且不产生调用
    with pytest.raises(RuntimeError):
        backend.set_pwm(17, 500.0, 0.5)
    with pytest.raises(RuntimeError):
        backend.set_level(17, False)
    assert len(fake.events) == count + 5


def test_lgpio_close_best_effort_on_free_error(monkeypatch):
    fake = FakeLgpio(handle=7, free_rc=-2)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_level(17, True)
    backend.close()  # 不抛异常；尽量继续 close handle
    assert fake.events[-2:] == [("free", 7, 17), ("close", 7)]
    assert isinstance(backend.last_close_error, RuntimeError)
    assert backend.closed is True and backend.opened is False
    assert backend.claimed_gpios == frozenset()


def test_lgpio_close_handle_error_recorded(monkeypatch):
    fake = FakeLgpio(handle=7, close_rc=-1)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend()
    backend.set_level(17, True)
    backend.close()
    assert fake.events[-1] == ("close", 7)
    assert isinstance(backend.last_close_error, RuntimeError)
    assert backend.closed is True


# ===========================================================================
# 4. At8236Driver：初始化安全态与参数校验
# ===========================================================================
def test_driver_init_safe_state_dry_run():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    assert backend.calls == [
        ("level", 17, False),
        ("level", 18, False),
        ("level", 22, False),
        ("level", 23, False),
    ]
    assert driver.pins is PINS
    assert driver.backend is backend
    assert driver.pwm_frequency_hz == 500.0
    assert driver.max_duty == 0.85
    assert driver.deadband == 0.0
    assert driver.closed is False
    assert driver.states == {"left": "coast", "right": "coast"}
    assert driver.last_output == {"left": 0.0, "right": 0.0}
    assert not any(call[2] is True for call in backend.calls if call[0] == "level")


def test_driver_init_safe_state_fake_backend():
    backend = FakeBackend()
    driver = At8236Driver(PINS, backend)
    assert_coast(backend)
    assert backend.pwms == {}
    assert driver.states == {"left": "coast", "right": "coast"}


@pytest.mark.parametrize("kwargs", [
    {"pwm_frequency_hz": 0.09},
    {"pwm_frequency_hz": 0.0},
    {"pwm_frequency_hz": -1.0},
    {"pwm_frequency_hz": 10000.01},
    {"pwm_frequency_hz": math.nan},
    {"pwm_frequency_hz": math.inf},
    {"pwm_frequency_hz": True},
    {"pwm_frequency_hz": "500"},
    {"pwm_frequency_hz": None},
    {"max_duty": 0.0},
    {"max_duty": -0.1},
    {"max_duty": 1.01},
    {"max_duty": math.nan},
    {"max_duty": math.inf},
    {"max_duty": True},
    {"max_duty": "0.85"},
    {"max_duty": None},
    {"deadband": -0.01},
    {"deadband": 1.0},
    {"deadband": 1.5},
    {"deadband": math.nan},
    {"deadband": math.inf},
    {"deadband": True},
    {"deadband": "0.1"},
    {"deadband": None},
])
def test_driver_init_param_validation(kwargs):
    backend = FakeBackend()
    with pytest.raises(At8236ConfigError):
        At8236Driver(PINS, backend, **kwargs)
    assert backend.calls == []  # 校验失败不得写硬件


def test_driver_init_accepts_boundaries():
    driver = At8236Driver(PINS, FakeBackend())
    assert driver.pwm_frequency_hz == 500.0 and driver.max_duty == 0.85
    d2 = At8236Driver(PINS, FakeBackend(), pwm_frequency_hz=0.1,
                      max_duty=1.0, deadband=0.999)
    assert d2.pwm_frequency_hz == 0.1 and d2.max_duty == 1.0 and d2.deadband == 0.999
    d3 = At8236Driver(PINS, FakeBackend(), pwm_frequency_hz=10000, deadband=0)
    assert d3.pwm_frequency_hz == 10000.0 and d3.deadband == 0.0


def test_driver_init_invalid_pins_backend():
    backend = FakeBackend()
    with pytest.raises(At8236ConfigError):
        At8236Driver(None, backend)  # type: ignore[arg-type]
    with pytest.raises(At8236ConfigError):
        At8236Driver(object(), backend)  # type: ignore[arg-type]
    with pytest.raises(At8236ConfigError):
        At8236Driver(PINS, None)  # type: ignore[arg-type]
    with pytest.raises(At8236ConfigError, match="set_pwm"):
        At8236Driver(PINS, object())
    with pytest.raises(At8236ConfigError, match="set_level"):
        At8236Driver(PINS, type("B", (), {"set_pwm": lambda *a: None,
                                          "close": lambda *a: None})())
    with pytest.raises(At8236ConfigError, match="close"):
        At8236Driver(PINS, type("B", (), {"set_pwm": lambda *a: None,
                                          "set_level": lambda *a: None})())
    assert backend.calls == []
    backend.closed = True
    with pytest.raises(RuntimeError):
        At8236Driver(PINS, backend)
    assert backend.calls == []


def test_driver_init_write_failure_attempts_all_four_pins():
    backend = FakeBackend(fail={("set_level", "*"): OSError("init write fail")})
    with pytest.raises(OSError, match="init write fail"):
        At8236Driver(PINS, backend)
    level_calls = [c for c in backend.calls if c[0] == "level"]
    assert [c[1] for c in level_calls] == [17, 18, 22, 23]
    assert backend.closed is False  # driver 不负责关闭 backend（调用方清理）


# ===========================================================================
# 5. At8236Driver：真值表
# ===========================================================================
@pytest.mark.parametrize("side,cmd,expected,duty_pin,low_pin", [
    ("left", 0.5, 0.5, 17, 18),
    ("left", -0.5, -0.5, 18, 17),
    ("right", 0.5, 0.5, 22, 23),
    ("right", -0.5, -0.5, 23, 22),
])
def test_truth_table_forward_reverse(side, cmd, expected, duty_pin, low_pin):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    actual = driver.set_motor(side, cmd)
    assert actual == pytest.approx(expected)
    modes = final_modes(backend.calls)
    assert modes[duty_pin] == "PWM"
    assert modes[low_pin] == "L"
    # 先非活动脚 L，再活动脚 PWM
    assert backend.calls[-2] == ("level", low_pin, False)
    pwm_call = backend.calls[-1]
    assert pwm_call[0] == "pwm" and pwm_call[1] == duty_pin
    assert pwm_call[2] == 500.0 and pwm_call[3] == pytest.approx(abs(expected))
    assert_no_both_high(backend.calls)
    assert driver.last_output[side] == pytest.approx(expected)


def test_truth_table_duty_zero_from_coast():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    mark = len(backend.calls)
    actual = driver.set_motor("left", 0.0)
    assert actual == 0.0
    assert backend.calls[mark:] == [
        ("level", 17, False),
        ("level", 18, False),
    ]
    assert final_modes(backend.calls)[17] == "L"
    assert final_modes(backend.calls)[18] == "L"
    assert driver.states["left"] == "coast"


@pytest.mark.parametrize("side,in1,in2", [("left", 17, 18), ("right", 22, 23)])
@pytest.mark.parametrize("cmd,active", [(0.5, "in1"), (-0.5, "in2")])
def test_truth_table_zero_after_drive(side, in1, in2, cmd, active):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor(side, cmd)
    active_pin = in1 if active == "in1" else in2
    mark = len(backend.calls)
    actual = driver.set_motor(side, 0.0)
    assert actual == 0.0
    assert backend.calls[mark:] == [
        ("pwm", active_pin, 500.0, 0.0),
        ("level", in1, False),
        ("level", in2, False),
    ]
    modes = final_modes(backend.calls)
    assert modes[in1] == "L" and modes[in2] == "L"
    assert driver.states[side] == "coast"
    assert driver.last_output[side] == 0.0


def test_direction_switch_forward_to_reverse_no_transient_both_high():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", 0.5)
    assert_no_both_high(backend.calls)
    mark = len(backend.calls)
    actual = driver.set_motor("left", -0.5)
    assert actual == -0.5
    # 先非活动脚（原活动脚 IN1）L，再在新活动脚 IN2 起 PWM
    assert backend.calls[mark:] == [
        ("level", 17, False),
        ("pwm", 18, 500.0, 0.5),
    ]
    assert_no_both_high(backend.calls)
    modes = final_modes(backend.calls)
    assert modes[17] == "L" and modes[18] == "PWM"
    assert driver.states["left"] == "reverse"


def test_direction_switch_reverse_to_forward_no_transient_both_high():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", -0.5)
    mark = len(backend.calls)
    actual = driver.set_motor("left", 0.5)
    assert actual == 0.5
    assert backend.calls[mark:] == [
        ("level", 18, False),
        ("pwm", 17, 500.0, 0.5),
    ]
    assert_no_both_high(backend.calls)


def test_same_direction_update_only_updates_pwm():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", 0.4)
    mark = len(backend.calls)
    driver.set_motor("left", 0.7)
    assert backend.calls[mark:] == [
        ("level", 18, False),
        ("pwm", 17, 500.0, 0.7),
    ]
    assert driver.states["left"] == "forward"


def test_stop_coast_truth_table():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motors(0.5, -0.5)
    mark = len(backend.calls)
    result = driver.stop()
    assert result is None
    assert backend.calls[mark:] == [
        ("pwm", 17, 500.0, 0.0),
        ("level", 17, False),
        ("level", 18, False),
        ("pwm", 23, 500.0, 0.0),
        ("level", 22, False),
        ("level", 23, False),
    ]
    modes = final_modes(backend.calls)
    for gpio in (17, 18, 22, 23):
        assert modes[gpio] == "L"
    assert driver.states == {"left": "coast", "right": "coast"}
    assert driver.last_output == {"left": 0.0, "right": 0.0}


def test_stop_brake_truth_table():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motors(0.5, -0.5)
    mark = len(backend.calls)
    result = driver.stop(brake=True)
    assert result is None
    assert backend.calls[mark:] == [
        ("pwm", 17, 500.0, 0.0),
        ("level", 17, True),
        ("level", 18, True),
        ("pwm", 23, 500.0, 0.0),
        ("level", 22, True),
        ("level", 23, True),
    ]
    modes = final_modes(backend.calls)
    for gpio in (17, 18, 22, 23):
        assert modes[gpio] == "H"
    assert driver.states == {"left": "brake", "right": "brake"}
    assert driver.last_output == {"left": 0.0, "right": 0.0}


def test_stop_from_fresh_state():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    mark = len(backend.calls)
    driver.stop(brake=True)
    assert backend.calls[mark:] == [
        ("level", 17, True), ("level", 18, True),
        ("level", 22, True), ("level", 23, True),
    ]
    mark = len(backend.calls)
    driver.stop()
    assert backend.calls[mark:] == [
        ("level", 17, False), ("level", 18, False),
        ("level", 22, False), ("level", 23, False),
    ]
    assert driver.states == {"left": "coast", "right": "coast"}


def test_brake_to_coast_stop_no_pwm_call():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.stop(brake=True)
    mark = len(backend.calls)
    driver.stop(brake=False)
    assert backend.calls[mark:] == [
        ("level", 17, False), ("level", 18, False),
        ("level", 22, False), ("level", 23, False),
    ]


# ===========================================================================
# 6. At8236Driver：deadband / max_duty / invert
# ===========================================================================
def test_deadband_zeroes_below_threshold_only():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, deadband=0.1)
    assert driver.set_motor("left", 0.09) == 0.0
    assert final_modes(backend.calls)[17] == "L"
    assert final_modes(backend.calls)[18] == "L"
    assert driver.set_motor("left", -0.09) == 0.0
    assert driver.set_motor("left", 0.1) == pytest.approx(0.1)
    assert final_modes(backend.calls)[17] == "PWM"
    assert driver.set_motor("left", -0.1) == pytest.approx(-0.1)
    assert final_modes(backend.calls)[18] == "PWM"
    assert driver.set_motor("left", 0.1000001) == pytest.approx(0.1000001)


def test_deadband_zero_disabled_but_exact_zero_off():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, deadband=0.0)
    driver.set_motor("left", 0.5)
    mark = len(backend.calls)
    assert driver.set_motor("left", 0.0) == 0.0
    assert backend.calls[mark:] == [
        ("pwm", 17, 500.0, 0.0),
        ("level", 17, False),
        ("level", 18, False),
    ]


def test_deadband_checked_before_max_duty_clamp():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, max_duty=0.2, deadband=0.3)
    assert driver.set_motor("left", 0.25) == 0.0  # 0.25 < deadband -> 0（不因 clamp 后 0.2 而驱动）
    assert final_modes(backend.calls)[17] == "L"
    assert driver.set_motor("left", 0.35) == pytest.approx(0.2)
    assert final_modes(backend.calls)[17] == "PWM"
    assert driver.set_motor("left", 0.9) == pytest.approx(0.2)


@pytest.mark.parametrize("cmd,expected", [
    (1.0, 0.85), (-1.0, -0.85), (0.85, 0.85), (-0.85, -0.85),
    (0.86, 0.85), (-0.86, -0.85), (0.5, 0.5),
])
def test_max_duty_clamp(cmd, expected):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, max_duty=0.85)
    actual = driver.set_motor("right", cmd)
    assert actual == pytest.approx(expected)
    sign = 1 if expected > 0 else -1
    pwm_call = backend.calls[-1]
    assert pwm_call[0] == "pwm"
    assert pwm_call[1] == (22 if sign > 0 else 23)
    assert pwm_call[3] == pytest.approx(abs(expected))


def test_max_duty_one_allows_full():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, max_duty=1.0)
    assert driver.set_motor("left", 1.0) == 1.0
    assert backend.calls[-1] == ("pwm", 17, 500.0, 1.0)


def test_invert_flips_physical_direction_and_returned_value():
    backend = DryRunBackend()
    driver = At8236Driver(INV_PINS, backend)
    # 初始化仍为四脚 L（安全态），invert 不影响
    assert backend.calls[:4] == [
        ("level", 17, False), ("level", 18, False),
        ("level", 22, False), ("level", 23, False),
    ]
    actual = driver.set_motor("left", 0.5)
    assert actual == pytest.approx(-0.5)  # + 表示被驱动轮物理正向；invert 后为负
    assert backend.calls[-2:] == [
        ("level", 17, False),
        ("pwm", 18, 500.0, 0.5),
    ]
    modes = final_modes(backend.calls)
    assert modes[17] == "L" and modes[18] == "PWM"
    assert driver.states["left"] == "reverse"

    actual = driver.set_motor("left", -0.5)
    assert actual == pytest.approx(0.5)
    assert backend.calls[-2:] == [
        ("level", 18, False),
        ("pwm", 17, 500.0, 0.5),
    ]
    modes = final_modes(backend.calls)
    assert modes[17] == "PWM" and modes[18] == "L"
    assert driver.states["left"] == "forward"
    assert_no_both_high(backend.calls, INV_PINS)


def test_invert_with_max_duty_and_deadband():
    backend = DryRunBackend()
    driver = At8236Driver(INV_PINS, backend, max_duty=0.85, deadband=0.1)
    assert driver.set_motor("left", 0.05) == 0.0
    assert final_modes(backend.calls)[17] == "L"
    assert final_modes(backend.calls)[18] == "L"
    assert driver.set_motor("left", 0.95) == pytest.approx(-0.85)
    assert backend.calls[-1] == ("pwm", 18, 500.0, 0.85)
    assert driver.set_motor("left", -1.0) == pytest.approx(0.85)
    assert backend.calls[-1] == ("pwm", 17, 500.0, 0.85)


def test_set_motors_invert_both_sides():
    backend = DryRunBackend()
    driver = At8236Driver(INV_PINS, backend)
    actual = driver.set_motors(0.5, -0.5)
    assert actual == (pytest.approx(-0.5), pytest.approx(0.5))
    modes = final_modes(backend.calls)
    assert modes[17] == "L" and modes[18] == "PWM"   # left 逻辑 + -> 物理反转
    assert modes[22] == "PWM" and modes[23] == "L"   # right 逻辑 - -> 物理正转
    assert driver.states == {"left": "reverse", "right": "forward"}
    assert_no_both_high(backend.calls, INV_PINS)


# ===========================================================================
# 7. At8236Driver：set_motors / 输入校验 / 先校验后写
# ===========================================================================
def test_set_motors_basic_and_order():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    mark = len(backend.calls)
    actual = driver.set_motors(0.5, -0.3)
    assert actual == (pytest.approx(0.5), pytest.approx(-0.3))
    assert backend.calls[mark:] == [
        ("level", 18, False),
        ("pwm", 17, 500.0, 0.5),
        ("level", 22, False),
        ("pwm", 23, 500.0, 0.3),
    ]
    modes = final_modes(backend.calls)
    assert modes[17] == "PWM" and modes[18] == "L"
    assert modes[22] == "L" and modes[23] == "PWM"
    assert_no_both_high(backend.calls)


def test_set_motors_applies_deadband_and_clamp_both():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, max_duty=0.8, deadband=0.1)
    actual = driver.set_motors(0.05, -1.0)
    assert actual == (0.0, pytest.approx(-0.8))
    assert final_modes(backend.calls)[17] == "L"
    assert final_modes(backend.calls)[23] == "PWM"
    assert driver.last_output["left"] == 0.0
    assert driver.last_output["right"] == pytest.approx(-0.8)


@pytest.mark.parametrize("side", ["middle", "LEFT", "Left", "", "both", None, 0, True])
def test_set_motor_invalid_side_no_writes(side):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    before = backend.calls
    with pytest.raises(At8236ConfigError):
        driver.set_motor(side, 0.5)
    assert backend.calls == before


@pytest.mark.parametrize("duty", [
    1.01, -1.01, 2.0, -2.0, math.nan, math.inf, -math.inf,
    True, False, "0.5", None,
])
def test_set_motor_invalid_duty_no_writes(duty):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    before = backend.calls
    with pytest.raises(At8236ConfigError):
        driver.set_motor("left", duty)
    assert backend.calls == before


@pytest.mark.parametrize("left,right", [
    (0.5, 1.5), (1.5, 0.5), (0.5, -1.01), (-1.01, 0.5),
    (0.5, math.nan), (math.nan, 0.5), (math.inf, 0.5),
    (True, 0.5), (0.5, False), ("0.5", 0.5), (0.5, None),
    (None, 0.5), (0.5, "x"),
])
def test_set_motors_validates_all_before_any_write(left, right):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motors(0.2, 0.3)
    before = backend.calls
    with pytest.raises(At8236ConfigError):
        driver.set_motors(left, right)
    assert backend.calls == before
    assert driver.last_output == {"left": 0.2, "right": 0.3}


def test_set_motors_boundaries_valid():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend, max_duty=1.0)
    assert driver.set_motors(1.0, -1.0) == (1.0, -1.0)
    assert driver.set_motors(-0.0, 0.0) == (0.0, 0.0)
    modes = final_modes(backend.calls)
    assert modes[17] == "L" and modes[18] == "L"
    assert modes[22] == "L" and modes[23] == "L"


# ===========================================================================
# 8. At8236Driver：stop / 失败处理 / close / 诊断
# ===========================================================================
@pytest.mark.parametrize("brake", [1, 0, "yes", "false", None, []])
def test_stop_invalid_brake_no_writes(brake):
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", 0.5)
    before = backend.calls
    with pytest.raises(At8236ConfigError):
        driver.stop(brake=brake)
    assert backend.calls == before


def test_stop_brake_is_keyword_only():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    with pytest.raises(TypeError):
        driver.stop(True)  # type: ignore[misc]


def test_stop_continues_remaining_pins_on_write_failure():
    backend = FakeBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motors(0.5, -0.5)
    backend.fail[("set_level", 18)] = OSError("left in2 fail")
    with pytest.raises(OSError, match="left in2 fail"):
        driver.stop(brake=True)
    # 仍尝试写其余脚；活动 PWM 先归零
    tail = backend.calls[-6:]
    assert tail == [
        ("pwm", 17, 500.0, 0.0),
        ("level", 17, True),
        ("level", 18, True),
        ("pwm", 23, 500.0, 0.0),
        ("level", 22, True),
        ("level", 23, True),
    ]
    # 18 的写失败（保持 init 时的 L），其余脚均已置 H
    assert backend.levels[17] is True
    assert backend.levels[18] is False
    assert backend.levels[22] is True and backend.levels[23] is True
    assert all(duty == 0.0 for _f, duty in backend.pwms.values())
    assert driver.states == {"left": "brake", "right": "brake"}
    assert driver.last_output == {"left": 0.0, "right": 0.0}


def test_stop_continues_levels_when_pwm_zero_fails():
    backend = FakeBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", 0.5)
    backend.fail[("set_pwm", 17)] = OSError("pwm fail")
    with pytest.raises(OSError, match="pwm fail"):
        driver.stop(brake=True)
    assert ("pwm", 17, 500.0, 0.0) in backend.calls
    assert backend.levels[17] is True and backend.levels[18] is True
    assert backend.levels[22] is True and backend.levels[23] is True
    assert driver.states == {"left": "brake", "right": "brake"}


def test_close_stops_coasts_closes_and_is_idempotent():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motors(0.5, -0.5)
    mark = len(backend.calls)
    assert driver.close() is None
    assert driver.closed is True and backend.closed is True
    assert backend.calls[mark:] == [
        ("pwm", 17, 500.0, 0.0),
        ("level", 17, False),
        ("level", 18, False),
        ("pwm", 23, 500.0, 0.0),
        ("level", 22, False),
        ("level", 23, False),
    ]
    assert driver.last_output == {"left": 0.0, "right": 0.0}
    assert driver.states == {"left": "coast", "right": "coast"}
    snapshot = backend.calls
    driver.close()  # 幂等
    assert backend.calls == snapshot
    # close 后所有写操作 RuntimeError 且不产生调用
    for op in (
        lambda: driver.set_motor("left", 0.5),
        lambda: driver.set_motors(0.5, 0.5),
        lambda: driver.stop(),
        lambda: driver.stop(brake=True),
    ):
        with pytest.raises(RuntimeError):
            op()
    assert backend.calls == snapshot


def test_close_fresh_driver_coasts_then_closes():
    backend = DryRunBackend()
    driver = At8236Driver(PINS, backend)
    mark = len(backend.calls)
    driver.close()
    assert backend.calls[mark:] == [
        ("level", 17, False), ("level", 18, False),
        ("level", 22, False), ("level", 23, False),
    ]
    assert backend.closed is True and driver.closed is True


def test_close_still_closes_backend_when_stop_write_fails():
    backend = FakeBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", 0.5)
    backend.fail[("set_level", 17)] = OSError("stop fail")
    driver.close()  # 不抛异常；backend 必须被关闭
    assert driver.closed is True
    assert backend.closed is True and backend.close_calls == 1
    assert ("level", 18, False) in backend.calls
    driver.close()
    assert backend.close_calls == 1


def test_stats_and_last_output_copies():
    backend = FakeBackend()
    driver = At8236Driver(PINS, backend)
    driver.set_motor("left", 0.5)
    driver.set_motors(0.2, -0.3)
    driver.set_motor("right", 0.0)
    driver.stop(brake=True)
    stats = driver.stats()
    assert stats["set_motor"] == 2
    assert stats["set_motors"] == 1
    assert stats["stop"] == 1
    assert stats["brake_stops"] == 1 and stats["coast_stops"] == 0
    assert stats["closed"] is False
    assert stats["last_output"] == {"left": 0.0, "right": 0.0}
    assert stats["states"] == {"left": "brake", "right": "brake"}
    # 返回值/诊断均为副本，不污染内部状态
    snapshot = driver.last_output
    snapshot["left"] = 9.9
    assert driver.last_output["left"] == 0.0
    stats["last_output"]["left"] = 9.9
    assert driver.last_output["left"] == 0.0
    driver.close()
    stats2 = driver.stats()
    assert stats2["closed"] is True and stats2["close"] == 1
    assert stats2["coast_stops"] == 1  # close 先 coast 停车


def test_driver_readonly_properties():
    driver = At8236Driver(PINS, DryRunBackend())
    for name in ("pins", "backend", "pwm_frequency_hz", "max_duty",
                 "deadband", "closed", "last_output", "states"):
        with pytest.raises(AttributeError):
            setattr(driver, name, None)


# ===========================================================================
# 9. At8236Driver + LgpioBackend 集成（假 lgpio）
# ===========================================================================
def test_driver_with_lgpio_backend_end_to_end(monkeypatch):
    fake = FakeLgpio(handle=7)
    monkeypatch.setitem(sys.modules, "lgpio", fake)
    backend = LgpioBackend(gpiochip=0)
    driver = At8236Driver(PINS, backend, pwm_frequency_hz=400.0,
                          max_duty=0.8, deadband=0.05)
    # 构造 driver 时安全态触发 open + claim 四脚 + 写 L
    assert fake.events[:9] == [
        ("open", 0),
        ("claim", 7, 17, 0, 0),
        ("write", 7, 17, 0),
        ("claim", 7, 18, 0, 0),
        ("write", 7, 18, 0),
        ("claim", 7, 22, 0, 0),
        ("write", 7, 22, 0),
        ("claim", 7, 23, 0, 0),
        ("write", 7, 23, 0),
    ]
    assert backend.claimed_gpios == frozenset({17, 18, 22, 23})
    assert backend.pwm_gpios == frozenset()

    # 真值表：左正转 0.5 -> IN1 PWM 40%；右反转 -0.5 -> IN2 PWM 40%
    actual = driver.set_motors(0.5, -0.5)
    assert actual == (pytest.approx(0.5), pytest.approx(-0.5))
    assert ("tx_pwm", 7, 17, 400.0, 50.0) in fake.events
    assert ("tx_pwm", 7, 23, 400.0, 50.0) in fake.events
    assert ("write", 7, 18, 0) in fake.events
    assert ("write", 7, 22, 0) in fake.events

    # 方向切换：左正转 -> 反转；原活动脚 17 先 tx_pwm(0,0) 停 PWM 再写低，然后 18 起 PWM
    mark = len(fake.events)
    actual = driver.set_motor("left", -0.5)
    assert actual == pytest.approx(-0.5)
    assert fake.events[mark:] == [
        ("tx_pwm", 7, 17, 0, 0),
        ("write", 7, 17, 0),
        ("tx_pwm", 7, 18, 400.0, 50.0),
    ]
    # 全事件回放：无两端同时驱动瞬态
    calls = lgpio_events_as_calls(fake.events)
    assert_no_both_high(calls)
    modes = final_modes(calls)
    assert modes[17] == "L" and modes[18] == "PWM"
    assert modes[22] == "L" and modes[23] == "PWM"

    # deadband + max_duty 在真实后端路径生效
    assert driver.set_motor("left", 0.01) == 0.0
    assert fake.events[-3:] == [
        ("tx_pwm", 7, 18, 0, 0),
        ("write", 7, 17, 0),
        ("write", 7, 18, 0),
    ]
    assert driver.set_motor("left", 1.0) == pytest.approx(0.8)
    assert fake.events[-1] == ("tx_pwm", 7, 17, 400.0, 80.0)

    # close：先 coast（停 17、23 与写 L），再 free 四脚并关闭 handle
    driver.close()
    assert driver.closed is True and backend.closed is True
    assert fake.events[-11:] == [
        ("tx_pwm", 7, 17, 0, 0),
        ("write", 7, 17, 0),
        ("write", 7, 18, 0),
        ("tx_pwm", 7, 23, 0, 0),
        ("write", 7, 22, 0),
        ("write", 7, 23, 0),
        ("free", 7, 17),
        ("free", 7, 18),
        ("free", 7, 22),
        ("free", 7, 23),
        ("close", 7),
    ]
    assert backend.claimed_gpios == frozenset()
    assert backend.pwm_gpios == frozenset()
    # 再 close 幂等且无新事件
    count = len(fake.events)
    driver.close()
    assert len(fake.events) == count


def test_driver_with_lgpio_backend_missing_lgpio_fails_at_init(monkeypatch):
    # autouse 已屏蔽真实 lgpio
    backend = LgpioBackend()
    with pytest.raises(RuntimeError, match="lgpio"):
        At8236Driver(PINS, backend)
    assert backend.opened is False
    assert backend.claimed_gpios == frozenset()
    assert backend.closed is False
