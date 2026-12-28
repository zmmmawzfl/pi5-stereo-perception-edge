"""Equivalence/fuzz tests for the optimized ICM-45686 FIFO parser/timestamps.

These tests compare the current implementation against a verbatim copy of the
pre-optimization reference implementation (per-record slicing + two
unpack_from calls + scale property access per sample; eagerly built fallback
list). Outputs, counters, timestamps, error messages and side effects must be
identical for every input, including malformed headers, short reads, wrap,
non-monotonic timestamps, n<=0 and non-bytes buffers.
"""
from __future__ import annotations

import random
import struct
import unittest

from pi.imu.base import ImuError, ImuSample
from pi.imu.icm45686 import (
    FIFO_HEADER,
    FIFO_RECORD_SIZE,
    FIFO_TIMESTAMP_RESOLUTION_NS,
    Icm45686,
    Icm45686Config,
    REG_FIFO_CONFIG2,
)


class _FakeTransport:
    def __init__(self):
        self.writes = []
        self.closed = False

    def read_regs(self, reg, length):
        return bytes(length)

    def write_reg(self, reg, value):
        self.writes.append((reg, value))

    def read_bank(self, address):
        return 0

    def write_bank(self, address, value):
        pass

    def close(self):
        self.closed = True


def _record(header=0x68, ax=0, ay=0, az=0, gx=0, gy=0, gz=0, temp=0, ts=0):
    return struct.pack("<B6hbH", header, ax, ay, az, gx, gy, gz, temp, ts)


def _reference_parse(self, data, n, clock_ns):
    """Verbatim behaviour of Icm45686._parse before the optimization."""
    if len(data) < n * FIFO_RECORD_SIZE:
        self.short_reads += 1
        raise ImuError(
            f"FIFO 数据不足：要 {n * FIFO_RECORD_SIZE} 字节，收到 {len(data)}"
        )
    now = clock_ns()
    period_ns = int(round(1_000_000_000.0 / self.config.odr_hz))
    raw_timestamps = []
    rows = []
    for i in range(n):
        rec = data[i * FIFO_RECORD_SIZE:(i + 1) * FIFO_RECORD_SIZE]
        if (rec[0] & 0xFC) != FIFO_HEADER:
            self.header_errors += 1
            self._flush_fifo()
            raise ImuError(f"ICM-45686 FIFO header 0x{rec[0]:02X}，期望 0x{FIFO_HEADER:02X}")
        rows.append(struct.unpack_from("<6h", rec, 1) + (
            struct.unpack_from("<b", rec, 13)[0],
        ))
        raw_timestamps.append(struct.unpack_from("<H", rec, 14)[0])
    timestamps = _reference_reconstruct(self, raw_timestamps, now, period_ns)
    out = []
    seq = self._seq
    for i, (ax, ay, az, gx, gy, gz, temp_raw) in enumerate(rows):
        sensor_ts = raw_timestamps[i]
        out.append(
            ImuSample(
                timestamp_ns=timestamps[i],
                accel_mps2=(
                    ax * self.config.accel_scale_mps2,
                    ay * self.config.accel_scale_mps2,
                    az * self.config.accel_scale_mps2,
                ),
                gyro_rad_s=(
                    gx * self.config.gyro_scale_rad_s,
                    gy * self.config.gyro_scale_rad_s,
                    gz * self.config.gyro_scale_rad_s,
                ),
                temperature_c=temp_raw * 0.5 + 25.0,
                seq=seq,
                sensor_timestamp=sensor_ts,
            )
        )
        seq += 1
    self._seq = seq
    return out


def _reference_reconstruct(self, raw, now, period_ns):
    """Verbatim behaviour of Icm45686._reconstruct_timestamps before the optimization."""
    n = len(raw)
    if n == 0:
        return []
    fallback = [now - (n - 1 - i) * period_ns for i in range(n)]
    if not any(raw):
        self.timestamp_fallback_batches += 1
        return fallback
    for a, b in zip(raw, raw[1:]):
        delta = (b - a) & 0xFFFF
        if delta >= 0x8000:
            delta -= 0x10000
        if delta <= 0:
            self.timestamp_fallback_batches += 1
            return fallback
    last = raw[-1]
    timestamps = []
    for value in raw:
        delta = (value - last) & 0xFFFF
        if delta >= 0x8000:
            delta -= 0x10000
        timestamps.append(now + delta * FIFO_TIMESTAMP_RESOLUTION_NS)
    return timestamps


