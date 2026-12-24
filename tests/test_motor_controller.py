"""Tests for pi.drive.controller.MotorController.

Deterministic: fake monotonic clock + fake driver recording calls (method, args
and clock timestamp); no sleeping, no hardware.

Reference geometry for expected duties:
  track_width = 0.16 m (half 0.08), max_wheel_speed = 0.8 m/s
  -> duty(v, omega) = ((v - omega*0.08)/0.8, (v + omega*0.08)/0.8)
Default test config: timeout 0.5 s, max_linear 0.3 m/s, max_angular 1.0 rad/s,
ramp 0 -> effective limits linear 0.3, angular 1.0 (min with geometry 0.5/2.0).
"""
from __future__ import annotations

import math
import time

import pytest

from pi.drive.controller import ControllerConfig, MotorController
from pi.drive.diff_drive import DriveGeometry

HALF_TRACK = 0.08
MAX_WHEEL = 0.8


def duty(linear: float, angular: float) -> tuple[float, float]:
    return (
        (linear - angular * HALF_TRACK) / MAX_WHEEL,
        (linear + angular * HALF_TRACK) / MAX_WHEEL,
    )


class FakeClock:
    """Deterministic injected clock; tests set ``t`` explicitly (may go backwards)."""

    def __init__(self, t: float = 0.0) -> None:
        self.t = float(t)

    def __call__(self) -> float:
        return self.t

    def set(self, t: float) -> float:
        self.t = float(t)
        return self.t


class FakeDriver:
    """Records (clock_time, method, *args) for every hardware call."""

    def __init__(self, clock, actual_fn=None) -> None:
        self.clock = clock
        self.actual_fn = actual_fn
        self.events: list[tuple] = []
        self.closed = False

    @property
    def calls(self) -> list[tuple]:
        return [(event[1], *event[2:]) for event in self.events]

    def set_motors(self, left, right):
        self.events.append((float(self.clock()), "set_motors", left, right))
        if self.actual_fn is not None:
            return self.actual_fn(left, right)
        return (left, right)

    def stop(self, brake: bool = False):
        self.events.append((float(self.clock()), "stop", brake))
        return None

    def close(self):
        self.events.append((float(self.clock()), "close"))
        self.closed = True
        return None


class FailingCloseDriver(FakeDriver):
    def close(self):
        self.events.append((float(self.clock()), "close"))
        raise OSError("close boom")


def make_geometry(**overrides) -> DriveGeometry:
    params = dict(
        wheel_radius_m=0.032,
        track_width_m=0.16,
        max_wheel_speed_mps=MAX_WHEEL,
        max_linear_mps=0.5,
        max_angular_rps=2.0,
    )
    params.update(overrides)
    return DriveGeometry(**params)


def make_config(**overrides) -> ControllerConfig:
    params = dict(
        timeout_s=0.5,
        max_linear_mps=0.3,
        max_angular_rps=1.0,
        ramp_s=0.0,
    )
    params.update(overrides)
    return ControllerConfig(**params)


def build(geometry=None, config=None, start=0.0, actual_fn=None, driver_cls=FakeDriver):
    geometry = make_geometry() if geometry is None else geometry
    config = make_config() if config is None else config
    clock = FakeClock(start)
    driver = driver_cls(clock, actual_fn=actual_fn)
    controller = MotorController(driver, geometry, config, clock=clock)
    return controller, driver, clock


def apply_at(controller, clock, linear, angular, t):
    clock.set(t)
    return controller.apply_command(linear, angular, now=t)


def tick_at(controller, clock, t):
    clock.set(t)
    return controller.tick(now=t)


def assert_event(event, t, method, *args):
    """Compare one recorded driver event, matching float args approximately."""
    assert len(event) == 2 + len(args), event
    assert event[1] == method, (event, method)
    assert event[0] == pytest.approx(t), event
    assert event[2:] == pytest.approx(tuple(args)), event


def assert_events(driver, expected):
    """Compare the full driver event list with approximate float matching."""
    assert len(driver.events) == len(expected), (driver.events, expected)
    for event, want in zip(driver.events, expected):
        assert_event(event, *want)


# --------------------------------------------------------------------------
# ControllerConfig validation
# --------------------------------------------------------------------------
def test_config_defaults_and_int_coercion():
    cfg = ControllerConfig()
    assert cfg.timeout_s == 0.6
    assert cfg.max_linear_mps == 0.35
    assert cfg.max_angular_rps == 1.2
    assert cfg.ramp_s == 0.0
    ci = ControllerConfig(timeout_s=0, max_linear_mps=1, max_angular_rps=2, ramp_s=0)
    assert isinstance(ci.timeout_s, float)
    assert isinstance(ci.max_linear_mps, float)
    assert ci.timeout_s == 0.0 and ci.ramp_s == 0.0
    with pytest.raises(Exception):
        cfg.timeout_s = 1.0  # type: ignore[misc]


