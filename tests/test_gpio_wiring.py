# -*- coding: utf-8 -*-
"""全部 GPIO 接线图、IMU 图与 2026-12-31 实测诊断文档的轻量回归测试。"""
import pathlib
import struct
import unittest

from pi.tools import encoder_watch

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _png_size(path: pathlib.Path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("not a PNG: %s" % path)
    return struct.unpack(">II", data[16:24])


class GpioWiringDocsTests(unittest.TestCase):
    def test_diagrams_exist_with_expected_sizes(self):
        cases = {
            "gpio_all_wiring.png": (1800, 1560),
            "imu_wiring.png": (1800, 1130),
            "motor_encoder_wiring.png": (1800, 1440),
            "motor_at8236_wiring.png": (1800, 1200),
        }
        for name, size in cases.items():
            path = ROOT / "docs" / "images" / name
            self.assertTrue(path.is_file(), name)
            self.assertEqual(_png_size(path), size, name)

    def test_gpio_wiring_doc_has_all_measured_connections(self):
        doc = (ROOT / "docs" / "gpio_wiring.md").read_text(encoding="utf-8")
        for token in (
            "gpio_all_wiring.png", "imu_wiring.png", "2026-12-31",
            "Pin38", "GPIO20", "Pin40", "GPIO21",
            "Pin36", "GPIO16", "Pin35", "GPIO19",
            "Pin37", "GPIO26", "Pin13", "GPIO27",
            "encoder_watch", "left_invert", "right_invert",
            "Pin23", "GPIO11", "Pin19", "GPIO10",
            "Pin21", "GPIO9", "Pin24", "GPIO8", "Pin22", "GPIO25",
            "Pin1", "Pin17", "Pin6/9/14/20/25/30/34/39",
        ):
            self.assertIn(token, doc, token)

    def test_gpio_generators_and_imu_docs_are_consistent(self):
        gen = (ROOT / "hardware" / "make_gpio_wiring.py").read_text(encoding="utf-8")
        for token in (
            "gpio_all_wiring.png", "Pin36", "Pin35", "Pin40", "Pin37",
            "GPIO16", "GPIO19", "GPIO20", "GPIO21", "GPIO26", "GPIO27",
            "encoder_watch", "2026-12-31",
        ):
            self.assertIn(token, gen, token)
        imu_gen = (ROOT / "hardware" / "make_imu_wiring.py").read_text(encoding="utf-8")
        for token in ("imu_wiring.png", "GPIO11", "GPIO10", "GPIO9", "GPIO8", "GPIO25"):
            self.assertIn(token, imu_gen, token)
        imu_doc = (ROOT / "docs" / "imu.md").read_text(encoding="utf-8")
        for token in ("images/imu_wiring.png", "gpio_wiring.md", "gpio_all_wiring.png"):
            self.assertIn(token, imu_doc, token)
        self.assertIn("imu_pi5_wiring.png", imu_doc)
        v6 = (ROOT / "hardware" / "v6_imu_bar" / "README.md").read_text(encoding="utf-8")
        for token in ("make_imu_wiring.py", "imu_wiring.png", "gpio_wiring.md"):
            self.assertIn(token, v6, token)

    def test_motor_docs_and_config_reflect_measured_wiring(self):
        doc = (ROOT / "docs" / "motor_drive.md").read_text(encoding="utf-8")
        for token in (
            "### 5.4 2026-12-31 真实电机/霍尔首次诊断",
            "encoder_watch.py", "gpio_all_wiring.png", "gpio_wiring.md",
            "Pin36", "Pin40", "Pin35", "Pin37", "Pin38", "Pin13",
            "GPIO16", "GPIO21", "GPIO19", "GPIO26",
            "left_invert", "right_invert",
        ):
            self.assertIn(token, doc, token)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for token in (
            "gpio_all_wiring.png", "gpio_wiring.md", "encoder_watch.py",
            "Pin36", "Pin40", "Pin35", "Pin37",
            "imu_wiring.png", "imu.md",
        ):
            self.assertIn(token, readme, token)
        cfg = (ROOT / "configs" / "drive" / "motor_at8236.yaml").read_text(encoding="utf-8")
        for token in ("Pin36", "Pin40", "Pin35", "Pin37", "gpio_wiring.md"):
            self.assertIn(token, cfg, token)
        motor_gen = (ROOT / "hardware" / "make_motor_wiring.py").read_text(encoding="utf-8")
        for token in ("2026-12-31", "gpio_wiring.md", "Pin36", "Pin40", "Pin35", "Pin37"):
            self.assertIn(token, motor_gen, token)
        enc_gen = (ROOT / "hardware" / "make_encoder_wiring.py").read_text(encoding="utf-8")
        for token in ("Pin36", "Pin40", "Pin35", "Pin37", "2026-12-31"):
            self.assertIn(token, enc_gen, token)

    def test_encoder_watch_defaults_cover_measured_and_target_pins(self):
        self.assertEqual(encoder_watch.DEFAULT_GPIOS, (16, 19, 20, 21, 26, 27))
        self.assertEqual(set(encoder_watch.PIN_NOTES), set(encoder_watch.DEFAULT_GPIOS))
        self.assertIn("A 通道", encoder_watch.PIN_NOTES[20])
        self.assertIn("A 通道", encoder_watch.PIN_NOTES[21])
        self.assertIn("B 通道", encoder_watch.PIN_NOTES[26])
        self.assertIn("B 通道", encoder_watch.PIN_NOTES[27])


if __name__ == "__main__":
    unittest.main()