def _new_imu(transport=None, clock_ns=lambda: 12_345_678_901, config=None):
    imu = Icm45686(transport or _FakeTransport(), config or Icm45686Config(),
                   clock_ns=clock_ns)
    return imu


def _old_imu(transport=None, clock_ns=lambda: 12_345_678_901, config=None):
    imu = _new_imu(transport, clock_ns, config)
    imu._parse = lambda data, n, _imu=imu, _clock=clock_ns: _reference_parse(
        _imu, data, n, _clock
    )
    imu._reconstruct_timestamps = (
        lambda raw, now, period_ns, _imu=imu: _reference_reconstruct(
            _imu, raw, now, period_ns
        )
    )
    return imu


def _snapshot(imu):
    return (
        imu._seq,
        imu.short_reads,
        imu.header_errors,
        imu.timestamp_fallback_batches,
    )


def _run_both(data, n, clock_ns=lambda: 12_345_678_901):
    """Run reference and optimized _parse; return (old, new) outcomes."""
    outs = []
    for factory in (_old_imu, _new_imu):
        transport = _FakeTransport()
        imu = factory(transport, clock_ns=clock_ns)
        try:
            result = imu._parse(data, n)
            outcome = ("ok", result, _snapshot(imu), list(transport.writes))
        except ImuError as exc:
            outcome = ("err", type(exc), str(exc), _snapshot(imu), list(transport.writes))
        outs.append(outcome)
    return outs[0], outs[1]


