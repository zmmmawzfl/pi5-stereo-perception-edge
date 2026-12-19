"""发布器统计与降级：Null/Tee/File 统计、meta 降级、close 超时、_derive_meta_endpoint。"""
import io
import json
import os
import tempfile
import threading
import time
import unittest
import uuid
from contextlib import redirect_stderr

import numpy as np

from pi.capture.base import CapturedPair
from pi.stream.publisher import (
    FilePublisher,
    NullPublisher,
    PublishStats,
    TeePublisher,
    ThreadedPublisher,
    ZmqPublisher,
    _aggregate_stats,
    _derive_meta_endpoint,
    build_publisher,
    encode_image,
    encode_jpeg,
    resize_for_stream,
)
from shared.config import StreamConfig


def make_pair(seq=1, meta=None, capture=None, width=32, height=24):
    left = np.full((height, width, 3), 80, np.uint8)
    right = np.full((height, width, 3), 120, np.uint8)
    return CapturedPair(
        left=left,
        right=right,
        ts_left_ns=1000 + seq,
        ts_right_ns=2000 + seq,
        seq=seq,
        meta=dict(meta or {}),
        capture=dict(capture or {}),
    )


class _Child:
    def __init__(self, stats=None):
        self.stats = stats
        self.publish_calls = 0
        self.closed = False

    def publish(self, pair):
        self.publish_calls += 1

    def close(self):
        self.closed = True


class _CloseBoom:
    def __init__(self):
        self.stats = PublishStats()
        self.closed = False

    def publish(self, pair):
        pass

    def close(self):
        raise RuntimeError("close boom")


class PublishStatsTest(unittest.TestCase):
    def test_empty_defaults(self):
        d = PublishStats().as_dict()
        self.assertEqual(
            set(d),
            {"published", "dropped", "meta_dropped", "bytes_sent", "avg_kb",
             "encode_ms", "send_ms", "queue_age_ms"},
        )
        self.assertEqual(d["published"], 0)
        self.assertEqual(d["dropped"], 0)
        self.assertEqual(d["meta_dropped"], 0)
        self.assertEqual(d["bytes_sent"], 0)
        self.assertEqual(d["avg_kb"], 0.0)
        for key in ("encode_ms", "send_ms", "queue_age_ms"):
            self.assertEqual(d[key]["n"], 0)

    def test_as_dict_aggregates(self):
        stats = PublishStats(published=4, dropped=1, bytes_sent=8192, meta_dropped=2)
        stats.encode_ms.extend([1.0, 2.0, 3.0])
        stats.send_ms.extend([4.0])
        stats.queue_age_ms.extend([2.0, 4.0])
        d = stats.as_dict()
        self.assertEqual(d["published"], 4)
        self.assertEqual(d["dropped"], 1)
        self.assertEqual(d["meta_dropped"], 2)
        self.assertEqual(d["bytes_sent"], 8192)
        self.assertEqual(d["avg_kb"], 2.0)
        self.assertAlmostEqual(d["encode_ms"]["mean"], 2.0)
        self.assertEqual(d["encode_ms"]["n"], 3)
        self.assertAlmostEqual(d["send_ms"]["mean"], 4.0)
        self.assertAlmostEqual(d["queue_age_ms"]["median"], 3.0)


class NullPublisherTest(unittest.TestCase):
    def test_publish_counts_frames_and_close_is_noop(self):
        pub = NullPublisher()
        pub.publish(make_pair(seq=1))
        pub.publish(make_pair(seq=2))
        self.assertEqual(pub.stats.published, 4)
        self.assertEqual(pub.stats.dropped, 0)
        self.assertEqual(pub.stats.bytes_sent, 0)
        self.assertEqual(pub.stats.meta_dropped, 0)
        self.assertEqual(pub.stats.as_dict()["avg_kb"], 0.0)
        pub.close()


