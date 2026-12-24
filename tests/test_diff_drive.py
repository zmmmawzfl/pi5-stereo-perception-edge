"""Tests for pi.drive.diff_drive: geometry validation, clamping and mixing.

Pure kinematics; no hardware, no sleeping, fully deterministic.
Conventions under test: +linear = forward, +angular = CCW / left turn;
v_left = v - omega*track/2, v_right = v + omega*track/2; duty = v_wheel /
max_wheel_speed; wheel speeds are scaled proportionally when over the limit;
deadband/max_duty are NOT applied by the pure functions.
"""
from __future__ import annotations

import dataclasses
import math

import pytest

from pi.drive.diff_drive import (
    DriveGeometry,
    clamp_cmd_vel,
    compute_wheel_speeds,
    mix_cmd_vel,
)

# track_width = 0.16 m -> half track 0.08 m; max_wheel_speed = 0.8 m/s
# => 1 m/s of linear = duty 1.25; pure angular 1 rad/s -> wheel +/-0.08 m/s
#    -> duty +/-0.1.
BASE = dict(
    wheel_radius_m=0.032,
    track_width_m=0.16,
    max_wheel_speed_mps=0.8,
    max_linear_mps=0.5,
    max_angular_rps=2.0,
)


def geom(**overrides):
    params = dict(BASE)
    params.update(overrides)
    return DriveGeometry(**params)


# --------------------------------------------------------------------------
# DriveGeometry validation
# --------------------------------------------------------------------------
def test_geometry_defaults_and_coercion():
    g = geom()
    assert g.max_duty == 0.85
    assert g.deadband == 0.0
    # Non-bool ints are accepted and coerced to float.
    gi = DriveGeometry(
        wheel_radius_m=1,
        track_width_m=2,
        max_wheel_speed_mps=3,
        max_linear_mps=4,
        max_angular_rps=5,
        max_duty=1,
        deadband=0,
    )
    assert isinstance(gi.wheel_radius_m, float)
    assert isinstance(gi.max_duty, float)
    assert gi.max_duty == 1.0
    assert gi.deadband == 0.0
    # Frozen dataclass: cannot mutate.
    with pytest.raises(dataclasses.FrozenInstanceError):
        g.track_width_m = 0.2  # type: ignore[misc]
    assert geom() == geom()


POSITIVE_FIELDS = [
    "wheel_radius_m",
    "track_width_m",
    "max_wheel_speed_mps",
    "max_linear_mps",
    "max_angular_rps",
]


@pytest.mark.parametrize("field", POSITIVE_FIELDS)
@pytest.mark.parametrize(
    "bad",
    [0, -0.0, -0.1, float("nan"), float("inf"), float("-inf"), True, False,
     "1.0", None],
)
def test_geometry_rejects_non_positive_or_invalid_numbers(field, bad):
    with pytest.raises(ValueError):
        geom(**{field: bad})


@pytest.mark.parametrize("bad", [0, -0.01, 1.0001, float("nan"), float("inf"),
                                 float("-inf"), True, False, "0.85", None])
def test_geometry_rejects_invalid_max_duty(bad):
    with pytest.raises(ValueError):
        geom(max_duty=bad)


@pytest.mark.parametrize("good", [0.1, 0.5, 0.85, 1.0])
def test_geometry_accepts_max_duty_bounds(good):
    assert geom(max_duty=good).max_duty == good


@pytest.mark.parametrize("bad", [-0.001, 1.0, 1.5, float("nan"), float("inf"),
                                 float("-inf"), True, False, "0.1", None])
def test_geometry_rejects_invalid_deadband(bad):
    with pytest.raises(ValueError):
        geom(deadband=bad)


@pytest.mark.parametrize("good", [0.0, 0.0001, 0.5, 0.99])
def test_geometry_accepts_deadband_bounds(good):
    assert geom(deadband=good).deadband == good


