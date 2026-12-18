"""推流 + 时间戳旁路。

本模块发的是"帧 + 元数据"的 ZMQ PUB 通道：
  * 视频帧默认 JPEG（可调质量），也可 raw_bgr8 做无损旁路；
  * 每帧 header 里带 SensorTimestamp 与 pair_id，配对不依赖到达顺序；
  * 另开一个 meta PUB，只发 {pair_id, ts_L, ts_R, skew_ms}，便于 PC 端
    单独监控同步质量，也方便将来换成 rpi-webrtc-streamer 时把时间戳旁路
    接到 WebRTC 数据通道。

raw_bgr8 的带宽约 442 Mbps@640×480@30fps / 590 Mbps@640×640@30fps，
只建议直连千兆时评估；生产环境若要 H.264 硬/软编码 + WebRTC，用 rpi-webrtc-streamer 推视频，
时间戳仍走这里的 meta 通道；ZMQ 的 JPEG 通道作为调试/备用链路。

统计口径（PublishStats）：
  * published / dropped 以"帧"为单位（一对 = 2 帧），meta_dropped 为 meta 消息条数；
  * bytes_sent 是实际发出的视频载荷字节数；TeePublisher 时为各子发布器之和，
    因此 avg_kb = bytes_sent / published 是"每帧平均总字节"（含落盘时偏大）。
"""
from __future__ import annotations

import json
import math
import queue
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Optional

import cv2
import numpy as np

from shared.config import AppConfig, StreamConfig
from shared.messages import FramePacket, make_packet
from shared.recording import PairRecorder
from shared.stats import summarize

from pi.capture.base import CapturedPair


@dataclass
class PublishStats:
    published: int = 0
    dropped: int = 0
    bytes_sent: int = 0
    meta_dropped: int = 0
    # 只保留最近一段窗口；长时间直播不能无限增长。
    encode_ms: deque = field(default_factory=lambda: deque(maxlen=4096))
    send_ms: deque = field(default_factory=lambda: deque(maxlen=4096))
    queue_age_ms: deque = field(default_factory=lambda: deque(maxlen=4096))

    def as_dict(self) -> Dict[str, object]:
        return {
            "published": self.published,
            "dropped": self.dropped,
            "meta_dropped": self.meta_dropped,
            "bytes_sent": self.bytes_sent,
            "avg_kb": round(self.bytes_sent / max(self.published, 1) / 1024.0, 1),
            "encode_ms": summarize(self.encode_ms),
            "send_ms": summarize(self.send_ms),
            "queue_age_ms": summarize(self.queue_age_ms),
        }


def resize_for_stream(img: np.ndarray, width: int, height: int) -> np.ndarray:
    """按 stream.width/height 缩放；0 表示原样。"""
    if width <= 0 or height <= 0:
        return img
    h, w = img.shape[:2]
    if (w, h) == (int(width), int(height)):
        return img
    return cv2.resize(img, (int(width), int(height)), interpolation=cv2.INTER_AREA)


def encode_jpeg(img: np.ndarray, quality: int) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        raise RuntimeError("JPEG 编码失败")
    return buf.tobytes()


def encode_image(img: np.ndarray, encoding: str, jpeg_quality: int = 90) -> bytes:
    """把 BGR 帧编码成线格式载荷。raw_bgr8 不做压缩，只保证连续内存。"""
    enc = str(encoding).lower()
    if enc == "jpeg":
        return encode_jpeg(img, jpeg_quality)
    if enc == "raw_bgr8":
        arr = np.ascontiguousarray(img, dtype=np.uint8)
        if arr.ndim != 3 or arr.shape[2] != 3:
            raise ValueError(f"raw_bgr8 需要 HxWx3 BGR，收到 {arr.shape}")
        return arr.tobytes()
    raise ValueError(f"不支持的 stream.encoding: {encoding!r}")


def _aggregate_stats(publishers) -> PublishStats:
    """把多个子发布器的统计合成一份（published 取最大，其余求和/取首个非空）。"""
    agg = PublishStats()
    for p in publishers:
        s = getattr(p, "stats", None)
        if s is None:
            continue
        agg.published = max(agg.published, s.published)
        agg.dropped += s.dropped
        agg.meta_dropped += getattr(s, "meta_dropped", 0)
        agg.bytes_sent += s.bytes_sent
        if not agg.encode_ms and getattr(s, "encode_ms", None):
            agg.encode_ms = s.encode_ms
        if not agg.send_ms and getattr(s, "send_ms", None):
            agg.send_ms = s.send_ms
        if not agg.queue_age_ms and getattr(s, "queue_age_ms", None):
            agg.queue_age_ms = s.queue_age_ms
    return agg


