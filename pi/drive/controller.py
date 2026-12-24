"""Motor controller: command limiting, ramp, watchdog, mixing and driver writes.

Safety model
------------
* ``apply_command`` validates and records the (effectively clamped) target and
  its timestamp only; it never touches the driver.
* ``tick`` is the single place that writes the driver: it runs the watchdog,
  advances the ramp toward the target, mixes to wheel duties and calls
  ``driver.set_motors(left, right)``.
* Watchdog: when ``timeout_s > 0`` and the last command is strictly older than
  ``timeout_s``, the first stale ``tick`` zeroes target/current, calls
  ``driver.stop(brake=False)`` exactly once and increments ``watchdog_stops``
  once.  Further ticks stay in the safe state and perform no further driver
  writes/counts until a new ``apply_command``.
* Before the first command (and after ``stop``, a watchdog stop or ``close``)
  the controller is idle: the first idle ``tick`` writes ``set_motors(0, 0)``
  once so the hardware is known to be coasting; later idle ticks return
  ``(0.0, 0.0)`` without touching the driver.  A watchdog stop already calls
  ``driver.stop``, so its following ticks do not write at all.
* Ramp (``ramp_s > 0``): the first tick of an active segment (no previous tick
  since activation) snaps ``current`` straight to ``target``; subsequent ticks
  move each channel toward its target by at most
  ``dt / ramp_s * full_scale`` per tick, where ``dt = now - last_tick_time``
  and ``full_scale`` is that channel's effective limit
  (``linear_limit`` / ``angular_limit``).  ``dt <= 0`` advances nothing.
  ``ramp_s <= 0`` snaps directly to target on every tick.  No overshoot.
* Non-monotonic timestamps (clock rollback): the watchdog never fires while
  ``now < last_cmd_time``; a ``now`` earlier than ``last_tick_time`` yields
  ``dt = 0`` (ramp holds).  Recorded reference times never move backwards.
* ``tick`` returns the duty pair actually applied to the driver: the driver's
  returned ``(actual_l, actual_r)`` when it returns two finite numbers,
  otherwise the mixed duties.  The same pair is stored in ``last_outputs`` and
  reported as ``left_duty``/``right_duty`` in :meth:`stats`.

Deadband, max_duty and motor inversion are not applied here; they belong to the
driver / ``MotorPins.invert``.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from pi.drive.diff_drive import DriveGeometry, mix_cmd_vel

__all__ = ["ControllerConfig", "MotorController"]


def _finite_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return result


def _clamp(value: float, limit: float) -> float:
    if value > limit:
        return limit
    if value < -limit:
        return -limit
    return value


def _clean_zero(value: float) -> float:
    return 0.0 if value == 0.0 else value


def _approach(value: float, target: float, max_delta: float) -> float:
    """Move ``value`` toward ``target`` by at most ``max_delta``, no overshoot."""
    difference = target - value
    if difference == 0.0 or max_delta <= 0.0:
        return value
    if abs(difference) <= max_delta:
        return target
    return value + math.copysign(max_delta, difference)


def _coerce_actual(
    actual: Any, fallback_left: float, fallback_right: float
) -> tuple[float, float]:
    """Use the driver's returned actual duties when they are two finite numbers."""
    if isinstance(actual, (tuple, list)) and len(actual) == 2:
        try:
            left = float(actual[0])
            right = float(actual[1])
        except (TypeError, ValueError):
            pass
        else:
            if math.isfinite(left) and math.isfinite(right):
                return (_clean_zero(left), _clean_zero(right))
    return (fallback_left, fallback_right)


@dataclass(frozen=True)
class ControllerConfig:
    """Controller limits/timing (validated on construction).

    ``timeout_s``: watchdog timeout; ``0`` disables the watchdog (dangerous,
    debugging only).  ``max_linear_mps``/``max_angular_rps`` are upper bounds;
    the effective limits are the minimum with the geometry's limits.
    ``ramp_s``: seconds from zero to full scale while ramping; ``0`` = no ramp.
    """

    timeout_s: float = 0.6
    max_linear_mps: float = 0.35
    max_angular_rps: float = 1.2
    ramp_s: float = 0.0

    def __post_init__(self) -> None:
        timeout_s = _finite_number(self.timeout_s, "timeout_s")
        if timeout_s < 0.0:
            raise ValueError(f"timeout_s must be >= 0, got {self.timeout_s!r}")
        object.__setattr__(self, "timeout_s", timeout_s)

        max_linear = _finite_number(self.max_linear_mps, "max_linear_mps")
        if max_linear <= 0.0:
            raise ValueError(f"max_linear_mps must be > 0, got {self.max_linear_mps!r}")
        object.__setattr__(self, "max_linear_mps", max_linear)

        max_angular = _finite_number(self.max_angular_rps, "max_angular_rps")
        if max_angular <= 0.0:
            raise ValueError(
                f"max_angular_rps must be > 0, got {self.max_angular_rps!r}")
        object.__setattr__(self, "max_angular_rps", max_angular)

        ramp_s = _finite_number(self.ramp_s, "ramp_s")
        if ramp_s < 0.0:
            raise ValueError(f"ramp_s must be >= 0, got {self.ramp_s!r}")
        object.__setattr__(self, "ramp_s", ramp_s)


