# -*- coding: utf-8 -*-
"""编码器/6-pin 接线图、电机文档与软件/硬件 PWM 说明的轻量回归测试。"""
import pathlib
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class MotorEncoderWiringTests(unittest.TestCase):
    def test_encoder_diagram_docs_and_pwm_guidance(self):
        png = ROOT / 'docs' / 'images' / 'motor_encoder_wiring.png'
        self.assertTrue(png.is_file())
        data = png.read_bytes()
        self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack('>II', data[16:24]), (1800, 1440))
        script = (ROOT / 'hardware' / 'make_encoder_wiring.py').read_text(encoding='utf-8')
        for token in ('motor_encoder_wiring.png', 'Pin38 · GPIO20', 'Pin13 · GPIO27',
                      'GPIO12/13/18/19', 'pwm-pio', '500Hz',
                      '蓝=编码器电源+（3.3V）', '红=电机电源+', '白=电机电源−',
                      '编码器 3.3V：Pin1/17', 'PURPLE'):
            self.assertIn(token, script)
        doc = (ROOT / 'docs' / 'motor_drive.md').read_text(encoding='utf-8')
        for token in ('motor_encoder_wiring.png', 'Pin 38 / Pin 40', 'Pin 37 / Pin 13',
                      'BCM GPIO20 / GPIO21', 'BCM GPIO26 / GPIO27',
                      '### 2.1 要不要改用硬件 PWM？', 'GPIO17/22/23 不支持硬件 PWM',
                      'pwm-pio', '现阶段不用改硬件 PWM',
                      '红=电机电源+、白=电机电源−、蓝=编码器电源+ 3.3V', '紫/橙/灰仅表示'):
            self.assertIn(token, doc)
        cfg = (ROOT / 'configs' / 'drive' / 'motor_at8236.yaml').read_text(encoding='utf-8')
        for token in ('motor_encoder_wiring.png', 'a: 20, b: 21', 'a: 26, b: 27', '§2.1'):
            self.assertIn(token, cfg)


if __name__ == '__main__':
    unittest.main()