@pytest.mark.parametrize(
    "field,bad",
    [
        ("timeout_s", -0.001),
        ("timeout_s", float("nan")),
        ("timeout_s", float("inf")),
        ("timeout_s", True),
        ("timeout_s", "0.6"),
        ("timeout_s", None),
        ("max_linear_mps", 0.0),
        ("max_linear_mps", -0.1),
        ("max_linear_mps", float("nan")),
        ("max_linear_mps", float("inf")),
        ("max_linear_mps", True),
        ("max_angular_rps", 0.0),
        ("max_angular_rps", -1.0),
        ("max_angular_rps", float("nan")),
        ("max_angular_rps", float("inf")),
        ("max_angular_rps", True),
        ("ramp_s", -0.01),
        ("ramp_s", float("nan")),
        ("ramp_s", float("inf")),
        ("ramp_s", True),
        ("ramp_s", "1.0"),
    ],
)
def test_config_rejects_invalid_values(field, bad):
    with pytest.raises(ValueError):
        ControllerConfig(**{field: bad})


def test_config_accepts_boundaries():
    assert ControllerConfig(timeout_s=0.0).timeout_s == 0.0
    assert ControllerConfig(ramp_s=0.0).ramp_s == 0.0
    assert ControllerConfig(timeout_s=0.0, ramp_s=5.0).ramp_s == 5.0


def test_default_clock_is_time_monotonic():
    clock = FakeClock()
    driver = FakeDriver(clock)
    controller = MotorController(driver, make_geometry(), make_config())
    assert controller.clock is time.monotonic


# --------------------------------------------------------------------------
# apply_command: validation, clamping, no hardware writes
# --------------------------------------------------------------------------
def test_apply_does_not_write_and_returns_clamped_target():
    controller, driver, clock = build()
    result = apply_at(controller, clock, 0.3, 0.0, 0.0)
    assert result == (0.3, 0.0)
    assert isinstance(result[0], float) and isinstance(result[1], float)
    assert driver.events == []  # apply never writes hardware
    assert controller.target_linear == 0.3
    assert controller.target_angular == 0.0
    assert controller.current_linear == 0.0
    assert controller.current_angular == 0.0
    stats = controller.stats()
    assert stats["target_linear_mps"] == 0.3
    assert stats["target_angular_rps"] == 0.0
    assert stats["current_linear_mps"] == 0.0
    assert stats["current_angular_rps"] == 0.0
    assert stats["left_duty"] == 0.0
    assert stats["right_duty"] == 0.0
    assert stats["last_cmd_age_s"] == 0.0
    assert stats["watchdog_stops"] == 0
    assert stats["closed"] is False


def test_apply_clamps_to_effective_limits():
    controller, driver, clock = build()
    assert apply_at(controller, clock, 9.0, -9.0, 1.0) == (0.3, -1.0)
    assert driver.events == []
    # Zero is accepted (non-bool ints/floats).
    assert apply_at(controller, clock, 0, 0, 1.1) == (0.0, 0.0)


def test_effective_limits_are_min_of_config_and_geometry():
    # Config tighter than geometry (default config 0.3/1.0 vs geometry 0.5/2.0).
    controller, _driver, clock = build()
    assert controller.linear_limit == 0.3
    assert controller.angular_limit == 1.0
    assert apply_at(controller, clock, 9.0, 9.0, 0.0) == (0.3, 1.0)

    # Geometry tighter than config.
    geom = make_geometry(max_linear_mps=0.4, max_angular_rps=0.9)
    cfg = make_config(max_linear_mps=0.9, max_angular_rps=5.0)
    controller, _driver, clock = build(geometry=geom, config=cfg)
    assert controller.linear_limit == 0.4
    assert controller.angular_limit == 0.9
    assert apply_at(controller, clock, 9.0, 9.0, 0.0) == (0.4, 0.9)
    tick_at(controller, clock, 0.0)
    assert controller.stats()["left_duty"] == pytest.approx(duty(0.4, 0.9)[0])
    assert controller.stats()["right_duty"] == pytest.approx(duty(0.4, 0.9)[1])


