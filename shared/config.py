"""配置：YAML/JSON -> 冻结 dataclass，带默认值与校验。

命令行里所有可调参数最终都落到 AppConfig，方便把一次实验的全部参数
写进报告（可复现）。
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Type, TypeVar, get_type_hints

T = TypeVar("T")

_TRUE_STRINGS = frozenset({"true", "1", "yes", "on"})
_FALSE_STRINGS = frozenset({"false", "0", "no", "off"})


def _parse_bool(value: Any, name: str) -> bool:
    """显式解析布尔配置，避免 ``bool("false") is True`` 这类隐式转换。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        token = value.strip().lower()
        if token in _TRUE_STRINGS:
            return True
        if token in _FALSE_STRINGS:
            return False
    elif isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise ValueError(f"{name} 必须是布尔值（true/false），当前 {value!r}")


# --------------------------------------------------------------------------- #
# 各子系统配置
# --------------------------------------------------------------------------- #
@dataclass
class CameraConfig:
    width: int = 640
    height: int = 480
    fps: int = 30
    buffer_count: int = 3
    # True：sensor 仍按 width/height 采集，主输出由 ISP 直接缩到 stream.width/height；
    # False：主输出就是 width/height，由发布端或后续代码缩放。
    isp_output: bool = False
    # "auto" 时按平台自动选：有 Picamera2 用真实相机，否则合成
    backend: str = "auto"
    # None = 后端自己按 0.75 帧长算；标定这类静态场景可以放大到 1000 ms
    max_skew_ms: Optional[float] = None
    # 固定白平衡 [红增益, 蓝增益]（libcamera 的 ColourGains）。
    # None = 每台相机各跑各的 AWB —— 两路画面内容不同，收敛点就会差几个百分点，
    # 同一场景左右颜色对不上；做点云着色/并排对比时给成同一组增益。
    awb_gains: Optional[List[float]] = None
    # 手动曝光/增益：两项必须同时给；设置后关闭 AeEnable。用于真值/弱纹理 A/B，
    # 避免自动曝光在左右目和帧间变化。曝光必须能装进当前帧周期。
    exposure_time_us: Optional[int] = None
    analogue_gain: Optional[float] = None
    # 可选 ScalerCrop (x, y, w, h)，按 sensor 全阵列坐标；None = 全视场。
    # 只用于左右模组视场轻微不齐时做小幅对齐，不替代几何标定。
    scaler_crop: Optional[List[int]] = None
    left_index: int = 0
    right_index: int = 1

    def __post_init__(self) -> None:
        self.isp_output = _parse_bool(self.isp_output, "camera.isp_output")
        self.width = int(self.width)
        self.height = int(self.height)
        self.fps = int(self.fps)
        self.buffer_count = int(self.buffer_count)
        if self.width <= 0 or self.height <= 0:
            raise ValueError("camera.width/height 必须为正整数")
        if self.fps <= 0:
            raise ValueError("camera.fps 必须为正整数")
        if self.buffer_count < 1:
            raise ValueError("camera.buffer_count 必须 >= 1")
        self.backend = str(self.backend).lower()
        if self.backend not in ("auto", "picamera2", "synthetic", "replay"):
            raise ValueError(
                f"camera.backend={self.backend!r} 不支持；可选 auto/picamera2/synthetic/replay"
            )
        self.left_index = int(self.left_index)
        self.right_index = int(self.right_index)
        if self.left_index < 0 or self.right_index < 0:
            raise ValueError("camera.left_index/right_index 不能为负")
        if self.left_index == self.right_index:
            raise ValueError("camera.left_index 和 right_index 必须不同")
        if self.max_skew_ms is not None:
            self.max_skew_ms = float(self.max_skew_ms)
            if not math.isfinite(self.max_skew_ms) or self.max_skew_ms <= 0:
                raise ValueError("camera.max_skew_ms 必须为正数（或 None 自动）")
        if self.awb_gains is not None:
            try:
                gains = [float(v) for v in self.awb_gains]
            except (TypeError, ValueError) as exc:
                raise ValueError("camera.awb_gains 必须是两个正数") from exc
            if len(gains) != 2 or any(not math.isfinite(g) or g <= 0 for g in gains):
                raise ValueError("camera.awb_gains 必须是两个正数")
            self.awb_gains = gains
        if (self.exposure_time_us is None) != (self.analogue_gain is None):
            raise ValueError("camera.exposure_time_us 和 camera.analogue_gain 必须同时设置")
        if self.exposure_time_us is not None:
            self.exposure_time_us = int(self.exposure_time_us)
            self.analogue_gain = float(self.analogue_gain)
            if (self.exposure_time_us <= 0 or not math.isfinite(self.analogue_gain)
                    or self.analogue_gain <= 0):
                raise ValueError("camera.exposure_time_us / analogue_gain 必须 >0")
            max_exposure = 1_000_000.0 / self.fps
            if self.exposure_time_us > max_exposure:
                raise ValueError(
                    f"camera.exposure_time_us={self.exposure_time_us} 超过 {self.fps} fps 的帧周期 "
                    f"{max_exposure:.0f} us"
                )
        if self.scaler_crop is not None:
            values = [int(v) for v in self.scaler_crop]
            # x/y 可以为 0；宽高必须为正。旧校验把左上角 (0,0) 也拒掉了。
            if (
                len(values) != 4
                or values[0] < 0
                or values[1] < 0
                or values[2] <= 0
                or values[3] <= 0
            ):
                raise ValueError(
                    f"camera.scaler_crop 必须是 [x>=0, y>=0, w>0, h>0]，当前 {self.scaler_crop!r}"
                )
            if values[0] + values[2] > self.width or values[1] + values[3] > self.height:
                raise ValueError(
                    f"camera.scaler_crop 超出采集尺寸 {self.width}x{self.height}: {self.scaler_crop!r}"
                )


