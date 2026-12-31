"""encoder_read / encoder.QuadratureDecoder：纯逻辑状态机、轮询采样、CLI 测试。"""
import argparse
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

from pi.drive.encoder import QuadratureDecoder, monitor_encoders
from pi.tools import encoder_read as er


class QuadratureDecoderTest(unittest.TestCase):
    def test_forward_sequence_counts_four_steps(self):
        d = QuadratureDecoder(0, 0)
        steps = [d.update(a, b) for a, b in [(0, 1), (1, 1), (1, 0), (0, 0)]]
        self.assertEqual(steps, [1, 1, 1, 1])
        self.assertEqual(d.count, 4)
        self.assertEqual(d.valid_edges, 4)
        self.assertEqual(d.invalid, 0)

    def test_reverse_sequence_negative(self):
        d = QuadratureDecoder(0, 0)
        steps = [d.update(a, b) for a, b in [(1, 0), (1, 1), (0, 1), (0, 0)]]
        self.assertEqual(steps, [-1, -1, -1, -1])
        self.assertEqual(d.count, -4)

    def test_same_state_no_count_and_invalid(self):
        d = QuadratureDecoder(0, 0)
        self.assertEqual(d.update(0, 0), 0)
        self.assertEqual(d.update(1, 1), 0)  # both bits change: invalid
        self.assertEqual(d.invalid, 1)
        self.assertEqual(d.count, 0)
        self.assertEqual(d.update(1, 0), 1)  # state machine recovers
        self.assertEqual(d.count, 1)

    def test_invert_and_swap(self):
        d = QuadratureDecoder(0, 0, invert=True)
        self.assertEqual(d.update(0, 1), -1)
        s = QuadratureDecoder(0, 0, swap=True)
        self.assertEqual(s.update(0, 1), -1)  # swap flips direction
        both = QuadratureDecoder(0, 0, swap=True, invert=True)
        self.assertEqual(both.update(0, 1), 1)

    def test_bad_levels_raise(self):
        with self.assertRaises(ValueError):
            QuadratureDecoder(0, 2)
        d = QuadratureDecoder(0, 0)
        with self.assertRaises(ValueError):
            d.update(-1, 0)

    def test_reset(self):
        d = QuadratureDecoder(0, 0)
        d.update(0, 1)
        d.reset()
        self.assertEqual((d.count, d.valid_edges, d.invalid), (0, 0, 0))


class FakeClock:
    def __init__(self, step=0.25):
        self.t = float(step)
        self.step = float(step)

    def __call__(self):
        self.t += self.step
        return self.t