@pytest.mark.parametrize(
    "bad",
    [float("nan"), float("inf"), float("-inf"), True, False, "0.1", None],
)
@pytest.mark.parametrize("which", ["linear", "angular"])
def test_apply_rejects_non_finite_and_non_numeric_without_state_change(which, bad):
    controller, driver, clock = build()
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    clock.set(0.2)
    args = (bad, 0.0) if which == "linear" else (0.0, bad)
    with pytest.raises(ValueError):
        controller.apply_command(*args, now=0.2)
    # Nothing was written or changed; the previous target/timestamp survives.
    assert driver.events == []
    assert controller.target_linear == 0.3
    assert controller.target_angular == 0.0
    assert controller.last_cmd_time == 0.0
    assert controller.current_linear == 0.0
    # The old command still executes and the watchdog still runs on its clock.
    assert tick_at(controller, clock, 0.4) == pytest.approx(duty(0.3, 0.0))
    assert controller.watchdog_stops == 0
    assert tick_at(controller, clock, 0.6) == (0.0, 0.0)
    assert controller.watchdog_stops == 1


def test_apply_and_tick_reject_non_finite_now():
    controller, driver, clock = build()
    with pytest.raises(ValueError):
        controller.apply_command(0.3, 0.0, now=float("nan"))
    assert controller.last_cmd_time is None
    with pytest.raises(ValueError):
        controller.tick(now=float("inf"))
    assert driver.events == []

    apply_at(controller, clock, 0.3, 0.0, 0.0)
    with pytest.raises(ValueError):
        controller.apply_command(0.1, 0.1, now=float("nan"))
    with pytest.raises(ValueError):
        controller.apply_command(0.1, 0.1, now=True)
    assert controller.target_linear == 0.3
    assert controller.last_cmd_time == 0.0
    with pytest.raises(ValueError):
        controller.tick(now=float("inf"))
    with pytest.raises(ValueError):
        controller.tick(now=float("nan"))
    assert driver.events == []
    assert controller.stats()["target_linear_mps"] == 0.3


# --------------------------------------------------------------------------
# tick: idle behavior
# --------------------------------------------------------------------------
def test_tick_before_first_command_writes_zero_once_then_stays_silent():
    controller, driver, clock = build()
    assert tick_at(controller, clock, 0.0) == (0.0, 0.0)
    assert driver.events == [(0.0, "set_motors", 0.0, 0.0)]
    assert tick_at(controller, clock, 0.1) == (0.0, 0.0)
    assert tick_at(controller, clock, 5.0) == (0.0, 0.0)
    assert driver.events == [(0.0, "set_motors", 0.0, 0.0)]
    stats = controller.stats()
    assert stats["last_cmd_age_s"] is None
    assert stats["watchdog_stops"] == 0
    assert stats["target_linear_mps"] == 0.0
    assert stats["left_duty"] == 0.0
    assert stats["right_duty"] == 0.0


def test_explicit_zero_command_stays_active_and_writes_each_tick():
    controller, driver, clock = build()
    apply_at(controller, clock, 0.0, 0.0, 0.0)
    assert tick_at(controller, clock, 0.0) == (0.0, 0.0)
    assert tick_at(controller, clock, 0.1) == (0.0, 0.0)
    assert driver.calls == [("set_motors", 0.0, 0.0), ("set_motors", 0.0, 0.0)]
    # Still a live command -> watchdog eventually fires.
    assert tick_at(controller, clock, 0.6) == (0.0, 0.0)
    assert controller.watchdog_stops == 1
    assert driver.calls[-1] == ("stop", False)


# --------------------------------------------------------------------------
# tick: mixing and driver writes
# --------------------------------------------------------------------------
def test_tick_writes_straight_and_turn_duties():
    controller, driver, clock = build()
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    assert tick_at(controller, clock, 0.0) == pytest.approx(duty(0.3, 0.0))
    assert_events(driver, [(0.0, "set_motors", 0.375, 0.375)])

    apply_at(controller, clock, 0.2, 0.5, 0.1)
    assert tick_at(controller, clock, 0.1) == pytest.approx(duty(0.2, 0.5))
    assert tick_at(controller, clock, 0.1) == pytest.approx((0.2, 0.3))
    assert_event(driver.events[-1], 0.1, "set_motors", 0.2, 0.3)

    # Pure CCW left turn: negative left duty, positive right duty.
    apply_at(controller, clock, 0.0, 1.0, 0.2)
    left, right = tick_at(controller, clock, 0.2)
    assert (left, right) == pytest.approx((-0.1, 0.1))
    assert left < right
    assert_event(driver.events[-1], 0.2, "set_motors", -0.1, 0.1)