class NullPublisher:
    def __init__(self) -> None:
        self.stats = PublishStats()

    def publish(self, pair: CapturedPair) -> None:
        self.stats.published += 2  # 一对 = 左右两帧

    def close(self) -> None:
        pass


class ZmqPublisher:
    def __init__(
        self,
        endpoint: str,
        jpeg_quality: int = 90,
        encoding: str = "jpeg",
        hwm: int = 4,
        meta_endpoint: Optional[str] = None,
        width: int = 0,
        height: int = 0,
    ) -> None:
        try:
            import zmq
        except ImportError as exc:
            raise RuntimeError("缺少 pyzmq：pip install pyzmq（或 python3-zmq）") from exc
        self.zmq = zmq
        self.ctx = zmq.Context.instance()
        self.sock = self.ctx.socket(zmq.PUB)
        self.sock.setsockopt(zmq.SNDHWM, int(hwm))
        self.meta_sock = None
        try:
            self.sock.bind(endpoint)
            if meta_endpoint:
                self.meta_sock = self.ctx.socket(zmq.PUB)
                self.meta_sock.setsockopt(zmq.SNDHWM, 1000)
                self.meta_sock.bind(meta_endpoint)
        except Exception:
            # 绑定失败时不要泄漏已创建/已绑定的 socket
            try:
                self.sock.close(0)
            except Exception:
                pass
            if self.meta_sock is not None:
                try:
                    self.meta_sock.close(0)
                except Exception:
                    pass
            raise
        self.endpoint = endpoint
        self.meta_endpoint = meta_endpoint
        self.jpeg_quality = int(jpeg_quality)
        self.width = int(width)
        self.height = int(height)
        self.encoding = str(encoding).lower()
        self.stats = PublishStats()
        self.last_error: Optional[str] = None
        self._wall_offset_ns = time.time_ns() - time.monotonic_ns()

    def publish(self, pair: CapturedPair) -> None:
        encode_ms = 0.0
        send_ms = 0.0
        for side, raw, ts in (
            ("left", pair.left, pair.ts_left_ns),
            ("right", pair.right, pair.ts_right_ns),
        ):
            img = resize_for_stream(raw, self.width, self.height)
            h, w = img.shape[:2]
            t_enc = time.perf_counter()
            payload = encode_image(img, self.encoding, self.jpeg_quality)
            encode_ms += (time.perf_counter() - t_enc) * 1000.0
            packet = make_packet(
                pair_id=pair.pair_id,
                seq=pair.seq,
                side=side,
                sensor_ts_ns=ts,
                width=w,
                height=h,
                encoding=self.encoding,
                payload=payload,
            )
            try:
                t_send = time.perf_counter()
                self.sock.send_multipart(packet.to_parts(), flags=self.zmq.NOBLOCK)
                send_ms += (time.perf_counter() - t_send) * 1000.0
                self.stats.published += 1
                self.stats.bytes_sent += len(payload)
            except self.zmq.Again:
                self.stats.dropped += 1
            except self.zmq.ZMQError as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.stats.dropped += 1

        self.stats.encode_ms.append(encode_ms)
        self.stats.send_ms.append(send_ms)

        if self.meta_sock is not None:
            meta = {
                "pair_id": pair.pair_id,
                "seq": pair.seq,
                "ts_L": pair.ts_left_ns,
                "ts_R": pair.ts_right_ns,
                "skew_ms": pair.ts_diff_ns / 1e6,
                "wall_ns": time.time_ns(),
                "encoding": self.encoding,
                "meta": pair.meta,
                "capture": pair.capture,
            }
            # meta 序列化失败不能拖垮视频主链路：先严格序列化，失败降级 default=str，
            # 再失败则只丢这条 meta 并计数。
            text: Optional[str] = None
            try:
                text = json.dumps(meta, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError):
                try:
                    text = json.dumps(meta, ensure_ascii=False, default=str, allow_nan=True)
                    self.last_error = "meta 含非严格 JSON 值，已降级序列化"
                except (TypeError, ValueError) as exc:
                    self.last_error = f"meta 序列化失败: {type(exc).__name__}: {exc}"
            if text is None:
                self.stats.meta_dropped += 1
            else:
                try:
                    self.meta_sock.send_string(text, flags=self.zmq.NOBLOCK)
                except self.zmq.Again:
                    self.stats.meta_dropped += 1
                except self.zmq.ZMQError as exc:
                    self.last_error = f"{type(exc).__name__}: {exc}"
                    self.stats.meta_dropped += 1

    def close(self) -> None:
        self.sock.close(0)
        if self.meta_sock is not None:
            self.meta_sock.close(0)


