import unittest

from pi.imu.base import ImuSample
from pi.imu.factory import build_imu
from pi.imu.synthetic import SyntheticImu
from shared.config import load_config


class SyntheticImuTest(unittest.TestCase):
    def test_samples_follow_the_clock(self):
        now = [1_000_000_000]
        imu = SyntheticImu(odr_hz=1000, clock_ns=lambda: now[0])
        imu.start()
        now[0] += 2_500_000
        samples = imu.read()
        self.assertEqual([s.seq for s in samples], [0, 1, 2])
        self.assertEqual(samples[0].timestamp_ns, 1_000_000_000)
        self.assertEqual(samples[2].timestamp_ns, 1_002_000_000)
        self.assertAlmostEqual(samples[0].accel_mps2[2], 9.80665)
        self.assertEqual(samples[0].gyro_rad_s, (0.0, 0.0, 0.0))

    def test_batch_is_capped(self):
        now = [0]
        imu = SyntheticImu(odr_hz=1000, max_batch=2, clock_ns=lambda: now[0])
        imu.start()
        now[0] = 10_000_000
        self.assertEqual(len(imu.read()), 2)
        self.assertEqual(len(imu.read()), 2)

    def test_factory_is_none_when_disabled(self):
        cfg = load_config("configs/default.yaml")
        self.assertIsNone(build_imu(cfg))

    def test_factory_builds_synthetic(self):
        cfg = load_config(overrides={"imu.enabled": True, "imu.backend": "synthetic",
                                     "imu.odr_hz": 1000})
        imu = build_imu(cfg)
        self.assertIsInstance(imu, SyntheticImu)
        imu.start()
        self.assertEqual(imu.info().name, "synthetic")


class ImuSampleTest(unittest.TestCase):
    def test_to_dict_keeps_si_units(self):
        sample = ImuSample(1, (1.0, 2.0, 3.0), (0.1, 0.2, 0.3), 25.0, 7, 99)
        self.assertEqual(sample.to_dict()["accel_mps2"], (1.0, 2.0, 3.0))
        self.assertEqual(sample.to_dict()["sensor_timestamp"], 99)


class ImuConfigTest(unittest.TestCase):
    def test_defaults_are_disabled(self):
        cfg = load_config("configs/default.yaml")
        self.assertFalse(cfg.imu.enabled)
        self.assertEqual(cfg.imu.backend, "none")
        self.assertEqual(cfg.imu.gyro_ui_lpf, "odr/32")
        self.assertEqual(cfg.imu.accel_ui_lpf, "odr/32")

    def test_ui_lpf_is_validated(self):
        with self.assertRaises(ValueError):
            load_config(overrides={"imu.gyro_ui_lpf": "odr/3"})
        with self.assertRaises(ValueError):
            load_config(overrides={"imu.accel_ui_lpf": "100hz"})
        cfg = load_config(overrides={"imu.gyro_ui_lpf": " ODR/16 ", "imu.accel_ui_lpf": "bypass"})
        self.assertEqual(cfg.imu.gyro_ui_lpf, "odr/16")
        self.assertEqual(cfg.imu.accel_ui_lpf, "bypass")

    def test_icm_odr_is_restricted(self):
        with self.assertRaises(ValueError):
            load_config(overrides={"imu.enabled": True, "imu.backend": "icm45686",
                                   "imu.odr_hz": 1000})

    def test_enabled_requires_backend(self):
        with self.assertRaises(ValueError):
            load_config(overrides={"imu.enabled": True})


if __name__ == "__main__":
    unittest.main()