@dataclass
class SyncConfig:
    enabled: bool = True
    # "p_controller": 逐对调整右目 FrameDurationLimits（原有行为）
    # "libcamera":   启用 libcamera 双摄 SyncMode（Server/Client 自动对齐）
    mode: str = "p_controller"
    sync_frames: int = 100
    kp: float = 0.05
    target_offset_ns: int = 0
    max_step_us: int = 300
    min_frame_us: int = 30_000
    # 必须覆盖相机标称周期：15 fps = 66_667 us。旧值 40_000 会让 15 fps
    # 配置永远卡在 max，P 控制器无法收敛，左右目相位持续漂移。
    max_frame_us: int = 120_000

    def __post_init__(self) -> None:
        self.enabled = _parse_bool(self.enabled, "sync.enabled")
        self.mode = str(self.mode).strip().lower()
        if self.mode not in ("p_controller", "libcamera"):
            raise ValueError("sync.mode 只能是 p_controller 或 libcamera")
        if isinstance(self.sync_frames, bool) or not isinstance(self.sync_frames, int):
            raise ValueError("sync.sync_frames 必须是整数")
        if not 100 <= self.sync_frames <= 100_000:
            raise ValueError("sync.sync_frames 必须在 100..100000")
        self.kp = float(self.kp)
        if not math.isfinite(self.kp) or not (0.0 < self.kp < 1.0):
            raise ValueError("sync.kp 必须在 (0, 1) 内")
        self.target_offset_ns = int(self.target_offset_ns)
        self.max_step_us = int(self.max_step_us)
        self.min_frame_us = int(self.min_frame_us)
        self.max_frame_us = int(self.max_frame_us)
        if not math.isfinite(float(self.max_step_us)) or self.max_step_us <= 0:
            raise ValueError("sync.max_step_us 必须为正数")
        if self.min_frame_us <= 0:
            raise ValueError("sync.min_frame_us 必须为正数")
        if self.max_frame_us <= self.min_frame_us:
            raise ValueError("sync.max_frame_us 必须大于 sync.min_frame_us")


