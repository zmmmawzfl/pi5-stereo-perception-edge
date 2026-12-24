"""Common IMU data model.

The rest of the system should depend on this small interface, not on a
particular chip or bus.  A sample is always SI units:

    accel: m/s^2, body axes x forward, y left, z up
    gyro:  rad/s, same body axes

``timestamp_ns`` is the time the Host/Pi observed the sample unless a backend
explicitly reports a sensor timestamp.  It is not a substitute for the final
IMU/camera time alignment used by VIO.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import time
from typing import Optional, Protocol, Sequence


class ImuError(RuntimeError):
    """IMU transport, identity, or FIFO error."""


def host_clock_ns() -> int:
    """Host clock shared with the camera timestamps where possible.

    Raspberry Pi camera metadata exposes SensorTimestamp in the
    CLOCK_BOOTTIME domain, so IMU host timestamps default to the same
    domain.  CLOCK_BOOTTIME and CLOCK_MONOTONIC advance at the same rate and
    differ only by time spent suspended; using one domain removes a constant
    offset when mapping IMU samples to camera frames.  Test/desktop platforms
    without CLOCK_BOOTTIME fall back to monotonic_ns.
    """
    try:
        return int(time.clock_gettime_ns(time.CLOCK_BOOTTIME))
    except (AttributeError, OSError):
        return time.monotonic_ns()


@dataclass(frozen=True)
class ImuSample:
    timestamp_ns: int
    accel_mps2: tuple[float, float, float]
    gyro_rad_s: tuple[float, float, float]
    temperature_c: Optional[float] = None
    seq: int = 0
    # Raw sensor timestamp (if the chip provides one); None for host-only backends.
    sensor_timestamp: Optional[int] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ImuInfo:
    name: str
    who_am_i: Optional[int]
    odr_hz: float
    accel_range_g: float
    gyro_range_dps: float
    timestamp_source: str

    def to_dict(self) -> dict:
        return asdict(self)


class ImuBackend(Protocol):
    def start(self) -> None: ...

    def read(self) -> Sequence[ImuSample]: ...

    def stop(self) -> None: ...

    def info(self) -> ImuInfo: ...