# --------------------------------------------------------------------------
# clamp_cmd_vel
# --------------------------------------------------------------------------
def test_clamp_within_limits_returns_unchanged():
    g = geom()
    assert clamp_cmd_vel(g, 0.3, 1.0) == (0.3, 1.0)
    assert clamp_cmd_vel(g, -0.5, -2.0) == (-0.5, -2.0)
    assert clamp_cmd_vel(g, 0.0, 0.0) == (0.0, 0.0)


def test_clamp_limits_independently():
    g = geom()
    assert clamp_cmd_vel(g, 9.0, 0.1) == (0.5, 0.1)
    assert clamp_cmd_vel(g, -9.0, 0.1) == (-0.5, 0.1)
    assert clamp_cmd_vel(g, 0.1, 9.0) == (0.1, 2.0)
    assert clamp_cmd_vel(g, 0.1, -9.0) == (0.1, -2.0)
    assert clamp_cmd_vel(g, 9.0, -9.0) == (0.5, -2.0)


def test_clamp_normalises_negative_zero():
    g = geom()
    lin, ang = clamp_cmd_vel(g, -0.0, -0.0)
    assert lin == 0.0 and ang == 0.0
    assert math.copysign(1.0, lin) == 1.0
    assert math.copysign(1.0, ang) == 1.0


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"),
                                 True, False, "0.1", None])
@pytest.mark.parametrize("which", ["linear", "angular"])
def test_clamp_rejects_invalid_inputs(which, bad):
    g = geom()
    args = (bad, 0.1) if which == "linear" else (0.1, bad)
    with pytest.raises(ValueError):
        clamp_cmd_vel(g, *args)


def test_clamp_accepts_int_inputs():
    g = geom()
    assert clamp_cmd_vel(g, 1, 0) == (0.5, 0.0)


# --------------------------------------------------------------------------
# compute_wheel_speeds / mix_cmd_vel
# --------------------------------------------------------------------------
def test_wheel_speeds_unscaled():
    g = geom()
    left, right = compute_wheel_speeds(g, 0.4, 1.0)
    assert left == pytest.approx(0.32)
    assert right == pytest.approx(0.48)
    left, right = compute_wheel_speeds(g, 0.4, -1.0)
    assert left == pytest.approx(0.48)
    assert right == pytest.approx(0.32)


def test_wheel_speeds_proportionally_scaled():
    g = geom()
    left, right = compute_wheel_speeds(g, 1.0, 2.0)
    assert max(abs(left), abs(right)) == pytest.approx(0.8)
    assert right == pytest.approx(0.8)
    assert left == pytest.approx(0.84 * 0.8 / 1.16)
    assert right / left == pytest.approx(1.16 / 0.84)


def test_mix_zero_is_exact_zero():
    g = geom()
    assert mix_cmd_vel(g, 0.0, 0.0) == (0.0, 0.0)
    left, right = mix_cmd_vel(g, 0.0, 0.0)
    assert math.copysign(1.0, left) == 1.0
    assert math.copysign(1.0, right) == 1.0
    assert mix_cmd_vel(g, 0, 0) == (0.0, 0.0)


def test_mix_straight_forward_and_reverse():
    g = geom()
    assert mix_cmd_vel(g, 0.4, 0.0) == pytest.approx((0.5, 0.5))
    assert mix_cmd_vel(g, -0.4, 0.0) == pytest.approx((-0.5, -0.5))
    left, right = mix_cmd_vel(g, 0.4, 0.0)
    assert left == right  # straight: equal wheel duties


def test_mix_pure_rotation_ccw_left_turn():
    g = geom()
    # Positive angular = CCW / left turn: left wheel backwards, right forwards.
    left, right = mix_cmd_vel(g, 0.0, 1.0)
    assert left == pytest.approx(-0.1)
    assert right == pytest.approx(0.1)
    assert left < right
    left, right = mix_cmd_vel(g, 0.0, 2.0)
    assert left == pytest.approx(-0.2)
    assert right == pytest.approx(0.2)


def test_mix_pure_rotation_cw_right_turn():
    g = geom()
    left, right = mix_cmd_vel(g, 0.0, -1.0)
    assert left == pytest.approx(0.1)
    assert right == pytest.approx(-0.1)
    assert left > right