def test_controller_does_not_apply_deadband_or_max_duty():
    geom = make_geometry(max_duty=0.3, deadband=0.2)
    controller, driver, clock = build(geometry=geom)
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    left, right = tick_at(controller, clock, 0.0)
    # Mixing is raw; driver/backend owns max_duty and deadband.
    assert (left, right) == pytest.approx((0.375, 0.375))
    assert_events(driver, [(0.0, "set_motors", left, right)])


def test_tick_returns_and_records_driver_actual_outputs():
    controller, driver, clock = build(actual_fn=lambda l, r: (l * 0.9, r * 0.9))
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    left, right = tick_at(controller, clock, 0.0)
    assert_events(driver, [(0.0, "set_motors", 0.375, 0.375)])
    assert (left, right) == pytest.approx((0.3375, 0.3375))
    stats = controller.stats()
    assert stats["left_duty"] == pytest.approx(0.3375)
    assert stats["right_duty"] == pytest.approx(0.3375)
    assert controller.last_outputs == pytest.approx((0.3375, 0.3375))


@pytest.mark.parametrize(
    "actual_fn",
    [
        lambda l, r: None,
        lambda l, r: "not-a-tuple",
        lambda l, r: (float("nan"), 0.0),
        lambda l, r: (1.0,),
    ],
)
def test_tick_falls_back_to_mixed_duties_when_driver_returns_nothing_useful(actual_fn):
    controller, _driver, clock = build(actual_fn=actual_fn)
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    left, right = tick_at(controller, clock, 0.0)
    assert (left, right) == pytest.approx((0.375, 0.375))
    assert controller.last_outputs == pytest.approx((0.375, 0.375))


# --------------------------------------------------------------------------
# tick: ramp
# --------------------------------------------------------------------------
def ramp_config():
    return make_config(timeout_s=100.0, max_linear_mps=0.3, max_angular_rps=1.0,
                       ramp_s=1.0)


def test_ramp_first_tick_snaps_then_moves_linearly():
    controller, driver, clock = build(config=ramp_config())
    apply_at(controller, clock, 0.3, 1.0, 0.0)
    # First tick of the active segment snaps straight to target.
    assert tick_at(controller, clock, 0.0) == pytest.approx(duty(0.3, 1.0))
    assert tick_at(controller, clock, 0.0) == pytest.approx((0.275, 0.475))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.3)
    assert controller.stats()["current_angular_rps"] == pytest.approx(1.0)

    # New target 0 at t=0.1: dt=0.1 -> linear step 0.1/1.0*0.3=0.03,
    # angular step 0.1/1.0*1.0=0.1 -> current (0.27, 0.9).
    apply_at(controller, clock, 0.0, 0.0, 0.1)
    assert tick_at(controller, clock, 0.1) == pytest.approx(duty(0.27, 0.9))
    assert tick_at(controller, clock, 0.1) == pytest.approx((0.2475, 0.4275))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.27)
    assert controller.stats()["current_angular_rps"] == pytest.approx(0.9)

    # dt=0.05 -> steps 0.015 / 0.05 -> current (0.255, 0.85).
    assert tick_at(controller, clock, 0.15) == pytest.approx(duty(0.255, 0.85))
    assert tick_at(controller, clock, 0.15) == pytest.approx((0.23375, 0.40375))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.255)
    assert controller.stats()["current_angular_rps"] == pytest.approx(0.85)

    # Same timestamp again: dt=0 -> ramp holds, still writes the same duties.
    assert tick_at(controller, clock, 0.15) == pytest.approx((0.23375, 0.40375))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.255)

    # dt=0.35 -> steps 0.105 / 0.35 -> current (0.15, 0.5).
    assert tick_at(controller, clock, 0.5) == pytest.approx(duty(0.15, 0.5))
    assert tick_at(controller, clock, 0.5) == pytest.approx((0.1375, 0.2375))

    # Huge dt: no overshoot, lands exactly on target (0, 0).
    assert tick_at(controller, clock, 2.0) == (0.0, 0.0)
    stats = controller.stats()
    assert stats["current_linear_mps"] == 0.0
    assert stats["current_angular_rps"] == 0.0
    assert stats["target_linear_mps"] == 0.0
    assert stats["target_angular_rps"] == 0.0
    assert tick_at(controller, clock, 2.1) == (0.0, 0.0)
    assert stats["watchdog_stops"] == 0
    # Every active tick wrote the driver.
    assert all(event[1] == "set_motors" for event in driver.events)
    assert len(driver.events) == 11


