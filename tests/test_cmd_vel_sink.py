import io
import json
import math
import unittest
from contextlib import redirect_stderr, redirect_stdout

from pi.tools.cmd_vel_sink import parse_args, validate_cmd


class CmdVelSinkTest(unittest.TestCase):
    def test_valid(self):
        cmd = validate_cmd(json.dumps({"v": 1, "lin": 0.2, "ang": -0.4,
                                       "stamp": 10, "seq": 3}), 0.6, 1.5)
        self.assertAlmostEqual(cmd["linear"], 0.2)
        self.assertAlmostEqual(cmd["angular"], -0.4)
        self.assertEqual(cmd["seq"], 3)

    def test_wrong_version(self):
        with self.assertRaises(ValueError):
            validate_cmd(json.dumps({"v": 2, "lin": 0, "ang": 0, "stamp": 1}), 0.6, 1.5)

    def test_missing_field(self):
        with self.assertRaises(ValueError):
            validate_cmd(json.dumps({"v": 1, "lin": 0, "stamp": 1}), 0.6, 1.5)

    def test_non_finite(self):
        with self.assertRaises(ValueError):
            validate_cmd(json.dumps({"v": 1, "lin": math.nan, "ang": 0, "stamp": 1}), 0.6, 1.5)

    def test_over_speed(self):
        with self.assertRaises(ValueError):
            validate_cmd(json.dumps({"v": 1, "lin": 1.0, "ang": 0, "stamp": 1}), 0.6, 1.5)

    def test_accepts_json_string(self):
        cmd = validate_cmd(json.dumps({"v": 1, "lin": 0, "ang": 0, "stamp": 1}), 0.6, 1.5)
        self.assertEqual(cmd["linear"], 0.0)

    def test_accepts_bytes_bytearray_and_defaults_seq(self):
        raw = b'{"v":1,"lin":0,"ang":-0.4,"stamp":1}'
        expected = {"linear": 0.0, "angular": -0.4, "stamp": 1.0, "seq": 0}
        self.assertEqual(validate_cmd(raw, 0.6, 1.5), expected)
        self.assertEqual(validate_cmd(bytearray(raw), 0.6, 1.5), expected)

    def test_strict_field_types(self):
        base = {"v": 1, "lin": 0.2, "ang": -0.4, "stamp": 10, "seq": 3}
        for field, bad in (("lin", True), ("lin", "0.2"), ("lin", None), ("lin", [0.2]),
                           ("ang", False), ("ang", "0"), ("ang", None),
                           ("stamp", True), ("stamp", "1"), ("stamp", None),
                           ("seq", True), ("seq", 1.5), ("seq", "1"), ("seq", -1)):
            with self.subTest(field=field, bad=bad):
                data = dict(base)
                data[field] = bad
                with self.assertRaises(ValueError):
                    validate_cmd(json.dumps(data), 0.6, 1.5)

    def test_rejects_bad_version_types(self):
        for version in (True, False, 1.0, "1", 0, 2, None):
            with self.subTest(version=version):
                with self.assertRaises(ValueError):
                    validate_cmd(json.dumps({"v": version, "lin": 0, "ang": 0, "stamp": 1}), 0.6, 1.5)
        with self.assertRaises(ValueError):
            validate_cmd(json.dumps({"lin": 0, "ang": 0, "stamp": 1}), 0.6, 1.5)

    def test_rejects_bad_json_and_payload_types(self):
        for payload in ("", "not-json", "[]", "null", "\"text\"", b"\xff\xfe", None, 123, {}):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    validate_cmd(payload, 0.6, 1.5)

    def test_rejects_bad_limits(self):
        payload = json.dumps({"v": 1, "lin": 0, "ang": 0, "stamp": 1})
        for bad in (math.nan, math.inf, -math.inf, -0.1, True, "0.6"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_cmd(payload, bad, 1.5)
                with self.assertRaises(ValueError):
                    validate_cmd(payload, 0.6, bad)

    def test_angular_limit_and_negative_values(self):
        at_limit = json.dumps({"v": 1, "lin": -0.6, "ang": 1.5, "stamp": 2})
        cmd = validate_cmd(at_limit, 0.6, 1.5)
        self.assertAlmostEqual(cmd["linear"], -0.6)
        self.assertAlmostEqual(cmd["angular"], 1.5)
        for lin, ang in ((0.61, 0.0), (0.0, -1.51), (-0.61, 0.0)):
            with self.subTest(lin=lin, ang=ang):
                with self.assertRaises(ValueError):
                    validate_cmd(json.dumps({"v": 1, "lin": lin, "ang": ang, "stamp": 1}), 0.6, 1.5)


class CmdVelSinkArgsTest(unittest.TestCase):
    def test_defaults(self):
        args = parse_args([])
        self.assertEqual(args.bind, "tcp://127.0.0.1:5560")
        self.assertEqual(args.timeout, 0.6)
        self.assertEqual(args.max_linear, 0.6)
        self.assertEqual(args.max_angular, 1.5)
        self.assertEqual(args.duration, 0.0)
        self.assertIsNone(args.log)
        self.assertFalse(args.quiet)

    def test_custom_values(self):
        args = parse_args(["--bind", "tcp://0.0.0.0:5560", "--timeout", "0",
                           "--max-linear", "0.3", "--max-angular", "1.0",
                           "--duration", "2.5", "--quiet"])
        self.assertEqual(args.bind, "tcp://0.0.0.0:5560")
        self.assertEqual(args.timeout, 0.0)
        self.assertEqual(args.max_linear, 0.3)
        self.assertEqual(args.max_angular, 1.0)
        self.assertEqual(args.duration, 2.5)
        self.assertTrue(args.quiet)

    def test_invalid_arguments_exit_2(self):
        cases = [
            ["--bind", "127.0.0.1:5560"], ["--bind", ""], ["--bind", "   "],
            ["--timeout", "-0.1"], ["--timeout", "nan"], ["--timeout", "inf"],
            ["--max-linear", "-0.1"], ["--max-linear", "nan"],
            ["--max-angular", "-1"], ["--max-angular", "inf"],
            ["--duration", "-1"], ["--duration", "nan"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                    parse_args(argv)
                self.assertEqual(cm.exception.code, 2)

    def test_help_exits_0(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as cm:
            parse_args(["--help"])
        self.assertEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