class TeePublisherStatsTest(unittest.TestCase):
    def test_aggregate_max_sum_and_first_non_empty_deques(self):
        s1 = PublishStats(published=2, dropped=1, bytes_sent=100, meta_dropped=2)
        s1.encode_ms.append(5.0)
        s1.send_ms.append(2.0)
        s2 = PublishStats(published=4, dropped=3, bytes_sent=300, meta_dropped=1)
        s2.send_ms.append(4.0)
        s2.queue_age_ms.append(1.5)
        p1, p2 = _Child(s1), _Child(s2)
        tee = TeePublisher(p1, p2)
        self.assertEqual(len(tee.publishers), 2)
        agg = tee.stats
        self.assertEqual(agg.published, 4)
        self.assertEqual(agg.dropped, 4)
        self.assertEqual(agg.meta_dropped, 3)
        self.assertEqual(agg.bytes_sent, 400)
        self.assertEqual(agg.as_dict()["avg_kb"], 0.1)
        self.assertIs(agg.encode_ms, p1.stats.encode_ms)
        self.assertIs(agg.send_ms, p1.stats.send_ms)
        self.assertIs(agg.queue_age_ms, p2.stats.queue_age_ms)
        self.assertEqual(agg.encode_ms[0], 5.0)
        self.assertEqual(agg.queue_age_ms[0], 1.5)

    def test_filters_none_and_publishes_to_all_children(self):
        p1, p2 = _Child(PublishStats()), _Child(PublishStats())
        tee = TeePublisher(None, p1, None, p2)
        self.assertEqual(tee.publishers, [p1, p2])
        tee.publish(make_pair(seq=1))
        self.assertEqual((p1.publish_calls, p2.publish_calls), (1, 1))
        tee.close()
        self.assertTrue(p1.closed and p2.closed)

    def test_aggregate_skips_missing_stats(self):
        no_stats = object()
        none_stats = _Child(None)
        p1 = _Child(PublishStats(published=2, dropped=1, bytes_sent=2048))
        agg = _aggregate_stats([no_stats, none_stats, p1])
        self.assertEqual(agg.published, 2)
        self.assertEqual(agg.dropped, 1)
        self.assertEqual(agg.bytes_sent, 2048)
        self.assertEqual(agg.meta_dropped, 0)

    def test_close_exception_keeps_closing_others(self):
        bad, good = _CloseBoom(), _Child(PublishStats())
        tee = TeePublisher(bad, good)
        buf = io.StringIO()
        with redirect_stderr(buf):
            tee.close()
        self.assertFalse(bad.closed)
        self.assertTrue(good.closed)
        self.assertEqual(tee.last_error, "RuntimeError: close boom")
        self.assertIn("子发布器关闭失败", buf.getvalue())