class ParseEquivalenceTest(unittest.TestCase):
    def assertSameParse(self, data, n, clock_ns=lambda: 12_345_678_901):
        old, new = _run_both(data, n, clock_ns)
        self.assertEqual(old[0], new[0], "outcome kind differs")
        if old[0] == "ok":
            self.assertEqual(old[1], new[1], "samples differ")
            self.assertEqual(old[2], new[2], "counters differ")
            self.assertEqual(old[3], new[3], "transport writes differ")
        else:
            self.assertEqual(old[1], new[1], "exception type differs")
            self.assertEqual(old[2], new[2], "exception message differs")
            self.assertEqual(old[3], new[3], "counters differ on error")
            self.assertEqual(old[4], new[4], "transport writes differ on error")
        return new

    def test_single_record_and_all_fields(self):
        rec = _record(ax=1234, ay=-5678, az=32767, gx=-32768, gy=1, gz=-1,
                      temp=-40, ts=1000)
        data = rec
        new = self.assertSameParse(data, 1)
        self.assertEqual(len(new[1]), 1)
        sample = new[1][0]
        self.assertEqual(sample.sensor_timestamp, 1000)
        self.assertEqual(sample.timestamp_ns, 12_345_678_901)
        self.assertEqual(sample.temperature_c, 5.0)
        self.assertEqual(sample.seq, 0)
        self.assertEqual(sample.accel_mps2[0], 1234 * 9.80665 * 32 / 32768.0)
        self.assertEqual(sample.gyro_rad_s[1], 1 * (3.141592653589793 / 180.0) * 4000 / 32768.0)

    def test_sequences_increment_seq_across_batches(self):
        data = b"".join(_record(ax=i, ts=(100 + i * 20) & 0xFFFF) for i in range(16))
        new = self.assertSameParse(data, 16)
        self.assertEqual([s.seq for s in new[1]], list(range(16)))
        imu = _new_imu()
        first = imu._parse(data, 16)
        second = imu._parse(data, 16)
        self.assertEqual([s.seq for s in first], list(range(16)))
        self.assertEqual([s.seq for s in second], list(range(16, 32)))

    def test_header_low_bits_are_ignored_like_before(self):
        for header in (0x68, 0x69, 0x6A, 0x6B):
            data = _record(header=header, ax=header, ts=100)
            new = self.assertSameParse(data, 1)
            self.assertEqual(new[1][0].accel_mps2[0], header * 9.80665 * 32 / 32768.0)

    def test_timestamp_wrap_and_gap(self):
        data = b"".join([
            _record(ts=0xFFEC), _record(ts=0x0000), _record(ts=0x0014),
            _record(ts=0x0028),
        ])
        new = self.assertSameParse(data, 4)
        self.assertEqual(new[2][3], 0)  # no fallback
        self.assertEqual([s.timestamp_ns for s in new[1]], [
            12_345_678_901 - 60 * 16_000,
            12_345_678_901 - 40 * 16_000,
            12_345_678_901 - 20 * 16_000,
            12_345_678_901,
        ])

    def test_zero_and_invalid_timestamps_fall_back(self):
        cases = [
            [0, 0, 0, 0],
            [500, 480],
            [5, 5, 6],
            [100, 90, 120],
            [65530, 65535, 0, 0],
            [0],
        ]
        for raw in cases:
            data = b"".join(_record(ts=v) for v in raw)
            new = self.assertSameParse(data, len(raw))
            self.assertEqual(len(new[1]), len(raw))
            # fallback anchored at ODR period from now
            self.assertEqual([s.timestamp_ns for s in new[1]], [
                12_345_678_901 - (len(raw) - 1 - i) * 312_500
                for i in range(len(raw))
            ])
            self.assertEqual(new[2][3], 1)

    def test_leading_zero_timestamp_is_not_all_zero(self):
        raw = [0, 10, 30]
        data = b"".join(_record(ts=v) for v in raw)
        new = self.assertSameParse(data, 3)
        self.assertEqual(new[2][3], 0)
        self.assertEqual([s.timestamp_ns for s in new[1]], [
            12_345_678_901 - 30 * 16_000,
            12_345_678_901 - 20 * 16_000,
            12_345_678_901,
        ])

    def test_bad_header_error_message_and_flush_side_effects(self):
        for bad_index in (0, 1, 5, 15):
            records = [_record(ax=i, ts=1000 + i * 20) for i in range(16)]
            records[bad_index] = _record(header=0x00, ts=9999)
            data = b"".join(records)
            new = self.assertSameParse(data, 16)
            self.assertEqual(new[0], "err")
            self.assertEqual(new[1], ImuError)
            self.assertIn("ICM-45686 FIFO header 0x00，期望 0x68", new[2])
            self.assertEqual(new[3], (0, 0, 1, 0))  # seq unchanged, header_errors=1
            self.assertEqual(new[4], [(REG_FIFO_CONFIG2, 0x80), (REG_FIFO_CONFIG2, 0x00)])

    def test_short_data_error_and_side_effects(self):
        data = _record(ts=100) * 2
        new = self.assertSameParse(data, 3)
        self.assertEqual(new[0], "err")
        self.assertEqual(new[1], ImuError)
        self.assertEqual(new[2], "FIFO 数据不足：要 48 字节，收到 32")
        self.assertEqual(new[3], (0, 1, 0, 0))
        self.assertEqual(new[4], [])

    def test_zero_and_negative_n_parse_nothing(self):
        data = _record(ax=7, ts=100) * 3
        for n in (0, -1, -5):
            new = self.assertSameParse(data, n)
            self.assertEqual(new[0], "ok")
            self.assertEqual(new[1], [])
            self.assertEqual(new[2], (0, 0, 0, 0))

    def test_extra_trailing_bytes_are_ignored(self):
        data = _record(ax=1, ts=100) + _record(ax=2, ts=120) + b"\x00" * 16
        new = self.assertSameParse(data, 2)
        self.assertEqual(len(new[1]), 2)
        self.assertEqual(new[2][0], 2)

    def test_buffer_types_bytes_bytearray_memoryview(self):
        data = b"".join(_record(ax=i, ts=100 + i * 20) for i in range(8))
        for buf in (data, bytearray(data), memoryview(data)):
            self.assertSameParse(buf, 8)

    def test_fuzz_against_reference(self):
        rng = random.Random(20261228)
        for trial in range(300):
            n = rng.randint(0, 64)
            records = []
            ts = rng.randrange(0, 65536)
            mode = trial % 7
            for i in range(n):
                header = FIFO_HEADER if rng.random() > 0.02 else rng.randrange(0, 256)
                if mode == 0:
                    ts = 0
                elif mode == 1:
                    ts = rng.randrange(0, 65536)
                elif mode == 2:
                    ts = (ts + rng.choice([-20, 0, 20, 40])) & 0xFFFF
                elif mode == 3:
                    ts = (ts + 20) & 0xFFFF
                elif mode == 4:
                    ts = (ts + rng.choice([19, 20, 21])) & 0xFFFF
                elif mode == 5:
                    ts = 0
                else:
                    ts = (ts + 20) & 0xFFFF if i % 3 else 0
                records.append(_record(
                    header=header,
                    ax=rng.randint(-32768, 32767),
                    ay=rng.randint(-32768, 32767),
                    az=rng.randint(-32768, 32767),
                    gx=rng.randint(-32768, 32767),
                    gy=rng.randint(-32768, 32767),
                    gz=rng.randint(-32768, 32767),
                    temp=rng.randint(-128, 127),
                    ts=ts,
                ))
            data = b"".join(records)
            extra = rng.randrange(0, 16)
            data += bytes(rng.randrange(0, 256) for _ in range(extra))
            parse_n = n if rng.random() > 0.05 else max(0, n - 1)
            clock_value = rng.randrange(0, 10**15)
            clock = lambda: clock_value
            self.assertSameParse(data, parse_n, clock_ns=clock)