@dataclass
class StreamConfig:
    # "zmq" | "none" | "file"
    transport: str = "zmq"
    endpoint: str = "tcp://0.0.0.0:5555"
    # "jpeg"（默认，低带宽）| "raw_bgr8"（无损，高带宽；用于 640x640/1GbE 评估）
    encoding: str = "jpeg"
    jpeg_quality: int = 90
    # 推流前把画面缩到这个尺寸（0 = 原样）。640×480 档用它省带宽：
    # 1640×1232 jpeg 约 209 KB/帧，640×480 约 50 KB/帧。
    width: int = 0
    height: int = 0
    # 无损帧旁路（用于压缩伪影量化）
    raw_max_pairs: int = 0
    h264_bitrate_kbps: int = 2500
    # 编码+发送是否放到后台线程（raw_bgr8 每对 1.8 MB，同步发会拖慢采集循环）
    publish_threaded: bool = True
    publish_queue: int = 2

    def __post_init__(self) -> None:
        self.publish_threaded = _parse_bool(self.publish_threaded, "stream.publish_threaded")
        self.transport = str(self.transport).lower()
        if self.transport not in ("zmq", "none", "file"):
            raise ValueError(
                f"stream.transport={self.transport!r} 不支持；可选 zmq/none/file"
            )
        self.endpoint = "" if self.endpoint is None else str(self.endpoint)
        if self.transport == "zmq" and not self.endpoint.strip():
            raise ValueError("stream.transport=zmq 时 stream.endpoint 不能为空")
        if int(self.raw_max_pairs) < 0:
            raise ValueError("stream.raw_max_pairs 不能为负")
        self.raw_max_pairs = int(self.raw_max_pairs)
        self.h264_bitrate_kbps = int(self.h264_bitrate_kbps)
        if self.h264_bitrate_kbps <= 0:
            raise ValueError("stream.h264_bitrate_kbps 必须为正数")
        self.encoding = str(self.encoding).lower()
        if self.encoding not in ("jpeg", "raw_bgr8"):
            raise ValueError(
                f"stream.encoding={self.encoding!r} 不支持；可选 jpeg/raw_bgr8"
            )
        if not 1 <= int(self.jpeg_quality) <= 100:
            raise ValueError("stream.jpeg_quality 必须在 1..100")
        self.width = int(self.width)
        self.height = int(self.height)
        if (self.width == 0) != (self.height == 0):
            raise ValueError("stream.width / stream.height 要么都设，要么都为 0（原样推流）")
        if self.width < 0 or self.height < 0:
            raise ValueError("stream.width / stream.height 不能为负")
        self.publish_queue = max(1, int(self.publish_queue))


@dataclass
class CalibConfig:
    pattern_cols: int = 9
    pattern_rows: int = 6
    square_mm: float = 30.0
    min_views: int = 10
    clahe: bool = False
    calib_path: str = "data/calib/stereo_calib.npz"

    def __post_init__(self) -> None:
        self.pattern_cols = int(self.pattern_cols)
        self.pattern_rows = int(self.pattern_rows)
        if self.pattern_cols < 2 or self.pattern_rows < 2:
            raise ValueError("calib.pattern_cols/pattern_rows 每边至少 2 个内角点")
        self.square_mm = float(self.square_mm)
        if not math.isfinite(self.square_mm) or self.square_mm <= 0:
            raise ValueError("calib.square_mm 必须为正数")
        self.min_views = int(self.min_views)
        if self.min_views < 1:
            raise ValueError("calib.min_views 必须 >= 1")
        self.clahe = _parse_bool(self.clahe, "calib.clahe")
        self.calib_path = str(self.calib_path or "").strip()
        if not self.calib_path:
            raise ValueError("calib.calib_path 不能为空")


