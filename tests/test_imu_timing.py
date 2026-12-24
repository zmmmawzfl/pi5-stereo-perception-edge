import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from pi.imu.base import ImuSample, host_clock_ns
from pi.tools.imu_probe import (
    _TimedTransport,
    _ms_summary,
    _percentile,
    format_timing,
    main,
    summarize_spi_reads,
    summarize_timing,
)


class TimingSummaryTest(unittest.TestCase):
    def test_percentile_nearest_rank(self):
        vals = [0.0, 1.0, 2.0, 10.0]
        self.assertEqual(_percentile(vals, 0), 0.0)
        self.assertEqual(_percentile(vals, 50), 1.0)
        self.assertEqual(_percentile(vals, 95), 10.0)
        self.assertEqual(_percentile(vals, 100), 10.0)

    def test_ms_summary_units_and_keys(self):
        block = _ms_summary([0, 1_000_000, 2_000_000, 10_000_000])
        self.assertEqual(block["min"], 0.0)
        self.assertEqual(block["p50"], 1.0)
        self.assertEqual(block["p95"], 10.0)
        self.assertEqual(block["max"], 10.0)
        for key in ("p50", "p95", "p99", "p99_9", "max"):
            self.assertIn(key, block)

    def test_summarize_timing_with_period_and_sensor_ts(self):
        period_ns = 5_000_000
        loops = [0, 5_000_000, 14_000_000]  # 5 ms then 9 ms
        reads = [200_000, 300_000, 250_000]
        batches = [10, 12, 11]
        samples = [
            ImuSample(0, (0, 0, 9.8), (0, 0, 0), sensor_timestamp=65530),
            ImuSample(1_000_000, (0, 0, 9.8), (0, 0, 0), sensor_timestamp=10),
            ImuSample(2_000_000, (0, 0, 9.8), (0, 0, 0), sensor_timestamp=20),
        ]
        t = summarize_timing(loops, reads, batches, 0, 20_000_000, samples,
                             period_ns=period_ns, odr_hz=1000)
        self.assertEqual(t["loops"], 3)
        self.assertEqual(t["period_ms"], 5.0)
        self.assertEqual(t["loop_interval_ms"]["p50"], 5.0)
        self.assertEqual(t["loop_interval_ms"]["max"], 9.0)
        self.assertEqual(t["sleep_jitter_ms"]["max"], 4.0)
        self.assertEqual(t["sleep_jitter_ms"]["over_1_5x_period"], 1)
        self.assertEqual(t["read_duration_ms"]["max"], 0.3)
        self.assertEqual(t["batch_size"]["max"], 12)
        self.assertEqual(t["sample_timestamp"]["host_span_ms"], 2.0)
        self.assertEqual(t["sensor_timestamp"]["samples"], 3)
        self.assertEqual(t["sensor_timestamp"]["samples_total"], 3)
        self.assertEqual(t["sensor_timestamp"]["effective_ratio"], 1.0)
        self.assertEqual(t["sensor_timestamp"]["wrap_count"], 1)
        self.assertEqual(t["sensor_timestamp"]["zero_delta_count"], 0)

    def test_format_timing_is_human_readable(self):
        samples = [ImuSample(0, (0, 0, 9.8), (0, 0, 0)),
                   ImuSample(1_000_000, (0, 0, 9.8), (0, 0, 0))]
        t = summarize_timing([0, 1_000_000], [100_000, 120_000], [1, 1],
                             0, 2_000_000, samples, period_ns=1_000_000,
                             odr_hz=1000)
        text = format_timing(t)
        self.assertIn("timing:", text)
        self.assertIn("sleep_jitter_ms", text)
        self.assertIn("sample_timestamp", text)
        self.assertIn("gaps_over_1.5x_odr", text)

    def test_summarize_spi_reads_separates_fifo_data_and_count(self):
        reads = [
            (0x12, 2, 200_000),
            (0x14, 1024, 1_200_000),
            (0x14, 512, 800_000),
            (0x24, 2, 100_000),
        ]
        out = summarize_spi_reads(reads)
        self.assertEqual(out["total_reads"], 4)
        self.assertEqual(out["fifo_data"]["count"], 2)
        self.assertEqual(out["fifo_data"]["records_total"], 96)
        self.assertEqual(out["fifo_data"]["records_max"], 64)
        self.assertEqual(out["fifo_data"]["duration_ms"]["p50"], 0.8)
        self.assertEqual(out["fifo_data"]["duration_ms"]["max"], 1.2)
        self.assertEqual(out["fifo_count"]["count"], 1)
        self.assertEqual(out["fifo_count"]["bytes_max"], 2)
        self.assertEqual(out["fifo_count"]["duration_ms"]["max"], 0.2)
        self.assertEqual(out["other"]["count"], 1)
        self.assertEqual(out["other"]["bytes_max"], 2)
        self.assertIsNone(summarize_spi_reads([]))

    def test_format_timing_prints_effective_and_spi(self):
        samples = [
            ImuSample(0, (0, 0, 9.8), (0, 0, 0), sensor_timestamp=0),
            ImuSample(1_000_000, (0, 0, 9.8), (0, 0, 0), sensor_timestamp=1),
        ]
        spi = summarize_spi_reads([(0x12, 2, 100_000), (0x14, 1024, 900_000)])
        t = summarize_timing([0, 1_000_000], [100_000, 120_000], [1, 1],
                             0, 2_000_000, samples, period_ns=1_000_000,
                             odr_hz=1000, spi_reads=spi)
        text = format_timing(t)
        self.assertIn("effective=2/2", text)
        self.assertIn("spi_reads: total=2", text)
        self.assertIn("spi_fifo_data: count=1 records_max=64", text)
        self.assertIn("spi_fifo_count: count=1", text)

    def test_timed_transport_records_read_regs(self):
        class FakeTransport:
            def read_regs(self, reg, length):
                return bytes([reg]) * length

            def write_reg(self, reg, value):
                self.written = (reg, value)

            def read_bank(self, address):
                return 7

            def write_bank(self, address, value):
                self.bank = (address, value)

            def close(self):
                self.closed = True

        inner = FakeTransport()
        tr = _TimedTransport(inner)
        self.assertEqual(tr.read_regs(0x14, 32), bytes([0x14]) * 32)
        self.assertEqual(len(tr.reads), 1)
        reg, length, duration_ns = tr.reads[0]
        self.assertEqual((reg, length), (0x14, 32))
        self.assertGreaterEqual(duration_ns, 0)
        tr.write_reg(0x10, 1)
        self.assertEqual(inner.written, (0x10, 1))
        self.assertEqual(tr.read_bank(2), 7)
        tr.write_bank(2, 9)
        self.assertEqual(inner.bank, (2, 9))
        tr.close()
        self.assertTrue(inner.closed)


