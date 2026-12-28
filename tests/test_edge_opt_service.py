"""Regression tests for Edge-opt service capture-stats micro-optimization.

PiService.run() used to call ``self.stats["capture"].setdefault(key, self._diag())``
for every capture field of every pair, which constructs (and immediately discards)
a fresh deque for already-known keys. The optimized version creates each series
once. Observable report values/keys/order and deque bounds must stay identical.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np

from pi.capture.base import CapturedPair
from pi.service import PiService
from shared.config import load_config


class _Stats:
    def as_dict(self):
        return {}


class _Publisher:
    def __init__(self):
        self.stats = _Stats()
        self.pairs = []

    def publish(self, pair):
        self.pairs.append(pair)

    def close(self):
        pass


class _ScriptBackend:
    width, height, fps = 640, 480, 30

    def __init__(self, pairs):
        self._pairs = list(pairs)
        self.started = self.closed = False

    def start(self):
        self.started = True

    def close(self):
        self.closed = True

    def set_slave_frame_duration(self, period_us):
        pass

    def read(self, strict=True):
        return self._pairs.pop(0) if self._pairs else None


def _pair(idx, capture, meta=None):
    img = np.zeros((2, 2, 3), np.uint8)
    return CapturedPair(
        left=img, right=img,
        ts_left_ns=1_000_000_000 + idx * 33_333_333,
        ts_right_ns=1_000_000_000 + idx * 33_333_333 + 100_000,
        seq=idx,
        capture=capture,
        meta=meta or {},
    )


class ServiceCaptureStatsOptTest(unittest.TestCase):
    def _run(self, pairs, sync=False):
        cfg = load_config(None, {"sync.enabled": sync, "camera.fps": 30})
        backend = _ScriptBackend(pairs)
        publisher = _Publisher()
        with patch("pi.service.build_backend", return_value=backend), \
                patch("pi.service.build_publisher", return_value=publisher):
            svc = PiService(cfg)
            created = []
            orig_diag = svc._diag
            def counting_diag():
                dq = orig_diag()
                created.append(dq)
                return dq
            svc._diag = counting_diag
            report = svc.run(max_frames=len(pairs))
        return svc, report, publisher, created

    def test_capture_deque_created_once_per_key(self):
        capture = {
            "left_request_ms": 1.0,
            "right_request_ms": 2.0,
            "left_copy_ms": 0.5,
            "right_copy_ms": 0.6,
            "left_queue_ms": 0.1,
            "right_queue_ms": 0.2,
            "left_sensor_age_ms": 10.0,
            "right_sensor_age_ms": 10.5,
            "enqueue_ns": 123_456_789,
        }
        pairs = [_pair(i, dict(capture)) for i in range(5)]
        _svc, report, publisher, created = self._run(pairs)
        self.assertEqual(len(publisher.pairs), 5)
        # 8 numeric keys x 5 pairs, but only 8 deques created total (one per key).
        self.assertEqual(len(created), 8)
        self.assertEqual(len(report["capture"]), 8)
        self.assertNotIn("enqueue_ns", report["capture"])
        self.assertEqual(report["capture"]["left_request_ms"]["n"], 5)
        self.assertEqual(report["capture"]["left_request_ms"]["median"], 1.0)
        self.assertEqual(report["capture"]["right_sensor_age_ms"]["median"], 10.5)
        # Standard series are still created in __init__ and reported.
        for key in ("skew_ms", "period_us"):
            self.assertIn(key, report)

    def test_same_deque_reused_across_pairs_and_keys(self):
        pairs = [
            _pair(0, {"left_request_ms": 1.0, "late_key_ms": 3.0}),
            _pair(1, {"left_request_ms": 2.0, "late_key_ms": 4.0}),
            _pair(2, {"left_request_ms": 3.0, "late_key_ms": 5.0}),
        ]
        svc, report, _pub, created = self._run(pairs)
        # 2 unique keys -> 2 deques even though 3 pairs pass both keys.
        self.assertEqual(len(created), 2)
        self.assertEqual(report["capture"]["left_request_ms"]["n"], 3)
        self.assertEqual(report["capture"]["left_request_ms"]["median"], 2.0)
        self.assertEqual(report["capture"]["late_key_ms"]["median"], 4.0)
        for dq in svc.stats["capture"].values():
            self.assertEqual(dq.maxlen, 4096)
            self.assertIsInstance(dq, type(created[0]))
        # The reported deques are the exact objects created for each key.
        self.assertIs(svc.stats["capture"]["left_request_ms"], created[0])
        self.assertIs(svc.stats["capture"]["late_key_ms"], created[1])

    def test_non_numeric_values_and_bool_semantics_preserved(self):
        capture = {
            "left_request_ms": 1.0,
            "weird": "not-a-number",
            "none_value": None,
            "bool_value": True,
            "enqueue_ns": 99,
        }
        _svc, report, _pub, created = self._run([_pair(0, capture)])
        self.assertEqual(set(report["capture"]), {"left_request_ms", "bool_value"})
        self.assertEqual(len(created), 2)
        self.assertEqual(report["capture"]["bool_value"]["median"], 1.0)

    def test_metadata_and_sync_series_unaffected(self):
        meta = {
            "left": {"ExposureTime": 33000, "AnalogueGain": 2.0, "Lux": 12.5,
                     "FrameDuration": 33333},
            "right": {"ExposureTime": 31000, "AnalogueGain": 2.0, "Lux": 11.5,
                      "FrameDuration": 33333},
        }
        pairs = [_pair(i, {"left_request_ms": float(i + 1)}, meta=meta) for i in range(3)]
        _svc, report, _pub, _created = self._run(pairs)
        self.assertEqual(report["metadata"]["exposure_us"]["n"], 6)
        self.assertEqual(report["metadata"]["exposure_us"]["median"], 32000.0)
        self.assertEqual(report["metadata"]["lux"]["median"], 12.0)
        self.assertEqual(report["pairs"], 3)
        self.assertEqual(report["frames"], 6)
        self.assertEqual(report["skew_ms"]["n"], 3)


if __name__ == "__main__":
    unittest.main()