class MonitorTest(unittest.TestCase):
    def test_monitor_counts_forward_and_reverse(self):
        # per-sample (la, lb, ra, rb); initial state 0000 is read at t0.
        seq = [(0, 0, 0, 0), (0, 1, 1, 0), (1, 1, 1, 1), (1, 0, 0, 1), (0, 0, 0, 0)]
        pins = (20, 21, 26, 27)
        calls = [0]

        def read_pin(pin):
            i = min((calls[0] // 4), len(seq) - 1)
            calls[0] += 1
            return seq[i][pins.index(pin)]

        msgs = []
        summary = monitor_encoders((20, 21), (26, 27), 1.0, 0.25, read_pin,
                                   clock=FakeClock(), emit=msgs.append)
        self.assertEqual(summary["left"]["count"], 4)
        self.assertEqual(summary["right"]["count"], -4)
        self.assertEqual(summary["left"]["direction"], "forward")
        self.assertEqual(summary["right"]["direction"], "reverse")
        self.assertEqual(summary["left"]["invalid"], 0)
        self.assertEqual(summary["right"]["invalid"], 0)
        self.assertTrue(msgs)
        json.dumps(summary)

    def test_monitor_invert_and_cpr(self):
        seq = [(0, 0, 0, 0), (0, 1, 1, 0), (1, 1, 1, 1), (1, 0, 0, 1), (0, 0, 0, 0)]
        pins = (20, 21, 26, 27)
        calls = [0]

        def read_pin(pin):
            i = min((calls[0] // 4), len(seq) - 1)
            calls[0] += 1
            return seq[i][pins.index(pin)]

        summary = monitor_encoders((20, 21), (26, 27), 1.0, 0.25, read_pin,
                                   clock=FakeClock(), emit=lambda m: None,
                                   left_invert=True, left_cpr=4, right_cpr=4)
        self.assertEqual(summary["left"]["count"], -4)
        self.assertEqual(summary["left"]["direction"], "reverse")
        # elapsed is 1.0 s -> -4 counts/s / 4 cpr = -1 rev/s -> -60 rpm
        self.assertEqual(summary["left"]["rpm"], -60.0)
        self.assertEqual(summary["right"]["rpm"], -60.0)

    def test_monitor_rejects_bad_pins(self):
        with self.assertRaises(ValueError):
            monitor_encoders((20, 21), (20, 27), 1.0, 1.0, lambda p: 0)
        with self.assertRaises(ValueError):
            monitor_encoders((20,), (26, 27), 1.0, 1.0, lambda p: 0)

    def test_monitor_stop_flag(self):
        summary = monitor_encoders((20, 21), (26, 27), 10.0, 1.0, lambda p: 0,
                                   stop_flag=[True])
        self.assertTrue(summary["stopped_by_signal"])
        self.assertEqual(summary["left"]["count"], 0)


class CliTest(unittest.TestCase):
    def test_parse_defaults(self):
        ns = er.parse_args([])
        self.assertEqual(ns.seconds, 10.0)
        self.assertEqual(ns.interval, 1.0)
        self.assertFalse(ns.left_invert)
        self.assertIsNone(ns.left_cpr)

    def test_parse_rejects_nonpositive(self):
        with self.assertRaises(SystemExit):
            er.parse_args(["--seconds", "0"])
        with self.assertRaises(SystemExit):
            er.parse_args(["--left-cpr", "-1"])

    def test_write_summary_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x", "enc.json")
            er.write_summary_json(path, {"left": {"count": 1}})
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"left": {"count": 1}})

    def test_main_loads_config_encoders(self):
        cfg = mock.Mock()
        cfg.encoders.left.a, cfg.encoders.left.b = 20, 21
        cfg.encoders.right.a, cfg.encoders.right.b = 26, 27
        with mock.patch.object(er, "load_drive_config", return_value=cfg), \
                mock.patch.object(er, "_run_lgpio", return_value=0) as run:
            rc = er.main(["--seconds", "1"])
        self.assertEqual(rc, 0)
        self.assertEqual(run.call_args[0][1], (20, 21))
        self.assertEqual(run.call_args[0][2], (26, 27))

    def test_main_missing_encoders_returns_2(self):
        cfg = mock.Mock()
        cfg.encoders = None
        with mock.patch.object(er, "load_drive_config", return_value=cfg):
            self.assertEqual(er.main([]), 2)


class FakeLgpio(types.ModuleType):
    SET_PULL_UP = 32

    def __init__(self):
        super().__init__("lgpio")
        self.claims = []
        self.freed = []
        self.closed = []

    def gpiochip_open(self, chip):
        return 7

    def gpio_claim_input(self, handle, pin, flags):
        self.claims.append(pin)

    def gpio_read(self, handle, pin):
        return 0

    def gpio_free(self, handle, pin):
        self.freed.append(pin)

    def gpiochip_close(self, handle):
        self.closed.append(handle)


class LgpioWrapperTest(unittest.TestCase):
    def test_run_lgpio_claims_frees_all_four(self):
        fake = FakeLgpio()
        args = argparse.Namespace(seconds=1.0, interval=0.5, out=None,
                                  left_invert=False, right_invert=False,
                                  left_cpr=None, right_cpr=None)
        with mock.patch.dict(sys.modules, {"lgpio": fake}), \
                mock.patch.object(er, "monitor_encoders",
                                  return_value={"left": {}, "right": {}}):
            rc = er._run_lgpio(args, (20, 21), (26, 27), [False])
        self.assertEqual(rc, 0)
        self.assertEqual(fake.claims, [20, 21, 26, 27])
        self.assertEqual(fake.freed, [20, 21, 26, 27])
        self.assertEqual(fake.closed, [7])


if __name__ == "__main__":
    unittest.main()