@dataclass
class SgbmConfig:
    min_disparity: int = 0
    # 64/96 是实时主线的推荐档位；128 留给近距离/高精度离线场景
    num_disparities: int = 96
    block_size: int = 5
    p1: int = 8 * 5 * 5
    p2: int = 32 * 5 * 5
    uniqueness_ratio: int = 10
    speckle_window_size: int = 150
    speckle_range: int = 2
    disp12_max_diff: int = 1
    mode: str = "sgbm_3way"
    lr_max_diff: float = 1.0
    texture_threshold: float = 6.0
    # 融合阶段是否再按「局部纹理」卡一道门。SGBM 自己已经按 texture_threshold
    # 过滤过；这里再卡一次会把通过左右一致性、只是纹理偏低的点也丢掉
    # （640×480 实测覆盖率 32% -> 16%）。默认关。
    fuse_texture_gate: bool = False
    min_valid_ratio: float = 0.05
    subpixel: bool = True
    # 视差后处理：median = 3x3/5x5 中值，去椒盐并补 1px 洞；
    # wls = 边缘感知加权最小二乘（需 opencv-contrib，慢）
    postprocess: str = "none"  # none | median | wls
    median_ksize: int = 3
    wls_lambda: float = 8000.0
    wls_sigma_color: float = 1.5
    # 视差范围：min_depth_m > 0 时按 f*B/Z 自动算 num_disparities（16 的倍数），
    # 解决"默认 96 只够测到 1 m"的近距盲区；0 = 用手写的 num_disparities
    min_depth_m: float = 0.0
    max_disparities: int = 256
    # 算力旋钮：scale<1 先降分辨率匹配，再上采样视差；roi_xywh 只算关注区域。
    # 归一化坐标 "x,y,w,h"（0~1），空串 = 全图。降分辨率时要求 min_disparity=0。
    scale: float = 1.0
    roi_xywh: str = ""
    # 学习型匹配器（阶段三）
    learned_backend: str = "none"  # none | onnx | tensorrt
    learned_model: str = ""
    learned_provider: str = "auto"     # auto | coreml | cuda | tensorrt | cpu
    learned_input_mode: str = "batch"  # batch(2x3xHxW) | concat(1x6xHxW)
    learned_input_size: str = ""       # 如 "640x480"；空 = 原图尺寸

    def __post_init__(self) -> None:
        self.fuse_texture_gate = _parse_bool(self.fuse_texture_gate, "sgbm.fuse_texture_gate")
        self.subpixel = _parse_bool(self.subpixel, "sgbm.subpixel")
        self.min_disparity = int(self.min_disparity)
        self.num_disparities = int(self.num_disparities)
        if self.min_disparity < 0:
            raise ValueError("sgbm.min_disparity 不能为负")
        if not math.isfinite(float(self.wls_lambda)) or not math.isfinite(float(self.wls_sigma_color)):
            raise ValueError("sgbm.wls_lambda / wls_sigma_color 需为有限正数")
        if not math.isfinite(float(self.min_depth_m)):
            raise ValueError("sgbm.min_depth_m 必须为有限数")
        if not math.isfinite(float(self.scale)):
            raise ValueError("sgbm.scale 必须为有限数")
        self.postprocess = str(self.postprocess).lower()
        if self.postprocess not in ("none", "median", "wls"):
            raise ValueError(f"sgbm.postprocess 需为 none/median/wls，当前 {self.postprocess!r}")
        if int(self.median_ksize) not in (3, 5):
            raise ValueError(f"sgbm.median_ksize 只能是 3 或 5，当前 {self.median_ksize}")
        if float(self.wls_lambda) <= 0.0 or float(self.wls_sigma_color) <= 0.0:
            raise ValueError("sgbm.wls_lambda / wls_sigma_color 需 > 0")
        if float(self.min_depth_m) < 0:
            raise ValueError("sgbm.min_depth_m 不能为负（0 = 不自动算视差范围）")
        if int(self.max_disparities) < 64 or int(self.max_disparities) % 16 != 0:
            raise ValueError("sgbm.max_disparities 需为 >=64 且是 16 的倍数")
        if not (0.0 < float(self.scale) <= 1.0):
            raise ValueError(f"sgbm.scale 必须在 (0,1] 内，当前 {self.scale}")
        if int(self.num_disparities) <= 0 or int(self.num_disparities) % 16 != 0:
            raise ValueError(f"sgbm.num_disparities 必须是 16 的倍数，当前 {self.num_disparities}")
        if self.min_disparity >= self.num_disparities:
            raise ValueError(
                f"sgbm.min_disparity={self.min_disparity} 必须小于 num_disparities={self.num_disparities}"
            )
        if self.scale != 1.0 and int(self.min_disparity) != 0:
            raise ValueError("sgbm.scale<1 时要求 min_disparity=0，避免视差尺度换算歧义")
        if self.roi_xywh:
            parts = [float(v) for v in str(self.roi_xywh).split(",")]
            if len(parts) != 4 or not (0 <= parts[0] < 1 and 0 <= parts[1] < 1
                                      and parts[2] > 0 and parts[3] > 0
                                      and parts[0] + parts[2] <= 1.0001
                                      and parts[1] + parts[3] <= 1.0001):
                raise ValueError(f"sgbm.roi_xywh 需为归一化 'x,y,w,h'，当前 {self.roi_xywh!r}")
        if str(self.learned_provider).lower() not in ("auto", "coreml", "cuda", "tensorrt", "cpu"):
            raise ValueError(
                f"sgbm.learned_provider 需为 auto/coreml/cuda/tensorrt/cpu，当前 {self.learned_provider!r}"
            )