def test_ramp_negative_direction_and_no_overshoot():
    controller, _driver, clock = build(config=ramp_config())
    apply_at(controller, clock, -0.3, -1.0, 0.0)
    assert tick_at(controller, clock, 0.0) == pytest.approx(duty(-0.3, -1.0))
    assert tick_at(controller, clock, 0.0) == pytest.approx((-0.275, -0.475))

    # Flip target to positive; ramp moves monotonically toward it.
    apply_at(controller, clock, 0.1, 0.2, 0.05)
    assert tick_at(controller, clock, 0.05) == pytest.approx(duty(-0.285, -0.95))
    assert tick_at(controller, clock, 0.05) == pytest.approx((-0.26125, -0.45125))

    apply_at(controller, clock, 0.3, 1.0, 0.1)
    # last_tick_time is 0.05 (the 0.1 apply alone does not advance it), so at
    # t=0.5 dt=0.45 -> steps 0.135 / 0.45 -> current (-0.15, -0.5).
    assert tick_at(controller, clock, 0.5) == pytest.approx(duty(-0.15, -0.5))
    assert tick_at(controller, clock, 0.5) == pytest.approx((-0.1375, -0.2375))

    # Large dt: snaps to target, never beyond.
    assert tick_at(controller, clock, 10.0) == pytest.approx(duty(0.3, 1.0))
    assert tick_at(controller, clock, 10.0) == pytest.approx((0.275, 0.475))
    stats = controller.stats()
    assert stats["current_linear_mps"] == pytest.approx(0.3)
    assert stats["current_angular_rps"] == pytest.approx(1.0)
    assert stats["watchdog_stops"] == 0


def test_ramp_disabled_snaps_on_target_change():
    controller, _driver, clock = build(config=make_config(ramp_s=0.0, timeout_s=100.0))
    apply_at(controller, clock, 0.3, 1.0, 0.0)
    assert tick_at(controller, clock, 0.0) == pytest.approx((0.275, 0.475))
    apply_at(controller, clock, -0.3, -1.0, 0.001)
    assert tick_at(controller, clock, 0.001) == pytest.approx((-0.275, -0.475))


# --------------------------------------------------------------------------
# Watchdog
# --------------------------------------------------------------------------
def test_watchdog_timeout_stops_once_and_latches():
    controller, driver, clock = build()  # timeout 0.5, ramp 0
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    assert driver.events == []
    assert tick_at(controller, clock, 0.0) == pytest.approx((0.375, 0.375))
    assert tick_at(controller, clock, 0.4) == pytest.approx((0.375, 0.375))
    assert_events(driver, [
        (0.0, "set_motors", 0.375, 0.375),
        (0.4, "set_motors", 0.375, 0.375),
    ])

    # First stale tick: coast stop once, zero state, count once.
    assert tick_at(controller, clock, 0.6) == (0.0, 0.0)
    assert_event(driver.events[-1], 0.6, "stop", False)
    assert_events(driver, [
        (0.0, "set_motors", 0.375, 0.375),
        (0.4, "set_motors", 0.375, 0.375),
        (0.6, "stop", False),
    ])
    stats = controller.stats()
    assert stats["target_linear_mps"] == 0.0
    assert stats["target_angular_rps"] == 0.0
    assert stats["current_linear_mps"] == 0.0
    assert stats["current_angular_rps"] == 0.0
    assert stats["left_duty"] == 0.0
    assert stats["right_duty"] == 0.0
    assert stats["last_cmd_age_s"] is None
    assert stats["watchdog_stops"] == 1
    assert stats["closed"] is False
    assert controller.last_cmd_time is None

    # Consecutive ticks stay in the safe state: no writes, no re-counting.
    for t in (0.7, 1.0, 5.0, 100.0):
        assert tick_at(controller, clock, t) == (0.0, 0.0)
        assert controller.watchdog_stops == 1
    assert len(driver.events) == 3
    assert sum(1 for call in driver.calls if call[0] == "stop") == 1
    assert stats["watchdog_stops"] == 1


def test_watchdog_boundary_is_strictly_greater_than_timeout():
    controller, driver, clock = build()  # timeout 0.5
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    assert tick_at(controller, clock, 0.0) == pytest.approx((0.375, 0.375))
    # Exactly timeout_s: not stale yet, still writes normal duties.
    assert tick_at(controller, clock, 0.5) == pytest.approx((0.375, 0.375))
    assert controller.watchdog_stops == 0
    assert_event(driver.events[-1], 0.5, "set_motors", 0.375, 0.375)
    # Infinitesimally beyond: watchdog trips.
    assert tick_at(controller, clock, 0.5 + 1e-9) == (0.0, 0.0)
    assert controller.watchdog_stops == 1
    assert driver.events[-1][1:] == ("stop", False)