class ThreadedPublisher:
    """把编码 + 发送挪到后台线程，采集循环只做一次入队。

    为什么要它：publish() 里 encode_image 与 ZMQ send_multipart 都是同步的，
    raw_bgr8 每对要搬 2 × 900 KiB，采集循环被拖慢后相机缓冲积压，左目拿到的是旧帧，
    实测左右时间戳差从 jpeg 的 0.2 ms 涨到 14.9 ms。解耦后采集节奏由相机决定。

    队列满时丢最旧的待发帧、保留最新的：宁可少发一帧，也不要发过时的帧。
    """

    def __init__(self, inner, queue_size: int = 2, join_timeout: float = 3.0) -> None:
        self.inner = inner
        self.queue_size = max(1, int(queue_size))
        if not math.isfinite(join_timeout) or join_timeout <= 0.0:
            raise ValueError(f"join_timeout 必须是有限正数，收到 {join_timeout!r}")
        self.join_timeout = float(join_timeout)
        self._q: "queue.Queue" = queue.Queue(maxsize=self.queue_size)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="pi-publisher", daemon=True)
        self.stats = PublishStats()
        self.last_error: Optional[str] = None
        self._own_dropped = 0
        self._thread.start()

    # ------------------------------------------------------------------ #
    def _add_own_dropped(self, frames: int) -> None:
        self._own_dropped += frames
        inner = getattr(self.inner, "stats", None)
        inner_dropped = inner.dropped if inner is not None else 0
        self.stats.dropped = self._own_dropped + inner_dropped

    def publish(self, pair: CapturedPair) -> None:
        if self._stop.is_set():
            self._add_own_dropped(2)
            return
        if self._q.full():
            # 丢最旧的，给最新的让位（同步环已经收敛，旧帧只会增加延迟）
            try:
                self._q.get_nowait()
                self._add_own_dropped(2)
            except queue.Empty:  # pragma: no cover - 竞态兜底
                pass
        pair.capture["enqueue_ns"] = time.monotonic_ns()
        try:
            self._q.put_nowait(pair)
        except queue.Full:  # pragma: no cover - 竞态兜底
            self._add_own_dropped(2)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                pair = self._q.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                enq = pair.capture.get("enqueue_ns")
                if enq:
                    self.stats.queue_age_ms.append((time.monotonic_ns() - enq) / 1e6)
                self.inner.publish(pair)
            except Exception as exc:  # noqa: BLE001 - 后台线程必须活着
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._add_own_dropped(2)
            self._sync_stats()

    def _sync_stats(self) -> None:
        inner = getattr(self.inner, "stats", None)
        if inner is not None:
            self.stats.published = inner.published
            self.stats.bytes_sent = inner.bytes_sent
            self.stats.encode_ms = inner.encode_ms
            self.stats.send_ms = inner.send_ms
            self.stats.meta_dropped = getattr(inner, "meta_dropped", 0)
            self.stats.dropped = self._own_dropped + inner.dropped

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=self.join_timeout)
        if self._thread.is_alive():
            # 后台线程仍卡在 publish 里：不能并发操作 inner（ZMQ socket 非线程安全），
            # 记录错误后直接返回；未发完的帧与本进程一起结束。
            self.last_error = (
                f"后台发布线程 {self.join_timeout:.1f}s 内未退出，跳过收尾与 inner.close()"
            )
            print(f"[publisher] {self.last_error}", file=sys.stderr, flush=True)
            return
        # 线程已退出，当前线程可以安全地收尾队列里剩下的帧（最多 queue_size 对）
        while True:
            try:
                pair = self._q.get_nowait()
            except queue.Empty:
                break
            try:
                self.inner.publish(pair)
            except Exception as exc:  # noqa: BLE001 - 关闭阶段的失败不影响退出
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._add_own_dropped(2)
                break
            self._sync_stats()
        self._sync_stats()
        self.inner.close()


