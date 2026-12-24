"""Deterministic IMU source for tests and offline pipeline work."""
from __future__ import annotations

from typing import Callable, List

from .base import ImuInfo, ImuSample, host_clock_ns


class SyntheticImu:
    """Stationary IMU at 1 g; timestamps advance with the supplied clock."""

    def __init__(
        self,
        odr_hz: float = 1000.0,
        *,
        gravity: float = 9.80665,
        max_batch: int = 32,
        clock_ns: Callable[[], int] = host_clock_ns,
    ) -> None:
        if odr_hz <= 0:
            raise ValueError("odr_hz 必须 >0")
        if max_batch < 1:
            raise ValueError("max_batch 必须 >=1")
        self.odr_hz = float(odr_hz)
        self.gravity = float(gravity)
        self.max_batch = int(max_batch)
        self._clock_ns = clock_ns
        self._start_ns = 0
        self._seq = 0

    def start(self) -> None:
        self._start_ns = self._clock_ns()
        self._seq = 0

    def stop(self) -> None:
        pass

    def info(self) -> ImuInfo:
        return ImuInfo(
            name="synthetic",
            who_am_i=None,
            odr_hz=self.odr_hz,
            accel_range_g=0.0,
            gyro_range_dps=0.0,
            timestamp_source="host CLOCK_BOOTTIME",
        )

    def read(self) -> List[ImuSample]:
        """Return samples whose ideal timestamp has passed, capped per call."""
        now = self._clock_ns()
        period = 1_000_000_000.0 / self.odr_hz
        target = int((now - self._start_ns) / period) + 1
        out: List[ImuSample] = []
        while self._seq < target and len(out) < self.max_batch:
            ts = self._start_ns + int(round(self._seq * period))
            out.append(
                ImuSample(
                    timestamp_ns=ts,
                    accel_mps2=(0.0, 0.0, self.gravity),
                    gyro_rad_s=(0.0, 0.0, 0.0),
                    temperature_c=25.0,
                    seq=self._seq,
                )
            )
            self._seq += 1
        return out