def test_watchdog_reactivates_after_new_command():
    controller, driver, clock = build()  # timeout 0.5
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    tick_at(controller, clock, 0.0)
    assert tick_at(controller, clock, 0.6) == (0.0, 0.0)
    assert controller.watchdog_stops == 1
    events_after_stop = len(driver.events)
    tick_at(controller, clock, 0.7)
    assert len(driver.events) == events_after_stop  # idle: no writes

    # New command reactivates; first tick of the new segment writes duties.
    assert apply_at(controller, clock, 0.2, 0.0, 1.0) == (0.2, 0.0)
    assert tick_at(controller, clock, 1.0) == pytest.approx((0.25, 0.25))
    assert_event(driver.events[-1], 1.0, "set_motors", 0.25, 0.25)
    assert controller.watchdog_stops == 1
    assert controller.stats()["last_cmd_age_s"] == 0.0
    assert tick_at(controller, clock, 1.4) == pytest.approx((0.25, 0.25))

    # Second stale gap trips the watchdog again (one more stop, one more count).
    assert tick_at(controller, clock, 1.6) == (0.0, 0.0)
    assert controller.watchdog_stops == 2
    assert_event(driver.events[-1], 1.6, "stop", False)
    assert sum(1 for call in driver.calls if call[0] == "stop") == 2


def test_timeout_zero_disables_watchdog():
    controller, driver, clock = build(config=make_config(timeout_s=0.0))
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    assert tick_at(controller, clock, 0.0) == pytest.approx((0.375, 0.375))
    assert tick_at(controller, clock, 100.0) == pytest.approx((0.375, 0.375))
    assert tick_at(controller, clock, 1_000_000.0) == pytest.approx((0.375, 0.375))
    assert controller.watchdog_stops == 0
    assert all(event[1] == "set_motors" for event in driver.events)
    assert len(driver.events) == 3
    assert controller.last_cmd_time == 0.0
    stats = controller.stats()
    assert stats["last_cmd_age_s"] == pytest.approx(1_000_000.0)
    assert stats["target_linear_mps"] == 0.3


def test_clock_rollback_does_not_trip_watchdog_and_holds_ramp():
    config = make_config(timeout_s=0.5, ramp_s=1.0)
    controller, driver, clock = build(config=config)
    apply_at(controller, clock, 0.3, 0.0, 10.0)
    assert tick_at(controller, clock, 10.0) == pytest.approx((0.375, 0.375))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.3)

    # Target 0 at t=10.0; then the clock jumps backwards.
    apply_at(controller, clock, 0.0, 0.0, 10.0)
    assert tick_at(controller, clock, 9.0) == pytest.approx((0.375, 0.375))
    assert tick_at(controller, clock, 9.5) == pytest.approx((0.375, 0.375))
    assert controller.watchdog_stops == 0
    assert all(call[0] == "set_motors" for call in driver.calls)
    # dt<0 is treated as 0: current does not move, last_tick_time not moved back.
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.3)
    assert controller.last_tick_time == 10.0

    # Clock catches up past the reference: ramp resumes with real dt.
    assert tick_at(controller, clock, 10.05) == pytest.approx((0.35625, 0.35625))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.285)
    assert tick_at(controller, clock, 10.2) == pytest.approx((0.3, 0.3))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.24)
    assert controller.watchdog_stops == 0

    # Eventually the original command is genuinely stale -> watchdog.
    assert tick_at(controller, clock, 10.6) == (0.0, 0.0)
    assert controller.watchdog_stops == 1
    assert_event(driver.events[-1], 10.6, "stop", False)


def test_apply_during_clock_rollback_does_not_move_reference_backwards():
    controller, _driver, clock = build(config=make_config(timeout_s=0.5, ramp_s=0.0))
    apply_at(controller, clock, 0.3, 0.0, 10.0)
    tick_at(controller, clock, 10.0)
    # Rolled-back command timestamp: watchdog reference stays at 10.0.
    apply_at(controller, clock, 0.1, 0.0, 9.0)
    assert controller.last_cmd_time == 10.0
    clock.set(9.5)
    assert controller.stats()["last_cmd_age_s"] == 0.0  # negative age clamps to 0
    assert controller.tick(now=9.5) == pytest.approx(duty(0.1, 0.0))
    assert controller.watchdog_stops == 0
    assert controller.tick(now=10.6) == (0.0, 0.0)
    assert controller.watchdog_stops == 1


