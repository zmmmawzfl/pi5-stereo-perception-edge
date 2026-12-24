"""motor_probe：参数/配置校验、dry-run 探针输出与退出停车、反相/限幅/斜坡、三重联锁与中断安全测试。"""
import io
import math
import os
import signal
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import yaml

from pi.drive.at8236 import At8236Driver, At8236Pins, DryRunBackend, MotorPins
from pi.drive.config import DEFAULT_CONFIG_PATH, apply_overrides, load_drive_config
from pi.tools import motor_probe
from pi.tools.motor_probe import _apply_motors, main, parse_args, probe_duty

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / DEFAULT_CONFIG_PATH


class FakeClock:
    def __init__(self, start=0.0):
        self.t = float(start)

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += float(dt)


def _make_driver(cfg):
    pins = At8236Pins(
        left=MotorPins(in1=cfg.pins.left.in1, in2=cfg.pins.left.in2, invert=cfg.left_invert),
        right=MotorPins(in1=cfg.pins.right.in1, in2=cfg.pins.right.in2, invert=cfg.right_invert),
    )
    backend = DryRunBackend()
    driver = At8236Driver(
        pins, backend,
        pwm_frequency_hz=cfg.pwm_frequency_hz,
        max_duty=cfg.max_duty,
        deadband=cfg.deadband,
    )
    return backend, driver, pins


def _nonzero_pwm(backend):
    # DryRunBackend.calls：pwm 为 4 元组，level 为 3 元组。
    return [(c[1], c[2], c[3]) for c in backend.calls
            if c[0] == "pwm" and c[3] > 0.0]


def _no_lgpio_patch():
    def fail(*args, **kwargs):
        raise AssertionError("LgpioBackend 不应被构造")

    return mock.patch.object(motor_probe, "LgpioBackend", side_effect=fail)


class ProbeParseArgsTest(unittest.TestCase):
    def test_defaults(self):
        args = parse_args([])
        self.assertEqual(args.config, DEFAULT_CONFIG_PATH)
        self.assertEqual(args.config, "configs/drive/motor_at8236.yaml")
        self.assertEqual(args.side, "left")
        self.assertEqual(args.duty, 0.15)
        self.assertEqual(args.seconds, 2.0)
        self.assertIsNone(args.backend)
        self.assertFalse(args.enable)
        self.assertIsNone(args.pwm_frequency_hz)
        self.assertIsNone(args.max_duty)
        self.assertIsNone(args.ramp_s)
        self.assertFalse(args.quiet)

    def test_all_flags_parsed(self):
        args = parse_args([
            "--config", "/tmp/motor.yaml", "--side", "both", "--duty", "-0.25",
            "--seconds", "0.5", "--backend", "lgpio", "--enable",
            "--pwm-frequency-hz", "1000", "--max-duty", "0.6", "--ramp-s", "0.3",
            "--quiet",
        ])
        self.assertEqual(args.config, "/tmp/motor.yaml")
        self.assertEqual(args.side, "both")
        self.assertAlmostEqual(args.duty, -0.25)
        self.assertAlmostEqual(args.seconds, 0.5)
        self.assertEqual(args.backend, "lgpio")
        self.assertTrue(args.enable)
        self.assertAlmostEqual(args.pwm_frequency_hz, 1000.0)
        self.assertAlmostEqual(args.max_duty, 0.6)
        self.assertAlmostEqual(args.ramp_s, 0.3)
        self.assertTrue(args.quiet)

    def test_boundary_values_accepted(self):
        for duty in (-1.0, 1.0, 0.0):
            with self.subTest(duty=duty):
                self.assertEqual(parse_args(["--duty", str(duty)]).duty, duty)
        for seconds in (0.0, 30.0):
            with self.subTest(seconds=seconds):
                self.assertEqual(parse_args(["--seconds", str(seconds)]).seconds, seconds)
        args = parse_args(["--pwm-frequency-hz", "0.1", "--max-duty", "1", "--ramp-s", "0"])
        self.assertEqual(args.pwm_frequency_hz, 0.1)
        self.assertEqual(args.max_duty, 1.0)
        self.assertEqual(args.ramp_s, 0.0)

    def test_invalid_numeric_args_exit2(self):
        cases = [
            (["--duty", "1.1"], "--duty"),
            (["--duty", "-1.1"], "--duty"),
            (["--duty", "nan"], "--duty"),
            (["--duty", "inf"], "--duty"),
            (["--seconds", "-0.1"], "--seconds"),
            (["--seconds", "30.1"], "--seconds"),
            (["--seconds", "nan"], "--seconds"),
            (["--pwm-frequency-hz", "0"], "--pwm-frequency-hz"),
            (["--pwm-frequency-hz", "10000.1"], "--pwm-frequency-hz"),
            (["--pwm-frequency-hz", "nan"], "--pwm-frequency-hz"),
            (["--max-duty", "0"], "--max-duty"),
            (["--max-duty", "1.1"], "--max-duty"),
            (["--max-duty", "nan"], "--max-duty"),
            (["--ramp-s", "-1"], "--ramp-s"),
            (["--ramp-s", "nan"], "--ramp-s"),
        ]
        for argv, token in cases:
            with self.subTest(argv=argv):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        parse_args(argv)
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn(token, stderr.getvalue())

    def test_invalid_choices_exit2(self):
        for argv, token in (
            (["--side", "middle"], "--side"),
            (["--backend", "pwm"], "--backend"),
        ):
            with self.subTest(argv=argv):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        parse_args(argv)
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn(token, stderr.getvalue())

    def test_format_summary(self):
        cfg = load_drive_config(CONFIG_PATH)
        text = motor_probe._format_summary(parse_args([]), cfg, False, "dry", 0.15)
        for token in ("config=configs/drive/motor_at8236.yaml", "backend=dry armed=False",
                      "dry-run", "side=left logical_duty=+0.150 seconds=2",
                      "ramp_s=0 max_duty=0.85 pwm_frequency=500Hz deadband=0",
                      "left(in1=17,in2=18,invert=False)", "right(in1=22,in2=23,invert=False)"):
            with self.subTest(token=token):
                self.assertIn(token, text)
        armed = motor_probe._format_summary(parse_args(["--enable"]), cfg, True, "lgpio", -0.2)
        self.assertIn("backend=lgpio armed=True", armed)
        self.assertIn("LgpioBackend", armed)
        self.assertIn("真实输出", armed)
        self.assertIn("logical_duty=-0.200", armed)


class ApplyMotorsMappingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_cfg = load_drive_config(CONFIG_PATH)

    def apply_case(self, cfg, side, duty):
        backend, driver, pins = _make_driver(cfg)
        try:
            applied = _apply_motors(driver, side, duty, duty)
            states = dict(driver.states)
            pwm = _nonzero_pwm(backend)
        finally:
            driver.stop()
            driver.close()
        return applied, states, pwm, backend, driver

    def test_initial_safe_state(self):
        backend, driver, pins = _make_driver(self.base_cfg)
        try:
            self.assertEqual(backend.calls, [("level", 17, False), ("level", 18, False),
                                             ("level", 22, False), ("level", 23, False)])
            self.assertEqual(driver.states, {"left": "coast", "right": "coast"})
            self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
            self.assertEqual(pins.all_gpios, (17, 18, 22, 23))
        finally:
            driver.close()

    def test_positive_duty_forward_pin_mapping(self):
        # 左正转：IN1=GPIO17=PWM、IN2=GPIO18=L；右正转：GPIO22=PWM、GPIO23=L。
        for side, expected, gpios, states in (
            ("left", (0.15, 0.0), [17], {"left": "forward", "right": "coast"}),
            ("right", (0.0, 0.15), [22], {"left": "coast", "right": "forward"}),
            ("both", (0.15, 0.15), [17, 22], {"left": "forward", "right": "forward"}),
        ):
            with self.subTest(side=side):
                applied, actual_states, pwm, backend, driver = self.apply_case(self.base_cfg, side, 0.15)
                self.assertEqual(applied, expected)
                self.assertEqual(actual_states, states)
                self.assertEqual([g for g, _f, _d in pwm], gpios)
                for _g, freq, duty in pwm:
                    self.assertAlmostEqual(freq, 500.0)
                    self.assertAlmostEqual(duty, 0.15)
                self.assertTrue(backend.closed)
                self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})

    def test_negative_duty_reverse_pin_mapping(self):
        # 左反转：IN1=GPIO17=L、IN2=GPIO18=PWM；右反转：GPIO22=L、GPIO23=PWM。
        for side, expected, gpios, states in (
            ("left", (-0.15, 0.0), [18], {"left": "reverse", "right": "coast"}),
            ("right", (0.0, -0.15), [23], {"left": "coast", "right": "reverse"}),
            ("both", (-0.15, -0.15), [18, 23], {"left": "reverse", "right": "reverse"}),
        ):
            with self.subTest(side=side):
                applied, actual_states, pwm, backend, _driver = self.apply_case(self.base_cfg, side, -0.15)
                self.assertEqual(applied, expected)
                self.assertEqual(actual_states, states)
                self.assertEqual([g for g, _f, _d in pwm], gpios)
                self.assertTrue(all(abs(duty - 0.15) < 1e-12 for _g, _f, duty in pwm))

    def test_invert_maps_physical_sign_and_pin(self):
        cases = (
            ({"left_invert": True}, "left", 0.15, (-0.15, 0.0), [18],
             {"left": "reverse", "right": "coast"}),
            ({"right_invert": True}, "right", 0.15, (0.0, -0.15), [23],
             {"left": "coast", "right": "reverse"}),
            ({"left_invert": True, "right_invert": True}, "both", 0.15, (-0.15, -0.15), [18, 23],
             {"left": "reverse", "right": "reverse"}),
        )
        for overrides, side, duty, expected, gpios, states in cases:
            with self.subTest(overrides=overrides, side=side):
                cfg = apply_overrides(self.base_cfg, **overrides)
                applied, actual_states, pwm, _backend, _driver = self.apply_case(cfg, side, duty)
                self.assertEqual(applied, expected)
                self.assertEqual(actual_states, states)
                self.assertEqual([g for g, _f, _d in pwm], gpios)

    def test_duty_clamped_to_max_duty(self):
        for duty, sign, gpio in ((0.95, 1.0, 17), (-0.95, -1.0, 18)):
            with self.subTest(duty=duty):
                applied, states, pwm, _backend, _driver = self.apply_case(self.base_cfg, "left", duty)
                self.assertEqual(applied[0], sign * 0.85)
                self.assertEqual(applied[1], 0.0)
                self.assertEqual([g for g, _f, _d in pwm], [gpio])
                self.assertAlmostEqual(pwm[0][2], 0.85)
                self.assertEqual(states["left"], "forward" if duty > 0 else "reverse")

    def test_unknown_side_rejected(self):
        backend, driver, pins = _make_driver(self.base_cfg)
        try:
            with self.assertRaises(ValueError):
                _apply_motors(driver, "middle", 0.15, 0.15)
            with self.assertRaises(ValueError):
                probe_duty(driver, side="middle", duty=0.15, seconds=0.1, ramp_s=0.0)
            # 参数校验失败不应产生任何 PWM。
            self.assertEqual(_nonzero_pwm(backend), [])
        finally:
            driver.close()


class ProbeDutyTimingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_cfg = load_drive_config(CONFIG_PATH)

    def build(self):
        backend, driver, pins = _make_driver(self.base_cfg)
        self.addCleanup(driver.close)
        return backend, driver, pins

    def test_immediate_target_and_duration_sleeps(self):
        backend, driver, _pins = self.build()
        clock = FakeClock(0.0)
        sleeps = []

        def fake_sleep(dt):
            sleeps.append(round(dt, 9))
            clock.advance(dt)

        applied = probe_duty(driver, side="left", duty=0.2, seconds=0.12, ramp_s=0.0,
                             clock=clock, sleep=fake_sleep, step_s=0.05)
        self.assertEqual(applied, (0.2, 0.0))
        self.assertEqual(sleeps, [0.05, 0.05, 0.02])
        self.assertAlmostEqual(clock(), 0.12, places=9)
        pwm = _nonzero_pwm(backend)
        self.assertEqual([g for g, _f, _d in pwm], [17])
        self.assertAlmostEqual(pwm[0][2], 0.2)
        self.assertEqual(driver.states, {"left": "forward", "right": "coast"})

    def test_seconds_zero_emits_no_pwm(self):
        backend, driver, _pins = self.build()
        clock = FakeClock(0.0)
        sleeps = []
        applied = probe_duty(driver, side="both", duty=0.2, seconds=0.0, ramp_s=0.0,
                             clock=clock, sleep=sleeps.append)
        self.assertEqual(applied, (0.0, 0.0))
        self.assertEqual(sleeps, [])
        self.assertEqual(_nonzero_pwm(backend), [])
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})
        self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})

    def test_ramp_soft_start_reaches_target_without_overshoot(self):
        backend, driver, _pins = self.build()
        clock = FakeClock(0.0)
        sleeps = []

        def fake_sleep(dt):
            sleeps.append(round(dt, 9))
            clock.advance(dt)

        applied = probe_duty(driver, side="left", duty=0.2, seconds=0.2, ramp_s=0.2,
                             clock=clock, sleep=fake_sleep, step_s=0.05)
        self.assertEqual(applied, (0.2, 0.0))
        self.assertEqual(sleeps, [0.05, 0.05, 0.05, 0.05])
        self.assertAlmostEqual(clock(), 0.2, places=9)
        duties = [d for _g, _f, d in _nonzero_pwm(backend)]
        # 0.05s/0.2s * 0.2 = 0.05 步进：0.05, 0.10, 0.15, 0.20。
        self.assertEqual(len(duties), 4)
        for got, expected in zip(duties, (0.05, 0.10, 0.15, 0.20)):
            self.assertAlmostEqual(got, expected, places=9)
        self.assertTrue(all(d <= 0.2 + 1e-12 for d in duties))

    def test_ramp_shorter_window_never_overshoots(self):
        backend, driver, _pins = self.build()
        clock = FakeClock(0.0)
        sleeps = []

        def fake_sleep(dt):
            sleeps.append(round(dt, 9))
            clock.advance(dt)

        # seconds=0.1 < ramp_s=0.4：结束时应为 0.2 * 0.1/0.4 = 0.05，绝不超调。
        applied = probe_duty(driver, side="left", duty=0.2, seconds=0.1, ramp_s=0.4,
                             clock=clock, sleep=fake_sleep, step_s=0.05)
        self.assertAlmostEqual(applied[0], 0.05, places=9)
        self.assertEqual(applied[1], 0.0)
        duties = [d for _g, _f, d in _nonzero_pwm(backend)]
        self.assertEqual(len(duties), 2)
        for got, expected in zip(duties, (0.025, 0.05)):
            self.assertAlmostEqual(got, expected, places=9)
        self.assertTrue(all(d < 0.2 for d in duties))

    def test_stop_requested_ends_early(self):
        backend, driver, _pins = self.build()
        clock = FakeClock(0.0)
        flag = {"stop": False}
        sleeps = []

        def fake_sleep(dt):
            sleeps.append(round(dt, 9))
            clock.advance(dt)
            if clock() >= 0.06:
                flag["stop"] = True

        started = clock()
        applied = probe_duty(driver, side="left", duty=0.2, seconds=5.0, ramp_s=0.0,
                             clock=clock, sleep=fake_sleep, step_s=0.05,
                             stop_requested=lambda: flag["stop"])
        self.assertEqual(applied, (0.2, 0.0))
        self.assertEqual(sleeps, [0.05, 0.05])
        self.assertLess(clock() - started, 0.2)
        self.assertEqual(driver.states, {"left": "forward", "right": "coast"})

    def test_probe_does_not_touch_hardware_in_dry(self):
        backend, driver, _pins = self.build()
        clock = FakeClock(0.0)
        applied = probe_duty(driver, side="both", duty=-0.3, seconds=0.1, ramp_s=0.0,
                             clock=clock, sleep=clock.advance, step_s=0.05)
        self.assertEqual(applied, (-0.3, -0.3))
        self.assertFalse(getattr(backend, "is_real", False))
        self.assertEqual(driver.last_output, {"left": -0.3, "right": -0.3})
        self.assertEqual(driver.states, {"left": "reverse", "right": "reverse"})
        self.assertEqual({g for g, _f, _d in _nonzero_pwm(backend)}, {18, 23})
        # 清理后必须滑行归零。
        driver.stop()
        self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})


class ProbeMainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_cfg = load_drive_config(CONFIG_PATH)

    def run_main(self, argv, *, spy_build=True):
        out, err = io.StringIO(), io.StringIO()
        holder = {}
        real_build = motor_probe._build_driver

        def spy_build_fn(cfg, *, armed):
            result = real_build(cfg, armed=armed)
            holder["build"] = result
            holder["armed"] = armed
            return result

        if spy_build:
            with mock.patch.object(motor_probe, "_build_driver", side_effect=spy_build_fn):
                with redirect_stdout(out), redirect_stderr(err):
                    rc = main(argv)
        else:
            with redirect_stdout(out), redirect_stderr(err):
                rc = main(argv)
        return rc, out.getvalue(), err.getvalue(), holder

    def assert_driver_safe_and_closed(self, holder):
        backend, driver, _pins = holder["build"]
        self.assertTrue(backend.closed)
        self.assertTrue(driver.closed)
        self.assertEqual(driver.last_output, {"left": 0.0, "right": 0.0})
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})
        calls = backend.calls
        pwm_nonzero = [i for i, c in enumerate(calls) if c[0] == "pwm" and c[3] > 0.0]
        if pwm_nonzero:
            last = pwm_nonzero[-1]
            self.assertTrue(all(c[3] == 0.0 for c in calls[last + 1:] if c[0] == "pwm"))
            levels_after = [c for c in calls[last + 1:] if c[0] == "level"]
            self.assertTrue(levels_after)
            self.assertTrue(all(c[2] is False for c in levels_after))
        return backend, driver

    def test_dry_run_left_default_output_and_stop(self):
        rc, out, err, holder = self.run_main(["--config", str(CONFIG_PATH), "--seconds", "0.01"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("backend=dry armed=False", out)
        self.assertIn("side=left logical_duty=+0.150 seconds=0.01", out)
        self.assertIn("applied duty: left=+0.150 right=+0.000", out)
        self.assertIn("stop: coast", out)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        self.assertFalse(holder["armed"])
        pwm = _nonzero_pwm(backend)
        self.assertEqual([g for g, _f, _d in pwm], [17])
        self.assertAlmostEqual(pwm[0][2], 0.15)
        self.assertAlmostEqual(pwm[0][1], 500.0)

    def test_dry_run_right_negative_and_both(self):
        with self.subTest(case="right-negative"):
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--side", "right", "--duty", "-0.2",
                "--seconds", "0.01",
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            self.assertIn("applied duty: left=+0.000 right=-0.200", out)
            backend, driver = self.assert_driver_safe_and_closed(holder)
            pwm = _nonzero_pwm(backend)
            self.assertEqual([g for g, _f, _d in pwm], [23])
            self.assertAlmostEqual(pwm[0][2], 0.2)
        with self.subTest(case="both-positive"):
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--side", "both", "--duty", "0.1",
                "--seconds", "0.01",
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            self.assertIn("applied duty: left=+0.100 right=+0.100", out)
            backend, driver = self.assert_driver_safe_and_closed(holder)
            self.assertEqual({g for g, _f, _d in _nonzero_pwm(backend)}, {17, 22})

    def test_dry_run_respects_config_invert(self):
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        data["drive"]["left_invert"] = True
        data["drive"]["right_invert"] = True
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
            rc, out, err, holder = self.run_main([
                "--config", str(path), "--side", "both", "--duty", "0.2", "--seconds", "0.01",
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("invert=True", out)
        self.assertIn("applied duty: left=-0.200 right=-0.200", out)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        # 反相后物理上走 IN2：左 GPIO18、右 GPIO23。
        self.assertEqual({g for g, _f, _d in _nonzero_pwm(backend)}, {18, 23})

    def test_duty_above_max_duty_is_clamped_and_warns(self):
        rc, out, err, holder = self.run_main([
            "--config", str(CONFIG_PATH), "--side", "left", "--duty", "0.8",
            "--max-duty", "0.5", "--seconds", "0.01",
        ])
        self.assertEqual(rc, 0)
        self.assertIn("超过 max_duty", err)
        self.assertIn("applied duty: left=+0.500 right=+0.000", out)
        backend, _driver = self.assert_driver_safe_and_closed(holder)
        pwm = _nonzero_pwm(backend)
        self.assertEqual([g for g, _f, _d in pwm], [17])
        self.assertAlmostEqual(pwm[0][2], 0.5)

    def test_seconds_zero_only_initializes_and_stops(self):
        rc, out, err, holder = self.run_main([
            "--config", str(CONFIG_PATH), "--side", "both", "--duty", "0.3", "--seconds", "0",
        ])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("seconds=0", out)
        self.assertIn("applied duty: left=+0.000 right=+0.000", out)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        self.assertEqual(_nonzero_pwm(backend), [])
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})

    def test_ramp_warns_when_longer_than_seconds_and_climbs(self):
        rc, out, err, holder = self.run_main([
            "--config", str(CONFIG_PATH), "--side", "left", "--duty", "0.2",
            "--ramp-s", "0.2", "--seconds", "0.12",
        ])
        self.assertEqual(rc, 0)
        self.assertIn("ramp_s=0.2s > seconds=0.12s", err)
        self.assertIn("不会达到目标占空比", err)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        pwm_duties = [d for _g, _f, d in _nonzero_pwm(backend)]
        self.assertGreaterEqual(len(pwm_duties), 2)
        self.assertEqual(pwm_duties, sorted(pwm_duties))
        self.assertTrue(all(d < 0.2 for d in pwm_duties), msg=pwm_duties)
        # 最终 applied 应与最后一次非零 PWM 一致（爬坡中结束，不超调）。
        m = None
        for line in out.splitlines():
            if "applied duty:" in line:
                m = line
        self.assertIsNotNone(m, msg=out)
        applied_left = float(m.split("left=")[1].split()[0])
        self.assertGreater(applied_left, 0.0)
        self.assertLess(applied_left, 0.2)
        self.assertAlmostEqual(applied_left, pwm_duties[-1], places=3)

    def test_lgpio_refused_without_all_three_conditions(self):
        # 1) --backend lgpio 但无 --enable
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _holder = self.run_main([
                "--config", str(CONFIG_PATH), "--backend", "lgpio", "--seconds", "0.01",
            ], spy_build=False)
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertEqual(out, "")
        self.assertIn("--enable", err)
        self.assertIn("拒绝真实输出", err)
        # 2) --enable 但 backend=dry
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _holder = self.run_main([
                "--config", str(CONFIG_PATH), "--enable", "--seconds", "0.01",
            ], spy_build=False)
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("--enable 只能与 backend=lgpio", err)
        self.assertIn("dry", err)
        # 3) --backend lgpio --enable 但 YAML enable_motors: false
        with _no_lgpio_patch() as lgpio:
            rc, out, err, _holder = self.run_main([
                "--config", str(CONFIG_PATH), "--backend", "lgpio", "--enable", "--seconds", "0.01",
            ], spy_build=False)
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("enable_motors", err)
        self.assertIn("configs/drive/motor_at8236.yaml", err)
        self.assertEqual(out, "")

    def test_lgpio_refused_when_yaml_enabled_but_cli_enable_missing(self):
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        data["drive"]["backend"] = "lgpio"
        data["drive"]["enable_motors"] = True
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
            with _no_lgpio_patch() as lgpio:
                rc, out, err, _holder = self.run_main([
                    "--config", str(path), "--seconds", "0.01",
                ], spy_build=False)
        self.assertEqual(rc, 2)
        self.assertFalse(lgpio.called)
        self.assertIn("--enable", err)
        self.assertEqual(out, "")

    def test_armed_path_offline_selects_lgpio_without_hardware(self):
        data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
        data["drive"]["backend"] = "lgpio"
        data["drive"]["enable_motors"] = True
        created = []
        real_dry = motor_probe.DryRunBackend

        def fake_lgpio(gpiochip=0, **kwargs):
            backend = real_dry()
            created.append((gpiochip, kwargs, backend))
            return backend

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "motor.yaml"
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
            with mock.patch.object(motor_probe, "LgpioBackend", side_effect=fake_lgpio):
                rc, out, err, holder = self.run_main([
                    "--config", str(path), "--backend", "lgpio", "--enable",
                    "--side", "left", "--duty", "0.1", "--seconds", "0.01",
                ])
        self.assertEqual(rc, 0)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0][0], 0)
        self.assertIs(holder["armed"], True)
        self.assertIn("真实输出已启用", err)
        self.assertIn("backend=lgpio armed=True", out)
        self.assertIn("LgpioBackend", out)
        self.assertIn("applied duty: left=+0.100 right=+0.000", out)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        self.assertIs(backend, created[0][2])
        self.assertIs(driver.backend, backend)
        self.assertEqual([g for g, _f, _d in _nonzero_pwm(backend)], [17])

    def test_bad_config_exit2_before_build(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.yaml"
            with mock.patch.object(motor_probe, "_build_driver", side_effect=AssertionError("不应构造")) as build:
                rc, out, err, _holder = self.run_main([
                    "--config", str(missing), "--seconds", "0.01",
                ], spy_build=False)
        self.assertEqual(rc, 2)
        self.assertFalse(build.called)
        self.assertIn(str(missing), err)
        self.assertEqual(out, "")

    def test_parse_error_exits_2_without_touching_driver(self):
        with _no_lgpio_patch() as lgpio, mock.patch.object(
                motor_probe, "_build_driver", side_effect=AssertionError("不应构造")) as build:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as ctx:
                    main(["--duty", "1.5", "--backend", "lgpio", "--enable"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertFalse(lgpio.called)
        self.assertFalse(build.called)
        self.assertIn("--duty", stderr.getvalue())

    def test_quiet_suppresses_stdout_but_not_warnings(self):
        with _no_lgpio_patch() as lgpio:
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--seconds", "0.01", "--quiet",
            ])
        self.assertEqual(rc, 0)
        self.assertFalse(lgpio.called)
        self.assertEqual(out, "")
        self.assertEqual(err, "")
        self.assert_driver_safe_and_closed(holder)
        # 即使 --quiet，超 max_duty 的安全/限幅提示仍写 stderr。
        rc, out, err, holder = self.run_main([
            "--config", str(CONFIG_PATH), "--duty", "0.8", "--max-duty", "0.5",
            "--seconds", "0.01", "--quiet",
        ])
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")
        self.assertIn("超过 max_duty", err)
        self.assert_driver_safe_and_closed(holder)

    def test_keyboard_interrupt_applies_then_safe_stops(self):
        def fake_probe(driver, **kwargs):
            driver.set_motor("left", 0.2)
            raise KeyboardInterrupt()

        with mock.patch.object(motor_probe, "probe_duty", side_effect=fake_probe):
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--side", "left", "--duty", "0.2", "--seconds", "1",
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("中断", out)
        self.assertIn("applied duty: left=+0.200 right=+0.000", out)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        self.assertEqual([g for g, _f, _d in _nonzero_pwm(backend)], [17])
        self.assertEqual(driver.states, {"left": "coast", "right": "coast"})

    def test_sigterm_clean_exit_and_stop(self):
        real_probe = motor_probe.probe_duty
        armed = threading.Event()
        fired = {"value": False}

        def probe_spy(driver, **kwargs):
            def fire():
                if armed.is_set():
                    fired["value"] = True
                    os.kill(os.getpid(), signal.SIGTERM)

            timer = threading.Timer(0.15, fire)
            timer.daemon = True
            timer.start()
            armed.set()
            try:
                return real_probe(driver, **kwargs)
            finally:
                armed.clear()
                if timer.is_alive():
                    timer.cancel()
                    timer.join(timeout=1.0)

        with mock.patch.object(motor_probe, "probe_duty", side_effect=probe_spy):
            started = time.monotonic()
            rc, out, err, holder = self.run_main([
                "--config", str(CONFIG_PATH), "--side", "left", "--duty", "0.15", "--seconds", "5",
            ])
            elapsed = time.monotonic() - started
        self.assertTrue(fired["value"])
        self.assertEqual(rc, 0)
        self.assertLess(elapsed, 2.0)
        self.assertEqual(err, "")
        self.assertIn("中断", out)
        self.assertIn("applied duty: left=+0.150 right=+0.000", out)
        self.assertIn("stop: coast", out)
        backend, driver = self.assert_driver_safe_and_closed(holder)
        self.assertEqual({g for g, _f, _d in _nonzero_pwm(backend)}, {17})


if __name__ == "__main__":
    unittest.main()
