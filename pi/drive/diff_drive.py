"""Differential-drive geometry, command clamping, and duty mixing.

Pure logic only (no hardware access).  Conventions:

* ``linear_mps`` > 0 = forward; ``angular_rps`` > 0 = CCW / turn left.
* Wheel speeds: ``v_left = v - omega * track_width / 2``,
  ``v_right = v + omega * track_width / 2`` (positive omega -> left wheel
  slower, right wheel faster -> left turn).
* If either wheel speed would exceed ``max_wheel_speed_mps``, both wheel speeds
  are scaled proportionally down to the limit; duties are
  ``v_wheel / max_wheel_speed_mps`` in ``[-1, 1]``.
* ``deadband``, ``max_duty`` and motor inversion are intentionally **not**
  applied here: deadband/max_duty are the driver/backend's responsibility and
  inversion is handled by ``MotorPins.invert`` in the AT8236 driver.  A
  ``DriveGeometry`` carries ``max_duty``/``deadband`` only as configuration
  consumed by the driver stack.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "DriveGeometry",
    "clamp_cmd_vel",
    "compute_wheel_speeds",
    "mix_cmd_vel",
]


def _finite_number(value: object, name: str) -> float:
    """Return ``value`` as a finite float, rejecting bools/non-numbers/NaN/inf."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return result


def _positive(value: object, name: str) -> float:
    result = _finite_number(value, name)
    if result <= 0.0:
        raise ValueError(f"{name} must be > 0, got {value!r}")
    return result


def _clean_zero(value: float) -> float:
    """Normalise ``-0.0`` to ``0.0`` (keeps output comparisons predictable)."""
    return 0.0 if value == 0.0 else value


def _clamp(value: float, limit: float) -> float:
    if value > limit:
        return limit
    if value < -limit:
        return -limit
    return value


@dataclass(frozen=True)
class DriveGeometry:
    """Chassis geometry and command limits (validated on construction).

    ``max_duty`` / ``deadband`` are validated here but applied by the driver,
    not by the pure mixing functions in this module.
    """

    wheel_radius_m: float
    track_width_m: float
    max_wheel_speed_mps: float
    max_linear_mps: float
    max_angular_rps: float
    max_duty: float = 0.85
    deadband: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "wheel_radius_m", _positive(self.wheel_radius_m, "wheel_radius_m"))
        object.__setattr__(
            self, "track_width_m", _positive(self.track_width_m, "track_width_m"))
        object.__setattr__(
            self, "max_wheel_speed_mps",
            _positive(self.max_wheel_speed_mps, "max_wheel_speed_mps"))
        object.__setattr__(
            self, "max_linear_mps", _positive(self.max_linear_mps, "max_linear_mps"))
        object.__setattr__(
            self, "max_angular_rps", _positive(self.max_angular_rps, "max_angular_rps"))

        max_duty = _finite_number(self.max_duty, "max_duty")
        if not (0.0 < max_duty <= 1.0):
            raise ValueError(
                f"max_duty must satisfy 0 < max_duty <= 1, got {self.max_duty!r}")
        object.__setattr__(self, "max_duty", max_duty)

        deadband = _finite_number(self.deadband, "deadband")
        if not (0.0 <= deadband < 1.0):
            raise ValueError(
                f"deadband must satisfy 0 <= deadband < 1, got {self.deadband!r}")
        object.__setattr__(self, "deadband", deadband)


def clamp_cmd_vel(
    geometry: DriveGeometry, linear_mps: float, angular_rps: float
) -> tuple[float, float]:
    """Validate and independently clamp (linear, angular) to the geometry limits.

    Returns ``(linear_clamped, angular_clamped)``.  Raises ``ValueError`` for
    non-finite or non-numeric inputs (bools are rejected).
    """
    linear = _finite_number(linear_mps, "linear_mps")
    angular = _finite_number(angular_rps, "angular_rps")
    return (
        _clean_zero(_clamp(linear, geometry.max_linear_mps)),
        _clean_zero(_clamp(angular, geometry.max_angular_rps)),
    )


def compute_wheel_speeds(
    geometry: DriveGeometry, linear_mps: float, angular_rps: float
) -> tuple[float, float]:
    """Return ``(v_left_mps, v_right_mps)`` after proportional wheel limiting.

    Raw speeds follow ``v_left = v - omega*track/2``, ``v_right = v + omega*track/2``.
    If ``max(|v_left|, |v_right|) > max_wheel_speed_mps`` the pair is scaled by
    the same factor so the faster wheel lands exactly on the limit.  No
    deadband/max_duty is applied.
    """
    linear = _finite_number(linear_mps, "linear_mps")
    angular = _finite_number(angular_rps, "angular_rps")
    half_track = geometry.track_width_m / 2.0
    max_wheel = geometry.max_wheel_speed_mps
    left = linear - angular * half_track
    right = linear + angular * half_track
    max_abs = max(abs(left), abs(right))
    if max_abs > max_wheel:
        if math.isfinite(max_abs):
            scale = max_wheel / max_abs
            left *= scale
            right *= scale
        else:
            # Raw wheel speeds overflowed float range: the overflowing side
            # saturates and the finite side scales to zero under the limit.
            left = math.copysign(max_wheel, left) if math.isinf(left) else 0.0
            right = math.copysign(max_wheel, right) if math.isinf(right) else 0.0
        # Guard against floating-point overshoot after scaling.
        left = _clamp(left, max_wheel)
        right = _clamp(right, max_wheel)
    return (_clean_zero(left), _clean_zero(right))


def mix_cmd_vel(
    geometry: DriveGeometry, linear_mps: float, angular_rps: float
) -> tuple[float, float]:
    """Mix (linear, angular) into ``(left_duty, right_duty)`` in ``[-1, 1]``.

    Validates finiteness, applies the differential model, proportionally limits
    wheel speeds to ``geometry.max_wheel_speed_mps`` and divides by that speed.
    Linear/angular are **not** clamped to ``max_linear_mps``/``max_angular_rps``
    here (use :func:`clamp_cmd_vel` or the controller for command limiting); only
    the wheel-speed limit is enforced, hence duty never leaves ``[-1, 1]``.
    Zero input yields exactly ``(0.0, 0.0)``.  deadband/max_duty are not applied.
    """
    left_mps, right_mps = compute_wheel_speeds(geometry, linear_mps, angular_rps)
    max_wheel = geometry.max_wheel_speed_mps
    return (
        _clean_zero(left_mps / max_wheel),
        _clean_zero(right_mps / max_wheel),
    )
