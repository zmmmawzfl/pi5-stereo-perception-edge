"""AT8236 双路有刷电机驱动的 YAML 配置加载与校验。

本模块只做配置解析/校验以及运行模式（dry-run / 真实输出）的判定，不导入
lgpio/zmq，也不触碰 GPIO；cmd_vel_drive 与 motor_probe 共用同一份配置对象。

配置格式见 configs/drive/motor_at8236.yaml 与 docs/motor_drive.md。
任何文件/YAML/类型/范围错误都抛 DriveConfigError（ValueError 子类），
错误消息带文件路径与字段路径（如 drive.pins.left.in1）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping, NoReturn, Optional, Union

import yaml

#: 默认配置路径（相对仓库根目录 raspberry-pi/；不要把电机配置放在 configs/ 顶层，
#: 那里是相机配置目录，会被 tests/test_config_fixes.py 当作相机配置遍历加载）。
DEFAULT_CONFIG_PATH = "configs/drive/motor_at8236.yaml"

VALID_BACKENDS = ("dry", "lgpio")

PWM_FREQUENCY_MIN_HZ = 0.1
PWM_FREQUENCY_MAX_HZ = 10000.0

GPIO_MIN = 0
GPIO_MAX = 53
#: 禁止用于电机/编码器的 GPIO：0/1（保留）、8-11（SPI0/IMU）、12/13（内核 pwm-2chan）。
RESERVED_GPIO_REASONS = {
    0: "GPIO0 为保留引脚（ID EEPROM 等）",
    1: "GPIO1 为保留引脚（ID EEPROM 等）",
    8: "GPIO8 为 SPI0/IMU 保留",
    9: "GPIO9 为 SPI0/IMU 保留",
    10: "GPIO10 为 SPI0/IMU 保留",
    11: "GPIO11 为 SPI0/IMU 保留",
    12: "GPIO12 为内核 pwm-2chan 保留",
    13: "GPIO13 为内核 pwm-2chan 保留",
}
RESERVED_GPIO = frozenset(RESERVED_GPIO_REASONS)

_TOP_KEYS = frozenset({"drive"})
_REQUIRED_DRIVE_KEYS = (
    "backend",
    "enable_motors",
    "pwm_frequency_hz",
    "max_duty",
    "deadband",
    "ramp_s",
    "timeout_s",
    "max_linear_mps",
    "max_angular_rps",
    "left_invert",
    "right_invert",
    "pins",
    "geometry",
)
_OPTIONAL_DRIVE_KEYS = ("encoders",)
_DRIVE_KEYS = frozenset(_REQUIRED_DRIVE_KEYS + _OPTIONAL_DRIVE_KEYS)
_PIN_KEYS = frozenset({"left", "right"})
_MOTOR_PIN_KEYS = frozenset({"in1", "in2"})
_ENCODER_PIN_KEYS = frozenset({"a", "b"})
_GEOMETRY_KEYS = frozenset({"wheel_radius_m", "track_width_m", "max_wheel_speed_mps"})


class DriveConfigError(ValueError):
    """电机配置/参数错误；消息包含文件路径或字段路径。"""


@dataclass(frozen=True)
class MotorPinConfig:
    """单路电机两个方向控制脚：in1=A/B IN1，in2=A/B IN2。"""

    in1: int
    in2: int


@dataclass(frozen=True)
class DrivePinConfig:
    left: MotorPinConfig
    right: MotorPinConfig


@dataclass(frozen=True)
class EncoderPinConfig:
    """编码器 A/B 相引脚（仅预留；MD-AT8236 V1.0 无编码器输出，本轮软件不读取）。"""

    a: int
    b: int


@dataclass(frozen=True)
class DriveEncoderConfig:
    left: EncoderPinConfig
    right: EncoderPinConfig


@dataclass(frozen=True)
class GeometryConfig:
    """底盘几何与轮速上限（占位值，必须按实车实测后修改）。"""

    wheel_radius_m: float
    track_width_m: float
    max_wheel_speed_mps: float


@dataclass(frozen=True)
class DriveConfig:
    """解析并校验后的完整电机驱动配置（不可变）。"""

    backend: str
    enable_motors: bool
    pwm_frequency_hz: float
    max_duty: float
    deadband: float
    ramp_s: float
    timeout_s: float
    max_linear_mps: float
    max_angular_rps: float
    left_invert: bool
    right_invert: bool
    pins: DrivePinConfig
    geometry: GeometryConfig
    encoders: Optional[DriveEncoderConfig] = None

    def as_dict(self) -> dict:
        """转成可 JSON 序列化的普通 dict（用于启动摘要/测试）。"""
        return {
            "backend": self.backend,
            "enable_motors": self.enable_motors,
            "pwm_frequency_hz": self.pwm_frequency_hz,
            "max_duty": self.max_duty,
            "deadband": self.deadband,
            "ramp_s": self.ramp_s,
            "timeout_s": self.timeout_s,
            "max_linear_mps": self.max_linear_mps,
            "max_angular_rps": self.max_angular_rps,
            "left_invert": self.left_invert,
            "right_invert": self.right_invert,
            "pins": {
                "left": {"in1": self.pins.left.in1, "in2": self.pins.left.in2},
                "right": {"in1": self.pins.right.in1, "in2": self.pins.right.in2},
            },
            "encoders": None if self.encoders is None else {
                "left": {"a": self.encoders.left.a, "b": self.encoders.left.b},
                "right": {"a": self.encoders.right.a, "b": self.encoders.right.b},
            },
            "geometry": {
                "wheel_radius_m": self.geometry.wheel_radius_m,
                "track_width_m": self.geometry.track_width_m,
                "max_wheel_speed_mps": self.geometry.max_wheel_speed_mps,
            },
        }


@dataclass(frozen=True)
class RuntimeMode:
    """实际生效的 backend 与是否 armed（允许真实输出）。"""

    backend: str
    armed: bool


def _fail(path: str, message: str) -> NoReturn:
    raise DriveConfigError(f"{path}: {message}")


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader 变体：拒绝重复键，避免同一字段被静默覆盖。"""


