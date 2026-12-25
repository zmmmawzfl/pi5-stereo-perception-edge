"""Tests for pi.imu.stream and pi.tools.imu_stream.

Covers the protocol-v1 JSON shape, stride/rate rules, ZMQ PUB loopback,
CLI validation, fake-backend streaming, SIGINT/SIGTERM cleanup and the
no-subscriber non-blocking behaviour.  No real SPI/GPIO/camera is touched.
"""
from __future__ import annotations

import io
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pi.imu.base import ImuError, ImuInfo, ImuSample
from pi.imu.stream import (
    DEFAULT_BIND,
    DEFAULT_LINGER_MS,
    DEFAULT_RATE_HZ,
    DEFAULT_SNDHWM,
    ImuStreamError,
    ImuStreamPublisher,
    StreamStats,
    actual_rate_hz,
    compute_stride,
    encode_imu_json,
    encode_imu_message,
    fifo_health,
    filter_samples,
    should_publish,
    summarize_ms,
    validate_rate_hz,
)
from pi.tools import imu_stream

try:
    import zmq
except ImportError:  # pragma: no cover - system python without pyzmq
    zmq = None

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = str(REPO_ROOT / "configs" / "default.yaml")
NEED_ZMQ = unittest.skipIf(zmq is None, "需要 pyzmq（用 .venv/bin/python 运行）")


def _sample(
    seq=0,
    *,
    t_ns=None,
    accel=(1.0, 2.0, 3.0),
    gyro=(0.1, 0.2, 0.3),
    temp=25.0,
    sensor_ts=None,
):
    return ImuSample(
        timestamp_ns=(1_000_000_000 + seq * 1_000_000) if t_ns is None else t_ns,
        accel_mps2=tuple(accel),
        gyro_rad_s=tuple(gyro),
        temperature_c=temp,
        seq=seq,
        sensor_timestamp=sensor_ts,
    )