@dataclass
class PointCloudConfig:
    """点云/ROS 2 发布参数（主线：点云 → 体素降采样 → 发布）。"""
    voxel_size_m: float = 0.03          # 0 = 不降采样；0.03 是机器人避障的起点
    max_depth_m: float = 6.0
    stride: int = 2                     # 像素采样步长，先稀疏再体素
    frame_id: str = "camera_left_optical"  # 光学系：x 右、y 下、z 前
    cloud_topic: str = "/stereo/points"
    objects_topic: str = "/stereo/objects"
    left_image_topic: str = "/stereo/left/image_rect"
    depth_topic: str = "/stereo/depth"
    camera_info_topic: str = "/stereo/left/camera_info"
    publish_rate_hz: float = 10.0

    def __post_init__(self) -> None:
        if float(self.voxel_size_m) < 0:
            raise ValueError(f"pointcloud.voxel_size_m 不能为负，当前 {self.voxel_size_m}")
        if int(self.stride) < 1:
            raise ValueError(f"pointcloud.stride 必须 >=1，当前 {self.stride}")
        if float(self.publish_rate_hz) <= 0:
            raise ValueError(f"pointcloud.publish_rate_hz 必须 >0，当前 {self.publish_rate_hz}")


@dataclass
class DetectConfig:
    backend: str = "auto"  # auto | yolo | color | none
    model_path: str = ""
    conf: float = 0.25
    imgsz: int = 640
    classes: Optional[str] = None  # 逗号分隔
    device: str = "auto"  # auto | 0(CUDA) | mps | cpu；.mlpackage 固定走 CoreML
    every: int = 1

    def __post_init__(self) -> None:
        if int(self.every) < 1:
            raise ValueError(f"detect.every 必须 >=1，当前 {self.every}")


