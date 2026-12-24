"""cmd_vel_drive：参数/配置校验、dry-run 主循环（正常/限幅/反相/斜坡/看门狗/重复 seq）与退出停车测试。"""
import io
import json
import math
import os
import re
import signal
import socket as pysocket
import tempfile
import threading
import time
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml
import zmq

from pi.drive.at8236 import At8236Driver, At8236Pins, DryRunBackend, LgpioBackend, MotorPins
from pi.drive.config import (
    DEFAULT_CONFIG_PATH,
    DriveConfigError,
    apply_overrides,
    load_drive_config,
    resolve_runtime_mode,
)
from pi.drive.controller import MotorController
from pi.tools import cmd_vel_drive
from pi.tools.cmd_vel_drive import LoopStats, main, parse_args, run_drive_loop

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / DEFAULT_CONFIG_PATH


def _frame(lin, ang, seq=1, *, stamp=1.0, v=1):
    return json.dumps({"v": v, "lin": lin, "ang": ang, "stamp": stamp, "seq": seq}).encode("utf-8")


class FakeClock:
    """确定性假时钟：只有 poller 推进时间。"""

    def __init__(self, start=0.0):
        self.t = float(start)

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += float(dt)


class FakeSocket:
    """假 PULL socket：由 FakePoller 投递帧。"""

    def __init__(self):
        self.frames = []
        self.recv_count = 0

    def recv(self):
        self.recv_count += 1
        return self.frames.pop(0)


class FakePoller:
    """假 Poller：按到达时间投递帧并推进 FakeClock；poll(wait_ms) 语义与 zmq.Poller 对齐。"""

    def __init__(self, sock, clock, arrivals=(), *, raise_exc=None):
        self.sock = sock
        self.clock = clock
        self.arrivals = sorted(list(arrivals), key=lambda item: item[0])
        self.polls = []
        self.raise_exc = raise_exc

    def poll(self, wait_ms):
        self.polls.append(wait_ms)
        if self.raise_exc is not None:
            raise self.raise_exc
        now = self.clock()
        target = now + max(int(wait_ms), 0) / 1000.0
        if self.arrivals and self.arrivals[0][0] <= target + 1e-12:
            at, frame = self.arrivals.pop(0)
            if at > now:
                self.clock.t = at
            self.sock.frames.append(frame)
            return [(self.sock, zmq.POLLIN)]
        self.clock.t = target
        return []