def _info(name="fake", odr_hz=1000.0):
    return ImuInfo(
        name=name,
        who_am_i=None,
        odr_hz=odr_hz,
        accel_range_g=0.0,
        gyro_range_dps=0.0,
        timestamp_source="test",
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class FakeImu:
    """Minimal ImuBackend double; can inject start/read errors and a signal."""

    def __init__(
        self,
        batches,
        *,
        info=None,
        start_error=None,
        read_error=None,
        signal_on_read=None,
        first_read_delay_s=0.0,
    ):
        self._batches = [list(batch) for batch in batches]
        self._info = info or _info()
        self.start_error = start_error
        self.read_error = read_error
        self.signal_on_read = signal_on_read
        self.first_read_delay_s = first_read_delay_s
        self.started = False
        self.stopped = False
        self.read_calls = 0
        self._first = True

    def start(self):
        if self.start_error is not None:
            raise self.start_error
        self.started = True

    def read(self):
        self.read_calls += 1
        if self._first:
            self._first = False
            if self.first_read_delay_s > 0:
                time.sleep(self.first_read_delay_s)
        if self.read_error is not None:
            raise self.read_error
        if self.signal_on_read is not None and self.read_calls == 1:
            sig = self.signal_on_read
            handler = signal.getsignal(sig)
            if handler in (signal.SIG_DFL, signal.SIG_IGN, signal.default_int_handler):
                raise RuntimeError(f"signal handler for {sig} not installed")
            os.kill(os.getpid(), sig)
        if self._batches:
            return self._batches.pop(0)
        return []

    def stop(self):
        self.stopped = True

    def info(self):
        return self._info


class RecordingPublisher(ImuStreamPublisher):
    """Real publisher that records instances and whether close() was called."""

    instances = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.closed = False
        RecordingPublisher.instances.append(self)

    def close(self):
        self.closed = True
        super().close()


class _Subscriber:
    """Background ZMQ SUB collecting single/multi-part messages."""

    def __init__(self, endpoint):
        self.ctx = zmq.Context()
        self.sock = self.ctx.socket(zmq.SUB)
        try:
            self.sock.setsockopt(zmq.SUBSCRIBE, b"")
            self.sock.setsockopt(zmq.RCVTIMEO, 50)
            self.sock.connect(endpoint)
        except Exception:
            try:
                self.sock.close(linger=0)
            except Exception:
                pass
            try:
                self.ctx.term()
            except Exception:
                pass
            raise
        self.messages = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                parts = self.sock.recv_multipart()
            except zmq.Again:
                continue
            except zmq.ZMQError:
                break
            self.messages.append(parts)

    def wait_for(self, count, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if len(self.messages) >= count:
                return True
            time.sleep(0.01)
        return len(self.messages) >= count

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2.0)
        try:
            self.sock.close(linger=0)
        except Exception:
            pass
        try:
            self.ctx.term()
        except Exception:
            pass


class EncodeProtocolTest(unittest.TestCase):
    def test_message_fields_and_types(self):
        sample = _sample(
            7,
            t_ns=123456789,
            accel=(1.5, -2.25, 9.8),
            gyro=(0.1, -0.2, 0.3),
            temp=25.5,
            sensor_ts=42,
        )
        msg = encode_imu_message(sample, source="icm45686", odr_hz=3200)
        self.assertEqual(
            list(msg),
            ["v", "type", "seq", "t_ns", "sensor_ts", "accel", "gyro",
             "temp_c", "source", "odr_hz"],
        )
        self.assertEqual(
            msg,
            {
                "v": 1,
                "type": "imu",
                "seq": 7,
                "t_ns": 123456789,
                "sensor_ts": 42,
                "accel": [1.5, -2.25, 9.8],
                "gyro": [0.1, -0.2, 0.3],
                "temp_c": 25.5,
                "source": "icm45686",
                "odr_hz": 3200.0,
            },
        )
        self.assertIsInstance(msg["v"], int)
        self.assertIsInstance(msg["seq"], int)
        self.assertIsInstance(msg["t_ns"], int)
        self.assertIsInstance(msg["sensor_ts"], int)
        self.assertIsInstance(msg["accel"], list)
        self.assertIsInstance(msg["gyro"], list)
        for value in msg["accel"] + msg["gyro"]:
            self.assertIsInstance(value, float)
        self.assertIsInstance(msg["temp_c"], float)
        self.assertIsInstance(msg["odr_hz"], float)
        self.assertEqual(msg["type"], "imu")
        self.assertEqual(msg["source"], "icm45686")

    def test_null_optional_fields(self):
        sample = _sample(0, temp=None, sensor_ts=None)
        msg = encode_imu_message(sample, source="synthetic", odr_hz=1000)
        self.assertIsNone(msg["sensor_ts"])
        self.assertIsNone(msg["temp_c"])
        payload = encode_imu_json(sample, source="synthetic", odr_hz=1000)
        self.assertIn(b'"sensor_ts":null', payload)
        self.assertIn(b'"temp_c":null', payload)
        self.assertEqual(json.loads(payload), msg)

    def test_json_is_single_utf8_object(self):
        payload = encode_imu_json(_sample(3), source="icm45686", odr_hz=3200)
        self.assertIsInstance(payload, bytes)
        text = payload.decode("utf-8")
        self.assertTrue(text.startswith("{"))
        self.assertTrue(text.endswith("}"))
        self.assertNotIn("\n", text)
        self.assertNotIn("NaN", text)
        self.assertNotIn("Infinity", text)
        self.assertEqual(json.loads(text)["seq"], 3)

    def test_seq_override(self):
        sample = _sample(3)
        self.assertEqual(
            encode_imu_message(sample, source="s", odr_hz=1000)["seq"], 3
        )
        self.assertEqual(
            encode_imu_message(sample, source="s", odr_hz=1000, seq=99)["seq"], 99
        )
        payload = encode_imu_json(sample, source="s", odr_hz=1000, seq=99)
        self.assertEqual(json.loads(payload)["seq"], 99)

    def test_invalid_values_rejected(self):
        bad_calls = [
            ("accel len", lambda: encode_imu_message(
                _sample(0, accel=(1.0, 2.0)), source="s", odr_hz=1000)),
            ("gyro len", lambda: encode_imu_message(
                _sample(0, gyro=(1.0, 2.0, 3.0, 4.0)), source="s", odr_hz=1000)),
            ("accel nan", lambda: encode_imu_message(
                _sample(0, accel=(float("nan"), 0.0, 0.0)), source="s", odr_hz=1000)),
            ("gyro inf", lambda: encode_imu_message(
                _sample(0, gyro=(float("inf"), 0.0, 0.0)), source="s", odr_hz=1000)),
            ("temp nan", lambda: encode_imu_message(
                _sample(0, temp=float("nan")), source="s", odr_hz=1000)),
            ("sensor_ts str", lambda: encode_imu_message(
                _sample(0, sensor_ts="abc"), source="s", odr_hz=1000)),
            ("t_ns none", lambda: encode_imu_message(
                ImuSample(timestamp_ns=None, accel_mps2=(0.0, 0.0, 0.0),
                          gyro_rad_s=(0.0, 0.0, 0.0), seq=0),
                source="s", odr_hz=1000)),
            ("empty source", lambda: encode_imu_message(
                _sample(0), source="", odr_hz=1000)),
            ("blank source", lambda: encode_imu_message(
                _sample(0), source="   ", odr_hz=1000)),
            ("odr zero", lambda: encode_imu_message(
                _sample(0), source="s", odr_hz=0)),
            ("odr negative", lambda: encode_imu_message(
                _sample(0), source="s", odr_hz=-1)),
            ("odr nan", lambda: encode_imu_message(
                _sample(0), source="s", odr_hz=float("nan"))),
            ("odr inf", lambda: encode_imu_message(
                _sample(0), source="s", odr_hz=float("inf"))),
        ]
        for name, call in bad_calls:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    call()
        with self.assertRaises(ValueError):
            encode_imu_json(
                _sample(0, accel=(float("nan"), 0.0, 0.0)),
                source="s",
                odr_hz=1000,
            )


class DecimationTest(unittest.TestCase):
    def test_stride_examples(self):
        cases = [
            (3200, 200, 16),
            (3200, 100, 32),
            (3200, 1000, 3),
            (3200, 500, 6),
            (3200, 1, 3200),
            (3200, 0, 1),
            (3200, 3200, 1),
            (3200, 6400, 1),
            (6400, 200, 32),
            (6400, 1000, 6),
            (1000, 200, 5),
            (1000, 1000, 1),
            (1000, 1001, 1),
            (1000, 300, 3),
            (1000, 400, 2),  # Python round(2.5) == 2
        ]
        for odr, rate, expected in cases:
            with self.subTest(odr=odr, rate=rate):
                self.assertEqual(compute_stride(odr, rate), expected)
                self.assertAlmostEqual(actual_rate_hz(odr, rate), odr / expected)

    def test_stride_rejects_bad_inputs(self):
        for odr, rate in (
            (0, 200), (-1, 200), (float("nan"), 200), (float("inf"), 200),
            (3200, -1), (3200, float("nan")), (3200, float("inf")),
        ):
            with self.subTest(odr=odr, rate=rate):
                with self.assertRaises(ValueError):
                    compute_stride(odr, rate)

    def test_should_publish(self):
        for seq in (0, 16, 32, 48):
            self.assertTrue(should_publish(seq, 16))
        for seq in (1, 15, 17, 31):
            self.assertFalse(should_publish(seq, 16))
        for seq in range(5):
            self.assertTrue(should_publish(seq, 1))
        for bad in (0, -1):
            with self.assertRaises(ValueError):
                should_publish(0, bad)

    def test_filter_samples(self):
        samples = [_sample(i) for i in range(32)]
        self.assertEqual([s.seq for s in filter_samples(samples, 16)], [0, 16])
        self.assertEqual(len(filter_samples(samples, 1)), 32)
        self.assertEqual(
            [s.seq for s in filter_samples(samples, 5)],
            [0, 5, 10, 15, 20, 25, 30],
        )
        self.assertEqual(
            [s.seq for s in filter_samples((s for s in samples), 16)],
            [0, 16],
        )
        with self.assertRaises(ValueError):
            filter_samples(samples, 0)

    def test_validate_rate_hz(self):
        for rate, odr, expected in (
            (0, 3200, 0.0),
            (200, 3200, 200.0),
            (1000, 3200, 1000.0),
            (1, 3200, 1.0),
            (3200, 3200, 3200.0),
            (6400, 3200, 6400.0),
            (1001, 1000, 1001.0),
            (1500, 1000, 1500.0),
        ):
            with self.subTest(rate=rate, odr=odr):
                self.assertEqual(validate_rate_hz(rate, odr), expected)
        for rate, odr in (
            (-1, 3200), (-0.1, 3200), (float("nan"), 3200), (float("inf"), 3200),
            (0.5, 3200), (1001, 3200), (1500, 3200), (1001, None),
        ):
            with self.subTest(rate=rate, odr=odr):
                with self.assertRaises(ValueError):
                    validate_rate_hz(rate, odr)

    def test_summarize_ms(self):
        self.assertEqual(
            summarize_ms([]),
            {"count": 0, "min": None, "p50": None, "p95": None, "p99": None, "max": None},
        )
        self.assertEqual(
            summarize_ms([1, 2, 3, 4]),
            {"count": 4, "min": 1.0, "p50": 2.0, "p95": 4.0, "p99": 4.0, "max": 4.0},
        )
        self.assertEqual(
            summarize_ms([5.0]),
            {"count": 1, "min": 5.0, "p50": 5.0, "p95": 5.0, "p99": 5.0, "max": 5.0},
        )

    def test_stream_stats(self):
        stats = StreamStats()
        stats.batches = 2
        stats.samples_read = 10
        stats.samples_published = 4
        stats.samples_filtered = 6
        stats.empty_reads = 1
        stats.record_loop_interval(5.0)
        stats.record_loop_interval(7.0)
        stats.record_read_duration(0.5)
        self.assertEqual(stats.samples_dropped, 6)
        data = stats.to_dict()
        self.assertEqual(data["samples_read"], 10)
        self.assertEqual(data["samples_published"], 4)
        self.assertEqual(data["samples_filtered"], 6)
        self.assertEqual(data["samples_dropped"], 6)
        self.assertEqual(data["batches"], 2)
        self.assertEqual(data["empty_reads"], 1)
        self.assertEqual(data["loop_interval_ms"]["count"], 2)
        self.assertEqual(data["loop_interval_ms"]["p50"], 5.0)
        self.assertEqual(data["loop_interval_ms"]["max"], 7.0)
        self.assertEqual(data["read_ms"]["count"], 1)
        self.assertEqual(data["read_ms"]["p50"], 0.5)


class FifoHealthTest(unittest.TestCase):
    def test_reads_known_counters_only(self):
        class Backend:
            backlog_events = 2
            max_backlog_records = 5
            overflow_events = 1
            header_errors = 0
            short_reads = 3
            truncated_reads = 4
            max_fifo_count = 7
            timestamp_fallback_batches = 9
            other = 10

        self.assertEqual(
            fifo_health(Backend()),
            {
                "backlog_events": 2,
                "max_backlog_records": 5,
                "overflow_events": 1,
                "header_errors": 0,
                "short_reads": 3,
                "truncated_reads": 4,
                "max_fifo_count": 7,
            },
        )
        self.assertEqual(fifo_health(object()), {})


@NEED_ZMQ
class PublisherTest(unittest.TestCase):
    def test_bind_options_and_endpoint(self):
        pub = ImuStreamPublisher("tcp://127.0.0.1:*")
        self.addCleanup(pub.close)
        self.assertTrue(pub.endpoint.startswith("tcp://127.0.0.1:"))
        port = int(pub.endpoint.rsplit(":", 1)[1])
        self.assertGreater(port, 0)
        self.assertEqual(pub.sock.getsockopt(zmq.SNDHWM), DEFAULT_SNDHWM)
        self.assertEqual(pub.sock.getsockopt(zmq.SNDHWM), 1000)
        self.assertEqual(pub.sock.getsockopt(zmq.LINGER), DEFAULT_LINGER_MS)
        self.assertEqual(pub.sock.getsockopt(zmq.LINGER), 0)
        self.assertEqual(pub.sock.getsockopt(zmq.TYPE), zmq.PUB)
        self.assertEqual(DEFAULT_BIND, "tcp://0.0.0.0:5561")
        self.assertEqual(DEFAULT_RATE_HZ, 200.0)

    def test_no_subscriber_does_not_block(self):
        pub = ImuStreamPublisher("tcp://127.0.0.1:*")
        self.addCleanup(pub.close)
        started = time.monotonic()
        for i in range(500):
            self.assertTrue(pub.publish(_sample(i), source="synthetic", odr_hz=1000))
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 1.0)
        self.assertEqual(pub.sent, 500)
        self.assertEqual(pub.send_dropped, 0)
        self.assertEqual(pub.send_errors, 0)
        self.assertEqual(pub.encode_errors, 0)

    def test_loopback_single_part_json(self):
        pub = ImuStreamPublisher("tcp://127.0.0.1:*")
        self.addCleanup(pub.close)
        ctx = zmq.Context()
        sub = ctx.socket(zmq.SUB)
        sub.setsockopt(zmq.SUBSCRIBE, b"")
        sub.setsockopt(zmq.RCVTIMEO, 2000)
        sub.connect(pub.endpoint)

        def _close_sub():
            sub.close(linger=0)
            ctx.term()

        self.addCleanup(_close_sub)
        deadline = time.monotonic() + 3.0
        warm = _sample(999, sensor_ts=7, temp=20.0)
        while time.monotonic() < deadline:
            pub.publish(warm, source="icm45686", odr_hz=3200)
            if sub.poll(50):
                sub.recv()
                break
            time.sleep(0.01)
        else:
            self.fail("subscriber did not connect")
        while sub.poll(20):
            sub.recv()
        samples = [
            _sample(
                i,
                sensor_ts=100 + i,
                temp=25.0 + i * 0.5,
                accel=(1.0 + i, 2.0, 3.0),
                gyro=(0.1, 0.2, 0.3 + i),
            )
            for i in range(5)
        ]
        for sample in samples:
            self.assertTrue(pub.publish(sample, source="icm45686", odr_hz=3200))
        received = []
        for _ in range(5):
            parts = sub.recv_multipart()
            self.assertEqual(len(parts), 1)
            received.append(parts[0])
        for sample, raw in zip(samples, received):
            self.assertTrue(raw.startswith(b"{"))
            msg = json.loads(raw.decode("utf-8"))
            self.assertEqual(msg["v"], 1)
            self.assertEqual(msg["type"], "imu")
            self.assertEqual(msg["seq"], sample.seq)
            self.assertEqual(msg["t_ns"], sample.timestamp_ns)
            self.assertEqual(msg["sensor_ts"], sample.sensor_timestamp)
            self.assertEqual(msg["accel"], list(sample.accel_mps2))
            self.assertEqual(msg["gyro"], list(sample.gyro_rad_s))
            self.assertAlmostEqual(msg["temp_c"], sample.temperature_c)
            self.assertEqual(msg["source"], "icm45686")
            self.assertEqual(msg["odr_hz"], 3200.0)

    def test_publish_encode_error_is_counted(self):
        pub = ImuStreamPublisher("tcp://127.0.0.1:*")
        self.addCleanup(pub.close)
        bad = _sample(0, accel=(float("nan"), 0.0, 0.0))
        self.assertFalse(pub.publish(bad, source="s", odr_hz=1000))
        self.assertEqual(pub.encode_errors, 1)
        self.assertEqual(pub.sent, 0)
        self.assertIn("encode", pub.last_error or "")
        self.assertTrue(pub.publish(_sample(1), source="s", odr_hz=1000))
        self.assertEqual(pub.sent, 1)

    def test_publish_send_error_raises_and_counts(self):
        pub = ImuStreamPublisher("tcp://127.0.0.1:*")
        self.addCleanup(pub.close)
        pub.sock.close(linger=0)
        with self.assertRaises(ImuStreamError):
            pub.publish(_sample(0), source="s", odr_hz=1000)
        self.assertEqual(pub.send_errors, 1)
        self.assertEqual(pub.sent, 0)
        self.assertIn("send", pub.last_error or "")

    def test_close_idempotent_and_publish_after_close(self):
        pub = ImuStreamPublisher("tcp://127.0.0.1:*")
        pub.close()
        pub.close()
        self.assertIsNone(pub.sock)
        with self.assertRaises(ImuStreamError):
            pub.publish(_sample(0), source="s", odr_hz=1000)

    def test_invalid_bind_raises(self):
        for bad in ("", "   ", "bogus://x", "tcp://", "tcp://127.0.0.1:notaport"):
            with self.subTest(bind=bad):
                with self.assertRaises(ImuStreamError):
                    ImuStreamPublisher(bad)

    def test_context_manager(self):
        with ImuStreamPublisher("tcp://127.0.0.1:*") as pub:
            self.assertIsNotNone(pub.sock)
            self.assertTrue(pub.publish(_sample(0), source="s", odr_hz=1000))
        self.assertIsNone(pub.sock)
        with self.assertRaises(ImuStreamError):
            pub.publish(_sample(1), source="s", odr_hz=1000)