def _construct_mapping_unique(loader: yaml.SafeLoader, node: yaml.MappingNode,
                              deep: bool = False) -> dict:
    loader.flatten_mapping(node)
    mapping: dict = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise DriveConfigError(f"YAML 映射键不可哈希: {key!r}") from exc
        if duplicate:
            raise DriveConfigError(
                f"YAML 重复键 {key!r}（第 {key_node.start_mark.line + 1} 行）")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping_unique,
)


def _expect_mapping(value: Any, path: str) -> Mapping:
    if not isinstance(value, Mapping):
        _fail(path, f"必须是 mapping（键值表），收到 {type(value).__name__}: {value!r}")
    return value


def _reject_unknown(mapping: Mapping, allowed: frozenset, path: str) -> None:
    unknown = [key for key in mapping if not isinstance(key, str) or key not in allowed]
    if unknown:
        allowed_text = ", ".join(sorted(allowed))
        _fail(path, f"未知字段 {unknown!r}（允许字段: {allowed_text}）")


def _get(mapping: Mapping, key: str, path: str) -> Any:
    if key not in mapping:
        _fail(f"{path}.{key}", "缺少必填字段")
    return mapping[key]


def _get_mapping(mapping: Mapping, key: str, path: str) -> Mapping:
    value = _get(mapping, key, path)
    return _expect_mapping(value, f"{path}.{key}")