def _free_tcp_port():
    with pysocket.socket(pysocket.AF_INET, pysocket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _inproc(name):
    return f"inproc://cmd-vel-drive-{name}-{uuid.uuid4().hex}"


def _no_lgpio_patch():
    """若 LgpioBackend 被构造则测试失败：用于验证拒绝路径不碰真实后端。"""

    def fail(*args, **kwargs):
        raise AssertionError("LgpioBackend 不应被构造")

    return mock.patch.object(cmd_vel_drive, "LgpioBackend", side_effect=fail)


class CmdVelDriveBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_cfg = load_drive_config(CONFIG_PATH)

    def cfg_with(self, **overrides):
        return apply_overrides(self.base_cfg, **overrides)

    def run_loop(self, cfg, arrivals=(), *, duration_s=0.2, quiet=False, stop_at=None):
        """直接注入 FakeSocket/FakePoller/FakeClock 运行主循环，并在返回前捕获停车前状态 + 清理。"""
        backend, driver, controller, pins, geometry = cmd_vel_drive._build_stack(cfg, armed=False)
        clock = FakeClock(0.0)
        controller.clock = clock
        sock = FakeSocket()
        poller = FakePoller(sock, clock, arrivals)
        emitted = []
        log = io.StringIO()
        stop_requested = (lambda: clock() >= stop_at) if stop_at is not None else None
        before = None
        stats = None
        try:
            stats = run_drive_loop(
                controller, sock, poller,
                max_linear=cfg.max_linear_mps,
                max_angular=cfg.max_angular_rps,
                timeout_s=cfg.timeout_s,
                duration_s=duration_s,
                clock=clock,
                stop_requested=stop_requested,
                log_file=log,
                quiet=quiet,
                emit=emitted.append,
            )
            before = {
                "last_output": dict(driver.last_output),
                "states": dict(driver.states),
                "controller_stats": controller.stats(),
            }
        finally:
            cmd_vel_drive._cleanup_stack(controller, driver, backend)
            after = {
                "backend_closed": backend.closed,
                "driver_closed": driver.closed,
                "controller_closed": controller.closed,
                "last_output": dict(driver.last_output),
                "states": dict(driver.states),
                "dry_calls": backend.calls,
            }
        return SimpleNamespace(
            stats=stats, emitted=emitted, log_text=log.getvalue(), lines=[],
            sock=sock, poller=poller, clock=clock, before=before, after=after,
            backend=backend, driver=driver, controller=controller, pins=pins, geometry=geometry,
        )


class ParseArgsTest(unittest.TestCase):
    def test_defaults(self):
        args = parse_args([])
        self.assertEqual(args.config, DEFAULT_CONFIG_PATH)
        self.assertEqual(args.config, "configs/drive/motor_at8236.yaml")
        self.assertEqual(args.bind, "tcp://127.0.0.1:5560")
        self.assertIsNone(args.backend)
        self.assertFalse(args.enable)
        self.assertIsNone(args.max_duty)
        self.assertIsNone(args.pwm_frequency_hz)
        self.assertIsNone(args.timeout)
        self.assertIsNone(args.max_linear)
        self.assertIsNone(args.max_angular)
        self.assertIsNone(args.ramp_s)
        self.assertIsNone(args.left_invert)
        self.assertIsNone(args.right_invert)
        self.assertIsNone(args.log)
        self.assertEqual(args.duration, 0.0)
        self.assertFalse(args.quiet)

    def test_all_flags_parsed(self):
        args = parse_args([
            "--config", "/tmp/x.yaml", "--bind", "tcp://0.0.0.0:5570",
            "--backend", "lgpio", "--enable", "--max-duty", "0.7",
            "--pwm-frequency-hz", "1000", "--timeout", "0.3",
            "--max-linear", "0.2", "--max-angular", "0.8", "--ramp-s", "0.4",
            "--left-invert", "--right-invert", "--log", "/tmp/x.jsonl",
            "--duration", "1.5", "--quiet",
        ])
        self.assertEqual(args.config, "/tmp/x.yaml")
        self.assertEqual(args.bind, "tcp://0.0.0.0:5570")
        self.assertEqual(args.backend, "lgpio")
        self.assertTrue(args.enable)
        self.assertAlmostEqual(args.max_duty, 0.7)
        self.assertAlmostEqual(args.pwm_frequency_hz, 1000.0)
        self.assertAlmostEqual(args.timeout, 0.3)
        self.assertAlmostEqual(args.max_linear, 0.2)
        self.assertAlmostEqual(args.max_angular, 0.8)
        self.assertAlmostEqual(args.ramp_s, 0.4)
        self.assertIs(args.left_invert, True)
        self.assertIs(args.right_invert, True)
        self.assertEqual(args.log, "/tmp/x.jsonl")
        self.assertAlmostEqual(args.duration, 1.5)
        self.assertTrue(args.quiet)

    def test_invert_flags_default_none_and_only_enable(self):
        self.assertIsNone(parse_args([]).left_invert)
        self.assertIs(parse_args(["--left-invert"]).left_invert, True)
        self.assertIsNone(parse_args(["--left-invert"]).right_invert)
        self.assertIs(parse_args(["--right-invert"]).right_invert, True)

    def test_boundary_values_accepted(self):
        args = parse_args([
            "--max-duty", "1", "--pwm-frequency-hz", "0.1", "--timeout", "0",
            "--max-linear", "0.001", "--max-angular", "0.001", "--ramp-s", "0",
            "--duration", "0",
        ])
        self.assertEqual(args.max_duty, 1.0)
        self.assertEqual(args.pwm_frequency_hz, 0.1)
        self.assertEqual(args.timeout, 0.0)
        self.assertEqual(args.ramp_s, 0.0)
        self.assertEqual(args.duration, 0.0)

    def test_invalid_numeric_args_exit2(self):
        cases = [
            (["--max-duty", "0"], "--max-duty"),
            (["--max-duty", "1.1"], "--max-duty"),
            (["--max-duty", "nan"], "--max-duty"),
            (["--max-duty", "inf"], "--max-duty"),
            (["--pwm-frequency-hz", "0"], "--pwm-frequency-hz"),
            (["--pwm-frequency-hz", "10000.1"], "--pwm-frequency-hz"),
            (["--pwm-frequency-hz", "nan"], "--pwm-frequency-hz"),
            (["--timeout", "-0.1"], "--timeout"),
            (["--timeout", "nan"], "--timeout"),
            (["--max-linear", "0"], "--max-linear"),
            (["--max-linear", "nan"], "--max-linear"),
            (["--max-angular", "-1"], "--max-angular"),
            (["--max-angular", "inf"], "--max-angular"),
            (["--ramp-s", "-1"], "--ramp-s"),
            (["--duration", "-1"], "--duration"),
            (["--duration", "nan"], "--duration"),
        ]
        for argv, token in cases:
            with self.subTest(argv=argv):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        parse_args(argv)
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn(token, stderr.getvalue())

    def test_invalid_bind_and_backend_exit2(self):
        for argv, token in (
            (["--bind", "127.0.0.1:5560"], "--bind"),
            (["--bind", "   "], "--bind"),
            (["--backend", "pwm"], "--backend"),
        ):
            with self.subTest(argv=argv):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        parse_args(argv)
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn(token, stderr.getvalue())

    def test_is_wildcard_bind(self):
        for bind in ("tcp://0.0.0.0:5560", "tcp://*:5560", "tcp://[::]:5560", "tcp://:::5560"):
            with self.subTest(bind=bind):
                self.assertTrue(cmd_vel_drive._is_wildcard_bind(bind))
        for bind in ("tcp://127.0.0.1:5560", "tcp://localhost:5560", "inproc://x",
                     "ipc:///tmp/drive.sock", "tcp://192.168.1.10:5560"):
            with self.subTest(bind=bind):
                self.assertFalse(cmd_vel_drive._is_wildcard_bind(bind))

    def test_startup_warnings(self):
        base = load_drive_config(CONFIG_PATH)
        self.assertEqual(cmd_vel_drive._startup_warnings(parse_args([]), base), [])
        cfg_no_wd = apply_overrides(base, timeout_s=0.0)
        warnings = cmd_vel_drive._startup_warnings(parse_args([]), cfg_no_wd)
        self.assertEqual(len(warnings), 1)
        self.assertIn("看门狗", warnings[0])
        for bind in ("tcp://0.0.0.0:5560", "tcp://*:5560", "tcp://[::]:5560"):
            with self.subTest(bind=bind):
                warnings = cmd_vel_drive._startup_warnings(parse_args(["--bind", bind]), base)
                self.assertEqual(len(warnings), 1)
                self.assertIn("明文无认证", warnings[0])
        # 同时关闭看门狗 + 全网卡：两条都警告
        warnings = cmd_vel_drive._startup_warnings(
            parse_args(["--bind", "tcp://0.0.0.0:5560"]), cfg_no_wd)
        self.assertEqual(len(warnings), 2)

    def test_format_summary(self):
        base = load_drive_config(CONFIG_PATH)
        text = cmd_vel_drive._format_summary(parse_args([]), base, False, "dry")
        for token in ("config=configs/drive/motor_at8236.yaml", "backend=dry armed=False",
                      "dry-run", "bind=tcp://127.0.0.1:5560", "timeout=0.6s",
                      "max_linear=0.35m/s", "max_angular=1.2rad/s", "ramp_s=0",
                      "max_duty=0.85", "pwm_frequency=500Hz", "deadband=0",
                      "pins: left(in1=17,in2=18) right(in1=22,in2=23)",
                      "invert(left=False,right=False)", "wheel_radius=0.0325m",
                      "track_width=0.16m", "max_wheel_speed=0.35m/s"):
            with self.subTest(token=token):
                self.assertIn(token, text)
        armed_text = cmd_vel_drive._format_summary(parse_args(["--enable"]), base, True, "lgpio")
        self.assertIn("backend=lgpio armed=True", armed_text)
        self.assertIn("LgpioBackend", armed_text)
        self.assertIn("真实输出", armed_text)


class BuildStackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_cfg = load_drive_config(CONFIG_PATH)

    def test_dry_stack_wiring(self):
        cfg = self.base_cfg
        backend, driver, controller, pins, geometry = cmd_vel_drive._build_stack(cfg, armed=False)
        try:
            self.assertIsInstance(backend, DryRunBackend)
            self.assertFalse(getattr(backend, "is_real", False))
            self.assertIs(driver.backend, backend)
            self.assertIsInstance(pins, At8236Pins)
            self.assertEqual(pins.all_gpios, (17, 18, 22, 23))
            self.assertFalse(pins.left.invert)
            self.assertFalse(pins.right.invert)
            self.assertAlmostEqual(driver.pwm_frequency_hz, 500.0)
            self.assertAlmostEqual(driver.max_duty, 0.85)
            self.assertAlmostEqual(driver.deadband, 0.0)
            self.assertAlmostEqual(geometry.max_linear_mps, 0.35)
            self.assertAlmostEqual(geometry.max_angular_rps, 1.2)
            self.assertAlmostEqual(geometry.max_duty, 0.85)
            self.assertAlmostEqual(geometry.wheel_radius_m, 0.0325)
            self.assertAlmostEqual(geometry.track_width_m, 0.16)
            self.assertAlmostEqual(geometry.max_wheel_speed_mps, 0.35)
            self.assertAlmostEqual(controller.linear_limit, 0.35)
            self.assertAlmostEqual(controller.angular_limit, 1.2)
            # At8236Driver 初始化即写四脚 L 进入滑行安全态。
            self.assertEqual(backend.calls, [("level", 17, False), ("level", 18, False),
                                             ("level", 22, False), ("level", 23, False)])
            self.assertEqual(driver.states, {"left": "coast", "right": "coast"})
            self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
        finally:
            cmd_vel_drive._cleanup_stack(controller, driver, backend)
        self.assertTrue(backend.closed)
        self.assertTrue(driver.closed)
        self.assertTrue(controller.closed)
        self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})

    def test_invert_and_overrides_wiring(self):
        cfg = apply_overrides(self.base_cfg, left_invert=True, right_invert=True,
                              pwm_frequency_hz=1000.0, max_duty=0.6, deadband=0.03,
                              ramp_s=0.4, timeout_s=1.0, max_linear_mps=0.2, max_angular_rps=0.8)
        backend, driver, controller, pins, geometry = cmd_vel_drive._build_stack(cfg, armed=False)
        try:
            self.assertTrue(pins.left.invert)
            self.assertTrue(pins.right.invert)
            self.assertAlmostEqual(driver.pwm_frequency_hz, 1000.0)
            self.assertAlmostEqual(driver.max_duty, 0.6)
            self.assertAlmostEqual(driver.deadband, 0.03)
            self.assertAlmostEqual(geometry.max_linear_mps, 0.2)
            self.assertAlmostEqual(geometry.max_angular_rps, 0.8)
            self.assertAlmostEqual(geometry.max_duty, 0.6)
            self.assertAlmostEqual(controller.linear_limit, 0.2)
            self.assertAlmostEqual(controller.angular_limit, 0.8)
            self.assertAlmostEqual(controller.ramp_s, 0.4)
            self.assertAlmostEqual(controller.timeout_s, 1.0)
        finally:
            cmd_vel_drive._cleanup_stack(controller, driver, backend)
        self.assertTrue(backend.closed)

    def test_build_failure_cleans_up_backend(self):
        created = []
        real_dry = cmd_vel_drive.DryRunBackend

        def make_backend():
            b = real_dry()
            created.append(b)
            return b

        with mock.patch.object(cmd_vel_drive, "DryRunBackend", side_effect=make_backend), \
             mock.patch.object(cmd_vel_drive, "At8236Driver", side_effect=RuntimeError("driver boom")):
            with self.assertRaises(RuntimeError):
                cmd_vel_drive._build_stack(self.base_cfg, armed=False)
        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].closed)

    def test_build_rejects_invalid_deadband_after_geometry(self):
        # deadband 在 config 层已限制 <1；直接构造 DriveGeometry 会在 controller 前失败。
        cfg = self.base_cfg
        bad = cfg.__class__(**{**cfg.__dict__, "deadband": 1.5})
        with self.assertRaises(DriveConfigError):
            apply_overrides(bad, deadband=1.5)
        with self.assertRaises(ValueError):
            cmd_vel_drive._build_stack(bad, armed=False)


