"""Build an IMU backend from the shared config without touching the camera."""
from __future__ import annotations

from typing import Optional

from shared.config import AppConfig

from .base import ImuBackend
from .icm45686 import Icm45686, Icm45686Config
from .synthetic import SyntheticImu


def build_imu(cfg: AppConfig) -> Optional[ImuBackend]:
    """Return None when disabled; this keeps the existing service path unchanged."""
    if not cfg.imu.enabled:
        return None
    backend = cfg.imu.backend
    if backend == "synthetic":
        return SyntheticImu(odr_hz=cfg.imu.odr_hz)
    if backend == "icm45686":
        return Icm45686.open_spi(
            bus=cfg.imu.spi_bus,
            cs=cfg.imu.spi_cs,
            speed_hz=cfg.imu.spi_speed_hz,
            config=Icm45686Config(
                odr_hz=cfg.imu.odr_hz,
                accel_range_g=cfg.imu.accel_range_g,
                gyro_range_dps=cfg.imu.gyro_range_dps,
                max_fifo_records=cfg.imu.max_fifo_records,
                gyro_ui_lpf=cfg.imu.gyro_ui_lpf,
                accel_ui_lpf=cfg.imu.accel_ui_lpf,
            ),
        )
    raise ValueError(f"imu.backend={backend!r} 不支持")