class ReconstructEquivalenceTest(unittest.TestCase):
    def _both(self, raw, now, period_ns):
        old = _old_imu()
        new = _new_imu()
        old_res = old._reconstruct_timestamps(list(raw), now, period_ns)
        new_res = new._reconstruct_timestamps(list(raw), now, period_ns)
        return (old_res, old.timestamp_fallback_batches), (new_res, new.timestamp_fallback_batches)

    def test_edges_and_fuzz(self):
        rng = random.Random(7)
        cases = [
            [], [0], [1], [0, 0], [10, 0], [0, 10], [65530, 10, 30],
            [65535, 0, 16, 32], [100, 120, 140], [100, 100, 120],
            [32000, 0, 100], [0, 0, 1], [900, 800, 700],
        ]
        for _ in range(200):
            n = rng.randint(0, 40)
            base = rng.randrange(0, 65536)
            step = rng.choice([0, 1, 19, 20, 21, 100])
            vals = [(base + i * step + rng.randrange(-2, 3)) & 0xFFFF for i in range(n)]
            cases.append(vals)
        for raw in cases:
            now = rng.randrange(0, 10**15)
            period = rng.choice([100_000, 156_250, 312_500, 333_333])
            old, new = self._both(raw, now, period)
            self.assertEqual(old, new, f"raw={raw!r}")


class EndToEndReadTest(unittest.TestCase):
    def test_read_with_wrap_and_seq_matches_expected(self):
        records = b"".join([
            _record(ax=1, ts=0xFFEC),
            _record(ax=2, ts=0x0000),
            _record(ax=3, ts=0x0014),
        ])
        transport = _FakeTransport()
        transport.fifo = bytearray(records)

        class _FifoTransport(_FakeTransport):
            def read_regs(self, reg, length):
                if reg == 0x72:
                    return bytes([0xE9])
                if reg == 0x12:
                    return (len(transport.fifo) // FIFO_RECORD_SIZE).to_bytes(2, "little")
                if reg == 0x14:
                    data = bytes(transport.fifo[:length])
                    del transport.fifo[:length]
                    return data
                return super().read_regs(reg, length)

        tr = _FifoTransport()
        imu = Icm45686(tr, Icm45686Config(odr_hz=3200), clock_ns=lambda: 2_000_000_000)
        imu.start()
        samples = imu.read()
        self.assertEqual([s.seq for s in samples], [0, 1, 2])
        self.assertEqual([s.timestamp_ns for s in samples], [
            2_000_000_000 - 40 * 16_000,
            2_000_000_000 - 20 * 16_000,
            2_000_000_000,
        ])
        self.assertEqual(imu.timestamp_fallback_batches, 0)
        self.assertEqual(imu.header_errors, 0)
        self.assertEqual(imu.short_reads, 0)


class _CountingScaleConfig:
    def __init__(self):
        self._cfg = Icm45686Config()
        self.accel_reads = 0
        self.gyro_reads = 0

    @property
    def odr_hz(self):
        return self._cfg.odr_hz

    @property
    def accel_scale_mps2(self):
        self.accel_reads += 1
        return self._cfg.accel_scale_mps2

    @property
    def gyro_scale_rad_s(self):
        self.gyro_reads += 1
        return self._cfg.gyro_scale_rad_s


class OptimizationInvariantTest(unittest.TestCase):
    def test_scale_properties_are_read_once_per_batch(self):
        cfg = _CountingScaleConfig()
        imu = Icm45686(_FakeTransport(), cfg, clock_ns=lambda: 1)
        data = b"".join(_record(ts=100 + i * 20) for i in range(16))
        imu._parse(data, 16)
        self.assertEqual(cfg.accel_reads, 1)
        self.assertEqual(cfg.gyro_reads, 1)


if __name__ == "__main__":
    unittest.main()