def test_ramp_gets_no_dt_credit_when_now_is_behind_last_command():
    controller, _driver, clock = build(
        config=make_config(timeout_s=10.0, ramp_s=1.0))
    apply_at(controller, clock, 0.1, 0.0, 0.0)
    assert tick_at(controller, clock, 0.0) == pytest.approx(duty(0.1, 0.0))
    # New command at t=10 while the last tick was at t=0.  A rolled-back tick at
    # 9.5 is behind last_cmd_time=10 -> dt=0 (ramp must not jump to the target).
    apply_at(controller, clock, 0.3, 0.0, 10.0)
    assert tick_at(controller, clock, 9.5) == pytest.approx(duty(0.1, 0.0))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.1)
    assert controller.watchdog_stops == 0
    # Once the clock is back at/after the command reference, normal ramping
    # resumes: dt = 10.05 - 9.5 = 0.55 -> step 0.165 -> current 0.1+0.165 = 0.265
    # (the rollback tick at 9.5 became the last tick reference).
    ticked = tick_at(controller, clock, 10.05)
    assert ticked == pytest.approx(duty(0.265, 0.0))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.265)
    assert controller.watchdog_stops == 0
    # Next tick: dt=0.55 -> step 0.165 >= remaining 0.035 -> lands on target.
    assert tick_at(controller, clock, 10.6) == pytest.approx(duty(0.3, 0.0))
    assert controller.stats()["current_linear_mps"] == pytest.approx(0.3)


# --------------------------------------------------------------------------
# stop / close
# --------------------------------------------------------------------------
def test_stop_coasts_then_brakes_and_is_idempotent():
    controller, driver, clock = build()
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    tick_at(controller, clock, 0.0)
    assert_events(driver, [(0.0, "set_motors", 0.375, 0.375)])

    assert controller.stop() is None
    assert_event(driver.events[-1], 0.0, "stop", False)
    stats = controller.stats()
    assert stats["target_linear_mps"] == 0.0
    assert stats["target_angular_rps"] == 0.0
    assert stats["current_linear_mps"] == 0.0
    assert stats["current_angular_rps"] == 0.0
    assert stats["left_duty"] == 0.0
    assert stats["right_duty"] == 0.0
    assert stats["last_cmd_age_s"] is None
    assert stats["watchdog_stops"] == 0
    assert stats["closed"] is False

    # Ticks after stop stay zero and silent (driver.stop already ran).
    assert tick_at(controller, clock, 0.1) == (0.0, 0.0)
    assert len(driver.events) == 2
    assert controller.watchdog_stops == 0

    # Explicit brake stop reaches the driver; repeated stops are safe.
    assert controller.stop(brake=True) is None
    assert controller.stop(brake=True) is None
    assert tick_at(controller, clock, 0.2) == (0.0, 0.0)
    assert_events(driver, [
        (0.0, "set_motors", 0.375, 0.375),
        (0.0, "stop", False),
        (0.1, "stop", True),
        (0.1, "stop", True),
    ])


def test_stop_before_any_command_then_command_works():
    controller, driver, clock = build()
    assert controller.stop(brake=True) is None
    assert_events(driver, [(0.0, "stop", True)])
    assert tick_at(controller, clock, 0.1) == (0.0, 0.0)
    assert len(driver.events) == 1  # idle and already synced: no set_motors

    apply_at(controller, clock, 0.3, 0.0, 0.2)
    assert tick_at(controller, clock, 0.2) == pytest.approx((0.375, 0.375))
    assert_event(driver.events[-1], 0.2, "set_motors", 0.375, 0.375)


def test_close_stops_then_closes_and_is_idempotent():
    controller, driver, clock = build()
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    tick_at(controller, clock, 0.0)
    assert controller.close() is None
    assert_events(driver, [
        (0.0, "set_motors", 0.375, 0.375),
        (0.0, "stop", False),
        (0.0, "close"),
    ])
    assert driver.closed is True
    stats = controller.stats()
    assert stats["closed"] is True
    assert stats["target_linear_mps"] == 0.0
    assert stats["current_linear_mps"] == 0.0
    assert stats["left_duty"] == 0.0
    assert stats["right_duty"] == 0.0
    assert stats["last_cmd_age_s"] is None

    # Second close is a no-op; no extra driver calls.
    assert controller.close() is None
    assert len(driver.events) == 3


def test_close_on_fresh_controller_calls_stop_then_close():
    controller, driver, _clock = build()
    assert controller.close() is None
    assert driver.calls == [("stop", False), ("close",)]
    assert controller.closed is True


