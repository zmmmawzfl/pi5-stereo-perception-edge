import struct
import unittest

from pi.imu.base import ImuError
from pi.imu.icm45686 import (
    FIFO_RECORD_SIZE,
    Icm45686,
    Icm45686Config,
    REG_ACCEL_CONFIG0,
    REG_FIFO_CONFIG0,
    REG_FIFO_CONFIG3,
    REG_GYRO_CONFIG0,
    REG_INTF_CONFIG0,
    REG_PWR_MGMT0,
)


def _record(header=0x68, ax=0, ay=0, az=0, gx=0, gy=0, gz=0, temp=0, ts=0):
    return struct.pack("<B6hbh", header, ax, ay, az, gx, gy, gz, temp, ts)


class FakeTransport:
    def __init__(self, who=0xE9, fifo=b""):
        self.who = who
        self.fifo = bytearray(fifo)
        self.regs = {}
        self.banks = {0xA258: 0}
        self.read_calls = []
        self.closed = False

    def read_regs(self, reg, length):
        self.read_calls.append((reg, length))
        if reg == 0x72:
            return bytes([self.who])
        if reg == 0x12:
            return (len(self.fifo) // FIFO_RECORD_SIZE).to_bytes(2, "little")
        if reg == 0x14:
            data = bytes(self.fifo[:length])
            del self.fifo[:length]
            return data
        if reg == 0x7E:
            return bytes([self.banks.get(0xA258, 0)])
        return bytes([self.regs.get(reg, 0)] * length)

    def write_reg(self, reg, value):
        self.regs[reg] = value

    def read_bank(self, address):
        return self.banks.get(address, 0)

    def write_bank(self, address, value):
        self.banks[address] = value

    def close(self):
        self.closed = True


class Icm45686Test(unittest.TestCase):
    def test_probe_and_configuration(self):
        transport = FakeTransport()
        imu = Icm45686(transport, Icm45686Config(odr_hz=3200))
        imu.start()
        self.assertEqual(imu.info().who_am_i, 0xE9)
        self.assertEqual(transport.regs[REG_PWR_MGMT0], 0x0F)
        self.assertEqual(transport.regs[REG_GYRO_CONFIG0], 0x04)
        self.assertEqual(transport.regs[REG_ACCEL_CONFIG0], 0x04)
        self.assertEqual(transport.regs[REG_FIFO_CONFIG3], 0x07)
        self.assertEqual(transport.regs[REG_FIFO_CONFIG0], 0x87)
        self.assertEqual(transport.regs[REG_INTF_CONFIG0], 0x40)
        self.assertEqual(transport.banks[0xA258], 1)

    def test_wrong_who_am_i_fails(self):
        transport = FakeTransport(who=0x00)
        with self.assertRaises(ImuError):
            Icm45686(transport).start()
        self.assertTrue(transport.closed)

    def test_parse_scales_and_timestamps(self):
        records = _record(ax=1000, az=2000, gx=100, temp=10, ts=123) + \
                  _record(ax=-1000, gz=-2000, gy=-100, temp=-10, ts=124)
        transport = FakeTransport(fifo=records)
        imu = Icm45686(transport, Icm45686Config(odr_hz=3200),
                       clock_ns=lambda: 1_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual(len(samples), 2)
        self.assertAlmostEqual(samples[0].accel_mps2[0], 1000 * 9.80665 * 32 / 32768)
        self.assertAlmostEqual(samples[0].gyro_rad_s[0], 100 * 3.141592653589793 / 180 * 4000 / 32768)
        self.assertEqual(samples[0].temperature_c, 30.0)
        self.assertEqual(samples[0].sensor_timestamp, 123)
        self.assertEqual(samples[0].seq, 0)
        self.assertEqual(samples[0].timestamp_ns, 1_000_000_000 - 312_500)
        self.assertEqual(samples[1].timestamp_ns, 1_000_000_000)

    def test_bad_fifo_header_is_rejected(self):
        transport = FakeTransport(fifo=_record(header=0x00))
        imu = Icm45686(transport)
        imu.start()
        with self.assertRaises(ImuError):
            imu.read()

    def test_stop_closes_transport(self):
        transport = FakeTransport()
        imu = Icm45686(transport)
        imu.start()
        imu.stop()
        self.assertTrue(transport.closed)


class Icm45686ConfigTest(unittest.TestCase):
    def test_only_supported_ranges(self):
        with self.assertRaises(ValueError):
            Icm45686Config(odr_hz=1000)
        with self.assertRaises(ValueError):
            Icm45686Config(accel_range_g=16)
        with self.assertRaises(ValueError):
            Icm45686Config(gyro_range_dps=2000)


if __name__ == "__main__":
    unittest.main()
