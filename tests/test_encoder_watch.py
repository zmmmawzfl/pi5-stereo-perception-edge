"""encoder_watch：参数校验、边沿计数、格式化、轮询循环与 lgpio 包装（伪模块）测试。"""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from pi.tools import encoder_watch as ew


class FakeClock:
    def __init__(self, step=0.1, start=0.0):
        self.t = float(start)
        self.step = float(step)

    def __call__(self):
        self.t += self.step
        return self.t


class FakeLgpio(types.ModuleType):
    SET_PULL_UP = 32

    def __init__(self, fail_on=None):
        super().__init__("lgpio")
        self.fail_on = fail_on
        self.claims = []
        self.freed = []
        self.closed = []
        self.levels = {}

    def gpiochip_open(self, chip):
        return 7

    def gpio_claim_input(self, handle, pin, flags):
        if self.fail_on == pin:
            raise RuntimeError("GPIO busy")
        self.claims.append((handle, pin, flags))

    def gpio_read(self, handle, pin):
        return self.levels.get(pin, 0)

    def gpio_free(self, handle, pin):
        self.freed.append((handle, pin))

    def gpiochip_close(self, handle):
        self.closed.append(handle)


class GpioListTest(unittest.TestCase):
    def test_parse_valid(self):
        self.assertEqual(ew.parse_gpio_list("16, 19,20"), (16, 19, 20))
        self.assertEqual(ew.parse_gpio_list("0,27"), (0, 27))

    def test_parse_invalid(self):
        for raw in ("", "  ", "16,,20", "abc", "16,28", "-1", "16,16", "16.0"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                ew.parse_gpio_list(raw)

    def test_gpio_label(self):
        self.assertEqual(ew.gpio_label(20), "GPIO20(Pin38)")
        self.assertEqual(ew.gpio_label(16), "GPIO16(Pin36)")
        self.assertEqual(ew.gpio_label(25), "GPIO25")


class EdgeCounterTest(unittest.TestCase):
    def test_counts_only_changes(self):
        c = ew.EdgeCounter([20, 16, 19], {20: 1, 16: 0, 19: 1})
        self.assertFalse(c.observe(20, 1, 0.1))
        self.assertTrue(c.observe(20, 0, 0.2))
        self.assertTrue(c.observe(16, 1, 0.25))
        self.assertTrue(c.observe(20, 1, 0.3))
        self.assertEqual(c.total, {20: 2, 16: 1, 19: 0})
        self.assertEqual(c.interval, {20: 2, 16: 1, 19: 0})
        self.assertEqual(c.first_change_s[20], 0.2)
        self.assertEqual(c.last_change_s[20], 0.3)
        self.assertIsNone(c.first_change_s[19])
        c.reset_interval()
        self.assertEqual(c.interval, {20: 0, 16: 0, 19: 0})
        self.assertEqual(c.total, {20: 2, 16: 1, 19: 0})
        self.assertEqual(c.levels(), {20: 1, 16: 1, 19: 1})

    def test_bad_level_or_unknown_pin(self):
        c = ew.EdgeCounter([20], {20: 1})
        with self.assertRaises(ValueError):
            c.observe(20, 2, 0.1)
        with self.assertRaises(KeyError):
            c.observe(21, 0, 0.1)


class FormatTest(unittest.TestCase):
    def test_interval_has_interval_and_total(self):
        line = ew.format_interval(1.5, {20: 12, 16: 12}, {20: 120, 16: 119, 19: 0},
                                  [20, 16, 19])
        self.assertIn("20=12/120", line)
        self.assertIn("16=12/119", line)
        self.assertIn("19=0/0", line)
        self.assertIn("活动: 20,16", line)

    def test_interval_no_activity(self):
        line = ew.format_interval(0.5, {20: 0}, {20: 0}, [20])
        self.assertIn("活动: -", line)

    def test_summary(self):
        text = ew.format_summary([20, 16, 19], {20: 5, 16: 4, 19: 0},
                                 {20: 0.5, 16: 0.6, 19: None},
                                 {20: 2.0, 16: 1.5, 19: None}, 2.5)
        self.assertIn("GPIO20(Pin38)=5", text)
        self.assertIn("GPIO16(Pin36)=4", text)
        self.assertIn("活动脚: GPIO20(Pin38), GPIO16(Pin36)", text)
        self.assertIn("首次=0.50s 末次=2.00s", text)
        self.assertIn("GPIO16(Pin36) 首次=0.60s 末次=1.50s", text)

    def test_build_summary(self):
        c = ew.EdgeCounter([20, 16], {20: 1, 16: 1})
        c.observe(20, 0, 0.0)
        c.observe(20, 1, 1.2)
        c.observe(16, 0, 1.3)
        data = ew.build_summary([20, 16], c, 2.3456, 10.0, False)
        self.assertEqual(data["counts"], {"20": 2, "16": 1})
        self.assertEqual(data["active_pins"], [20, 16])
        self.assertEqual(data["elapsed_s"], 2.346)
        self.assertEqual(data["first_change_s"]["20"], 0.0)
        self.assertEqual(data["last_change_s"]["20"], 1.2)
        self.assertFalse(data["stopped_by_signal"])


class MonitorLoopTest(unittest.TestCase):
    def test_loop_prints_and_counts(self):
        clk = FakeClock(step=0.1)
        state = {20: 1, 16: 0}
        lines = []

        def read_pin(pin):
            if pin == 20:
                state[pin] ^= 1
            return state[pin]

        summary = ew.monitor_pins([20, 16], 0.5, 0.2, read_pin, clock=clk,
                                  emit=lines.append)
        self.assertGreater(summary["counts"]["20"], 0)
        self.assertEqual(summary["counts"]["16"], 0)
        self.assertEqual(summary["active_pins"], [20])
        self.assertEqual(summary["elapsed_s"], 0.5)
        self.assertTrue(any("区间/累计" in line for line in lines))
        self.assertTrue(any("DONE" in line for line in lines))
        self.assertFalse(summary["stopped_by_signal"])

    def test_stop_flag_breaks_early(self):
        clk = FakeClock(step=0.1)
        stop = [False]
        lines = []

        def emit(msg):
            lines.append(msg)
            if "区间/累计" in msg:
                stop[0] = True

        summary = ew.monitor_pins([20], 100.0, 0.2, lambda pin: 0, clock=clk,
                                  stop_flag=stop, emit=emit)
        self.assertTrue(summary["stopped_by_signal"])
        self.assertLess(summary["elapsed_s"], 1.0)
        self.assertEqual(summary["counts"]["20"], 0)


class CliTest(unittest.TestCase):
    def _parse_err(self, argv):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                ew.parse_args(argv)
        self.assertEqual(ctx.exception.code, 2)

    def test_defaults(self):
        args = ew.parse_args([])
        self.assertEqual(args.gpios, ew.DEFAULT_GPIOS)
        self.assertEqual(args.seconds, ew.DEFAULT_SECONDS)
        self.assertEqual(args.interval, ew.DEFAULT_INTERVAL)
        self.assertIsNone(args.out)

    def test_bad_args(self):
        for argv in (["--seconds", "0"], ["--seconds", "nan"], ["--seconds", "abc"],
                     ["--interval", "0"], ["--interval", "inf"],
                     ["--gpios", ""], ["--gpios", "16,16"], ["--gpios", "28"]):
            with self.subTest(argv=argv):
                self._parse_err(argv)

    def test_valid_args(self):
        args = ew.parse_args(["--seconds", "2.5", "--interval", "0.2",
                              "--gpios", "20,16", "--out", "/tmp/x.json"])
        self.assertEqual(args.seconds, 2.5)
        self.assertEqual(args.interval, 0.2)
        self.assertEqual(args.gpios, (20, 16))
        self.assertEqual(args.out, "/tmp/x.json")


class LgpioWrapperTest(unittest.TestCase):
    def test_run_cleans_up_and_writes_json(self):
        fake = FakeLgpio()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "sub" / "result.json"
            buf = io.StringIO()
            with mock.patch.dict(sys.modules, {"lgpio": fake}):
                with contextlib.redirect_stdout(buf):
                    rc = ew._run_lgpio((20, 16), 0.01, 0.005, str(out), [False])
            self.assertEqual(rc, 0)
            text = buf.getvalue()
            self.assertIn("READY", text)
            self.assertIn("GPIO20(Pin38)", text)
            self.assertEqual([c[1] for c in fake.claims], [20, 16])
            self.assertEqual(fake.freed, [(7, 20), (7, 16)])
            self.assertEqual(fake.closed, [7])
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["pins"], [20, 16])
            self.assertEqual(data["counts"], {"20": 0, "16": 0})

    def test_claim_failure_cleans_up(self):
        fake = FakeLgpio(fail_on=16)
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"lgpio": fake}):
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = ew._run_lgpio((20, 16), 0.01, 0.005, None, [False])
        self.assertEqual(rc, 2)
        self.assertEqual(fake.claims, [(7, 20, 32)])
        self.assertEqual(fake.freed, [(7, 20)])
        self.assertEqual(fake.closed, [7])


class WriteSummaryTest(unittest.TestCase):
    def test_write_summary_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "a" / "b.json"
            ew.write_summary_json(str(target), {"x": 1, "中文": "值"})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")),
                             {"x": 1, "中文": "值"})
            self.assertFalse(target.with_name("b.json.tmp").exists())


if __name__ == "__main__":
    unittest.main()
