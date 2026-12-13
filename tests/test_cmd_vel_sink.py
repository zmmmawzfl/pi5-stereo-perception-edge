import json
import math
import unittest

from pi.tools.cmd_vel_sink import validate_cmd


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


if __name__ == "__main__":
    unittest.main()
