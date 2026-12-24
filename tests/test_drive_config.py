"""pi.drive.config 的 YAML 加载/校验、命令行覆盖与真实输出安全联锁测试。

不触碰 GPIO / lgpio / zmq；只验证纯配置逻辑。
"""
import contextlib
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

import yaml

from pi.drive.config import (
    DEFAULT_CONFIG_PATH,
    DriveConfig,
    DriveConfigError,
    RESERVED_GPIO,
    RuntimeMode,
    apply_overrides,
    load_drive_config,
    resolve_runtime_mode,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / DEFAULT_CONFIG_PATH
BASE_DATA = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

REQUIRED_DRIVE_KEYS = (
    "backend", "enable_motors", "pwm_frequency_hz", "max_duty", "deadband",
    "ramp_s", "timeout_s", "max_linear_mps", "max_angular_rps",
    "left_invert", "right_invert", "pins", "geometry",
)
NUMERIC_DRIVE_FIELDS = (
    "pwm_frequency_hz", "max_duty", "deadband", "ramp_s", "timeout_s",
    "max_linear_mps", "max_angular_rps",
)
GEOMETRY_FIELDS = ("wheel_radius_m", "track_width_m", "max_wheel_speed_mps")


def _set_path(data, keys, value):
    node = data
    for key in keys[:-1]:
        node = node[key]
    node[keys[-1]] = value


def _del_path(data, keys):
    node = data
    for key in keys[:-1]:
        node = node[key]
    del node[keys[-1]]


class _ConfigTestMixin:
    """用默认配置的深拷贝派生临时 YAML，避免重复样板。"""

    def load_data(self, data):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(
                yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                encoding="utf-8")
            return load_drive_config(path)

    def load_text(self, text):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(text, encoding="utf-8")
            return load_drive_config(path)

    def assert_invalid_data(self, data, *contains):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(
                yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                load_drive_config(path)
            self.assertIsInstance(ctx.exception, DriveConfigError)
            self.assertIsInstance(ctx.exception, ValueError)
            msg = str(ctx.exception)
            self.assertIn(str(path), msg, "错误消息应包含配置文件路径")
            for token in contains:
                self.assertIn(token, msg)
            return msg

    def assert_invalid_text(self, text, *contains):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(DriveConfigError) as ctx:
                load_drive_config(path)
            msg = str(ctx.exception)
            self.assertIn(str(path), msg)
            for token in contains:
                self.assertIn(token, msg)
            return msg

    def load_with(self, keys, value):
        data = copy.deepcopy(BASE_DATA)
        _set_path(data, keys, value)
        return self.load_data(data)

    def reject_with(self, keys, value, *contains):
        data = copy.deepcopy(BASE_DATA)
        _set_path(data, keys, value)
        return self.assert_invalid_data(data, *contains)

    def reject_mutated(self, mutate, *contains):
        data = copy.deepcopy(BASE_DATA)
        mutate(data)
        return self.assert_invalid_data(data, *contains)

    def assert_accepts(self, keys, value):
        cfg = self.load_with(keys, value)
        self.assertIsInstance(cfg, DriveConfig)
        return cfg


class DefaultConfigTest(_ConfigTestMixin, unittest.TestCase):
    def test_default_config_path_and_location(self):
        self.assertEqual(DEFAULT_CONFIG_PATH, "configs/drive/motor_at8236.yaml")
        self.assertTrue(CONFIG_PATH.is_file())
        # 不能放在 configs/ 顶层：tests/test_config_fixes.py 会把 configs/*.yaml 当相机配置加载
        self.assertFalse((ROOT / "configs" / "motor_at8236.yaml").exists())
        self.assertEqual(CONFIG_PATH.parent.name, "drive")

    def test_default_config_values(self):
        cfg = load_drive_config(CONFIG_PATH)
        self.assertIsInstance(cfg, DriveConfig)
        self.assertEqual(cfg.backend, "dry")
        self.assertIs(cfg.enable_motors, False)
        self.assertEqual(cfg.pwm_frequency_hz, 500.0)
        self.assertEqual(cfg.max_duty, 0.85)
        self.assertEqual(cfg.deadband, 0.0)
        self.assertEqual(cfg.ramp_s, 0.0)
        self.assertEqual(cfg.timeout_s, 0.6)
        self.assertEqual(cfg.max_linear_mps, 0.35)
        self.assertEqual(cfg.max_angular_rps, 1.2)
        self.assertIs(cfg.left_invert, False)
        self.assertIs(cfg.right_invert, False)
        self.assertEqual((cfg.pins.left.in1, cfg.pins.left.in2), (17, 18))
        self.assertEqual((cfg.pins.right.in1, cfg.pins.right.in2), (22, 23))
        self.assertEqual((cfg.encoders.left.a, cfg.encoders.left.b), (20, 21))
        self.assertEqual((cfg.encoders.right.a, cfg.encoders.right.b), (26, 27))
        self.assertEqual(
            (cfg.geometry.wheel_radius_m, cfg.geometry.track_width_m,
             cfg.geometry.max_wheel_speed_mps),
            (0.0325, 0.16, 0.35))
        for value in (cfg.pwm_frequency_hz, cfg.max_duty, cfg.deadband,
                      cfg.ramp_s, cfg.timeout_s, cfg.max_linear_mps,
                      cfg.max_angular_rps, cfg.geometry.wheel_radius_m,
                      cfg.geometry.track_width_m, cfg.geometry.max_wheel_speed_mps):
            self.assertIsInstance(value, float)

    def test_default_config_loads_via_default_relative_path(self):
        with contextlib.chdir(ROOT):
            cfg = load_drive_config()
        self.assertEqual(cfg.backend, "dry")

    def test_default_config_is_fail_safe(self):
        cfg = load_drive_config(CONFIG_PATH)
        mode = resolve_runtime_mode(cfg)
        self.assertEqual(mode, RuntimeMode(backend="dry", armed=False))
        self.assertFalse(mode.armed)
        # 默认配置下即使显式 --backend lgpio --enable 也拒绝：enable_motors 仍为 false
        with self.assertRaises(DriveConfigError) as ctx:
            resolve_runtime_mode(cfg, backend_override="lgpio", enable=True)
        msg = str(ctx.exception)
        self.assertIn("enable_motors", msg)
        self.assertIn("configs/drive/motor_at8236.yaml", msg)

    def test_as_dict_is_json_serializable_and_complete(self):
        cfg = load_drive_config(CONFIG_PATH)
        d = cfg.as_dict()
        json.dumps(d)
        self.assertEqual(d["backend"], "dry")
        self.assertEqual(d["enable_motors"], False)
        self.assertEqual(d["pins"], {
            "left": {"in1": 17, "in2": 18},
            "right": {"in1": 22, "in2": 23},
        })
        self.assertEqual(d["encoders"], {
            "left": {"a": 20, "b": 21},
            "right": {"a": 26, "b": 27},
        })
        self.assertEqual(d["geometry"], {
            "wheel_radius_m": 0.0325,
            "track_width_m": 0.16,
            "max_wheel_speed_mps": 0.35,
        })

    def test_encoders_optional(self):
        data = copy.deepcopy(BASE_DATA)
        del data["drive"]["encoders"]
        cfg = self.load_data(data)
        self.assertIsNone(cfg.encoders)
        self.assertIsNone(cfg.as_dict()["encoders"])


class TopLevelAndYamlTest(_ConfigTestMixin, unittest.TestCase):
    def test_top_level_must_be_mapping(self):
        for text in ("", "[]", "- a\n- b\n", "drive", "123", "null", "true"):
            with self.subTest(text=text):
                self.assert_invalid_text(text, "<root>")

    def test_missing_drive_section(self):
        self.assert_invalid_data({}, "drive")
        self.assert_invalid_data({"other": {}}, "other")

    def test_unknown_top_level_key_rejected(self):
        data = copy.deepcopy(BASE_DATA)
        data["motor"] = {"backend": "dry"}
        self.assert_invalid_data(data, "<root>", "motor")

    def test_yaml_syntax_error(self):
        text = CONFIG_PATH.read_text(encoding="utf-8")
        self.assert_invalid_text(text.replace("drive:", "drive: [", 1), "YAML")

    def test_duplicate_key_rejected(self):
        text = CONFIG_PATH.read_text(encoding="utf-8")
        bad = text.replace("  max_duty: 0.85",
                           "  max_duty: 0.85\n  max_duty: 0.5", 1)
        self.assertNotEqual(bad, text)
        self.assert_invalid_text(bad, "重复键", "max_duty")

    def test_multi_document_yaml_rejected(self):
        text = CONFIG_PATH.read_text(encoding="utf-8")
        self.assert_invalid_text(text + "\n---\ndrive: {}\n", "YAML")

    def test_missing_file_raises_value_error_with_path(self):
        missing = ROOT / "configs" / "drive" / "no_such_motor_config.yaml"
        with self.assertRaises(DriveConfigError) as ctx:
            load_drive_config(missing)
        self.assertIn(str(missing), str(ctx.exception))
        self.assertIsInstance(ctx.exception, ValueError)

    def test_directory_path_raises_value_error(self):
        with self.assertRaises(DriveConfigError) as ctx:
            load_drive_config(CONFIG_PATH.parent)
        self.assertIn(str(CONFIG_PATH.parent), str(ctx.exception))


class FieldValidationTest(_ConfigTestMixin, unittest.TestCase):
    def test_missing_required_drive_fields(self):
        for key in REQUIRED_DRIVE_KEYS:
            with self.subTest(key=key):
                data = copy.deepcopy(BASE_DATA)
                del data["drive"][key]
                self.assert_invalid_data(data, f"drive.{key}", "缺少必填字段")

    def test_unknown_drive_field_rejected(self):
        self.reject_with(("drive", "max_duty_typo"), 0.5, "drive", "max_duty_typo")

    def test_backend_valid_values(self):
        for backend in ("dry", "lgpio"):
            with self.subTest(backend=backend):
                cfg = self.load_with(("drive", "backend"), backend)
                self.assertEqual(cfg.backend, backend)

    def test_backend_invalid_values(self):
        for backend in ("pwm", "DRY", "LGPIO", "", " dry", 1, None, True, ["dry"]):
            with self.subTest(backend=backend):
                self.reject_with(("drive", "backend"), backend, "drive.backend")

    def test_bool_fields_strict(self):
        for key in ("enable_motors", "left_invert", "right_invert"):
            for value in (0, 1, "true", "false", "yes", None, [], 0.0):
                with self.subTest(key=key, value=value):
                    self.reject_with(("drive", key), value, f"drive.{key}", "布尔")
            for value in (True, False):
                with self.subTest(key=key, value=value):
                    cfg = self.load_with(("drive", key), value)
                    self.assertIs(getattr(cfg, key), value)

    def test_numeric_fields_reject_wrong_types(self):
        for key in NUMERIC_DRIVE_FIELDS:
            for value in ("0.5", True, False, None, [0.5], {"v": 0.5}):
                with self.subTest(key=key, value=value):
                    self.reject_with(("drive", key), value, f"drive.{key}")

    def test_numeric_fields_reject_non_finite(self):
        for key in NUMERIC_DRIVE_FIELDS:
            for value in (math.nan, math.inf, -math.inf):
                with self.subTest(key=key, value=value):
                    self.reject_with(("drive", key), value, f"drive.{key}", "有限")

    def test_geometry_fields_reject_wrong_types_and_non_finite(self):
        for key in GEOMETRY_FIELDS:
            for value in ("0.1", True, None, [0.1], math.nan, math.inf):
                with self.subTest(key=key, value=value):
                    self.reject_with(("drive", "geometry", key), value,
                                     f"drive.geometry.{key}")

    def test_geometry_unknown_field_rejected(self):
        self.reject_with(("drive", "geometry", "wheel_radius"), 0.03,
                         "drive.geometry", "wheel_radius")

    def test_missing_geometry_field(self):
        for key in GEOMETRY_FIELDS:
            with self.subTest(key=key):
                data = copy.deepcopy(BASE_DATA)
                del data["drive"]["geometry"][key]
                self.assert_invalid_data(data, f"drive.geometry.{key}", "缺少必填字段")


class RangeValidationTest(_ConfigTestMixin, unittest.TestCase):
    def test_pwm_frequency_range(self):
        for value in (0.1, 1.0, 50.0, 500.0, 10000.0, 10000):
            with self.subTest(ok=value):
                self.assertEqual(self.assert_accepts(
                    ("drive", "pwm_frequency_hz"), value).pwm_frequency_hz, float(value))
        for value in (0.0, 0.09, -1.0, 10000.01, 20000.0):
            with self.subTest(bad=value):
                self.reject_with(("drive", "pwm_frequency_hz"), value,
                                 "drive.pwm_frequency_hz", "0.1..10000")

    def test_max_duty_range(self):
        for value in (0.85, 1.0, 1, 0.01):
            with self.subTest(ok=value):
                self.assertEqual(self.assert_accepts(
                    ("drive", "max_duty"), value).max_duty, float(value))
        for value in (0.0, 0, -0.1, 1.0001, 2.0):
            with self.subTest(bad=value):
                self.reject_with(("drive", "max_duty"), value,
                                 "drive.max_duty", "0 < max_duty <= 1")

    def test_non_negative_fields(self):
        for key in ("ramp_s", "timeout_s"):
            for value in (0, 0.0, 0.5, 2.5, 60):
                with self.subTest(key=key, ok=value):
                    self.assertEqual(getattr(self.assert_accepts(("drive", key), value), key),
                                     float(value))
            for value in (-0.001, -1, -100.0):
                with self.subTest(key=key, bad=value):
                    self.reject_with(("drive", key), value, f"drive.{key}", ">= 0")

    def test_deadband_range(self):
        # deadband 为占空比比例：0 <= deadband < 1（与 DriveGeometry/At8236Driver 校验一致）。
        for value in (0, 0.0, 0.02, 0.5, 0.999):
            with self.subTest(ok=value):
                self.assertEqual(self.assert_accepts(("drive", "deadband"), value).deadband,
                                 float(value))
        for value in (-0.001, -1, 1.0, 1, 1.5, 60):
            with self.subTest(bad=value):
                self.reject_with(("drive", "deadband"), value,
                                 "drive.deadband", "0 <= deadband < 1")

    def test_timeout_zero_is_allowed(self):
        # timeout_s=0 表示关闭看门狗；配置层允许（文档/工具负责警告）。
        cfg = self.assert_accepts(("drive", "timeout_s"), 0)
        self.assertEqual(cfg.timeout_s, 0.0)

    def test_max_cmd_limits_must_be_positive(self):
        for key in ("max_linear_mps", "max_angular_rps"):
            for value in (0.01, 0.35, 1.2, 5):
                with self.subTest(key=key, ok=value):
                    self.assertEqual(getattr(self.assert_accepts(("drive", key), value), key),
                                     float(value))
            for value in (0, 0.0, -0.01, -1):
                with self.subTest(key=key, bad=value):
                    self.reject_with(("drive", key), value, f"drive.{key}", "> 0")

    def test_geometry_values_must_be_positive(self):
        for key in GEOMETRY_FIELDS:
            for value in (0.001, 0.0325, 1, 2.5):
                with self.subTest(key=key, ok=value):
                    cfg = self.assert_accepts(("drive", "geometry", key), value)
                    self.assertEqual(getattr(cfg.geometry, key), float(value))
            for value in (0, 0.0, -0.0325, -1):
                with self.subTest(key=key, bad=value):
                    self.reject_with(("drive", "geometry", key), value,
                                     f"drive.geometry.{key}", "> 0")


class PinValidationTest(_ConfigTestMixin, unittest.TestCase):
    def test_alternate_valid_pins_accepted(self):
        def mutate(data):
            data["drive"]["pins"] = {
                "left": {"in1": 5, "in2": 6},
                "right": {"in1": 16, "in2": 19},
            }
            data["drive"]["encoders"] = {
                "left": {"a": 20, "b": 21},
                "right": {"a": 26, "b": 27},
            }
        data = copy.deepcopy(BASE_DATA)
        mutate(data)
        cfg = self.load_data(data)
        self.assertEqual((cfg.pins.left.in1, cfg.pins.left.in2), (5, 6))
        self.assertEqual((cfg.pins.right.in1, cfg.pins.right.in2), (16, 19))

    def test_boundary_non_reserved_pins_accepted(self):
        data = copy.deepcopy(BASE_DATA)
        data["drive"]["pins"] = {
            "left": {"in1": 2, "in2": 3},
            "right": {"in1": 52, "in2": 53},
        }
        del data["drive"]["encoders"]
        cfg = self.load_data(data)
        self.assertEqual((cfg.pins.right.in1, cfg.pins.right.in2), (52, 53))

    def test_pin_out_of_range_rejected(self):
        for bad in (-1, 54, 99):
            for keys in (("drive", "pins", "left", "in1"),
                         ("drive", "pins", "right", "in2")):
                with self.subTest(bad=bad, keys=keys):
                    self.reject_with(keys, bad, ".".join(keys), "0..53")

    def test_reserved_pins_rejected(self):
        for gpio in (0, 1, 8, 9, 10, 11, 12, 13):
            with self.subTest(gpio=gpio):
                self.assertIn(gpio, RESERVED_GPIO)
                msg = self.reject_with(("drive", "pins", "left", "in1"), gpio,
                                       "drive.pins.left.in1", "保留")
                self.assertIn(f"GPIO{gpio}", msg)

    def test_reserved_pin_13_rejected_in_any_motor_slot(self):
        for side in ("left", "right"):
            for field in ("in1", "in2"):
                with self.subTest(side=side, field=field):
                    self.reject_with(("drive", "pins", side, field), 13,
                                     f"drive.pins.{side}.{field}", "pwm-2chan")

    def test_pin_types_strict(self):
        for bad in (17.0, "17", True, None, [17]):
            with self.subTest(bad=bad):
                self.reject_with(("drive", "pins", "left", "in1"), bad,
                                 "drive.pins.left.in1", "整数")

    def test_duplicate_motor_pins_rejected(self):
        for keys, value, token in (
            (("drive", "pins", "left", "in2"), 17, "drive.pins.left.in2"),
            (("drive", "pins", "right", "in1"), 18, "drive.pins.right.in1"),
            (("drive", "pins", "right", "in2"), 17, "drive.pins.right.in2"),
            (("drive", "pins", "right", "in1"), 23, "drive.pins.right.in1"),
        ):
            with self.subTest(keys=keys, value=value):
                self.reject_with(keys, value, token, "重复")

    def test_same_side_in1_equals_in2_rejected(self):
        self.reject_with(("drive", "pins", "left", "in2"), 17,
                         "drive.pins.left.in2", "重复")
        self.reject_with(("drive", "pins", "right", "in1"), 23,
                         "drive.pins.right.in1", "重复")

    def test_missing_pin_fields(self):
        for side in ("left", "right"):
            for field in ("in1", "in2"):
                with self.subTest(side=side, field=field):
                    data = copy.deepcopy(BASE_DATA)
                    del data["drive"]["pins"][side][field]
                    self.assert_invalid_data(
                        data, f"drive.pins.{side}.{field}", "缺少必填字段")
        for side in ("left", "right"):
            with self.subTest(missing_side=side):
                data = copy.deepcopy(BASE_DATA)
                del data["drive"]["pins"][side]
                self.assert_invalid_data(data, f"drive.pins.{side}", "缺少必填字段")
        data = copy.deepcopy(BASE_DATA)
        del data["drive"]["pins"]
        self.assert_invalid_data(data, "drive.pins", "缺少必填字段")

    def test_unknown_pin_keys_rejected(self):
        self.reject_with(("drive", "pins", "left", "pwm"), 17,
                         "drive.pins.left", "pwm")
        self.reject_with(("drive", "pins", "middle"), {"in1": 5, "in2": 6},
                         "drive.pins", "middle")
        self.reject_with(("drive", "pins"), [], "drive.pins", "mapping")
        self.reject_with(("drive", "pins", "left"), [],
                         "drive.pins.left", "mapping")

    def test_encoders_absent_ok_but_null_rejected(self):
        data = copy.deepcopy(BASE_DATA)
        del data["drive"]["encoders"]
        self.assertIsNone(self.load_data(data).encoders)
        self.reject_with(("drive", "encoders"), None, "drive.encoders", "mapping")

    def test_encoders_validation(self):
        for bad in (54, -1, 12, 13, 8, 0, 1):
            with self.subTest(pin=bad):
                self.reject_with(("drive", "encoders", "left", "a"), bad,
                                 "drive.encoders.left.a")
        self.reject_with(("drive", "encoders", "left", "a"), 20.0,
                         "drive.encoders.left.a", "整数")
        self.reject_with(("drive", "encoders", "left", "a"), "20",
                         "drive.encoders.left.a", "整数")
        self.reject_with(("drive", "encoders", "left", "a"), True,
                         "drive.encoders.left.a", "整数")

    def test_encoder_pin_collisions_rejected(self):
        # 与电机引脚冲突
        self.reject_with(("drive", "encoders", "left", "a"), 17,
                         "drive.encoders.left.a", "drive.pins.left.in1", "重复")
        self.reject_with(("drive", "encoders", "right", "b"), 23,
                         "drive.encoders.right.b", "drive.pins.right.in2", "重复")
        # 编码器之间冲突
        self.reject_with(("drive", "encoders", "right", "a"), 20,
                         "drive.encoders.right.a", "drive.encoders.left.a", "重复")
        self.reject_with(("drive", "encoders", "left", "b"), 20,
                         "drive.encoders.left.b", "drive.encoders.left.a", "重复")

    def test_encoder_structure_errors(self):
        self.reject_with(("drive", "encoders", "left"), [],
                         "drive.encoders.left", "mapping")
        self.reject_with(("drive", "encoders", "left", "c"), 22,
                         "drive.encoders.left", "c")
        data = copy.deepcopy(BASE_DATA)
        del data["drive"]["encoders"]["right"]["b"]
        self.assert_invalid_data(data, "drive.encoders.right.b", "缺少必填字段")
        data = copy.deepcopy(BASE_DATA)
        del data["drive"]["encoders"]["right"]
        self.assert_invalid_data(data, "drive.encoders.right", "缺少必填字段")
        self.reject_with(("drive", "encoders"), {"left": {"a": 20, "b": 21}},
                         "drive.encoders.right", "缺少必填字段")


class ApplyOverridesTest(_ConfigTestMixin, unittest.TestCase):
    def setUp(self):
        self.cfg = load_drive_config(CONFIG_PATH)

    def test_no_overrides_returns_equivalent_config(self):
        out = apply_overrides(self.cfg)
        self.assertEqual(out, self.cfg)

    def test_all_overrides_applied_and_original_unchanged(self):
        out = apply_overrides(
            self.cfg, backend="lgpio", pwm_frequency_hz=50.0, max_duty=0.5,
            deadband=0.02, ramp_s=0.4, timeout_s=1.2, max_linear_mps=0.2,
            max_angular_rps=0.8, left_invert=True, right_invert=True)
        self.assertEqual(out.backend, "lgpio")
        self.assertEqual(out.pwm_frequency_hz, 50.0)
        self.assertEqual(out.max_duty, 0.5)
        self.assertEqual(out.deadband, 0.02)
        self.assertEqual(out.ramp_s, 0.4)
        self.assertEqual(out.timeout_s, 1.2)
        self.assertEqual(out.max_linear_mps, 0.2)
        self.assertEqual(out.max_angular_rps, 0.8)
        self.assertIs(out.left_invert, True)
        self.assertIs(out.right_invert, True)
        # 未覆盖部分保留
        self.assertEqual(out.pins, self.cfg.pins)
        self.assertEqual(out.geometry, self.cfg.geometry)
        self.assertEqual(out.encoders, self.cfg.encoders)
        self.assertIs(out.enable_motors, self.cfg.enable_motors)
        # 原对象不变
        self.assertEqual(self.cfg.backend, "dry")
        self.assertEqual(self.cfg.max_duty, 0.85)
        self.assertIs(self.cfg.left_invert, False)

    def test_invalid_overrides_rejected(self):
        cases = (
            ({"backend": "pwm"}, "drive.backend"),
            ({"pwm_frequency_hz": 0.0}, "drive.pwm_frequency_hz"),
            ({"pwm_frequency_hz": 10001.0}, "drive.pwm_frequency_hz"),
            ({"pwm_frequency_hz": math.nan}, "drive.pwm_frequency_hz"),
            ({"max_duty": 0.0}, "drive.max_duty"),
            ({"max_duty": 1.1}, "drive.max_duty"),
            ({"max_duty": True}, "drive.max_duty"),
            ({"deadband": -0.1}, "drive.deadband"),
            ({"deadband": 1.0}, "drive.deadband"),
            ({"deadband": 2.5}, "drive.deadband"),
            ({"ramp_s": -1.0}, "drive.ramp_s"),
            ({"timeout_s": -0.1}, "drive.timeout_s"),
            ({"max_linear_mps": 0.0}, "drive.max_linear_mps"),
            ({"max_angular_rps": -1.0}, "drive.max_angular_rps"),
            ({"left_invert": 1}, "drive.left_invert"),
            ({"right_invert": "yes"}, "drive.right_invert"),
        )
        for kwargs, token in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(DriveConfigError) as ctx:
                    apply_overrides(self.cfg, **kwargs)
                self.assertIn(token, str(ctx.exception))
        self.assertEqual(self.cfg.backend, "dry")


class ResolveRuntimeModeTest(unittest.TestCase):
    def setUp(self):
        self.dry = load_drive_config(CONFIG_PATH)
        self.lgpio_locked = apply_overrides(self.dry, backend="lgpio")
        data = copy.deepcopy(BASE_DATA)
        data["drive"]["backend"] = "lgpio"
        data["drive"]["enable_motors"] = True
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                            encoding="utf-8")
            self.lgpio_unlocked = load_drive_config(path)

    def test_default_dry_run(self):
        self.assertEqual(resolve_runtime_mode(self.dry),
                         RuntimeMode(backend="dry", armed=False))

    def test_dry_with_enable_rejected(self):
        with self.assertRaises(DriveConfigError) as ctx:
            resolve_runtime_mode(self.dry, enable=True)
        msg = str(ctx.exception)
        self.assertIn("--enable", msg)
        self.assertIn("dry", msg)
        self.assertIn("enable_motors", msg)

    def test_lgpio_without_enable_rejected(self):
        for cfg in (self.lgpio_locked, self.lgpio_unlocked):
            with self.subTest(cfg=cfg.backend, unlocked=cfg.enable_motors):
                with self.assertRaises(DriveConfigError) as ctx:
                    resolve_runtime_mode(cfg)
                self.assertIn("--enable", str(ctx.exception))

    def test_lgpio_enable_but_config_locked_rejected(self):
        with self.assertRaises(DriveConfigError) as ctx:
            resolve_runtime_mode(self.lgpio_locked, enable=True)
        msg = str(ctx.exception)
        self.assertIn("enable_motors", msg)
        self.assertIn("configs/drive/motor_at8236.yaml", msg)
        self.assertIn("--enable", msg)

    def test_lgpio_all_three_conditions_armed(self):
        mode = resolve_runtime_mode(self.lgpio_unlocked, enable=True)
        self.assertEqual(mode, RuntimeMode(backend="lgpio", armed=True))
        self.assertTrue(mode.armed)

    def test_backend_override_dry_from_lgpio_config_is_dry(self):
        mode = resolve_runtime_mode(self.lgpio_unlocked, backend_override="dry")
        self.assertEqual(mode, RuntimeMode(backend="dry", armed=False))

    def test_backend_override_lgpio_with_unlocked_config_armed(self):
        mode = resolve_runtime_mode(self.lgpio_unlocked, backend_override="lgpio",
                                    enable=True)
        self.assertEqual(mode, RuntimeMode(backend="lgpio", armed=True))

    def test_backend_override_lgpio_with_locked_config_rejected(self):
        with self.assertRaises(DriveConfigError) as ctx:
            resolve_runtime_mode(self.dry, backend_override="lgpio", enable=True)
        self.assertIn("enable_motors", str(ctx.exception))

    def test_backend_override_dry_with_enable_rejected(self):
        with self.assertRaises(DriveConfigError) as ctx:
            resolve_runtime_mode(self.lgpio_unlocked, backend_override="dry",
                                 enable=True)
        self.assertIn("--enable", str(ctx.exception))

    def test_invalid_backend_override_rejected(self):
        with self.assertRaises(DriveConfigError) as ctx:
            resolve_runtime_mode(self.dry, backend_override="pwm")
        self.assertIn("--backend", str(ctx.exception))

    def test_overrides_then_resolve_flow(self):
        cfg = apply_overrides(self.dry, backend="lgpio", max_duty=0.5,
                              max_linear_mps=0.2, timeout_s=0.3)
        with self.assertRaises(DriveConfigError):
            resolve_runtime_mode(cfg, enable=True)  # enable_motors 仍 false
        # 模拟用户把 YAML enable_motors 打开后再次 parse
        data = copy.deepcopy(BASE_DATA)
        data["drive"]["enable_motors"] = True
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                            encoding="utf-8")
            unlocked = load_drive_config(path)
        cfg2 = apply_overrides(unlocked, backend="lgpio", max_duty=0.5)
        self.assertEqual(resolve_runtime_mode(cfg2, enable=True),
                         RuntimeMode(backend="lgpio", armed=True))

    def test_error_type_is_value_error(self):
        self.assertTrue(issubclass(DriveConfigError, ValueError))
        with self.assertRaises(ValueError):
            resolve_runtime_mode(self.lgpio_unlocked)


if __name__ == "__main__":
    unittest.main()
