"""Focus tests for ICM-45686 FIFO backlog/overflow/timestamp fixes."""
import struct
import sys
import types
import unittest
import warnings
from unittest.mock import patch

from pi.imu.base import ImuError
from pi.imu.icm45686 import (
    FIFO_CAPACITY_RECORDS,
    FIFO_RECORD_SIZE,
    Icm45686,
    Icm45686Config,
    REG_FIFO_CONFIG2,
    SpiTransport,
)


def _record(header=0x68, ax=0, ay=0, az=0, gx=0, gy=0, gz=0, temp=0, ts=0):
    return struct.pack("<B6hbH", header, ax, ay, az, gx, gy, gz, temp, ts)


def _records(n, header=0x68):
    # ts=0 exercises the ODR fallback path; raw-timestamp reconstruction is
    # covered in tests/test_imu_icm45686.py.
    return b"".join(_record(header=header, ax=i, ts=0) for i in range(n))


class FakeTransport:
    def __init__(self, who=0xE9, fifo=b""):
        self.who = who
        self.fifo = bytearray(fifo)
        self.regs = {}
        self.banks = {0xA258: 0}
        self.writes = []
        self.read_calls = []
        self.closed = False
        self.close_calls = 0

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
        self.writes.append((reg, value))
        self.regs[reg] = value

    def read_bank(self, address):
        return self.banks.get(address, 0)

    def write_bank(self, address, value):
        self.banks[address] = value

    def close(self):
        self.closed = True
        self.close_calls += 1