class FilePublisherTest(unittest.TestCase):
    def test_publish_writes_pair_and_counts_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            pub = FilePublisher(td)
            pair = make_pair(seq=1)
            pub.publish(pair)
            self.assertEqual(pub.stats.published, 2)
            self.assertEqual(pub.stats.dropped, 0)
            self.assertIsNone(pub.last_error)
            left = os.path.join(td, "frames", "000000_left.png")
            right = os.path.join(td, "frames", "000000_right.png")
            self.assertTrue(os.path.isfile(left) and os.path.isfile(right))
            self.assertEqual(
                pub.stats.bytes_sent, os.path.getsize(left) + os.path.getsize(right)
            )
            with self.assertRaises(FileExistsError):
                pub.publish(pair)
            pub.close()

    def test_on_error_drop_records_failure_and_continues(self):
        with tempfile.TemporaryDirectory() as td:
            pub = FilePublisher(td, on_error="drop")
            pair = make_pair(seq=1)
            pub.publish(pair)
            buf = io.StringIO()
            with redirect_stderr(buf):
                pub.publish(pair)
            self.assertTrue(pub.last_error.startswith("FileExistsError:"))
            self.assertEqual(pub.stats.published, 2)
            self.assertEqual(pub.stats.dropped, 2)
            self.assertIn("落盘失败", buf.getvalue())
            pub.close()

    def test_invalid_on_error(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                FilePublisher(td, on_error="ignore")

    def test_tee_with_null_aggregates_file_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            pub = TeePublisher(NullPublisher(), FilePublisher(td, on_error="drop"))
            pair = make_pair(seq=1)
            pub.publish(pair)
            d = pub.stats.as_dict()
            self.assertEqual(d["published"], 2)
            self.assertEqual(d["dropped"], 0)
            self.assertGreater(d["bytes_sent"], 0)
            self.assertEqual(d["avg_kb"], round(d["bytes_sent"] / 2 / 1024.0, 1))
            pub.publish(pair)  # 落盘重复：只丢这一路
            d2 = pub.stats.as_dict()
            # NullPublisher 仍记为已发 2 对；聚合 published 取各子发布器最大值
            self.assertEqual(d2["published"], 4)
            self.assertEqual(d2["dropped"], 2)
            self.assertIsNotNone(pub.publishers[1].last_error)
            pub.close()


class ZmqMetaDegradeTest(unittest.TestCase):
    def _publisher(self):
        tag = uuid.uuid4().hex
        video_ep = f"inproc://test-video-{tag}"
        meta_ep = f"inproc://test-meta-{tag}"
        import zmq
        sub_ctx = zmq.Context.instance()
        video_sub = sub_ctx.socket(zmq.SUB)
        meta_sub = sub_ctx.socket(zmq.SUB)
        video_sub.setsockopt(zmq.SUBSCRIBE, b"")
        meta_sub.setsockopt(zmq.SUBSCRIBE, b"")
        pub = ZmqPublisher(video_ep, jpeg_quality=80, meta_endpoint=meta_ep)
        video_sub.connect(video_ep)
        meta_sub.connect(meta_ep)
        time.sleep(0.2)
        def cleanup():
            pub.close()
            video_sub.close(0)
            meta_sub.close(0)
        return pub, video_sub, meta_sub, cleanup

    def test_normal_meta_matches_video(self):
        pub, video_sub, meta_sub, cleanup = self._publisher()
        try:
            pair = make_pair(seq=3, meta={"k": "v"}, capture={"exposure": 12})
            pub.publish(pair)
            self.assertIsNone(pub.last_error)
            self.assertEqual(pub.stats.meta_dropped, 0)
            self.assertEqual(pub.stats.published, 2)
            self.assertGreater(pub.stats.bytes_sent, 0)
            self.assertEqual(pub.stats.encode_ms[-1] >= 0.0, True)
            self.assertEqual(pub.stats.send_ms[-1] >= 0.0, True)
            msg = meta_sub.recv(flags=0)
            payload = json.loads(msg.decode("utf-8"))
            self.assertEqual(payload["pair_id"], 3)
            self.assertEqual(payload["seq"], 3)
            self.assertEqual(payload["ts_L"], 1003)
            self.assertEqual(payload["ts_R"], 2003)
            self.assertAlmostEqual(payload["skew_ms"], 0.001)
            self.assertEqual(payload["encoding"], "jpeg")
            self.assertEqual(payload["meta"], {"k": "v"})
            self.assertEqual(payload["capture"], {"exposure": 12})
            self.assertIsInstance(payload["wall_ns"], int)
            frames = [video_sub.recv_multipart(flags=0), video_sub.recv_multipart(flags=0)]
            self.assertEqual([len(f) for f in frames], [2, 2])
            self.assertTrue(frames[0][1].startswith(b"\xff\xd8"))
        finally:
            cleanup()

    def test_non_json_meta_degrades_but_still_sends(self):
        pub, video_sub, meta_sub, cleanup = self._publisher()
        try:
            pub.publish(make_pair(seq=1, meta={"bad": object()}))
            self.assertEqual(pub.last_error, "meta 含非严格 JSON 值，已降级序列化")
            self.assertEqual(pub.stats.meta_dropped, 0)
            self.assertEqual(pub.stats.published, 2)
            payload = json.loads(meta_sub.recv(flags=0).decode("utf-8"))
            self.assertIn("object object", payload["meta"]["bad"])

            # NaN 也走 allow_nan=False 失败后的降级路径
            pub.publish(make_pair(seq=2, meta={"nan": float("nan")}))
            self.assertEqual(pub.last_error, "meta 含非严格 JSON 值，已降级序列化")
            self.assertEqual(pub.stats.meta_dropped, 0)
            text = meta_sub.recv(flags=0).decode("utf-8")
            self.assertIn("NaN", text)
            self.assertEqual(pub.stats.published, 4)
        finally:
            cleanup()

    def test_circular_meta_is_dropped_but_video_continues(self):
        pub, video_sub, meta_sub, cleanup = self._publisher()
        try:
            loop = {}
            loop["self"] = loop
            buf = io.StringIO()
            with redirect_stderr(buf):
                pub.publish(make_pair(seq=4, meta=loop))
            self.assertEqual(
                pub.last_error,
                "meta 序列化失败: ValueError: Circular reference detected",
            )
            self.assertEqual(pub.stats.meta_dropped, 1)
            self.assertEqual(pub.stats.published, 2)
            self.assertTrue(video_sub.poll(1000))
            first = video_sub.recv_multipart(flags=0)
            second = video_sub.recv_multipart(flags=0)
            self.assertTrue(first[1].startswith(b"\xff\xd8"))
            self.assertTrue(second[1].startswith(b"\xff\xd8"))
            self.assertFalse(meta_sub.poll(200))
        finally:
            cleanup()


class DeriveMetaEndpointTest(unittest.TestCase):
    def test_tcp_port_plus_one(self):
        self.assertEqual(
            _derive_meta_endpoint("tcp://127.0.0.1:5555"), "tcp://127.0.0.1:5556"
        )
        self.assertEqual(_derive_meta_endpoint("tcp://*:5555"), "tcp://*:5556")
        self.assertEqual(
            _derive_meta_endpoint("tcp://0.0.0.0:5555"), "tcp://0.0.0.0:5556"
        )
        self.assertEqual(
            _derive_meta_endpoint("tcp://[::1]:5555"), "tcp://[::1]:5556"
        )
        self.assertEqual(
            _derive_meta_endpoint("tcp://127.0.0.1:65534"), "tcp://127.0.0.1:65535"
        )

    def test_unportable_endpoints_return_none(self):
        for ep in (
            "tcp://127.0.0.1:65535",
            "tcp://127.0.0.1:0",
            "tcp://host",
            "tcp://:5555",
            "tcp://host:abc",
            "ipc:///tmp/x",
            "inproc://x",
            "",
        ):
            with self.subTest(ep=ep):
                self.assertIsNone(_derive_meta_endpoint(ep))


class BuildPublisherTest(unittest.TestCase):
    def test_none_transport_returns_null(self):
        for threaded in (True, False):
            with self.subTest(threaded=threaded):
                pub = build_publisher(
                    StreamConfig(transport="none", publish_threaded=threaded)
                )
                self.assertIsInstance(pub, NullPublisher)
                pub.close()

    def test_unknown_transport_raises(self):
        cfg = StreamConfig(transport="file")
        with self.assertRaises(ValueError):
            build_publisher(cfg)

    def test_zmq_empty_meta_endpoint_raises(self):
        cfg = StreamConfig(
            transport="zmq", endpoint="tcp://127.0.0.1:0", publish_threaded=False
        )
        for bad in ("", "   "):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    build_publisher(cfg, meta_endpoint=bad)

    def test_zmq_unthreaded_and_explicit_meta(self):
        tag = uuid.uuid4().hex
        cfg = StreamConfig(
            transport="zmq",
            endpoint=f"inproc://build-video-{tag}",
            publish_threaded=False,
        )
        pub = build_publisher(cfg, meta_endpoint=f"inproc://build-meta-{tag}")
        try:
            self.assertIsInstance(pub, ZmqPublisher)
            self.assertEqual(pub.meta_endpoint, f"inproc://build-meta-{tag}")
        finally:
            pub.close()

    def test_zmq_threaded_wraps(self):
        tag = uuid.uuid4().hex
        cfg = StreamConfig(
            transport="zmq",
            endpoint=f"inproc://build-thread-video-{tag}",
            publish_threaded=True,
            publish_queue=3,
        )
        pub = build_publisher(cfg, meta_endpoint=f"inproc://build-thread-meta-{tag}")
        try:
            self.assertIsInstance(pub, ThreadedPublisher)
            self.assertEqual(pub.queue_size, 3)
        finally:
            pub.close()

    def test_record_root_wraps_tee_and_writes_files(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = StreamConfig(transport="none")
            pub = build_publisher(cfg, record_root=td)
            self.assertIsInstance(pub, TeePublisher)
            pub.publish(make_pair(seq=1))
            pub.close()
            self.assertTrue(os.path.isfile(os.path.join(td, "frames", "000000_left.png")))
            self.assertTrue(os.path.isfile(os.path.join(td, "frames", "000000_right.png")))
            self.assertEqual(pub.stats.published, 2)
            self.assertGreater(pub.stats.bytes_sent, 0)


class _BlockingInner:
    def __init__(self):
        self.stats = PublishStats()
        self.started = threading.Event()
        self.gate = threading.Event()
        self.closed = False

    def publish(self, pair):
        self.started.set()
        if not self.gate.wait(5.0):
            raise RuntimeError("gate timeout")
        self.stats.published += 2

    def close(self):
        self.closed = True


class _RecordingInner:
    def __init__(self):
        self.stats = PublishStats()
        self.closed = False
        self.got = []

    def publish(self, pair):
        self.got.append(pair.seq)
        self.stats.published += 2

    def close(self):
        self.closed = True


class ThreadedPublisherCloseTest(unittest.TestCase):
    def test_join_timeout_must_be_positive_finite(self):
        for bad in (0, 0.0, -1, float("nan"), float("inf")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    ThreadedPublisher(NullPublisher(), join_timeout=bad)

    def test_queue_size_clamped_to_one(self):
        inner = NullPublisher()
        tp = ThreadedPublisher(inner, queue_size=0, join_timeout=1.0)
        try:
            self.assertEqual(tp.queue_size, 1)
        finally:
            tp.close()

    def test_close_timeout_skips_inner_close_and_records_error(self):
        inner = _BlockingInner()
        tp = ThreadedPublisher(inner, queue_size=1, join_timeout=0.05)
        tp.publish(make_pair(seq=1))
        self.assertTrue(inner.started.wait(2.0))
        expected = f"后台发布线程 {tp.join_timeout:.1f}s 内未退出，跳过收尾与 inner.close()"
        buf = io.StringIO()
        t0 = time.monotonic()
        with redirect_stderr(buf):
            tp.close()
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 2.0)
        self.assertFalse(inner.closed)
        self.assertEqual(tp.last_error, expected)
        self.assertIn("跳过收尾与 inner.close()", buf.getvalue())
        # 放行后线程退出，再次 close 才能安全收尾 inner
        inner.gate.set()
        tp._thread.join(2.0)
        self.assertFalse(tp._thread.is_alive())
        tp.close()
        self.assertTrue(inner.closed)

    def test_close_flushes_queued_pair_before_inner_close(self):
        inner = _RecordingInner()
        tp = ThreadedPublisher(inner, queue_size=2, join_timeout=2.0)
        tp.publish(make_pair(seq=7))
        tp.close()
        self.assertEqual(inner.got, [7])
        self.assertEqual(tp.stats.published, 2)
        self.assertEqual(tp.stats.dropped, 0)
        self.assertTrue(inner.closed)


class EncodeHelpersTest(unittest.TestCase):
    def test_resize_for_stream(self):
        img = np.zeros((24, 32, 3), np.uint8)
        self.assertIs(resize_for_stream(img, 0, 0), img)
        self.assertIs(resize_for_stream(img, 32, 24), img)
        out = resize_for_stream(img, 16, 12)
        self.assertEqual(out.shape, (12, 16, 3))

    def test_encode_image_and_jpeg(self):
        img = np.full((24, 32, 3), 77, np.uint8)
        raw = encode_image(img, "raw_bgr8")
        self.assertEqual(len(raw), img.size)
        self.assertTrue(encode_jpeg(img, 80).startswith(b"\xff\xd8"))
        for bad_img, enc in ((np.zeros((24, 32), np.uint8), "raw_bgr8"),
                             (img, "h264")):
            with self.subTest(enc=enc):
                with self.assertRaises(ValueError):
                    encode_image(bad_img, enc)


if __name__ == "__main__":
    unittest.main()
