import struct
import unittest

from pi.imu.base import ImuError
from pi.imu.icm45686 import (
    FIFO_RECORD_SIZE,
    Icm45686,
    Icm45686Config,
    IPREG_SYS1_GYRO_UI_LPF_ADDR,
    IPREG_SYS2_ACCEL_UI_LPF_ADDR,
    REG_ACCEL_CONFIG0,
    REG_FIFO_CONFIG0,
    REG_FIFO_CONFIG3,
    REG_FIFO_CONFIG4,
    REG_GYRO_CONFIG0,
    REG_INTF_CONFIG0,
    REG_PWR_MGMT0,
    REG_TMST_WOM_CONFIG,
)


def _record(header=0x68, ax=0, ay=0, az=0, gx=0, gy=0, gz=0, temp=0, ts=0):
    return struct.pack("<B6hbH", header, ax, ay, az, gx, gy, gz, temp, ts)


class FakeTransport:
    def __init__(self, who=0xE9, fifo=b""):
        self.who = who
        self.fifo = bytearray(fifo)
        self.regs = {}
        # Power-on defaults: timestamp enable off, gyro HPF bypass set.
        self.banks = {0xA258: 0, IPREG_SYS1_GYRO_UI_LPF_ADDR: 0x80}
        self.bank_writes = []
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
        self.bank_writes.append((address, value))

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
        # Per-packet hardware timestamp enable + 16 us resolution.
        self.assertEqual(transport.regs[REG_FIFO_CONFIG4] & 0x02, 0x02)
        self.assertEqual(transport.regs[REG_TMST_WOM_CONFIG] & 0x20, 0x20)
        # IPREG TOP1 0xA258 bit0 is the hardware timestamp enable; the direct
        # SMC_CONTROL_0 (0x58) bit0 is not equivalent. Hardware needs this bit
        # restored after every power cycle.
        self.assertEqual(
            transport.bank_writes,
            [(0xA258, 0x01), (IPREG_SYS1_GYRO_UI_LPF_ADDR, 0x84),
             (IPREG_SYS2_ACCEL_UI_LPF_ADDR, 0x04)],
        )

    def test_timestamp_enable_preserves_other_ipreg_bits(self):
        transport = FakeTransport()
        transport.banks[0xA258] = 0x60
        imu = Icm45686(transport, Icm45686Config(odr_hz=3200))
        imu.start()
        self.assertEqual(transport.banks[0xA258], 0x61)
        self.assertEqual(
            transport.bank_writes,
            [(0xA258, 0x61), (IPREG_SYS1_GYRO_UI_LPF_ADDR, 0x84),
             (IPREG_SYS2_ACCEL_UI_LPF_ADDR, 0x04)],
        )
        # The direct SMC_CONTROL_0 register is not repurposed as a substitute.
        self.assertNotIn(0x58, transport.regs)

    def test_ui_lpf_config_and_preserves_upper_bits(self):
        transport = FakeTransport()
        transport.banks[IPREG_SYS1_GYRO_UI_LPF_ADDR] = 0x80  # HPF bypass, bypass LPF
        transport.banks[IPREG_SYS2_ACCEL_UI_LPF_ADDR] = 0x00
        imu = Icm45686(
            transport,
            Icm45686Config(odr_hz=3200, gyro_ui_lpf="odr/16", accel_ui_lpf="bypass"),
        )
        imu.start()
        self.assertEqual(transport.banks[IPREG_SYS1_GYRO_UI_LPF_ADDR], 0x83)
        self.assertEqual(transport.banks[IPREG_SYS2_ACCEL_UI_LPF_ADDR], 0x00)
        self.assertEqual(
            transport.bank_writes,
            [(0xA258, 0x01), (IPREG_SYS1_GYRO_UI_LPF_ADDR, 0x83),
             (IPREG_SYS2_ACCEL_UI_LPF_ADDR, 0x00)],
        )

    def test_ui_lpf_validation(self):
        self.assertEqual(Icm45686Config().gyro_ui_lpf, "odr/32")
        self.assertEqual(Icm45686Config().accel_ui_lpf, "odr/32")
        with self.assertRaises(ValueError):
            Icm45686Config(gyro_ui_lpf="odr/3")
        with self.assertRaises(ValueError):
            Icm45686Config(accel_ui_lpf="100hz")

    def test_wrong_who_am_i_fails(self):
        transport = FakeTransport(who=0x00)
        with self.assertRaises(ImuError):
            Icm45686(transport).start()
        self.assertTrue(transport.closed)

    def test_parse_scales_and_timestamps(self):
        # 3200 Hz -> 312.5 us/sample; at 16 us/tick that is 19/20 ticks.
        records = _record(ax=1000, az=2000, gx=100, temp=10, ts=1000) + \
                  _record(ax=-1000, gz=-2000, gy=-100, temp=-10, ts=1020)
        transport = FakeTransport(fifo=records)
        imu = Icm45686(transport, Icm45686Config(odr_hz=3200),
                       clock_ns=lambda: 1_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual(len(samples), 2)
        self.assertAlmostEqual(samples[0].accel_mps2[0], 1000 * 9.80665 * 32 / 32768)
        self.assertAlmostEqual(samples[0].gyro_rad_s[0], 100 * 3.141592653589793 / 180 * 4000 / 32768)
        self.assertEqual(samples[0].temperature_c, 30.0)
        self.assertEqual(samples[0].sensor_timestamp, 1000)
        self.assertEqual(samples[1].sensor_timestamp, 1020)
        self.assertEqual(samples[0].seq, 0)
        self.assertEqual(samples[0].timestamp_ns, 1_000_000_000 - 20 * 16_000)
        self.assertEqual(samples[1].timestamp_ns, 1_000_000_000)

    def test_zero_raw_timestamps_fall_back_to_odr(self):
        records = _record(ax=1, ts=0) + _record(ax=2, ts=0)
        imu = Icm45686(FakeTransport(fifo=records), Icm45686Config(odr_hz=3200),
                       clock_ns=lambda: 1_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual([s.timestamp_ns for s in samples],
                         [1_000_000_000 - 312_500, 1_000_000_000])
        self.assertEqual(imu.timestamp_fallback_batches, 1)

    def test_raw_timestamp_wrap_and_dropped_sample_gap(self):
        # Wrap: 0xFFEC -> 0x0000 -> 0x0014.  The middle sample is one nominal
        # period before the last; the first is one nominal period before that.
        records = _record(ax=1, ts=0xFFEC) + _record(ax=2, ts=0x0000) + \
                  _record(ax=3, ts=0x0014)
        imu = Icm45686(FakeTransport(fifo=records), Icm45686Config(odr_hz=3200),
                       clock_ns=lambda: 2_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual([s.timestamp_ns for s in samples],
                         [2_000_000_000 - 40 * 16_000,
                          2_000_000_000 - 20 * 16_000,
                          2_000_000_000])
        self.assertEqual(imu.timestamp_fallback_batches, 0)

        # A dropped record shows up as a larger raw delta (2 periods here).
        records = _record(ts=1000) + _record(ts=1020) + _record(ts=1060)
        imu = Icm45686(FakeTransport(fifo=records), Icm45686Config(odr_hz=3200),
                       clock_ns=lambda: 3_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual([s.timestamp_ns for s in samples],
                         [3_000_000_000 - 60 * 16_000,
                          3_000_000_000 - 40 * 16_000,
                          3_000_000_000])

    def test_non_monotonic_raw_timestamps_fall_back(self):
        records = _record(ts=500) + _record(ts=480)
        imu = Icm45686(FakeTransport(fifo=records), Icm45686Config(odr_hz=3200),
                       clock_ns=lambda: 4_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual([s.timestamp_ns for s in samples],
                         [4_000_000_000 - 312_500, 4_000_000_000])
        self.assertEqual(imu.timestamp_fallback_batches, 1)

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