class DriveLoopTest(CmdVelDriveBase):
    def test_idle_duration_exit_writes_zero_once(self):
        res = self.run_loop(self.base_cfg, [], duration_s=0.2)
        self.assertEqual(res.stats, LoopStats())
        self.assertEqual(res.log_text, "")
        self.assertEqual(res.emitted, [])
        self.assertIsNotNone(res.before)
        self.assertEqual(res.before["last_output"], {"left": 0.0, "right": 0.0})
        self.assertEqual(res.before["states"], {"left": "coast", "right": "coast"})
        self.assertTrue(res.after["backend_closed"])
        self.assertTrue(res.after["driver_closed"])
        self.assertTrue(res.after["controller_closed"])
        self.assertEqual(res.after["last_output"], {"left": 0.0, "right": 0.0})
        self.assertGreaterEqual(res.clock(), 0.2)
        self.assertLess(res.clock(), 0.35)
        pwm_calls = [c for c in res.after["dry_calls"] if c[0] == "pwm"]
        self.assertEqual(pwm_calls, [])
        # 初始化安全态 + 首个 idle tick 的 set_motors(0,0)，全部为低电平。
        level_calls = [c for c in res.after["dry_calls"] if c[0] == "level"]
        self.assertGreaterEqual(len(level_calls), 8)
        self.assertTrue(all(call[2] is False for call in level_calls))

    def test_forward_command_maps_to_duties_and_logs(self):
        cfg = self.base_cfg
        res = self.run_loop(cfg, [(0.05, _frame(0.2, 0.0, seq=1))], duration_s=0.2)
        self.assertEqual(res.stats.received, 1)
        self.assertEqual(res.stats.rejected, 0)
        self.assertEqual(res.stats.timeouts, 0)
        self.assertEqual(res.stats.seq_regressions, 0)
        lines = res.log_text.splitlines()
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertEqual(set(rec), {"ts", "lin", "ang", "seq", "left_duty", "right_duty"})
        self.assertAlmostEqual(rec["ts"], 0.05)
        self.assertAlmostEqual(rec["lin"], 0.2)
        self.assertAlmostEqual(rec["ang"], 0.0)
        self.assertEqual(rec["seq"], 1)
        expected = 0.2 / 0.35
        self.assertAlmostEqual(rec["left_duty"], expected, places=9)
        self.assertAlmostEqual(rec["right_duty"], expected, places=9)
        self.assertEqual(len(res.emitted), 1)
        self.assertIn("lin=0.200 ang=0.000 seq=1", res.emitted[0])
        self.assertIn(f"left_duty={expected:.3f}", res.emitted[0])
        self.assertIn(f"right_duty={expected:.3f}", res.emitted[0])
        self.assertAlmostEqual(res.before["last_output"]["left"], expected, places=9)
        self.assertAlmostEqual(res.before["last_output"]["right"], expected, places=9)
        self.assertEqual(res.before["states"], {"left": "forward", "right": "forward"})
        # 物理引脚层：左正转 GPIO17=PWM、GPIO18=L；右正转 GPIO22=PWM、GPIO23=L。
        pwm_nonzero = [c for c in res.after["dry_calls"] if c[0] == "pwm" and c[3] > 0.0]
        self.assertTrue(pwm_nonzero)
        self.assertEqual({c[1] for c in pwm_nonzero}, {17, 22})
        for call in pwm_nonzero:
            self.assertAlmostEqual(call[2], 500.0)
            self.assertAlmostEqual(call[3], expected, places=9)
        # 退出清理：所有 pwm 归零、四脚 L、后端关闭。
        pwm_calls = [c for c in res.after["dry_calls"] if c[0] == "pwm"]
        self.assertTrue(any(c[3] == 0.0 for c in pwm_calls))
        last_nonzero = max(i for i, c in enumerate(res.after["dry_calls"])
                           if c[0] == "pwm" and c[3] > 0.0)
        self.assertTrue(all(c[3] == 0.0 for c in res.after["dry_calls"][last_nonzero + 1:]
                            if c[0] == "pwm"))
        self.assertTrue(all(c[3] <= cfg.max_duty + 1e-12 for c in pwm_calls))
        self.assertEqual(res.after["last_output"], {"left": 0.0, "right": 0.0})
        self.assertEqual(res.after["states"], {"left": "coast", "right": "coast"})
        self.assertTrue(res.after["backend_closed"])

    def test_turn_left_negative_angular_and_reverse(self):
        cfg = self.base_cfg
        res = self.run_loop(cfg, [(0.05, _frame(0.0, 0.5, seq=1))], duration_s=0.2)
        self.assertEqual(res.stats.received, 1)
        rec = json.loads(res.log_text.splitlines()[0])
        # v_l = 0 - 0.5*0.16/2 = -0.04 m/s；v_r = +0.04 m/s；duty = v / 0.35。
        left_expected = -0.04 / 0.35
        right_expected = 0.04 / 0.35
        self.assertAlmostEqual(rec["left_duty"], left_expected, places=9)
        self.assertAlmostEqual(rec["right_duty"], right_expected, places=9)
        self.assertAlmostEqual(res.before["last_output"]["left"], left_expected, places=9)
        self.assertAlmostEqual(res.before["last_output"]["right"], right_expected, places=9)
        self.assertEqual(res.before["states"], {"left": "reverse", "right": "forward"})
        # 左反转 GPIO18=PWM；右正转 GPIO22=PWM。
        pwm_nonzero = [c for c in res.after["dry_calls"] if c[0] == "pwm" and c[3] > 0.0]
        self.assertEqual({c[1] for c in pwm_nonzero}, {18, 22})
        for call in pwm_nonzero:
            self.assertAlmostEqual(call[2], 500.0)
            self.assertAlmostEqual(call[3], right_expected, places=9)
        self.assertEqual(res.after["last_output"], {"left": 0.0, "right": 0.0})

    def test_reverse_straight_uses_in2_pins(self):
        cfg = self.base_cfg
        res = self.run_loop(cfg, [(0.05, _frame(-0.2, 0.0, seq=1))], duration_s=0.2)
        rec = json.loads(res.log_text.splitlines()[0])
        expected = -0.2 / 0.35
        self.assertAlmostEqual(rec["left_duty"], expected, places=9)
        self.assertAlmostEqual(rec["right_duty"], expected, places=9)
        self.assertEqual(res.before["states"], {"left": "reverse", "right": "reverse"})
        pwm_nonzero = [c for c in res.after["dry_calls"] if c[0] == "pwm" and c[3] > 0.0]
        self.assertEqual({c[1] for c in pwm_nonzero}, {18, 23})
        self.assertTrue(all(c[3] > 0.0 for c in pwm_nonzero))

    def test_max_duty_clamps_physical_output(self):
        cfg = self.base_cfg
        # lin=0.35 恰好等于限幅，validate_cmd 接受；mix duty=1.0 -> driver 限幅到 max_duty=0.85。
        res = self.run_loop(cfg, [(0.05, _frame(0.35, 0.0, seq=1))], duration_s=0.2)
        self.assertEqual(res.stats.received, 1)
        rec = json.loads(res.log_text.splitlines()[0])
        self.assertAlmostEqual(rec["left_duty"], 0.85, places=9)
        self.assertAlmostEqual(rec["right_duty"], 0.85, places=9)
        pwm_nonzero = [c for c in res.after["dry_calls"] if c[0] == "pwm" and c[3] > 0.0]
        self.assertTrue(pwm_nonzero)
        self.assertTrue(all(abs(c[3] - 0.85) < 1e-12 for c in pwm_nonzero))
        self.assertTrue(all(c[3] <= cfg.max_duty + 1e-12 for c in res.after["dry_calls"]
                            if c[0] == "pwm"))

    def test_proportional_wheel_limit_with_turn(self):
        cfg = self.base_cfg
        # lin=0.3, ang=1.2: v_l=0.204, v_r=0.396 > max_wheel=0.35 -> 等比缩放。
        res = self.run_loop(cfg, [(0.05, _frame(0.3, 1.2, seq=1))], duration_s=0.2)
        self.assertEqual(res.stats.received, 1)
        rec = json.loads(res.log_text.splitlines()[0])
        # v_r 压到 0.35 -> duty 1.0 -> driver 限到 0.85；v_l = 0.204*(0.35/0.396)/0.35 = 0.5151515。
        self.assertAlmostEqual(rec["left_duty"], 0.204 / 0.396, places=9)
        self.assertAlmostEqual(rec["right_duty"], 0.85, places=9)
        self.assertEqual(res.before["states"], {"left": "forward", "right": "forward"})

    def test_cli_max_duty_and_limits_override(self):
        cfg = self.cfg_with(max_duty=0.5, max_linear_mps=0.2, max_angular_rps=0.5)
        res = self.run_loop(cfg, [(0.05, _frame(0.2, 0.0, seq=1))], duration_s=0.2)
        rec = json.loads(res.log_text.splitlines()[0])
        self.assertAlmostEqual(rec["left_duty"], 0.5, places=9)
        self.assertAlmostEqual(rec["right_duty"], 0.5, places=9)
        # 超配置限幅的指令被拒收（限幅取配置/CLI 覆盖值）。
        res2 = self.run_loop(cfg, [(0.05, _frame(0.25, 0.0, seq=1))], duration_s=0.15)
        self.assertEqual(res2.stats.received, 0)
        self.assertEqual(res2.stats.rejected, 1)
        self.assertEqual(res2.log_text, "")
        self.assertIn("超速", res2.emitted[0])

    def test_invert_maps_physical_direction(self):
        cfg = self.cfg_with(left_invert=True)
        res = self.run_loop(cfg, [(0.05, _frame(0.2, 0.0, seq=1))], duration_s=0.2)
        rec = json.loads(res.log_text.splitlines()[0])
        expected = 0.2 / 0.35
        # 逻辑正转，左路 invert -> 物理负；右路正常物理正。
        self.assertAlmostEqual(rec["left_duty"], -expected, places=9)
        self.assertAlmostEqual(rec["right_duty"], expected, places=9)
        self.assertAlmostEqual(res.before["last_output"]["left"], -expected, places=9)
        self.assertAlmostEqual(res.before["last_output"]["right"], expected, places=9)
        self.assertEqual(res.before["states"], {"left": "reverse", "right": "forward"})
        pwm_nonzero = [c for c in res.after["dry_calls"] if c[0] == "pwm" and c[3] > 0.0]
        self.assertEqual({c[1] for c in pwm_nonzero}, {18, 22})

    def test_watchdog_stops_once_and_latches(self):
        cfg = self.cfg_with(timeout_s=0.1)
        res = self.run_loop(cfg, [(0.05, _frame(0.2, 0.0, seq=1))], duration_s=0.4)
        self.assertEqual(res.stats.received, 1)
        self.assertEqual(res.stats.rejected, 0)
        self.assertEqual(res.stats.timeouts, 1)
        self.assertEqual(sum(1 for m in res.emitted if "WATCHDOG stop" in m), 1)
        self.assertTrue(any("WATCHDOG stop (no cmd > 0.1s)" in m for m in res.emitted))
        # tick 本身完成看门狗停车（不是等退出清理才停）。
        self.assertEqual(res.before["controller_stats"]["watchdog_stops"], 1)
        self.assertEqual(res.before["last_output"], {"left": 0.0, "right": 0.0})
        self.assertEqual(res.before["states"], {"left": "coast", "right": "coast"})
        self.assertAlmostEqual(res.before["controller_stats"]["current_linear_mps"], 0.0)
        self.assertAlmostEqual(res.before["controller_stats"]["target_linear_mps"], 0.0)
        # 看门狗停车应先对原活动脚发 PWM=0 再双 L。
        calls = res.after["dry_calls"]
        pwm_zero = [c for c in calls if c[0] == "pwm" and c[3] == 0.0]
        self.assertTrue(any(c[1] == 17 for c in pwm_zero))
        self.assertTrue(any(c[1] == 22 for c in pwm_zero))
        # 清理后仍为零/关闭。
        self.assertEqual(res.after["last_output"], {"left": 0.0, "right": 0.0})
        self.assertEqual(res.after["states"], {"left": "coast", "right": "coast"})
        self.assertTrue(res.after["backend_closed"])
        self.assertTrue(res.after["controller_closed"])
        self.assertEqual(len(res.log_text.splitlines()), 1)

    def test_watchdog_rearms_after_new_command(self):
        cfg = self.cfg_with(timeout_s=0.08)
        arrivals = [
            (0.05, _frame(0.2, 0.0, seq=1)),
            (0.25, _frame(0.1, 0.0, seq=2)),
        ]
        res = self.run_loop(cfg, arrivals, duration_s=0.40)
        self.assertEqual(res.stats.received, 2)
        self.assertEqual(res.stats.rejected, 0)
        self.assertEqual(res.stats.timeouts, 2)
        self.assertEqual(sum(1 for m in res.emitted if "WATCHDOG stop" in m), 2)
        self.assertEqual(res.before["controller_stats"]["watchdog_stops"], 2)
        lines = [json.loads(line) for line in res.log_text.splitlines()]
        self.assertEqual([r["seq"] for r in lines], [1, 2])
        self.assertAlmostEqual(lines[0]["left_duty"], 0.2 / 0.35, places=9)
        self.assertAlmostEqual(lines[1]["left_duty"], 0.1 / 0.35, places=9)
        self.assertEqual(res.before["last_output"], {"left": 0.0, "right": 0.0})
        self.assertEqual(res.before["states"], {"left": "coast", "right": "coast"})
        self.assertTrue(res.after["backend_closed"])

    def test_duplicate_and_regressed_seq(self):
        cfg = self.base_cfg  # timeout 0.6s，duration 0.5s 内不会看门狗
        arrivals = [
            (0.05, _frame(0.1, 0.0, seq=1)),
            (0.10, _frame(0.1, 0.0, seq=1)),   # 重复 -> 拒收
            (0.15, _frame(0.2, 0.0, seq=3)),
            (0.20, _frame(0.1, 0.0, seq=2)),   # 回退（Host 重启）-> 接受并计数
            (0.25, _frame(0.1, 0.0, seq=2)),   # 重复 -> 拒收
            (0.30, _frame(0.1, 0.0, seq=1)),   # 再次回退 -> 接受并计数
        ]
        res = self.run_loop(cfg, arrivals, duration_s=0.5)
        self.assertEqual(res.stats.received, 4)
        self.assertEqual(res.stats.rejected, 2)
        self.assertEqual(res.stats.seq_regressions, 2)
        self.assertEqual(res.stats.timeouts, 0)
        lines = [json.loads(line) for line in res.log_text.splitlines()]
        self.assertEqual([r["seq"] for r in lines], [1, 3, 2, 1])
        self.assertEqual(sum(1 for m in res.emitted if "重复 seq" in m), 2)
        self.assertEqual(sum(1 for m in res.emitted if m.startswith("[cmd-vel-drive] lin=")), 4)
        self.assertFalse(any("WATCHDOG" in m for m in res.emitted))
        self.assertTrue(res.after["backend_closed"])

    def test_overspeed_and_malformed_rejected_then_valid(self):
        cfg = self.base_cfg
        arrivals = [
            (0.05, b"{not-json"),
            (0.08, _frame(0.5, 0.0, seq=1)),   # lin 超 0.35
            (0.11, _frame(0.0, 1.5, seq=2)),   # ang 超 1.2
            (0.14, _frame(0.1, 0.0, seq=1)),
        ]
        res = self.run_loop(cfg, arrivals, duration_s=0.25)
        self.assertEqual(res.stats.received, 1)
        self.assertEqual(res.stats.rejected, 3)
        self.assertEqual(res.stats.timeouts, 0)
        lines = [json.loads(line) for line in res.log_text.splitlines()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["seq"], 1)
        self.assertAlmostEqual(lines[0]["left_duty"], 0.1 / 0.35, places=9)
        self.assertAlmostEqual(lines[0]["right_duty"], 0.1 / 0.35, places=9)
        rejects = [m for m in res.emitted if "reject:" in m]
        self.assertEqual(len(rejects), 3)
        self.assertTrue(any("超速" in m for m in rejects))
        self.assertTrue(any("不是合法 JSON" in m for m in rejects))
        self.assertTrue(res.after["backend_closed"])

    def test_quiet_suppresses_emit_but_still_logs(self):
        cfg = self.base_cfg
        res = self.run_loop(cfg, [(0.05, _frame(0.2, 0.0, seq=1))], duration_s=0.15, quiet=True)
        self.assertEqual(res.stats.received, 1)
        self.assertEqual(res.emitted, [])
        self.assertEqual(len(res.log_text.splitlines()), 1)
        self.assertEqual(json.loads(res.log_text.splitlines()[0])["seq"], 1)

    def test_stop_requested_breaks_loop(self):
        cfg = self.base_cfg
        res = self.run_loop(cfg, [], duration_s=0.0, stop_at=0.10)
        self.assertEqual(res.stats, LoopStats())
        self.assertGreaterEqual(res.clock(), 0.10)
        self.assertLess(res.clock(), 0.25)
        self.assertEqual(res.emitted, [])
        self.assertTrue(res.after["backend_closed"])

    def test_keyboard_interrupt_from_poll_propagates(self):
        cfg = self.base_cfg
        backend, driver, controller, _pins, _geom = cmd_vel_drive._build_stack(cfg, armed=False)
        clock = FakeClock(0.0)
        poller = FakePoller(FakeSocket(), clock, raise_exc=KeyboardInterrupt())
        try:
            with self.assertRaises(KeyboardInterrupt):
                run_drive_loop(
                    controller, FakeSocket(), poller,
                    max_linear=cfg.max_linear_mps, max_angular=cfg.max_angular_rps,
                    timeout_s=cfg.timeout_s, duration_s=1.0, clock=clock, quiet=True)
        finally:
            cmd_vel_drive._cleanup_stack(controller, driver, backend)
        self.assertTrue(backend.closed)
        self.assertTrue(controller.closed)
        self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})

    def test_ramp_s_limits_command_changes(self):
        cfg = self.cfg_with(ramp_s=0.5)
        arrivals = [
            (0.05, _frame(0.175, 0.0, seq=1)),
            (0.15, _frame(0.0, 0.0, seq=2)),
        ]
        res = self.run_loop(cfg, arrivals, duration_s=0.45)
        self.assertEqual(res.stats.received, 2)
        lines = [json.loads(line) for line in res.log_text.splitlines()]
        self.assertEqual(len(lines), 2)
        # 首条命令第一拍直接到位：0.175/0.35 = 0.5。
        self.assertAlmostEqual(lines[0]["left_duty"], 0.5, places=9)
        # 第二条命令在 t=0.15，距上一拍 dt=0.05s；ramp_s=0.5 -> 每拍最多变化 0.05/0.5*0.35=0.035 m/s。
        # 当前 0.175 -> 0.14 m/s，duty = 0.14/0.35 = 0.4（而非立刻归零）。
        self.assertAlmostEqual(lines[1]["left_duty"], 0.4, places=9)
        self.assertAlmostEqual(lines[1]["right_duty"], 0.4, places=9)
        # 继续运行后斜坡最终归零并保持。
        self.assertEqual(res.before["last_output"], {"left": 0.0, "right": 0.0})
        self.assertEqual(res.before["states"], {"left": "coast", "right": "coast"})
        self.assertTrue(res.after["backend_closed"])


class MainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_cfg = load_drive_config(CONFIG_PATH)

    def run_main(self, argv, *, spy_stack=False):
        out, err = io.StringIO(), io.StringIO()
        holder = {}
        real_build = cmd_vel_drive._build_stack

        def spy_build(cfg, *, armed):
            stack = real_build(cfg, armed=armed)
            holder["stack"] = stack
            holder["armed"] = armed
            return stack

        ctx = mock.patch.object(cmd_vel_drive, "_build_stack", side_effect=spy_build) if spy_stack else mock.MagicMock()
        if spy_stack:
            with ctx, redirect_stdout(out), redirect_stderr(err):
                rc = main(argv)
        else:
            with redirect_stdout(out), redirect_stderr(err):
                rc = main(argv)
        return rc, out.getvalue(), err.getvalue(), holder

    def assert_stack_safe_and_closed(self, holder):
        backend, driver, controller, pins, geometry = holder["stack"]
        self.assertTrue(backend.closed)
        self.assertTrue(driver.closed)
        self.assertTrue(controller.closed)
        self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})

    def test_refuses_real_backend_without_enable(self):
        # 1) --backend lgpio 但无 --enable
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _ = self.run_main(["--config", str(CONFIG_PATH), "--backend", "lgpio"])
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertEqual(out, "")
        self.assertIn("--enable", err)
        self.assertIn("拒绝真实输出", err)
        # 2) --enable 但 backend=dry（默认）
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _ = self.run_main(["--config", str(CONFIG_PATH), "--enable"])
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("--enable 只能与 backend=lgpio", err)
        self.assertIn("dry", err)
        # 3) --backend lgpio --enable 但 YAML enable_motors: false
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _ = self.run_main(
                ["--config", str(CONFIG_PATH), "--backend", "lgpio", "--enable"])
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("enable_motors", err)
        self.assertIn("configs/drive/motor_at8236.yaml", err)
        # 4) 显式 --backend dry --enable
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _ = self.run_main(["--config", str(CONFIG_PATH), "--backend", "dry", "--enable"])
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("--enable", err)

    def test_refuses_lgpio_when_yaml_enable_motors_true_but_cli_missing_enable(self):
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        data["drive"]["backend"] = "lgpio"
        data["drive"]["enable_motors"] = True
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
            with _no_lgpio_patch() as lgpio:
                rc, out, err, _ = self.run_main(["--config", str(path)])
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("--enable", err)
        self.assertEqual(out, "")

    def test_bad_config_path_exit2(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.yaml"
            rc, out, err, _ = self.run_main(["--config", str(missing)])
        self.assertEqual(rc, 2)
        self.assertIn(str(missing), err)
        self.assertIn("无法读取配置文件", err)
        self.assertEqual(out, "")

    def test_parse_error_raises_systemexit2(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["--backend", "lgpio", "--max-duty", "0"])
        self.assertEqual(ctx.exception.code, 2)

    def test_armed_path_offline_uses_lgpio_selection_without_hardware(self):
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        data["drive"]["backend"] = "lgpio"
        data["drive"]["enable_motors"] = True
        created = []
        real_dry = cmd_vel_drive.DryRunBackend

        def fake_lgpio(gpiochip=0, **kwargs):
            backend = real_dry()
            created.append((gpiochip, kwargs, backend))
            return backend

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
            with mock.patch.object(cmd_vel_drive, "LgpioBackend", side_effect=fake_lgpio):
                rc, out, err, holder = self.run_main([
                    "--config", str(path), "--backend", "lgpio", "--enable",
                    "--bind", _inproc("armed"), "--duration", "0.1",
                ], spy_stack=True)
        self.assertEqual(rc, 0)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0][0], 0)
        self.assertIs(holder["armed"], True)
        backend, driver, controller, _pins, _geom = holder["stack"]
        self.assertIs(backend, created[0][2])
        self.assertIs(driver.backend, backend)
        self.assertIn("真实输出已启用", err)
        self.assertIn("backend=lgpio armed=True", out)
        self.assertIn("LgpioBackend", out)
        self.assert_stack_safe_and_closed(holder)

    def test_quiet_main_dry_run_prints_nothing(self):
        rc, out, err, holder = self.run_main([
            "--config", str(CONFIG_PATH), "--bind", _inproc("quiet"),
            "--duration", "0.1", "--quiet",
        ], spy_stack=True)
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")
        self.assertEqual(err, "")
        self.assert_stack_safe_and_closed(holder)

    def test_dry_end_to_end_tcp_commands_log_and_exit_stop(self):
        port = _free_tcp_port()
        bind = f"tcp://127.0.0.1:{port}"
        out, err = io.StringIO(), io.StringIO()
        holder = {}
        real_build = cmd_vel_drive._build_stack

        def spy_build(cfg, *, armed):
            stack = real_build(cfg, armed=armed)
            holder["stack"] = stack
            return stack

        with tempfile.TemporaryDirectory() as td:
            log_path = Path(td) / "drive.jsonl"

            def run_main_thread():
                try:
                    holder["rc"] = main([
                        "--config", str(CONFIG_PATH), "--bind", bind,
                        "--duration", "0.7", "--log", str(log_path),
                    ])
                except BaseException as exc:  # pragma: no cover - 失败时便于诊断
                    holder["exc"] = exc

            with mock.patch.object(cmd_vel_drive, "_build_stack", side_effect=spy_build), \
                 redirect_stdout(out), redirect_stderr(err):
                thread = threading.Thread(target=run_main_thread, daemon=True)
                thread.start()
                ctx = zmq.Context()
                push = ctx.socket(zmq.PUSH)
                push.setsockopt(zmq.LINGER, 500)
                push.connect(bind)
                try:
                    time.sleep(0.15)
                    for i in range(1, 6):
                        lin = 0.2 if i % 2 else 0.1
                        push.send(_frame(lin, 0.0, seq=i, stamp=float(i)))
                        time.sleep(0.05)
                    thread.join(timeout=5.0)
                finally:
                    push.close(0)
                    ctx.term()
            if thread.is_alive():
                self.fail("main 未在 5s 内退出")
            self.assertNotIn("exc", holder)
            self.assertEqual(holder.get("rc"), 0)
            log_text = log_path.read_text(encoding="utf-8")
        stdout, stderr = out.getvalue(), err.getvalue()
        self.assertEqual(stderr, "")
        self.assertIn("backend=dry armed=False", stdout)
        self.assertIn("pins: left(in1=17,in2=18) right(in1=22,in2=23)", stdout)
        m = re.search(r"received=(\d+) rejected=(\d+) timeouts=(\d+) seq_regressions=(\d+)", stdout)
        self.assertIsNotNone(m, msg=stdout)
        received, rejected, timeouts, regressions = map(int, m.groups())
        self.assertEqual(rejected, 0)
        self.assertEqual(timeouts, 0)
        self.assertEqual(regressions, 0)
        lines = [json.loads(line) for line in log_text.splitlines()]
        self.assertEqual(len(lines), received)
        self.assertGreaterEqual(received, 3, msg=f"stdout={stdout!r} stderr={stderr!r}")
        self.assertLessEqual(received, 5)
        seqs = [rec["seq"] for rec in lines]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(len(set(seqs)), len(seqs))
        for rec in lines:
            self.assertEqual(set(rec), {"ts", "lin", "ang", "seq", "left_duty", "right_duty"})
            expected = (0.2 if rec["seq"] % 2 else 0.1) / 0.35
            self.assertAlmostEqual(rec["left_duty"], expected, places=9)
            self.assertAlmostEqual(rec["right_duty"], expected, places=9)
        # 运行中确实驱动过电机，退出清理后归零/滑行/关闭。
        backend, driver, controller, _pins, _geom = holder["stack"]
        self.assert_stack_safe_and_closed(holder)
        calls = backend.calls
        pwm_nonzero = [i for i, c in enumerate(calls) if c[0] == "pwm" and c[3] > 0.0]
        self.assertTrue(pwm_nonzero)
        last_nonzero = pwm_nonzero[-1]
        self.assertTrue(all(c[3] == 0.0 for c in calls[last_nonzero + 1:] if c[0] == "pwm"))
        self.assertTrue(any(c[0] == "pwm" and c[3] == 0.0 for c in calls[last_nonzero + 1:]))
        level_after = [c for c in calls[last_nonzero + 1:] if c[0] == "level"]
        self.assertTrue(level_after)
        self.assertTrue(all(c[2] is False for c in level_after))

    def test_sigterm_clean_exit_and_stop(self):
        real_loop = cmd_vel_drive.run_drive_loop
        timer_holder = {}
        armed = threading.Event()

        def loop_spy(controller, socket_, poller, **kwargs):
            def fire():
                if armed.is_set():
                    os.kill(os.getpid(), signal.SIGTERM)
            timer = threading.Timer(0.15, fire)
            timer.daemon = True
            timer.start()
            timer_holder["timer"] = timer
            armed.set()
            try:
                return real_loop(controller, socket_, poller, **kwargs)
            finally:
                armed.clear()
                if timer.is_alive():
                    timer.cancel()
                    timer.join(timeout=1.0)

        with mock.patch.object(cmd_vel_drive, "run_drive_loop", side_effect=loop_spy):
            started = time.monotonic()
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--bind", _inproc("sigterm"), "--duration", "0",
            ], spy_stack=True)
            elapsed = time.monotonic() - started
        self.assertEqual(rc, 0)
        self.assertLess(elapsed, 2.0)
        self.assertIn("received=0", out)
        self.assertEqual(err, "")
        self.assert_stack_safe_and_closed(holder)

    def test_keyboard_interrupt_clean_exit_and_stop(self):
        with mock.patch.object(cmd_vel_drive, "run_drive_loop", side_effect=KeyboardInterrupt()):
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--bind", _inproc("kbd"), "--duration", "5",
            ], spy_stack=True)
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("received=0", out)
        self.assert_stack_safe_and_closed(holder)

    def test_runtime_error_exit2_and_cleanup(self):
        with mock.patch.object(cmd_vel_drive, "run_drive_loop", side_effect=RuntimeError("boom")):
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--bind", _inproc("err"), "--duration", "5",
            ], spy_stack=True)
        self.assertEqual(rc, 2)
        self.assertIn("运行错误", err)
        self.assertIn("RuntimeError: boom", err)
        self.assert_stack_safe_and_closed(holder)

    def test_log_open_failure_exit2_and_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            # 把目录当文件打开 -> OSError。
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--bind", _inproc("logfail"),
                "--log", td,
            ], spy_stack=True)
        self.assertEqual(rc, 2)
        self.assertIn("无法打开日志", err)
        self.assert_stack_safe_and_closed(holder)

    def test_bind_failure_exit2_and_cleanup(self):
        port = _free_tcp_port()
        bind = f"tcp://127.0.0.1:{port}"
        ctx = zmq.Context.instance()
        blocker = ctx.socket(zmq.PULL)
        blocker.bind(bind)
        try:
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--bind", bind, "--duration", "0.1",
            ], spy_stack=True)
        finally:
            blocker.close(0)
        self.assertEqual(rc, 2)
        self.assertIn("无法 bind", err)
        self.assert_stack_safe_and_closed(holder)


if __name__ == "__main__":
    unittest.main()