def test_closed_controller_rejects_apply_and_tick_but_stop_is_safe():
    controller, driver, clock = build()
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    tick_at(controller, clock, 0.0)
    controller.close()
    events_before = list(driver.events)

    with pytest.raises(RuntimeError):
        controller.apply_command(0.1, 0.0, now=1.0)
    with pytest.raises(RuntimeError):
        controller.apply_command(0.1, 0.0)
    with pytest.raises(RuntimeError):
        controller.tick(now=1.0)
    with pytest.raises(RuntimeError):
        controller.tick()

    # stop remains safe and idempotent after close: state reset, no driver calls.
    assert controller.stop() is None
    assert controller.stop(brake=True) is None
    assert driver.events == events_before
    stats = controller.stats()
    assert stats["closed"] is True
    assert stats["last_cmd_age_s"] is None
    assert stats["target_linear_mps"] == 0.0

    # close again is a no-op; driver untouched.
    assert controller.close() is None
    assert driver.events == events_before


def test_close_propagates_driver_error_but_stays_closed():
    controller, driver, clock = build(driver_cls=FailingCloseDriver)
    apply_at(controller, clock, 0.3, 0.0, 0.0)
    tick_at(controller, clock, 0.0)
    with pytest.raises(OSError, match="close boom"):
        controller.close()
    assert controller.closed is True
    assert_events(driver, [
        (0.0, "set_motors", 0.375, 0.375),
        (0.0, "stop", False),
        (0.0, "close"),
    ])
    # Already marked closed: retry is a no-op, tick/apply rejected.
    assert controller.close() is None
    with pytest.raises(RuntimeError):
        controller.tick(now=1.0)
    assert controller.stop() is None
    assert_events(driver, [
        (0.0, "set_motors", 0.375, 0.375),
        (0.0, "stop", False),
        (0.0, "close"),
    ])


# --------------------------------------------------------------------------
# stats / injected clock
# --------------------------------------------------------------------------
def test_stats_has_documented_fields_and_age_tracks_clock():
    controller, _driver, clock = build()
    stats = controller.stats()
    assert set(stats) == {
        "target_linear_mps",
        "target_angular_rps",
        "current_linear_mps",
        "current_angular_rps",
        "left_duty",
        "right_duty",
        "last_cmd_age_s",
        "watchdog_stops",
        "closed",
    }
    assert stats["last_cmd_age_s"] is None
    assert stats["closed"] is False

    apply_at(controller, clock, 0.3, -1.0, 2.0)
    clock.set(2.0)
    assert controller.stats()["last_cmd_age_s"] == 0.0
    clock.set(2.25)
    stats = controller.stats()
    assert stats["last_cmd_age_s"] == pytest.approx(0.25)
    assert stats["target_linear_mps"] == 0.3
    assert stats["target_angular_rps"] == -1.0

    tick_at(controller, clock, 2.25)  # 0.25 <= 0.5: active
    stats = controller.stats()
    assert stats["left_duty"] == pytest.approx(duty(0.3, -1.0)[0])
    assert stats["right_duty"] == pytest.approx(duty(0.3, -1.0)[1])
    assert stats["current_linear_mps"] == pytest.approx(0.3)
    assert stats["current_angular_rps"] == pytest.approx(-1.0)
    assert stats["watchdog_stops"] == 0

    # Rolled-back clock never reports a negative age.
    clock.set(1.0)
    assert controller.stats()["last_cmd_age_s"] == 0.0
    clock.set(2.75)
    assert tick_at(controller, clock, 2.75) == (0.0, 0.0)  # 2.75-2.0 > 0.5
    stats = controller.stats()
    assert stats["watchdog_stops"] == 1
    assert stats["last_cmd_age_s"] is None


def test_apply_and_tick_use_injected_clock_when_now_omitted():
    controller, driver, clock = build(start=5.0)
    assert controller.apply_command(0.3, 0.0) == (0.3, 0.0)
    assert controller.last_cmd_time == 5.0
    assert controller.tick() == pytest.approx((0.375, 0.375))
    assert_event(driver.events[-1], 5.0, "set_motors", 0.375, 0.375)

    clock.set(5.2)
    assert controller.tick() == pytest.approx((0.375, 0.375))
    assert_event(driver.events[-1], 5.2, "set_motors", 0.375, 0.375)
    assert controller.stats()["last_cmd_age_s"] == pytest.approx(0.2)

    clock.set(5.6)  # 0.6 > 0.5 since last command
    assert controller.tick() == (0.0, 0.0)
    assert controller.watchdog_stops == 1
    assert_event(driver.events[-1], 5.6, "stop", False)
