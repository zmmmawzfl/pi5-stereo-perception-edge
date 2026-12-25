"""IMU → ZMQ PUB stream: protocol v1 encoding, rate decimation, publisher.

The Pi side binds a ZMQ ``PUB`` socket and sends one sample per message as a
single-part UTF-8 JSON object (no topic prefix, no multipart)::

    {"v":1,"type":"imu","seq":int,"t_ns":int,"sensor_ts":int|null,
     "accel":[ax,ay,az],"gyro":[gx,gy,gz],"temp_c":float|null,
     "source":"icm45686","odr_hz":float}

``t_ns`` is ``ImuSample.timestamp_ns`` (Pi CLOCK_BOOTTIME ns domain),
``sensor_ts`` is the raw sensor timestamp (or ``None``), ``accel`` is m/s^2,
``gyro`` is rad/s, ``temp_c`` is degrees C, ``source`` is
``imu.info().name`` and ``odr_hz`` is the sensor ODR (not the publish rate).

Rate decimation: ``stride = max(1, round(odr_hz / rate_hz))``; only samples
with ``seq % stride == 0`` are published.  ``rate_hz == 0`` or
``rate_hz >= odr_hz`` publishes every sample (``stride == 1``).  The actual
publish rate is ``odr_hz / stride`` and can differ slightly from the requested
rate (e.g. 3200 Hz / 1000 Hz -> stride 3 -> 1066.67 Hz).

The pure helpers do not import pyzmq; only :class:`ImuStreamPublisher` imports
it lazily, so protocol/decimation code and tests work without pyzmq.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import math
from typing import Any, Iterable, Optional, Sequence

from .base import ImuSample

PROTOCOL_VERSION = 1
MESSAGE_TYPE = "imu"
DEFAULT_BIND = "tcp://0.0.0.0:5561"
DEFAULT_RATE_HZ = 200.0
DEFAULT_SNDHWM = 1000
DEFAULT_LINGER_MS = 0
DEFAULT_STATS_EVERY_S = 5.0
DEFAULT_LOOP_SLEEP_S = 0.005
MIN_RATE_HZ = 1.0
MAX_RATE_HZ = 1000.0
MAX_TIMING_SAMPLES = 50_000
FIFO_STAT_KEYS = (
    "backlog_events",
    "max_backlog_records",
    "overflow_events",
    "header_errors",
    "short_reads",
    "truncated_reads",
    "max_fifo_count",
)


class ImuStreamError(RuntimeError):
    """ZMQ bind/send or stream publisher error."""


def _finite_float(value: Any, name: str) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数值：{value!r}") from exc
    if not math.isfinite(out):
        raise ValueError(f"{name} 必须是有限数值：{value!r}")
    return out


def compute_stride(odr_hz: float, rate_hz: float) -> int:
    """Return the sample decimation stride for ``rate_hz`` at ``odr_hz``.

    ``rate_hz == 0`` or ``rate_hz >= odr_hz`` publishes every sample.
    Otherwise ``stride = max(1, round(odr_hz / rate_hz))`` using Python
    ``round`` (banker's rounding at exact .5).
    """
    odr = _finite_float(odr_hz, "odr_hz")
    rate = _finite_float(rate_hz, "rate_hz")
    if odr <= 0:
        raise ValueError(f"odr_hz 必须为正数：{odr_hz!r}")
    if rate < 0:
        raise ValueError(f"rate_hz 必须 >=0：{rate_hz!r}")
    if rate == 0.0 or rate >= odr:
        return 1
    return max(1, int(round(odr / rate)))


def actual_rate_hz(odr_hz: float, rate_hz: float) -> float:
    """Actual publish rate after decimation: ``odr_hz / stride``."""
    return float(odr_hz) / compute_stride(odr_hz, rate_hz)


def validate_rate_hz(rate_hz: float, odr_hz: Optional[float] = None) -> float:
    """Validate a requested publish rate (CLI ``--rate-hz``).

    Allowed: ``0`` (publish all), ``1..1000``, or any value ``>= odr_hz``
    (publish all; e.g. 3200 for a 3200 Hz sensor).  Values above 1000 that
    are below ``odr_hz`` are rejected so a typo cannot silently decimate.
    """
    rate = _finite_float(rate_hz, "--rate-hz")
    if rate < 0:
        raise ValueError(f"--rate-hz 必须 >=0：{rate_hz!r}")
    if rate == 0.0:
        return 0.0
    if rate < MIN_RATE_HZ:
        raise ValueError(
            f"--rate-hz 必须在 {MIN_RATE_HZ:g}..{MAX_RATE_HZ:g} 内（0 表示全发）：{rate_hz!r}"
        )
    if rate > MAX_RATE_HZ:
        if odr_hz is None or rate < float(odr_hz):
            raise ValueError(
                f"--rate-hz 必须在 {MIN_RATE_HZ:g}..{MAX_RATE_HZ:g} 内，"
                f"或 0/>=odr_hz 表示全发：{rate_hz!r}"
            )
    return rate


def should_publish(seq: int, stride: int) -> bool:
    """True when ``seq`` passes the stride filter (``seq % stride == 0``)."""
    if stride < 1:
        raise ValueError(f"stride 必须 >=1：{stride!r}")
    return int(seq) % int(stride) == 0


def filter_samples(samples: Iterable[ImuSample], stride: int) -> list[ImuSample]:
    """Return the samples whose ``seq`` passes the stride filter."""
    if stride < 1:
        raise ValueError(f"stride 必须 >=1：{stride!r}")
    step = int(stride)
    return [sample for sample in samples if int(sample.seq) % step == 0]


def _triple(values: Sequence[float], name: str) -> list[float]:
    try:
        out = [float(v) for v in values]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是 3 个数值：{values!r}") from exc
    if len(out) != 3 or not all(math.isfinite(v) for v in out):
        raise ValueError(f"{name} 必须是 3 个有限数值：{values!r}")
    return out


def encode_imu_message(
    sample: ImuSample,
    *,
    source: str,
    odr_hz: float,
    seq: Optional[int] = None,
) -> dict[str, Any]:
    """Build the protocol-v1 dict for one sample.

    ``seq`` defaults to ``sample.seq``; pass an explicit value only if a
    caller needs to override the wire sequence number.  Non-finite values,
    wrong-length vectors and invalid metadata raise ``ValueError`` so a bad
    sample never produces invalid JSON.
    """
    if not isinstance(source, str) or not source.strip():
        raise ValueError(f"source 必须是非空字符串：{source!r}")
    odr = _finite_float(odr_hz, "odr_hz")
    if odr <= 0:
        raise ValueError(f"odr_hz 必须为正数：{odr_hz!r}")
    try:
        t_ns = int(sample.timestamp_ns)
        wire_seq = int(sample.seq if seq is None else seq)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"timestamp_ns/seq 必须是整数：{exc}") from exc
    sensor_ts = sample.sensor_timestamp
    if sensor_ts is not None:
        try:
            sensor_ts = int(sensor_ts)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"sensor_timestamp 必须是 int 或 None：{sensor_ts!r}"
            ) from exc
    temp = sample.temperature_c
    if temp is not None:
        temp = _finite_float(temp, "temperature_c")
    return {
        "v": PROTOCOL_VERSION,
        "type": MESSAGE_TYPE,
        "seq": wire_seq,
        "t_ns": t_ns,
        "sensor_ts": sensor_ts,
        "accel": _triple(sample.accel_mps2, "accel"),
        "gyro": _triple(sample.gyro_rad_s, "gyro"),
        "temp_c": temp,
        "source": source,
        "odr_hz": odr,
    }


def encode_imu_json(
    sample: ImuSample,
    *,
    source: str,
    odr_hz: float,
    seq: Optional[int] = None,
) -> bytes:
    """Encode one sample as compact single-part UTF-8 JSON bytes."""
    message = encode_imu_message(sample, source=source, odr_hz=odr_hz, seq=seq)
    return json.dumps(
        message,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def fifo_health(backend: object) -> dict[str, int]:
    """Read optional FIFO health counters from a backend (empty if none)."""
    out: dict[str, int] = {}
    for key in FIFO_STAT_KEYS:
        if hasattr(backend, key):
            try:
                out[key] = int(getattr(backend, key))
            except (TypeError, ValueError):
                continue
    return out


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    rank = max(1, math.ceil(q / 100.0 * len(sorted_values)))
    return float(sorted_values[min(len(sorted_values) - 1, rank - 1)])


def summarize_ms(values: Iterable[float]) -> dict[str, Any]:
    """Nearest-rank summary of millisecond values (rounded to 3 decimals)."""
    data = sorted(float(v) for v in values)
    if not data:
        return {
            "count": 0,
            "min": None,
            "p50": None,
            "p95": None,
            "p99": None,
            "max": None,
        }
    return {
        "count": len(data),
        "min": round(data[0], 3),
        "p50": round(_percentile(data, 50), 3),
        "p95": round(_percentile(data, 95), 3),
        "p99": round(_percentile(data, 99), 3),
        "max": round(data[-1], 3),
    }


@dataclass
class StreamStats:
    """Read/filter counters and loop timing for one stream run."""

    samples_read: int = 0
    samples_published: int = 0
    samples_filtered: int = 0
    batches: int = 0
    empty_reads: int = 0
    loop_intervals_ms: deque[float] = field(
        default_factory=lambda: deque(maxlen=MAX_TIMING_SAMPLES)
    )
    read_durations_ms: deque[float] = field(
        default_factory=lambda: deque(maxlen=MAX_TIMING_SAMPLES)
    )

    @property
    def samples_dropped(self) -> int:
        """All read samples not published (filtered + send/encode errors)."""
        return self.samples_read - self.samples_published

    def record_loop_interval(self, ms: float) -> None:
        self.loop_intervals_ms.append(float(ms))

    def record_read_duration(self, ms: float) -> None:
        self.read_durations_ms.append(float(ms))

    def to_dict(self) -> dict[str, Any]:
        return {
            "samples_read": self.samples_read,
            "samples_published": self.samples_published,
            "samples_filtered": self.samples_filtered,
            "samples_dropped": self.samples_dropped,
            "batches": self.batches,
            "empty_reads": self.empty_reads,
            "loop_interval_ms": summarize_ms(self.loop_intervals_ms),
            "read_ms": summarize_ms(self.read_durations_ms),
        }


class ImuStreamPublisher:
    """ZMQ PUB socket that binds and sends one JSON message per sample.

    ``PUB`` never blocks when there are no subscribers: libzmq silently drops
    messages for unconnected subscribers.  ``send`` uses ``NOBLOCK`` so a full
    HWM is reported as ``send_dropped`` instead of stalling the read loop.
    """

    def __init__(
        self,
        bind: str = DEFAULT_BIND,
        *,
        sndhwm: int = DEFAULT_SNDHWM,
        linger_ms: int = DEFAULT_LINGER_MS,
        context: Any = None,
    ) -> None:
        try:
            import zmq
        except ImportError as exc:
            raise ImuStreamError(
                "缺少 pyzmq：pip install pyzmq（或 python3-zmq）"
            ) from exc
        if not isinstance(bind, str) or not bind.strip():
            raise ImuStreamError(f"ZMQ bind 地址不能为空：{bind!r}")
        self.zmq = zmq
        self.bind = bind
        self.sndhwm = int(sndhwm)
        self.linger_ms = int(linger_ms)
        self._owns_context = context is None
        try:
            self.ctx = context if context is not None else zmq.Context()
        except Exception as exc:
            raise ImuStreamError(f"创建 ZMQ Context 失败：{exc}") from exc
        self.sock = None
        self.endpoint = bind
        self.sent = 0
        self.send_dropped = 0
        self.send_errors = 0
        self.encode_errors = 0
        self.bytes_sent = 0
        self.last_error: Optional[str] = None
        self._closed = False
        sock = None
        try:
            sock = self.ctx.socket(zmq.PUB)
            sock.setsockopt(zmq.SNDHWM, self.sndhwm)
            sock.setsockopt(zmq.LINGER, self.linger_ms)
            sock.bind(bind)
            self.sock = sock
            raw_endpoint = sock.getsockopt(zmq.LAST_ENDPOINT)
            if isinstance(raw_endpoint, bytes):
                self.endpoint = raw_endpoint.decode("utf-8", "replace")
            else:
                self.endpoint = str(raw_endpoint)
        except Exception as exc:
            if sock is not None:
                try:
                    sock.close(linger=0)
                except Exception:
                    pass
            if self._owns_context:
                try:
                    self.ctx.term()
                except Exception:
                    pass
            raise ImuStreamError(f"ZMQ PUB 绑定失败 {bind!r}：{exc}") from exc

    def publish(
        self,
        sample: ImuSample,
        *,
        source: str,
        odr_hz: float,
        seq: Optional[int] = None,
    ) -> bool:
        """Encode and send one sample; return True if handed to ZMQ.

        Encode errors are counted (``encode_errors``) and skipped.  A full HWM
        (``zmq.Again``) is counted in ``send_dropped``.  Other ZMQ errors are
        counted in ``send_errors`` and raised as :class:`ImuStreamError`
        because the socket is no longer usable.
        """
        if self._closed or self.sock is None:
            raise ImuStreamError("publisher 已关闭")
        try:
            payload = encode_imu_json(sample, source=source, odr_hz=odr_hz, seq=seq)
        except (TypeError, ValueError, OverflowError) as exc:
            self.encode_errors += 1
            self.last_error = f"encode: {type(exc).__name__}: {exc}"
            return False
        return self.publish_payload(payload)

    def publish_payload(self, payload: bytes) -> bool:
        """Send an already-encoded single-part payload."""
        if self._closed or self.sock is None:
            raise ImuStreamError("publisher 已关闭")
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            raise TypeError(f"payload 必须是 bytes：{type(payload).__name__}")
        try:
            self.sock.send(payload, flags=self.zmq.NOBLOCK)
        except self.zmq.Again:
            self.send_dropped += 1
            return False
        except self.zmq.ZMQError as exc:
            self.send_errors += 1
            self.last_error = f"send: {type(exc).__name__}: {exc}"
            raise ImuStreamError(f"ZMQ 发送失败：{exc}") from exc
        self.sent += 1
        self.bytes_sent += len(payload)
        return True

    def stats_dict(self) -> dict[str, Any]:
        return {
            "sent": self.sent,
            "send_dropped": self.send_dropped,
            "send_errors": self.send_errors,
            "encode_errors": self.encode_errors,
            "bytes_sent": self.bytes_sent,
            "last_error": self.last_error,
        }

    def close(self) -> None:
        """Close the socket (linger=0) and terminate an owned context."""
        if self._closed:
            return
        self._closed = True
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.close(linger=self.linger_ms)
            except Exception:
                pass
        if self._owns_context:
            try:
                self.ctx.term()
            except Exception:
                pass

    def __enter__(self) -> "ImuStreamPublisher":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


__all__ = [
    "DEFAULT_BIND",
    "DEFAULT_LINGER_MS",
    "DEFAULT_LOOP_SLEEP_S",
    "DEFAULT_RATE_HZ",
    "DEFAULT_SNDHWM",
    "DEFAULT_STATS_EVERY_S",
    "FIFO_STAT_KEYS",
    "ImuStreamError",
    "ImuStreamPublisher",
    "MAX_RATE_HZ",
    "MIN_RATE_HZ",
    "PROTOCOL_VERSION",
    "StreamStats",
    "actual_rate_hz",
    "compute_stride",
    "encode_imu_json",
    "encode_imu_message",
    "fifo_health",
    "filter_samples",
    "should_publish",
    "summarize_ms",
    "validate_rate_hz",
]