class StaleCountTransport(FakeTransport):
    """First FIFO_COUNT read is stale (AN-000364 2.2); later reads are real."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fifo_count_reads = 0

    def read_regs(self, reg, length):
        if reg == 0x12:
            self.fifo_count_reads += 1
            if self.fifo_count_reads == 1:
                return b"\x00\x00"
        return super().read_regs(reg, length)


class ShortDataTransport(FakeTransport):
    def read_regs(self, reg, length):
        if reg == 0x14:
            self.read_calls.append((reg, length))
            data = bytes(self.fifo[:length])
            del self.fifo[:length]
            return data[:-1] if data else data
        return super().read_regs(reg, length)


class IcmFifoFixTest(unittest.TestCase):
    def _imu(self, transport, **cfg):
        cfg.setdefault("odr_hz", 3200)
        self.clock_calls = []
        def clock():
            self.clock_calls.append(1)
            return 10_000_000_000
        imu = Icm45686(transport, Icm45686Config(**cfg), clock_ns=clock)
        imu.start()
        return imu

    def test_fifo_count_read_twice_uses_second_value(self):
        transport = StaleCountTransport(fifo=_records(3))
        imu = self._imu(transport)
        samples = imu.read()
        self.assertEqual(len(samples), 3)
        self.assertEqual([s.seq for s in samples], [0, 1, 2])
        self.assertGreaterEqual(transport.fifo_count_reads, 2)

    def test_empty_fifo_does_not_call_clock(self):
        transport = FakeTransport()
        imu = self._imu(transport)
        self.assertEqual(imu.read(), [])
        self.assertEqual(self.clock_calls, [])

    def test_backlog_is_drained_in_one_read(self):
        transport = FakeTransport(fifo=_records(100))
        imu = self._imu(transport, max_fifo_records=32)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            samples = imu.read()
        self.assertEqual(len(samples), 100)
        self.assertEqual(len(transport.fifo), 0)
        self.assertEqual(imu.backlog_events, 1)
        self.assertEqual(imu.max_backlog_records, 68)
        self.assertEqual(imu.overflow_events, 0)
        self.assertEqual(imu.max_fifo_count, 100)
        self.assertEqual([s.seq for s in samples], list(range(100)))
        self.assertEqual(self.clock_calls, [1])
        period = 312_500
        self.assertEqual(samples[0].timestamp_ns, 10_000_000_000 - 99 * period)
        self.assertEqual(samples[-1].timestamp_ns, 10_000_000_000)
        diffs = {b.timestamp_ns - a.timestamp_ns for a, b in zip(samples, samples[1:])}
        self.assertEqual(diffs, {period})
        self.assertEqual(imu.timestamp_fallback_batches, 1)
        self.assertEqual([w for w in caught if issubclass(w.category, RuntimeWarning)], [])

    def test_overflow_emits_warning_and_drains_all(self):
        transport = FakeTransport(fifo=_records(130))
        imu = self._imu(transport, max_fifo_records=64)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            samples = imu.read()
        rw = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        self.assertTrue(rw)
        self.assertTrue(any("溢出" in str(w.message) for w in rw))
        self.assertEqual(len(samples), 130)
        self.assertEqual(len(transport.fifo), 0)
        self.assertEqual(imu.overflow_events, 1)
        self.assertEqual(imu.backlog_events, 1)
        self.assertGreaterEqual(imu.max_fifo_count, FIFO_CAPACITY_RECORDS)
        period = 312_500
        self.assertEqual(samples[0].timestamp_ns, 10_000_000_000 - 129 * period)
        self.assertEqual(samples[-1].timestamp_ns, 10_000_000_000)

    def test_truncated_drain_leaves_rest_and_counts(self):
        transport = FakeTransport(fifo=_records(600))
        imu = self._imu(transport, max_fifo_records=64)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            first = imu.read()
        self.assertEqual(len(first), 512)
        self.assertEqual(len(transport.fifo), 88 * FIFO_RECORD_SIZE)
        self.assertEqual(imu.truncated_reads, 1)
        self.assertTrue(any("上限" in str(w.message) for w in caught))
        self.assertEqual(first[-1].timestamp_ns, 10_000_000_000)
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            second = imu.read()
        self.assertEqual(len(second), 88)
        self.assertEqual(len(transport.fifo), 0)
        self.assertEqual([s.seq for s in second], list(range(512, 600)))

    def test_bad_header_flushes_fifo_and_recovers(self):
        transport = FakeTransport(fifo=_record(header=0x00) + _record())
        imu = self._imu(transport)
        with self.assertRaises(ImuError):
            imu.read()
        self.assertEqual(imu.header_errors, 1)
        self.assertEqual(len(transport.fifo), 0)
        self.assertEqual(transport.regs[REG_FIFO_CONFIG2], 0x00)
        self.assertIn((REG_FIFO_CONFIG2, 0x80), transport.writes)
        transport.fifo.extend(_record(ax=7))
        samples = imu.read()
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].seq, 0)

    def test_short_fifo_data_flushes_and_raises(self):
        transport = ShortDataTransport(fifo=_records(2))
        imu = self._imu(transport)
        with self.assertRaises(ImuError):
            imu.read()
        self.assertEqual(imu.short_reads, 1)
        self.assertIn((REG_FIFO_CONFIG2, 0x80), transport.writes)
        self.assertEqual(transport.regs[REG_FIFO_CONFIG2], 0x00)

    def test_start_and_stop_are_idempotent(self):
        transport = FakeTransport()
        imu = self._imu(transport)
        writes_after_start = len(transport.writes)
        imu.start()
        self.assertEqual(len(transport.writes), writes_after_start)
        imu.stop()
        imu.stop()
        self.assertEqual(transport.close_calls, 1)
        with self.assertRaises(ImuError):
            imu.start()


class _FakeSpi:
    def __init__(self):
        self.closed = False
        self.close_calls = 0
        self.xfer_result = None
        self.opened = None
        self.max_speed_hz = 0
        self.mode = 0
        self.bits_per_word = 0

    def open(self, bus, cs):
        self.opened = (bus, cs)

    def xfer2(self, data):
        if self.xfer_result is not None:
            return list(self.xfer_result)
        return [0] * len(data)

    def close(self):
        self.closed = True
        self.close_calls += 1


class _FakeSpiFail(_FakeSpi):
    last = None
    def __init__(self):
        self._fail = False
        super().__init__()
        self._fail = True
        _FakeSpiFail.last = self

    @property
    def mode(self):
        return getattr(self, "_mode", 0)

    @mode.setter
    def mode(self, value):
        if self._fail:
            raise RuntimeError("mode not supported")
        self._mode = value


class SpiTransportFixTest(unittest.TestCase):
    def test_short_spi_read_raises_imu_error(self):
        fake = types.SimpleNamespace(SpiDev=_FakeSpi)
        with patch.dict(sys.modules, {"spidev": fake}):
            tr = SpiTransport()
        tr._spi.xfer_result = [0]
        with self.assertRaises(ImuError):
            tr.read_regs(0x72, 1)
        tr.close(); tr.close()
        self.assertEqual(tr._spi.close_calls, 1)

    def test_init_failure_closes_spi(self):
        fake = types.SimpleNamespace(SpiDev=_FakeSpiFail)
        with patch.dict(sys.modules, {"spidev": fake}):
            with self.assertRaises(RuntimeError):
                SpiTransport()
        self.assertTrue(_FakeSpiFail.last.closed)


if __name__ == "__main__":
    unittest.main()