class ProbeCliTest(unittest.TestCase):
    def test_stats_json_with_synthetic(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--backend", "synthetic", "--seconds", "0.05",
                       "--period-ms", "2", "--stats", "--json"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        timing = out["timing"]
        self.assertGreaterEqual(timing["loops"], 2)
        self.assertGreater(timing["samples"], 0)
        self.assertEqual(timing["period_ms"], 2.0)
        self.assertIn("loop_interval_ms", timing)
        self.assertIn("sleep_jitter_ms", timing)
        self.assertIn("read_duration_ms", timing)
        self.assertIn("batch_size", timing)
        self.assertNotIn("sensor_timestamp", timing)  # synthetic has none
        self.assertGreater(timing["effective_rate_hz"], 0)

    def test_no_stats_omits_timing(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--backend", "synthetic", "--seconds", "0.01", "--json"])
        self.assertEqual(rc, 0)
        self.assertIsNone(json.loads(buf.getvalue())["timing"])

    def test_bad_period_is_rejected(self):
        for bad in ("-1", "nan", "1001"):
            buf = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(buf), mock.patch("sys.stderr", err):
                rc = main(["--backend", "synthetic", "--seconds", "0.01",
                           "--period-ms", bad])
            self.assertEqual(rc, 2, bad)
            self.assertIn("--period-ms", err.getvalue())

    def test_bad_max_fifo_records_is_rejected(self):
        for bad in ("0", "129"):
            buf = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(buf), mock.patch("sys.stderr", err):
                rc = main(["--backend", "synthetic", "--seconds", "0.01",
                           "--max-fifo-records", bad])
            self.assertEqual(rc, 2, bad)
            self.assertIn("--max-fifo-records", err.getvalue())

    def test_max_fifo_records_accepted_with_synthetic(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--backend", "synthetic", "--seconds", "0.01",
                       "--max-fifo-records", "16", "--json"])
        self.assertEqual(rc, 0)
        self.assertGreater(json.loads(buf.getvalue())["samples"], 0)


class ClockDomainTest(unittest.TestCase):
    def test_falls_back_to_monotonic_without_boottime(self):
        with mock.patch("pi.imu.base.time.clock_gettime_ns",
                        side_effect=AttributeError("no clock")), \
             mock.patch("pi.imu.base.time.monotonic_ns", return_value=123456):
            self.assertEqual(host_clock_ns(), 123456)

    def test_uses_boottime_when_available(self):
        with mock.patch("pi.imu.base.time.clock_gettime_ns", return_value=789012) as m:
            self.assertEqual(host_clock_ns(), 789012)
        self.assertTrue(m.called)
        self.assertIsInstance(host_clock_ns(), int)


if __name__ == "__main__":
    unittest.main()