@dataclass
class ObjectConfig:
    bbox_shrink: float = 0.15
    min_valid_ratio: float = 0.20
    min_pixels: int = 200
    # 物体级 3D 可靠性：框内深度的中位绝对偏差/IQR 超过阈值就标记为不可靠。
    max_depth_mad_m: float = 0.08
    max_depth_iqr_m: float = 0.15
    drop_unreliable: bool = False
    # 需要地面约束的类别；"*" 表示全部
    ground_classes: str = "object,box,cup,bottle,chair"
    ground_band: float = 0.45       # 取图像底部多少比例拟合地面（越大越能覆盖远处地面）
    ransac_iters: int = 300
    ransac_thresh_m: float = 0.02
    min_ground_points: int = 800
    snap_bottom: bool = True

    def __post_init__(self) -> None:
        self.drop_unreliable = _parse_bool(self.drop_unreliable, "objects.drop_unreliable")
        self.snap_bottom = _parse_bool(self.snap_bottom, "objects.snap_bottom")


@dataclass
class TemporalConfig:
    """静态场景视差时间滤波（IIR；默认关；会引入 1–2 帧延迟）。"""
    enabled: bool = False
    alpha: float = 0.5          # 新帧权重；1.0 等于不滤波
    warmup_frames: int = 3
    max_gap: int = 1
    jump_reset_px: float = 1.5  # 视差跳变超过它就采用新值，避免拖影
    hold_frames: int = 1        # 当前帧无效时沿用上一帧的帧数；0 表示不补洞

    def __post_init__(self) -> None:
        self.enabled = _parse_bool(self.enabled, "temporal.enabled")
        self.alpha = float(self.alpha)
        self.warmup_frames = int(self.warmup_frames)
        self.max_gap = int(self.max_gap)
        self.jump_reset_px = float(self.jump_reset_px)
        self.hold_frames = int(self.hold_frames)
        if not (0.0 < self.alpha <= 1.0):
            raise ValueError("temporal.alpha 必须在 (0,1] 内")
        if self.warmup_frames < 1:
            raise ValueError("temporal.warmup_frames 必须 >=1")
        if self.max_gap < 1:
            raise ValueError("temporal.max_gap 必须 >=1")
        if self.jump_reset_px < 0:
            raise ValueError("temporal.jump_reset_px 不能为负")
        if self.hold_frames < 0:
            raise ValueError("temporal.hold_frames 不能为负")


@dataclass
class MotionConfig:
    """静态相机运动检测（默认关；相机一动就会整幅误报）。"""
    enabled: bool = False
    diff_threshold: int = 25
    blur_ksize: int = 5
    min_area_px: int = 64
    background_alpha: float = 0.02
    warmup_frames: int = 5
    max_gap: int = 1
    dilate_iterations: int = 1

    def __post_init__(self) -> None:
        self.enabled = _parse_bool(self.enabled, "motion.enabled")
        self.diff_threshold = int(self.diff_threshold)
        self.blur_ksize = int(self.blur_ksize)
        self.min_area_px = int(self.min_area_px)
        self.background_alpha = float(self.background_alpha)
        self.warmup_frames = int(self.warmup_frames)
        self.max_gap = int(self.max_gap)
        self.dilate_iterations = int(self.dilate_iterations)
        if self.diff_threshold <= 0:
            raise ValueError("motion.diff_threshold 必须 > 0")
        if self.blur_ksize not in (0, 3, 5, 7):
            raise ValueError("motion.blur_ksize 只能取 0/3/5/7")
        if self.min_area_px < 0:
            raise ValueError("motion.min_area_px 不能为负")
        if not (0.0 < self.background_alpha <= 1.0):
            raise ValueError("motion.background_alpha 必须在 (0,1] 内")
        if self.warmup_frames < 1:
            raise ValueError("motion.warmup_frames 必须 >=1")
        if self.max_gap < 1:
            raise ValueError("motion.max_gap 必须 >=1")
        if self.dilate_iterations < 0:
            raise ValueError("motion.dilate_iterations 不能为负")