class FilePublisher:
    """无损落盘（PNG），用于压缩伪影量化与离线复算。

    on_error="raise"（默认，录制工具用）：写盘失败直接抛错；
    on_error="drop"（build_publisher 推流+落盘用）：记 last_error、丢该对并继续推流。
    """

    def __init__(
        self,
        root: str,
        image_format: str = "png",
        jpeg_quality: int = 95,
        *,
        on_error: str = "raise",
    ) -> None:
        if on_error not in ("raise", "drop"):
            raise ValueError(f"on_error 必须是 raise/drop，收到 {on_error!r}")
        self.on_error = on_error
        self.recorder = PairRecorder(root, image_format=image_format, jpeg_quality=jpeg_quality)
        self.stats = PublishStats()
        self.last_error: Optional[str] = None
        self._error_count = 0

    def publish(self, pair: CapturedPair) -> None:
        try:
            rec = self.recorder.add(
                pair.left, pair.right, pair.ts_left_ns, pair.ts_right_ns, pair.pair_id
            )
            for rel in (rec.left_path, rec.right_path):
                try:
                    self.stats.bytes_sent += (self.recorder.root / rel).stat().st_size
                except OSError:
                    pass
            self.stats.published += 2
        except Exception as exc:  # noqa: BLE001 - 按 on_error 决定抛出或降级
            self.last_error = f"{type(exc).__name__}: {exc}"
            if self.on_error == "raise":
                raise
            self.stats.dropped += 2
            self._error_count += 1
            if self._error_count == 1 or self._error_count % 100 == 0:
                print(
                    f"[publisher] 落盘失败（第 {self._error_count} 次，已丢帧继续推流）: "
                    f"{self.last_error}",
                    file=sys.stderr,
                    flush=True,
                )

    def close(self) -> None:
        self.recorder.close()


class TeePublisher:
    def __init__(self, *publishers) -> None:
        self.publishers = [p for p in publishers if p is not None]
        self.last_error: Optional[str] = None

    @property
    def stats(self) -> PublishStats:
        # 子发布器在后台线程里更新统计；每次取用时合并成一份逻辑统计。
        return _aggregate_stats(self.publishers)

    def publish(self, pair: CapturedPair) -> None:
        for p in self.publishers:
            p.publish(pair)

    def close(self) -> None:
        for p in self.publishers:
            try:
                p.close()
            except Exception as exc:  # noqa: BLE001 - 一个子发布器关闭失败不应阻止其他收尾
                self.last_error = f"{type(exc).__name__}: {exc}"
                print(f"[publisher] 子发布器关闭失败: {self.last_error}", file=sys.stderr, flush=True)


def _derive_meta_endpoint(endpoint: str) -> Optional[str]:
    """tcp://host:port → tcp://host:port+1；非 tcp 或端口非法时返回 None。"""
    if not endpoint.startswith("tcp://"):
        return None
    host, sep, port_text = endpoint[len("tcp://"):].rpartition(":")
    if not sep or not host or not port_text.isdigit():
        return None
    port = int(port_text)
    if not (1 <= port < 65535):
        return None
    return f"tcp://{host}:{port + 1}"


def build_publisher(
    cfg: StreamConfig,
    record_root: Optional[str] = None,
    meta_endpoint: Optional[str] = None,
):
    """按配置构建发布器；record_root 非空时额外无损落盘。

    meta_endpoint 显式给出时优先使用；否则 TCP 视频端点自动取 port+1
    （5555→5556），非 TCP（ipc:// 等）不自动推导 meta 通道。
    """
    pub = None
    transport = (cfg.transport or "none").lower()
    if transport == "zmq":
        meta = meta_endpoint if meta_endpoint is not None else _derive_meta_endpoint(cfg.endpoint)
        if meta is not None and not str(meta).strip():
            raise ValueError("meta_endpoint 不能为空字符串")
        pub = ZmqPublisher(
            cfg.endpoint,
            cfg.jpeg_quality,
            encoding=cfg.encoding,
            meta_endpoint=meta,
            width=cfg.width,
            height=cfg.height,
        )
        if cfg.publish_threaded:
            # 只把网络这一路放到后台；落盘（record_root）仍同步，不丢帧
            pub = ThreadedPublisher(pub, queue_size=cfg.publish_queue)
    elif transport in ("none", ""):
        pub = NullPublisher()
    else:
        raise ValueError(f"未知 stream.transport: {cfg.transport}")

    if record_root:
        return TeePublisher(pub, FilePublisher(record_root, on_error="drop"))
    return pub
