"""采集后端工厂。"""
from __future__ import annotations

from typing import Optional

from shared.config import AppConfig

from .base import CameraBackend
from .synthetic_backend import ReplayBackend, SyntheticBackend


def has_picamera2() -> bool:
    try:
        import picamera2  # noqa: F401

        return True
    except Exception:
        return False


def build_backend(cfg: AppConfig, replay_root: Optional[str] = None) -> CameraBackend:
    backend = (cfg.camera.backend or "auto").lower()
    if backend == "auto":
        backend = "picamera2" if has_picamera2() else "synthetic"
        print(f"[capture] backend=auto -> {backend}")

    if backend == "picamera2":
        from .picamera2_backend import Picamera2Backend

        output_size = (
            cfg.stream.width or cfg.camera.width,
            cfg.stream.height or cfg.camera.height,
        )
        return Picamera2Backend(
            width=cfg.camera.width,
            height=cfg.camera.height,
            fps=cfg.camera.fps,
            buffer_count=cfg.camera.buffer_count,
            max_skew_ms=cfg.camera.max_skew_ms,
            awb_gains=cfg.camera.awb_gains,
            scaler_crop=cfg.camera.scaler_crop,
            exposure_time_us=cfg.camera.exposure_time_us,
            analogue_gain=cfg.camera.analogue_gain,
            left_index=cfg.camera.left_index,
            right_index=cfg.camera.right_index,
            isp_output=cfg.camera.isp_output,
            output_size=output_size,
            sync_mode=cfg.sync.mode if cfg.sync.enabled else "p_controller",
            sync_frames=cfg.sync.sync_frames,
        )

    if backend == "synthetic":
        scene_kwargs = dict(cfg.scene or {})
        allowed = {"master_period_us", "slave_period_us", "jitter_us", "initial_offset_ms", "seed"}
        unknown = sorted(set(scene_kwargs) - allowed)
        if unknown:
            raise ValueError(
                f"scene 配置含不支持的键 {unknown}；synthetic 后端支持: {sorted(allowed)}"
            )
        max_skew = cfg.camera.max_skew_ms
        if max_skew is None:
            max_skew = 0.75 * 1000.0 / float(cfg.camera.fps)
        return SyntheticBackend(
            width=cfg.camera.width,
            height=cfg.camera.height,
            fps=cfg.camera.fps,
            realtime=True,  # 服务模式下按真实帧率出帧，skew/丢帧统计才有意义
            max_skew_ms=max_skew,
            **scene_kwargs,
        )

    if backend == "replay":
        if not replay_root:
            raise ValueError("replay 模式需要 --replay-root 指向录制目录")
        return ReplayBackend(replay_root)

    raise ValueError(f"未知 camera.backend: {cfg.camera.backend}")