@dataclass
class ImuConfig:
    """IMU transport settings; off by default until the board is wired."""
    enabled: bool = False
    backend: str = "none"  # none | synthetic | icm45686
    spi_bus: int = 0
    spi_cs: int = 0
    spi_speed_hz: int = 4_000_000  # 2027-01-01 当前接线：4 MHz 稳定；8 MHz 出错
    odr_hz: int = 3200
    accel_range_g: int = 32
    gyro_range_dps: int = 4000
    max_fifo_records: int = 64
    gyro_ui_lpf: str = "odr/32"
    accel_ui_lpf: str = "odr/32"

    def __post_init__(self) -> None:
        self.enabled = _parse_bool(self.enabled, "imu.enabled")
        self.backend = str(self.backend).lower()
        self.gyro_ui_lpf = str(self.gyro_ui_lpf).strip().lower()
        self.accel_ui_lpf = str(self.accel_ui_lpf).strip().lower()
        self.spi_bus = int(self.spi_bus)
        self.spi_cs = int(self.spi_cs)
        self.spi_speed_hz = int(self.spi_speed_hz)
        self.odr_hz = int(self.odr_hz)
        self.accel_range_g = int(self.accel_range_g)
        self.gyro_range_dps = int(self.gyro_range_dps)
        self.max_fifo_records = int(self.max_fifo_records)
        if self.backend not in ("none", "synthetic", "icm45686"):
            raise ValueError(
                f"imu.backend={self.backend!r} 不支持；可选 none/synthetic/icm45686"
            )
        if self.enabled and self.backend == "none":
            raise ValueError("imu.enabled=true 时必须指定 imu.backend")
        if self.spi_bus < 0 or self.spi_cs < 0:
            raise ValueError("imu.spi_bus / imu.spi_cs 不能为负")
        if not 100_000 <= self.spi_speed_hz <= 24_000_000:
            raise ValueError("imu.spi_speed_hz 必须在 100k..24M 内")
        if self.odr_hz <= 0:
            raise ValueError("imu.odr_hz 必须 >0")
        if self.backend == "icm45686" and self.odr_hz not in (3200, 6400):
            raise ValueError("imu.backend=icm45686 时 odr_hz 只能是 3200 或 6400")
        if self.accel_range_g <= 0 or self.gyro_range_dps <= 0:
            raise ValueError("imu.accel_range_g / gyro_range_dps 必须 >0")
        if self.backend == "icm45686" and (self.accel_range_g != 32 or self.gyro_range_dps != 4000):
            raise ValueError("当前 ICM-45686 只配置 ±32 g / ±4000 dps")
        if not 1 <= self.max_fifo_records <= 128:
            raise ValueError("imu.max_fifo_records 必须在 1..128 内")
        lpf_values = ("bypass", "odr/4", "odr/8", "odr/16", "odr/32", "odr/64", "odr/128")
        if self.gyro_ui_lpf not in lpf_values:
            raise ValueError(f"imu.gyro_ui_lpf={self.gyro_ui_lpf!r} 不支持；可选 {list(lpf_values)}")
        if self.accel_ui_lpf not in lpf_values:
            raise ValueError(f"imu.accel_ui_lpf={self.accel_ui_lpf!r} 不支持；可选 {list(lpf_values)}")


@dataclass
class ProofConfig:
    """验证用真值（仅离线合成/已知距离场景有）。"""
    enabled: bool = False
    target_depths_m: str = "0.65,1.00,1.50"

    def __post_init__(self) -> None:
        self.enabled = _parse_bool(self.enabled, "proof.enabled")


@dataclass
class AppConfig:
    camera: CameraConfig = field(default_factory=CameraConfig)
    sync: SyncConfig = field(default_factory=SyncConfig)
    stream: StreamConfig = field(default_factory=StreamConfig)
    calib: CalibConfig = field(default_factory=CalibConfig)
    sgbm: SgbmConfig = field(default_factory=SgbmConfig)
    detect: DetectConfig = field(default_factory=DetectConfig)
    objects: ObjectConfig = field(default_factory=ObjectConfig)
    pointcloud: PointCloudConfig = field(default_factory=PointCloudConfig)
    temporal: TemporalConfig = field(default_factory=TemporalConfig)
    motion: MotionConfig = field(default_factory=MotionConfig)
    imu: ImuConfig = field(default_factory=ImuConfig)
    proof: ProofConfig = field(default_factory=ProofConfig)
    # 合成场景（无相机时使用）
    scene: Dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# 反序列化：dict -> dataclass（只认已知字段，拼错立即报错）