def _bool(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        _fail(path, f"必须是布尔值 true/false，收到 {value!r}（{type(value).__name__}）")
    return value


def _number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(path, f"必须是有限数值（int/float），收到 {value!r}（{type(value).__name__}）")
    number = float(value)
    if not math.isfinite(number):
        _fail(path, f"必须是有限数值，收到 {value!r}")
    return number


def _check_number(value: Any, path: str, *,
                  low: Optional[float] = None, high: Optional[float] = None,
                  low_inclusive: bool = True, high_inclusive: bool = True,
                  low_message: str = "", high_message: str = "") -> float:
    number = _number(value, path)
    if low is not None:
        if low_inclusive and number < low:
            _fail(path, f"{low_message or f'必须 >= {low}'}，收到 {number}")
        if not low_inclusive and number <= low:
            _fail(path, f"{low_message or f'必须 > {low}'}，收到 {number}")
    if high is not None:
        if high_inclusive and number > high:
            _fail(path, f"{high_message or f'必须 <= {high}'}，收到 {number}")
        if not high_inclusive and number >= high:
            _fail(path, f"{high_message or f'必须 < {high}'}，收到 {number}")
    return number


def _number_in_range(mapping: Mapping, key: str, path: str, *,
                     low: Optional[float] = None, high: Optional[float] = None,
                     low_inclusive: bool = True, high_inclusive: bool = True,
                     low_message: str = "", high_message: str = "") -> float:
    return _check_number(
        _get(mapping, key, path), f"{path}.{key}",
        low=low, high=high, low_inclusive=low_inclusive,
        high_inclusive=high_inclusive, low_message=low_message,
        high_message=high_message)


def _pin(value: Any, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(path, f"GPIO 引脚必须是整数，收到 {value!r}（{type(value).__name__}）")
    if not (GPIO_MIN <= value <= GPIO_MAX):
        _fail(path, f"GPIO 引脚必须在 {GPIO_MIN}..{GPIO_MAX} 范围内，收到 {value}")
    reason = RESERVED_GPIO_REASONS.get(value)
    if reason is not None:
        _fail(path, f"{reason}，禁止用于电机/编码器")
    return value


def _parse_motor_pins(mapping: Mapping, path: str) -> MotorPinConfig:
    mapping = _expect_mapping(mapping, path)
    _reject_unknown(mapping, _MOTOR_PIN_KEYS, path)
    in1 = _pin(_get(mapping, "in1", path), f"{path}.in1")
    in2 = _pin(_get(mapping, "in2", path), f"{path}.in2")
    if in1 == in2:
        _fail(f"{path}.in2", f"GPIO{in2} 与 {path}.in1 重复；同一路电机的 in1/in2 必须不同")
    return MotorPinConfig(in1=in1, in2=in2)


def _parse_pins(value: Any) -> DrivePinConfig:
    path = "drive.pins"
    mapping = _expect_mapping(value, path)
    _reject_unknown(mapping, _PIN_KEYS, path)
    left = _parse_motor_pins(_get(mapping, "left", path), f"{path}.left")
    right = _parse_motor_pins(_get(mapping, "right", path), f"{path}.right")
    seen: dict = {}
    for side, pins in (("left", left), ("right", right)):
        for field, gpio in (("in1", pins.in1), ("in2", pins.in2)):
            where = f"{path}.{side}.{field}"
            if gpio in seen:
                _fail(where, f"GPIO{gpio} 与 {seen[gpio]} 重复；4 个电机引脚必须互不相同")
            seen[gpio] = where
    return DrivePinConfig(left=left, right=right)


def _parse_encoders(value: Any, motor_pins: DrivePinConfig) -> DriveEncoderConfig:
    path = "drive.encoders"
    mapping = _expect_mapping(value, path)
    _reject_unknown(mapping, _PIN_KEYS, path)
    seen: dict = {
        motor_pins.left.in1: "drive.pins.left.in1",
        motor_pins.left.in2: "drive.pins.left.in2",
        motor_pins.right.in1: "drive.pins.right.in1",
        motor_pins.right.in2: "drive.pins.right.in2",
    }
    result = {}
    for side in ("left", "right"):
        side_path = f"{path}.{side}"
        side_mapping = _expect_mapping(_get(mapping, side, path), side_path)
        _reject_unknown(side_mapping, _ENCODER_PIN_KEYS, side_path)
        pins = {}
        for field in ("a", "b"):
            where = f"{side_path}.{field}"
            gpio = _pin(_get(side_mapping, field, side_path), where)
            if gpio in seen:
                _fail(where, f"GPIO{gpio} 与 {seen[gpio]} 重复；编码器引脚不能与电机或彼此冲突")
            seen[gpio] = where
            pins[field] = gpio
        result[side] = EncoderPinConfig(a=pins["a"], b=pins["b"])
    return DriveEncoderConfig(left=result["left"], right=result["right"])


def _parse_geometry(value: Any) -> GeometryConfig:
    path = "drive.geometry"
    mapping = _expect_mapping(value, path)
    _reject_unknown(mapping, _GEOMETRY_KEYS, path)
    wheel_radius_m = _number_in_range(
        mapping, "wheel_radius_m", path, low=0.0, low_inclusive=False,
        low_message="必须 > 0（轮胎半径，单位 m）")
    track_width_m = _number_in_range(
        mapping, "track_width_m", path, low=0.0, low_inclusive=False,
        low_message="必须 > 0（两轮中心距，单位 m）")
    max_wheel_speed_mps = _number_in_range(
        mapping, "max_wheel_speed_mps", path, low=0.0, low_inclusive=False,
        low_message="必须 > 0（单轮线速度上限，单位 m/s）")
    return GeometryConfig(
        wheel_radius_m=wheel_radius_m,
        track_width_m=track_width_m,
        max_wheel_speed_mps=max_wheel_speed_mps,
    )


def _validate_loaded(data: Any) -> DriveConfig:
    root = _expect_mapping(data, "<root>")
    _reject_unknown(root, _TOP_KEYS, "<root>")
    drive = _expect_mapping(_get(root, "drive", "<root>"), "drive")
    _reject_unknown(drive, _DRIVE_KEYS, "drive")
    for key in _REQUIRED_DRIVE_KEYS:
        if key not in drive:
            _fail(f"drive.{key}", "缺少必填字段")

    backend = _get(drive, "backend", "drive")
    if not isinstance(backend, str) or backend not in VALID_BACKENDS:
        _fail("drive.backend", f"必须是 'dry' 或 'lgpio'，收到 {backend!r}")

    enable_motors = _bool(_get(drive, "enable_motors", "drive"), "drive.enable_motors")
    pwm_frequency_hz = _number_in_range(
        drive, "pwm_frequency_hz", "drive", low=0.1, high=10000.0,
        low_message="必须在 0.1..10000 Hz 范围内",
        high_message="必须在 0.1..10000 Hz 范围内")
    max_duty = _number_in_range(
        drive, "max_duty", "drive", low=0.0, high=1.0, low_inclusive=False,
        low_message="必须满足 0 < max_duty <= 1",
        high_message="必须满足 0 < max_duty <= 1")
    deadband = _number_in_range(
        drive, "deadband", "drive", low=0.0,
        high=1.0, high_inclusive=False,
        low_message="必须满足 0 <= deadband < 1（占空比死区比例）",
        high_message="必须满足 0 <= deadband < 1（占空比死区比例）")
    ramp_s = _number_in_range(
        drive, "ramp_s", "drive", low=0.0,
        low_message="必须 >= 0（0 表示不限制）")
    timeout_s = _number_in_range(
        drive, "timeout_s", "drive", low=0.0,
        low_message="必须 >= 0（0 表示关闭看门狗，仅调试）")
    max_linear_mps = _number_in_range(
        drive, "max_linear_mps", "drive", low=0.0, low_inclusive=False,
        low_message="必须 > 0")
    max_angular_rps = _number_in_range(
        drive, "max_angular_rps", "drive", low=0.0, low_inclusive=False,
        low_message="必须 > 0")
    left_invert = _bool(_get(drive, "left_invert", "drive"), "drive.left_invert")
    right_invert = _bool(_get(drive, "right_invert", "drive"), "drive.right_invert")

    pins = _parse_pins(_get(drive, "pins", "drive"))
    geometry = _parse_geometry(_get(drive, "geometry", "drive"))
    encoders = None
    if "encoders" in drive:
        encoders = _parse_encoders(drive["encoders"], pins)

    return DriveConfig(
        backend=backend,
        enable_motors=enable_motors,
        pwm_frequency_hz=pwm_frequency_hz,
        max_duty=max_duty,
        deadband=deadband,
        ramp_s=ramp_s,
        timeout_s=timeout_s,
        max_linear_mps=max_linear_mps,
        max_angular_rps=max_angular_rps,
        left_invert=left_invert,
        right_invert=right_invert,
        pins=pins,
        geometry=geometry,
        encoders=encoders,
    )


def load_drive_config(path: Union[str, Path] = DEFAULT_CONFIG_PATH) -> DriveConfig:
    """读取并严格校验电机 YAML 配置。

    文件不存在/不可读、YAML 语法错误、重复键、未知字段、缺字段、类型或范围
    错误都会抛出 DriveConfigError（ValueError 子类），消息带文件与字段路径。
    """
    config_path = Path(path).expanduser()
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DriveConfigError(f"{config_path}: 无法读取配置文件: {exc}") from exc
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)
    except DriveConfigError as exc:
        raise DriveConfigError(f"{config_path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise DriveConfigError(f"{config_path}: YAML 解析失败: {exc}") from exc
    try:
        return _validate_loaded(data)
    except DriveConfigError as exc:
        raise DriveConfigError(f"{config_path}: {exc}") from exc


def apply_overrides(cfg: DriveConfig, *, backend: Optional[str] = None,
                    pwm_frequency_hz: Optional[float] = None,
                    max_duty: Optional[float] = None,
                    deadband: Optional[float] = None,
                    ramp_s: Optional[float] = None,
                    timeout_s: Optional[float] = None,
                    max_linear_mps: Optional[float] = None,
                    max_angular_rps: Optional[float] = None,
                    left_invert: Optional[bool] = None,
                    right_invert: Optional[bool] = None) -> DriveConfig:
    """用命令行覆盖值生成新的 DriveConfig（None=沿用 YAML）；校验规则与 YAML 一致。"""
    if backend is not None:
        if not isinstance(backend, str) or backend not in VALID_BACKENDS:
            raise DriveConfigError(
                f"drive.backend: 必须是 'dry' 或 'lgpio'，收到 {backend!r}")
    if pwm_frequency_hz is not None:
        pwm_frequency_hz = _check_number(
            pwm_frequency_hz, "drive.pwm_frequency_hz",
            low=PWM_FREQUENCY_MIN_HZ, high=PWM_FREQUENCY_MAX_HZ,
            low_message=f"必须在 {PWM_FREQUENCY_MIN_HZ}..{PWM_FREQUENCY_MAX_HZ:g} Hz 范围内",
            high_message=f"必须在 {PWM_FREQUENCY_MIN_HZ}..{PWM_FREQUENCY_MAX_HZ:g} Hz 范围内")
    if max_duty is not None:
        max_duty = _check_number(
            max_duty, "drive.max_duty", low=0.0, high=1.0, low_inclusive=False,
            low_message="必须满足 0 < max_duty <= 1",
            high_message="必须满足 0 < max_duty <= 1")
    if deadband is not None:
        deadband = _check_number(
            deadband, "drive.deadband", low=0.0,
            high=1.0, high_inclusive=False,
            low_message="必须满足 0 <= deadband < 1（占空比死区比例）",
            high_message="必须满足 0 <= deadband < 1（占空比死区比例）")
    if ramp_s is not None:
        ramp_s = _check_number(
            ramp_s, "drive.ramp_s", low=0.0,
            low_message="必须 >= 0（0 表示不限制）")
    if timeout_s is not None:
        timeout_s = _check_number(
            timeout_s, "drive.timeout_s", low=0.0,
            low_message="必须 >= 0（0 表示关闭看门狗，仅调试）")
    if max_linear_mps is not None:
        max_linear_mps = _check_number(
            max_linear_mps, "drive.max_linear_mps", low=0.0, low_inclusive=False,
            low_message="必须 > 0")
    if max_angular_rps is not None:
        max_angular_rps = _check_number(
            max_angular_rps, "drive.max_angular_rps", low=0.0, low_inclusive=False,
            low_message="必须 > 0")
    if left_invert is not None and not isinstance(left_invert, bool):
        raise DriveConfigError(
            f"drive.left_invert: 必须是布尔值 true/false，收到 {left_invert!r}")
    if right_invert is not None and not isinstance(right_invert, bool):
        raise DriveConfigError(
            f"drive.right_invert: 必须是布尔值 true/false，收到 {right_invert!r}")
    changes: dict = {}
    for name, value in (
        ("backend", backend),
        ("pwm_frequency_hz", pwm_frequency_hz),
        ("max_duty", max_duty),
        ("deadband", deadband),
        ("ramp_s", ramp_s),
        ("timeout_s", timeout_s),
        ("max_linear_mps", max_linear_mps),
        ("max_angular_rps", max_angular_rps),
        ("left_invert", left_invert),
        ("right_invert", right_invert),
    ):
        if value is not None:
            changes[name] = value
    return replace(cfg, **changes) if changes else cfg

def resolve_runtime_mode(cfg: DriveConfig, *, backend_override: Optional[str] = None,
                         enable: bool = False) -> RuntimeMode:
    """判定实际 backend 与是否 armed；不满足安全联锁时抛 DriveConfigError。

    真实输出（armed=True）必须同时满足：
      1. 生效 backend == "lgpio"（--backend lgpio 或 YAML backend: lgpio）；
      2. 命令行显式 --enable；
      3. YAML 显式 enable_motors: true（默认 false，双保险）。
    默认配置（dry + enable_motors:false）永远只做 dry-run，不触碰 GPIO。
    """
    backend = cfg.backend if backend_override is None else backend_override
    if backend not in VALID_BACKENDS:
        raise DriveConfigError(
            f"--backend: 必须是 'dry' 或 'lgpio'，收到 {backend!r}")
    if enable and backend != "lgpio":
        raise DriveConfigError(
            "--enable 只能与 backend=lgpio 一起使用；当前 backend=dry（dry-run 不会驱动电机）。"
            "请去掉 --enable；若要真实输出，请显式 --backend lgpio，并把配置（默认 "
            f"{DEFAULT_CONFIG_PATH}）的 enable_motors 改为 true")
    if backend == "lgpio":
        if not enable:
            raise DriveConfigError(
                "backend=lgpio 但命令行未指定 --enable：拒绝真实输出（安全）。"
                "如只需链路/逻辑测试请用 --backend dry")
        if not cfg.enable_motors:
            raise DriveConfigError(
                "配置 drive.enable_motors 为 false：真实输出要求把配置（默认 "
                f"{DEFAULT_CONFIG_PATH}）中的 enable_motors 改为 true，且命令行显式 --enable"
                "（双重保险）。如只需 dry-run 请用 --backend dry")
        return RuntimeMode(backend="lgpio", armed=True)
    return RuntimeMode(backend="dry", armed=False)