def test_mix_forward_with_left_turn_slows_left_wheel():
    g = geom()
    left, right = mix_cmd_vel(g, 0.4, 1.0)
    assert left == pytest.approx(0.4)   # 0.32 / 0.8
    assert right == pytest.approx(0.6)  # 0.48 / 0.8
    assert left < right
    left, right = mix_cmd_vel(g, 0.4, -1.0)
    assert left == pytest.approx(0.6)
    assert right == pytest.approx(0.4)
    assert left > right


def test_mix_proportional_wheel_speed_scaling_preserves_ratio():
    g = geom(max_linear_mps=1.0, max_angular_rps=4.0)
    # Raw wheel speeds: 1.0 - 2.0*0.08 = 0.84, 1.0 + 0.16 = 1.16 > 0.8.
    left, right = mix_cmd_vel(g, 1.0, 2.0)
    assert right == pytest.approx(1.0)
    assert left == pytest.approx(0.84 / 1.16)
    assert left / right == pytest.approx(0.84 / 1.16)
    assert abs(left) <= 1.0 and abs(right) <= 1.0


def test_mix_extreme_rotation_saturates_both_wheels():
    g = geom(max_angular_rps=100.0)
    left, right = mix_cmd_vel(g, 0.0, 100.0)
    assert (left, right) == pytest.approx((-1.0, 1.0))


def test_mix_duty_always_within_unit_range():
    g = geom(max_wheel_speed_mps=0.8, max_linear_mps=0.5, max_angular_rps=2.0)
    for linear in (-5.0, -0.9, -0.5, 0.0, 0.3, 0.5, 0.9, 5.0, 1e6):
        for angular in (-20.0, -2.0, -0.1, 0.0, 0.1, 2.0, 20.0, 1e6):
            left, right = mix_cmd_vel(g, linear, angular)
            assert -1.0 <= left <= 1.0
            assert -1.0 <= right <= 1.0
            assert math.isfinite(left) and math.isfinite(right)


def test_mix_does_not_apply_deadband_or_max_duty():
    g = geom(max_duty=0.3, deadband=0.2, max_linear_mps=0.5)
    # Tiny command: deadband (driver-side) must NOT zero it here.
    assert mix_cmd_vel(g, 0.008, 0.0) == pytest.approx((0.01, 0.01))
    # This duty (0.5) exceeds max_duty=0.3: max_duty is the driver's job.
    assert mix_cmd_vel(g, 0.4, 0.0) == pytest.approx((0.5, 0.5))


def test_mix_only_enforces_wheel_limit_not_command_limits():
    # mix validates finiteness and limits wheel speed; command clamping to
    # max_linear/max_angular is done by clamp_cmd_vel / the controller.
    g = geom(max_linear_mps=0.5, max_wheel_speed_mps=2.0)
    assert mix_cmd_vel(g, 1.0, 0.0) == pytest.approx((0.5, 0.5))


def test_mix_overflowing_intermediate_stays_finite():
    # 1.7e308 + 1.7e308 overflows to inf internally; result must stay finite.
    g = geom(track_width_m=2.0, max_linear_mps=1.0, max_angular_rps=1.0)
    left, right = mix_cmd_vel(g, 1.7e308, -1.7e308)
    assert math.isfinite(left) and math.isfinite(right)
    assert -1.0 <= left <= 1.0
    assert -1.0 <= right <= 1.0
    assert (left, right) == pytest.approx((1.0, 0.0))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"),
                                 True, False, "0.1", None])
@pytest.mark.parametrize("which", ["linear", "angular"])
def test_mix_rejects_invalid_inputs(which, bad):
    g = geom()
    args = (bad, 0.1) if which == "linear" else (0.1, bad)
    with pytest.raises(ValueError):
        mix_cmd_vel(g, *args)
    with pytest.raises(ValueError):
        compute_wheel_speeds(g, *args)


def test_mix_accepts_int_inputs():
    g = geom()
    # linear=1 clamps only through the wheel-speed limit (1.0 -> 0.8 m/s).
    assert mix_cmd_vel(g, 1, 0) == pytest.approx((1.0, 1.0))