# --------------------------------------------------------------------------- #
def _construct(cls: Type[T], data: Mapping[str, Any]) -> T:
    if not is_dataclass(cls):
        raise TypeError(f"{cls} 不是 dataclass")
    if not isinstance(data, Mapping):
        raise ValueError(f"{cls.__name__} 配置必须是映射，收到 {type(data).__name__}")
    known = {f.name: f for f in fields(cls)}
    hints = get_type_hints(cls)
    unknown = set(data) - set(known)
    if unknown:
        raise ValueError(f"{cls.__name__} 未知配置项: {sorted(unknown)}")
    kwargs: Dict[str, Any] = {}
    for name, f in known.items():
        if name not in data:
            continue
        value = data[name]
        hint = hints.get(name, f.type)
        if is_dataclass(hint):
            kwargs[name] = _construct(hint, value)
        else:
            kwargs[name] = value
    return cls(**kwargs)  # type: ignore[call-arg]


def _with_defaults(cls: Type[T], data: Mapping[str, Any]) -> Dict[str, Any]:
    """递归合并：默认值 + 用户覆盖。"""
    merged = asdict(cls())  # type: ignore[call-arg]
    for key, value in data.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, Mapping):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


def load_config(path: Optional[str | Path] = None, overrides: Optional[Mapping[str, Any]] = None) -> AppConfig:
    """读取 YAML/JSON 配置并与默认值合并。"""
    data: Dict[str, Any] = {}
    if path is not None:
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        if p.suffix.lower() in (".yaml", ".yml"):
            import yaml

            try:
                loaded = yaml.safe_load(text)
            except yaml.YAMLError as exc:
                raise ValueError(f"配置文件不是合法 YAML: {p}: {exc}") from exc
            # 只有空文件/纯注释才视为空配置；显式 YAML null/[] 必须按顶层映射错误处理。
            if loaded is None:
                has_content = any(
                    line.split("#", 1)[0].strip() for line in text.splitlines()
                )
                data = {} if not has_content else loaded
            else:
                data = loaded
        else:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"配置文件不是合法 JSON: {p}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"配置文件顶层必须是映射: {p}")
    if overrides:
        # 父路径先于子路径应用：若同时给出父级标量与子级路径，必定触发清晰冲突错误。
        for key in sorted(overrides, key=lambda k: (str(k).count("."), str(k))):
            if not isinstance(key, str):
                raise ValueError(f"配置覆盖键必须是字符串: {key!r}")
            _deep_update(data, key.split("."), overrides[key])
    merged = _with_defaults(AppConfig, data)
    return _construct(AppConfig, merged)


def _deep_update(target: Dict[str, Any], path: list[str], value: Any) -> None:
    if not path:
        raise ValueError("配置覆盖路径不能为空")
    cur = target
    for key in path[:-1]:
        nxt = cur.get(key)
        if nxt is None:
            nxt = {}
            cur[key] = nxt
        elif not isinstance(nxt, dict):
            raise ValueError(
                f"配置路径 {'.'.join(path)} 冲突：{key!r} 不是映射"
            )
        cur = nxt
    cur[path[-1]] = value


def config_to_dict(cfg: AppConfig) -> Dict[str, Any]:
    return asdict(cfg)


def dump_config(cfg: AppConfig, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix.lower() in (".yaml", ".yml"):
        import yaml

        p.write_text(yaml.safe_dump(asdict(cfg), allow_unicode=True, sort_keys=False), encoding="utf-8")
    else:
        p.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