class _CliTestCase(unittest.TestCase):
    def setUp(self):
        RecordingPublisher.instances.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def _write_config(self, text):
        path = Path(self._tmp.name) / "imu.yaml"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def _run_cli(self, argv, *, fake=None, config=DEFAULT_CONFIG, publisher_cls=None):
        out, err = io.StringIO(), io.StringIO()
        patches = []
        if fake is not None:
            patches.append(patch.object(imu_stream, "build_imu", return_value=fake))
        if publisher_cls is not None:
            patches.append(patch.object(imu_stream, "ImuStreamPublisher", publisher_cls))
        for p in patches:
            p.start()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                rc = imu_stream.main(["--config", config, *argv])
        finally:
            for p in reversed(patches):
                p.stop()
        return rc, out.getvalue(), err.getvalue()


class CliValidationTest(_CliTestCase):
    def test_disabled_config_without_backend_exits_2(self):
        fake = FakeImu([])
        rc, out, err = self._run_cli([], fake=fake)
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("IMU 未启用", err)
        self.assertIn("imu.enabled", err)
        self.assertFalse(fake.started)
        self.assertFalse(fake.stopped)

    def test_enabled_config_uses_cfg_backend(self):
        cfg_path = self._write_config(
            "imu:\n  enabled: true\n  backend: synthetic\n  odr_hz: 1000\n"
        )
        args = imu_stream._parse_args(["--config", cfg_path, "--rate-hz", "200"])
        plan = imu_stream._build(args)
        try:
            self.assertEqual(plan.backend, "synthetic")
            self.assertEqual(plan.source, "synthetic")
            self.assertEqual(plan.odr_hz, 1000.0)
            self.assertEqual(plan.stride, 5)
            self.assertEqual(plan.rate_hz, 200.0)
            self.assertEqual(plan.rate_hz_actual, 200.0)
        finally:
            plan.imu.stop()

    def test_enabled_icm_config_uses_cfg_backend(self):
        cfg_path = self._write_config(
            "imu:\n  enabled: true\n  backend: icm45686\n  odr_hz: 3200\n"
        )
        fake = FakeImu([], info=_info("icm45686", 3200.0))
        captured = {}

        def _fake_build(cfg):
            captured["cfg"] = cfg
            return fake

        args = imu_stream._parse_args(["--config", cfg_path, "--rate-hz", "200"])
        with patch.object(imu_stream, "build_imu", side_effect=_fake_build):
            plan = imu_stream._build(args)
        self.assertEqual(plan.backend, "icm45686")
        self.assertEqual(captured["cfg"].imu.backend, "icm45686")
        self.assertEqual(plan.source, "icm45686")
        self.assertEqual(plan.odr_hz, 3200.0)
        self.assertEqual(plan.stride, 16)
        self.assertEqual(plan.rate_hz_actual, 200.0)

    def test_explicit_synthetic_overrides_enabled_icm_config(self):
        cfg_path = self._write_config(
            "imu:\n  enabled: true\n  backend: icm45686\n  odr_hz: 3200\n"
        )
        args = imu_stream._parse_args([
            "--config", cfg_path, "--backend", "synthetic",
            "--odr-hz", "1000", "--rate-hz", "200",
        ])
        plan = imu_stream._build(args)
        try:
            self.assertEqual(plan.backend, "synthetic")
            self.assertEqual(plan.odr_hz, 1000.0)
            self.assertEqual(plan.stride, 5)
        finally:
            plan.imu.stop()

    def test_rate_1000_at_3200_odr_uses_stride_3(self):
        args = imu_stream._parse_args([
            "--config", DEFAULT_CONFIG, "--backend", "synthetic",
            "--odr-hz", "3200", "--rate-hz", "1000",
        ])
        plan = imu_stream._build(args)
        try:
            self.assertEqual(plan.stride, 3)
            self.assertAlmostEqual(plan.rate_hz_actual, 3200.0 / 3)
        finally:
            plan.imu.stop()

    def test_explicit_backend_overrides_disabled_config(self):
        args = imu_stream._parse_args([
            "--config", DEFAULT_CONFIG, "--backend", "synthetic",
            "--odr-hz", "1000", "--rate-hz", "200",
        ])
        plan = imu_stream._build(args)
        try:
            self.assertEqual(plan.backend, "synthetic")
            self.assertEqual(plan.odr_hz, 1000.0)
            self.assertEqual(plan.stride, 5)
        finally:
            plan.imu.stop()

    def test_icm_overrides_passed_to_factory(self):
        fake = FakeImu([], info=_info("icm45686", 6400.0))
        captured = {}

        def _fake_build(cfg):
            captured["cfg"] = cfg
            return fake

        args = imu_stream._parse_args([
            "--config", DEFAULT_CONFIG, "--backend", "icm45686",
            "--spi-bus", "1", "--spi-cs", "2", "--speed-hz", "4000000",
            "--odr-hz", "6400", "--max-fifo-records", "32", "--rate-hz", "200",
        ])
        with patch.object(imu_stream, "build_imu", side_effect=_fake_build):
            plan = imu_stream._build(args)
        cfg = captured["cfg"]
        self.assertTrue(cfg.imu.enabled)
        self.assertEqual(cfg.imu.backend, "icm45686")
        self.assertEqual(cfg.imu.spi_bus, 1)
        self.assertEqual(cfg.imu.spi_cs, 2)
        self.assertEqual(cfg.imu.spi_speed_hz, 4_000_000)
        self.assertEqual(cfg.imu.odr_hz, 6400)
        self.assertEqual(cfg.imu.max_fifo_records, 32)
        self.assertIs(plan.imu, fake)
        self.assertEqual(plan.backend, "icm45686")
        self.assertEqual(plan.source, "icm45686")
        self.assertEqual(plan.odr_hz, 6400.0)
        self.assertEqual(plan.stride, 32)
        self.assertEqual(plan.rate_hz_actual, 200.0)

    def test_icm_odr_restriction(self):
        fake = FakeImu([])
        rc, out, err = self._run_cli(
            ["--backend", "icm45686", "--odr-hz", "1000"], fake=fake
        )
        self.assertEqual(rc, 2)
        self.assertIn("3200", err)
        self.assertIn("6400", err)
        self.assertFalse(fake.started)

    def test_invalid_rate_rejected(self):
        for extra in (
            ["--rate-hz", "-1"],
            ["--rate-hz", "1001"],
            ["--rate-hz", "nan"],
            ["--rate-hz", "inf"],
            ["--rate-hz", "0.5"],
        ):
            with self.subTest(extra=extra):
                fake = FakeImu([])
                rc, out, err = self._run_cli(
                    ["--backend", "synthetic", *extra], fake=fake
                )
                self.assertEqual(rc, 2, out + err)
                self.assertIn("rate-hz", err)
                self.assertFalse(fake.started)

    def test_invalid_spi_fifo_duration_args(self):
        for extra in (
            ["--spi-bus", "-1"],
            ["--spi-cs", "-1"],
            ["--speed-hz", "0"],
            ["--speed-hz", "1000"],
            ["--max-fifo-records", "0"],
            ["--max-fifo-records", "129"],
            ["--duration-s", "-1"],
            ["--stats-every", "-1"],
            ["--bind", ""],
        ):
            with self.subTest(extra=extra):
                fake = FakeImu([])
                rc, out, err = self._run_cli(
                    ["--backend", "synthetic", *extra], fake=fake
                )
                self.assertEqual(rc, 2, out + err)
                self.assertTrue(err.strip())
                self.assertFalse(fake.started)

    def test_unknown_backend_argparse_exit_2(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                imu_stream.main(["--backend", "bogus"])
        self.assertEqual(cm.exception.code, 2)

    def test_missing_config_exits_2(self):
        fake = FakeImu([])
        missing = str(REPO_ROOT / "configs" / "does_not_exist.yaml")
        rc, out, err = self._run_cli(
            ["--backend", "synthetic"], fake=fake, config=missing
        )
        self.assertEqual(rc, 2)
        self.assertIn("参数/配置错误", err)
        self.assertFalse(fake.started)

    def test_rate_zero_and_high_values_accepted(self):
        cases = [
            ("0", 1, 1000.0),
            ("1000", 1, 1000.0),
            ("1001", 1, 1000.0),
            ("200", 5, 200.0),
            ("1", 1000, 1.0),
        ]
        for rate, stride, actual in cases:
            with self.subTest(rate=rate):
                args = imu_stream._parse_args([
                    "--config", DEFAULT_CONFIG, "--backend", "synthetic",
                    "--odr-hz", "1000", "--rate-hz", rate,
                ])
                plan = imu_stream._build(args)
                try:
                    self.assertEqual(plan.stride, stride)
                    self.assertEqual(plan.rate_hz_actual, actual)
                finally:
                    plan.imu.stop()
        args = imu_stream._parse_args([
            "--config", DEFAULT_CONFIG, "--backend", "synthetic",
            "--odr-hz", "3200", "--rate-hz", "3200",
        ])
        plan = imu_stream._build(args)
        try:
            self.assertEqual(plan.stride, 1)
            self.assertEqual(plan.rate_hz_actual, 3200.0)
        finally:
            plan.imu.stop()


@NEED_ZMQ
class CliLoopTest(_CliTestCase):
    def test_fake_backend_publishes_decimated_json_and_cleans_up(self):
        port = _free_port()
        endpoint = f"tcp://127.0.0.1:{port}"
        fake = FakeImu(
            [[_sample(i, sensor_ts=1000 + i, temp=25.0 + i * 0.1) for i in range(20)]],
            info=_info("fake", 1000.0),
            first_read_delay_s=0.25,
        )
        sub = _Subscriber(endpoint)
        sub.start()
        self.addCleanup(sub.stop)
        rc, out, err = self._run_cli(
            [
                "--backend", "synthetic", "--odr-hz", "1000", "--rate-hz", "200",
                "--bind", endpoint, "--duration-s", "0.5", "--stats-every", "0",
            ],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(fake.started)
        self.assertTrue(fake.stopped)
        self.assertEqual(len(RecordingPublisher.instances), 1)
        pub = RecordingPublisher.instances[0]
        self.assertTrue(pub.closed)
        self.assertEqual(pub.sent, 4)
        self.assertTrue(sub.wait_for(4, timeout=2.0), f"received {len(sub.messages)}")
        self.assertEqual(len(sub.messages), 4)
        seqs = []
        for parts in sub.messages:
            self.assertEqual(len(parts), 1)
            msg = json.loads(parts[0].decode("utf-8"))
            seqs.append(msg["seq"])
            self.assertEqual(msg["v"], 1)
            self.assertEqual(msg["type"], "imu")
            self.assertEqual(msg["source"], "fake")
            self.assertEqual(msg["odr_hz"], 1000.0)
            self.assertEqual(msg["sensor_ts"], 1000 + msg["seq"])
            self.assertAlmostEqual(msg["temp_c"], 25.0 + msg["seq"] * 0.1)
            self.assertEqual(msg["accel"], [1.0, 2.0, 3.0])
            self.assertEqual(msg["gyro"], [0.1, 0.2, 0.3])
            self.assertEqual(msg["t_ns"], 1_000_000_000 + msg["seq"] * 1_000_000)
        self.assertEqual(seqs, [0, 5, 10, 15])
        summary = json.loads(out)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["exit_code"], 0)
        self.assertEqual(summary["stop_reason"], "duration")
        self.assertEqual(summary["endpoint"], endpoint)
        self.assertEqual(summary["backend"], "synthetic")
        self.assertEqual(summary["source"], "fake")
        self.assertEqual(summary["odr_hz"], 1000.0)
        self.assertEqual(summary["rate_hz_requested"], 200.0)
        self.assertEqual(summary["stride"], 5)
        self.assertEqual(summary["rate_hz_actual"], 200.0)
        self.assertEqual(summary["samples_read"], 20)
        self.assertEqual(summary["samples_published"], 4)
        self.assertEqual(summary["samples_filtered"], 16)
        self.assertEqual(summary["samples_dropped"], 16)
        self.assertEqual(summary["send_dropped"], 0)
        self.assertEqual(summary["encode_errors"], 0)
        self.assertEqual(summary["send_errors"], 0)
        self.assertIsNone(summary["fifo"])
        self.assertEqual(summary["imu"]["name"], "fake")
        self.assertIsNone(summary["error"])
        self.assertIn("已绑定", err)
        self.assertNotIn("[imu_stream]", out)

    def test_no_subscriber_cli_does_not_block(self):
        port = _free_port()
        endpoint = f"tcp://127.0.0.1:{port}"
        fake = FakeImu(
            [[_sample(i) for i in range(200)]],
            info=_info("fake", 1000.0),
        )
        started = time.monotonic()
        rc, out, err = self._run_cli(
            [
                "--backend", "synthetic", "--odr-hz", "1000", "--rate-hz", "0",
                "--bind", endpoint, "--duration-s", "0.2", "--stats-every", "0",
            ],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        elapsed = time.monotonic() - started
        self.assertEqual(rc, 0, out + err)
        self.assertLess(elapsed, 2.0)
        summary = json.loads(out)
        self.assertEqual(summary["samples_read"], 200)
        self.assertEqual(summary["samples_published"], 200)
        self.assertEqual(summary["samples_filtered"], 0)
        self.assertEqual(summary["samples_dropped"], 0)
        self.assertEqual(summary["send_dropped"], 0)
        self.assertEqual(summary["stride"], 1)
        self.assertTrue(RecordingPublisher.instances[0].closed)

    def test_sigint_and_sigterm_graceful_stop(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(sig=sig.name):
                RecordingPublisher.instances.clear()
                fake = FakeImu(
                    [[_sample(i) for i in range(10)]],
                    info=_info("fake", 1000.0),
                    signal_on_read=sig,
                )
                before = signal.getsignal(sig)
                rc, out, err = self._run_cli(
                    [
                        "--backend", "synthetic", "--odr-hz", "1000",
                        "--rate-hz", "0", "--bind", "tcp://127.0.0.1:*",
                        "--duration-s", "0", "--stats-every", "0",
                    ],
                    fake=fake,
                    publisher_cls=RecordingPublisher,
                )
                self.assertEqual(rc, 0, out + err)
                self.assertTrue(fake.started)
                self.assertTrue(fake.stopped)
                self.assertEqual(len(RecordingPublisher.instances), 1)
                self.assertTrue(RecordingPublisher.instances[0].closed)
                summary = json.loads(out)
                self.assertEqual(summary["stop_reason"], f"signal:{sig.name}")
                self.assertEqual(summary["samples_read"], 10)
                self.assertEqual(summary["samples_published"], 10)
                self.assertEqual(summary["samples_filtered"], 0)
                self.assertEqual(signal.getsignal(sig), before)

    def test_startup_failure_cleans_up(self):
        fake = FakeImu([], start_error=ImuError("boom"))
        rc, out, err = self._run_cli(
            ["--backend", "synthetic", "--bind", "tcp://127.0.0.1:*",
             "--duration-s", "0.1"],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 2)
        self.assertTrue(fake.stopped)
        # The PUB socket is bound before the sensor starts, so it exists and
        # must be closed on startup failure.
        self.assertEqual(len(RecordingPublisher.instances), 1)
        self.assertTrue(RecordingPublisher.instances[0].closed)
        summary = json.loads(out)
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["exit_code"], 2)
        self.assertEqual(summary["stop_reason"], "startup_error")
        self.assertIn("boom", summary["error"])
        self.assertIn("启动失败", err)

    def test_read_error_exits_1_and_cleans_up(self):
        fake = FakeImu([], read_error=ImuError("read boom"))
        rc, out, err = self._run_cli(
            ["--backend", "synthetic", "--bind", "tcp://127.0.0.1:*",
             "--duration-s", "0"],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 1)
        self.assertTrue(fake.stopped)
        self.assertEqual(len(RecordingPublisher.instances), 1)
        self.assertTrue(RecordingPublisher.instances[0].closed)
        summary = json.loads(out)
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["exit_code"], 1)
        self.assertEqual(summary["stop_reason"], "error")
        self.assertIn("read boom", summary["error"])
        self.assertIn("读取失败", err)

    def test_bind_failure_exits_2_and_stops_imu(self):
        fake = FakeImu([])
        rc, out, err = self._run_cli(
            ["--backend", "synthetic", "--bind", "bogus://x",
             "--duration-s", "0.1"],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 2)
        self.assertTrue(fake.stopped)
        self.assertEqual(RecordingPublisher.instances, [])
        summary = json.loads(out)
        self.assertEqual(summary["stop_reason"], "startup_error")
        self.assertIn("ZMQ", summary["error"])
        self.assertIn("ZMQ 绑定失败", err)

    def test_periodic_stats_to_stderr(self):
        fake = FakeImu(
            [[_sample(i) for i in range(5)]],
            info=_info("fake", 1000.0),
        )
        rc, out, err = self._run_cli(
            [
                "--backend", "synthetic", "--odr-hz", "1000", "--rate-hz", "0",
                "--bind", "tcp://127.0.0.1:*", "--duration-s", "0.25",
                "--stats-every", "0.1",
            ],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 0, out + err)
        self.assertIn("[imu_stream] t=", err)
        self.assertIn("read=5", err)
        self.assertNotIn("[imu_stream]", out)
        self.assertEqual(json.loads(out)["samples_read"], 5)

    def test_stats_every_zero_disables_periodic(self):
        fake = FakeImu(
            [[_sample(i) for i in range(5)]],
            info=_info("fake", 1000.0),
        )
        rc, out, err = self._run_cli(
            [
                "--backend", "synthetic", "--odr-hz", "1000", "--rate-hz", "0",
                "--bind", "tcp://127.0.0.1:*", "--duration-s", "0.15",
                "--stats-every", "0",
            ],
            fake=fake,
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("[imu_stream] t=", err)
        self.assertIn("已绑定", err)

    def test_real_synthetic_backend_loopback(self):
        port = _free_port()
        endpoint = f"tcp://127.0.0.1:{port}"
        sub = _Subscriber(endpoint)
        sub.start()
        self.addCleanup(sub.stop)
        rc, out, err = self._run_cli(
            [
                "--backend", "synthetic", "--odr-hz", "1000", "--rate-hz", "200",
                "--bind", endpoint, "--duration-s", "0.5", "--stats-every", "0",
            ],
            publisher_cls=RecordingPublisher,
        )
        self.assertEqual(rc, 0, out + err)
        summary = json.loads(out)
        self.assertEqual(summary["source"], "synthetic")
        self.assertEqual(summary["odr_hz"], 1000.0)
        self.assertEqual(summary["stride"], 5)
        self.assertEqual(summary["rate_hz_actual"], 200.0)
        self.assertGreater(summary["samples_published"], 0)
        self.assertTrue(sub.wait_for(5, timeout=2.0), f"received {len(sub.messages)}")
        seqs = []
        for parts in sub.messages:
            self.assertEqual(len(parts), 1)
            msg = json.loads(parts[0].decode("utf-8"))
            seqs.append(msg["seq"])
            self.assertEqual(msg["v"], 1)
            self.assertEqual(msg["type"], "imu")
            self.assertEqual(msg["source"], "synthetic")
            self.assertEqual(msg["odr_hz"], 1000.0)
            self.assertEqual(msg["seq"] % 5, 0)
            self.assertIsNone(msg["sensor_ts"])
            self.assertAlmostEqual(msg["temp_c"], 25.0)
            self.assertAlmostEqual(msg["accel"][2], 9.80665, places=4)
            self.assertEqual(msg["gyro"], [0.0, 0.0, 0.0])
            self.assertIsInstance(msg["t_ns"], int)
        self.assertEqual(seqs, sorted(seqs))

    def test_subprocess_sigterm_end_to_end(self):
        cmd = [
            sys.executable, "-m", "pi.tools.imu_stream",
            "--backend", "synthetic", "--odr-hz", "1000", "--rate-hz", "200",
            "--bind", "tcp://127.0.0.1:*", "--duration-s", "0", "--stats-every", "0",
        ]
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        sub = None
        stderr_lines = []
        endpoint_holder = {}
        endpoint_event = threading.Event()

        def _read_stderr():
            try:
                for line in proc.stderr:
                    stderr_lines.append(line)
                    match = re.search(r"已绑定\s+([^\s；]+)", line)
                    if match and "endpoint" not in endpoint_holder:
                        endpoint_holder["endpoint"] = match.group(1)
                        endpoint_event.set()
            except Exception:
                pass

        reader = threading.Thread(target=_read_stderr, daemon=True)
        reader.start()
        try:
            self.assertTrue(
                endpoint_event.wait(8.0),
                f"未看到绑定日志；stderr={''.join(stderr_lines)!r}",
            )
            endpoint = endpoint_holder["endpoint"]
            sub = _Subscriber(endpoint)
            sub.start()
            self.assertTrue(
                sub.wait_for(3, timeout=4.0),
                f"未收到消息；stderr={''.join(stderr_lines)!r}",
            )
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=8.0)
            reader.join(timeout=2.0)
            stdout = proc.stdout.read()
            stderr_all = "".join(stderr_lines)
            self.assertEqual(proc.returncode, 0, stdout + stderr_all)
            summary = json.loads(stdout)
            self.assertEqual(summary["stop_reason"], "signal:SIGTERM")
            self.assertEqual(summary["source"], "synthetic")
            self.assertEqual(summary["stride"], 5)
            self.assertEqual(summary["odr_hz"], 1000.0)
            self.assertGreater(summary["samples_published"], 0)
            self.assertIsNone(summary["fifo"])
            for parts in sub.messages[:5]:
                self.assertEqual(len(parts), 1)
                msg = json.loads(parts[0].decode("utf-8"))
                self.assertEqual(msg["source"], "synthetic")
                self.assertEqual(msg["seq"] % 5, 0)
                self.assertIsNone(msg["sensor_ts"])
                self.assertAlmostEqual(msg["accel"][2], 9.80665, places=4)
                self.assertEqual(msg["gyro"], [0.0, 0.0, 0.0])
                self.assertEqual(msg["temp_c"], 25.0)
                self.assertEqual(msg["odr_hz"], 1000.0)
        finally:
            if sub is not None:
                sub.stop()
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5.0)
            reader.join(timeout=2.0)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass


if __name__ == "__main__":
    unittest.main()