class MotorController:
    """Stateful differential-drive controller around a duck-typed motor driver.

    Driver protocol: ``set_motors(left, right) -> (actual_l, actual_r)``,
    ``stop(brake=False)``, ``close()``.
    """

    def __init__(
        self,
        driver: Any,
        geometry: DriveGeometry,
        config: ControllerConfig,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.driver = driver
        self.geometry = geometry
        self.config = config
        self.clock = clock

        self.timeout_s = _finite_number(getattr(config, "timeout_s"), "config.timeout_s")
        if self.timeout_s < 0.0:
            raise ValueError(f"timeout_s must be >= 0, got {self.timeout_s!r}")
        self.ramp_s = _finite_number(getattr(config, "ramp_s"), "config.ramp_s")
        if self.ramp_s < 0.0:
            raise ValueError(f"ramp_s must be >= 0, got {self.ramp_s!r}")
        config_linear = _finite_number(
            getattr(config, "max_linear_mps"), "config.max_linear_mps")
        config_angular = _finite_number(
            getattr(config, "max_angular_rps"), "config.max_angular_rps")
        if config_linear <= 0.0:
            raise ValueError(f"max_linear_mps must be > 0, got {config_linear!r}")
        if config_angular <= 0.0:
            raise ValueError(f"max_angular_rps must be > 0, got {config_angular!r}")

        geometry_linear = _finite_number(
            getattr(geometry, "max_linear_mps"), "geometry.max_linear_mps")
        geometry_angular = _finite_number(
            getattr(geometry, "max_angular_rps"), "geometry.max_angular_rps")
        if geometry_linear <= 0.0 or geometry_angular <= 0.0:
            raise ValueError("geometry linear/angular limits must be > 0")

        # Effective limits: config can only tighten the geometry limits.
        self.linear_limit = min(config_linear, geometry_linear)
        self.angular_limit = min(config_angular, geometry_angular)

        # Command / motion state.
        self.target_linear = 0.0
        self.target_angular = 0.0
        self.current_linear = 0.0
        self.current_angular = 0.0

        # Timing / bookkeeping.
        self.last_cmd_time: Optional[float] = None
        self.last_tick_time: Optional[float] = None
        self.watchdog_stops = 0
        self.closed = False
        self.last_outputs: tuple[float, float] = (0.0, 0.0)

        # True while a command is live (between apply_command and timeout/stop).
        self._active = False
        # True once the hardware is known to be in a safe zero/stopped state.
        self._idle_synced = False

    # ------------------------------------------------------------------ helpers
    def _resolve_now(self, now: Optional[float]) -> float:
        value = self.clock() if now is None else now
        return _finite_number(value, "now")

    def _reset_motion(self) -> None:
        self.target_linear = 0.0
        self.target_angular = 0.0
        self.current_linear = 0.0
        self.current_angular = 0.0
        self.last_cmd_time = None
        self.last_tick_time = None
        self._active = False
        self._idle_synced = True
        self.last_outputs = (0.0, 0.0)

    # --------------------------------------------------------------- public API
    def apply_command(
        self, linear_mps: float, angular_rps: float, now: Optional[float] = None
    ) -> tuple[float, float]:
        """Validate + record a target command; never writes hardware.

        Inputs must be finite non-bool numbers (otherwise ``ValueError`` is
        raised and no state changes).  The target is clamped to the effective
        limits; ``last_cmd_time`` is refreshed (never moves backwards) and the
        controller becomes active.  Returns ``(linear_clamped, angular_clamped)``.
        """
        if self.closed:
            raise RuntimeError("MotorController is closed; apply_command is not allowed")
        linear = _finite_number(linear_mps, "linear_mps")
        angular = _finite_number(angular_rps, "angular_rps")
        timestamp = self._resolve_now(now)

        clamped_linear = _clean_zero(_clamp(linear, self.linear_limit))
        clamped_angular = _clean_zero(_clamp(angular, self.angular_limit))
        self.target_linear = clamped_linear
        self.target_angular = clamped_angular
        if self.last_cmd_time is None:
            self.last_cmd_time = timestamp
        else:
            self.last_cmd_time = max(timestamp, self.last_cmd_time)
        self._active = True
        self._idle_synced = False
        return (clamped_linear, clamped_angular)

    def tick(self, now: Optional[float] = None) -> tuple[float, float]:
        """Run watchdog + ramp + mix and write the driver once; returns applied duties.

        Raises ``RuntimeError`` if the controller is closed and ``ValueError`` if
        ``now`` is not a finite number.  Idle ticks (no command yet, or after a
        watchdog stop / ``stop``) return ``(0.0, 0.0)``; only the very first
        idle tick writes ``set_motors(0.0, 0.0)`` once.
        """
        if self.closed:
            raise RuntimeError("MotorController is closed; tick is not allowed")
        timestamp = self._resolve_now(now)

        if not self._active:
            return self._tick_idle()

        # Watchdog: strictly stale command fires; clock rollback never fires it.
        if (
            self.timeout_s > 0.0
            and self.last_cmd_time is not None
            and timestamp >= self.last_cmd_time
            and (timestamp - self.last_cmd_time) > self.timeout_s
        ):
            return self._watchdog_stop()

        # Ramp current toward target.
        if self.last_tick_time is None:
            # First tick of this active segment: snap straight to target.
            self.current_linear = self.target_linear
            self.current_angular = self.target_angular
        else:
            dt = timestamp - self.last_tick_time
            if (self.last_cmd_time is not None
                    and timestamp < self.last_cmd_time):
                # Clock rolled back behind the command reference: no ramp credit.
                dt = 0.0
            elif dt < 0.0:
                dt = 0.0
            if self.ramp_s <= 0.0:
                self.current_linear = self.target_linear
                self.current_angular = self.target_angular
            elif dt > 0.0:
                step_linear = (dt / self.ramp_s) * self.linear_limit
                step_angular = (dt / self.ramp_s) * self.angular_limit
                self.current_linear = _approach(
                    self.current_linear, self.target_linear, step_linear)
                self.current_angular = _approach(
                    self.current_angular, self.target_angular, step_angular)
        self.current_linear = _clean_zero(_clamp(self.current_linear, self.linear_limit))
        self.current_angular = _clean_zero(_clamp(self.current_angular, self.angular_limit))

        left_duty, right_duty = mix_cmd_vel(
            self.geometry, self.current_linear, self.current_angular)
        actual = self.driver.set_motors(left_duty, right_duty)
        outputs = _coerce_actual(actual, left_duty, right_duty)
        self.last_outputs = outputs
        if self.last_tick_time is None or timestamp > self.last_tick_time:
            self.last_tick_time = timestamp
        return outputs

    def stop(self, brake: bool = False) -> None:
        """Coast (``brake=False``) or brake stop: zero state and stop the driver.

        Safe to call repeatedly and safe after ``close`` (in which case the
        driver is not touched, since ``close`` already stopped and closed it).
        """
        if not isinstance(brake, bool):
            brake = bool(brake)
        self._reset_motion()
        if not self.closed:
            self.driver.stop(brake=brake)
        return None

    def close(self) -> None:
        """Stop (coast), then close the driver; idempotent.

        After closing, ``apply_command``/``tick`` raise ``RuntimeError``;
        ``stop`` remains a safe no-op on the driver and ``stats`` still works.
        """
        if self.closed:
            return None
        self.stop(brake=False)
        self.closed = True
        self.driver.close()
        return None

    def stats(self) -> dict[str, object]:
        """Snapshot of controller state for logging/telemetry.

        Keys: ``target_linear_mps``, ``target_angular_rps``,
        ``current_linear_mps``, ``current_angular_rps``, ``left_duty``,
        ``right_duty``, ``last_cmd_age_s`` (None when no command is live),
        ``watchdog_stops``, ``closed``.  Negative ages (clock rollback) clamp
        to ``0.0``.
        """
        now = _finite_number(self.clock(), "clock()")
        age: Optional[float] = None
        if self.last_cmd_time is not None:
            age = now - self.last_cmd_time
            if age < 0.0:
                age = 0.0
        return {
            "target_linear_mps": self.target_linear,
            "target_angular_rps": self.target_angular,
            "current_linear_mps": self.current_linear,
            "current_angular_rps": self.current_angular,
            "left_duty": self.last_outputs[0],
            "right_duty": self.last_outputs[1],
            "last_cmd_age_s": age,
            "watchdog_stops": self.watchdog_stops,
            "closed": self.closed,
        }

    # ---------------------------------------------------------------- internals
    def _tick_idle(self) -> tuple[float, float]:
        """Idle tick: zero output; write ``set_motors(0, 0)`` once, then stay silent."""
        if not self._idle_synced:
            self.driver.set_motors(0.0, 0.0)
            self._idle_synced = True
        self.last_outputs = (0.0, 0.0)
        return (0.0, 0.0)

    def _watchdog_stop(self) -> tuple[float, float]:
        """One-shot watchdog transition: coast-stop the driver and latch safe state."""
        self.driver.stop(brake=False)
        self.target_linear = 0.0
        self.target_angular = 0.0
        self.current_linear = 0.0
        self.current_angular = 0.0
        self.last_cmd_time = None
        self.last_tick_time = None
        self._active = False
        self._idle_synced = True
        self.last_outputs = (0.0, 0.0)
        self.watchdog_stops += 1
        return (0.0, 0.0)
