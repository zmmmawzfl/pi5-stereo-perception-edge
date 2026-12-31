"""Minimal ICM-45686 SPI transport and FIFO reader.

This is the hardware-facing layer, not a full VIO/calibration driver.  It
uses the 16-bit FIFO record format (header + accel + gyro + temperature +
timestamp), enables the per-packet hardware timestamp field, and returns SI
samples whose ``timestamp_ns`` are reconstructed from those raw timestamps.

The register sequence was validated on the Pi 5 + ICM-45686 module on
2026-12-25: WHO_AM_I=0xE9, FIFO headers 0x68, FIFO timestamp increments at
3200 Hz with 16 us resolution.  Axes/signs and bias still need a dedicated
static/mounting calibration before VIO or control use.
"""
from __future__ import annotations

import math
import struct
import time
import warnings
from dataclasses import dataclass
from typing import Callable, List, Optional, Protocol, Sequence

from .base import ImuError, ImuInfo, ImuSample, host_clock_ns


REG_WHO_AM_I = 0x72
WHO_AM_I_ICM45686 = 0xE9
REG_PWR_MGMT0 = 0x10
REG_ACCEL_CONFIG0 = 0x1B
REG_GYRO_CONFIG0 = 0x1C
REG_FIFO_CONFIG0 = 0x1D
REG_FIFO_CONFIG2 = 0x20
REG_FIFO_CONFIG3 = 0x21
REG_FIFO_CONFIG4 = 0x22
REG_TMST_WOM_CONFIG = 0x23
REG_FIFO_COUNTH = 0x12
REG_FIFO_DATA = 0x14
REG_INTF_CONFIG0 = 0x2C
REG_MISC2 = 0x7F
REG_IREG_ADDRH = 0x7C
REG_IREG_DATA = 0x7E
# IPREG TOP1 0xA258 bit0 is the hardware timestamp enable. It lives in the
# indirect (IPREG) space; the directly addressed SMC_CONTROL_0 (0x58) bit0 is
# NOT equivalent (writing 0x58=0x05 alone left every FIFO timestamp at 0).
# The bit is cleared by a power cycle, so it must be restored on every start.
IPREG_TOP1_TMST_EN_ADDR = 0xA258
IPREG_TOP1_TMST_EN = 0x01
# IPREG_SYS1_REG_172 (0xA400 + 0xAC) GYRO_UI_LPFBW_SEL bits 2:0 and
# IPREG_SYS2_REG_131 (0xA500 + 0x83) ACCEL_UI_LPFBW_SEL bits 2:0.
# 000 bypass, 001 ODR/4, 010 ODR/8, 011 ODR/16, 100 ODR/32, 101 ODR/64,
# 110 ODR/128.  The lower three bits are replaced; bit7 (gyro HPF bypass) and
# other reserved bits are preserved.  At 3200 Hz ODR, ODR/32 = 100 Hz.
IPREG_SYS1_GYRO_UI_LPF_ADDR = 0xA4AC
IPREG_SYS2_ACCEL_UI_LPF_ADDR = 0xA583
UI_LPF_SEL_MASK = 0x07
UI_LPF_CODES = {
    "bypass": 0x00,
    "odr/4": 0x01,
    "odr/8": 0x02,
    "odr/16": 0x03,
    "odr/32": 0x04,
    "odr/64": 0x05,
    "odr/128": 0x06,
}

FIFO_RECORD_SIZE = 16
FIFO_HEADER = 0x68  # accel + gyro + temperature + timestamp field
# FIFO_CONFIG4 (0x22) bit1 FIFO_TMST_FSYNC_EN: 0 keeps the timestamp field
# 0x0000; 1 inserts the per-packet hardware timestamp/FSYNC data.
FIFO_CONFIG4_TMST_FSYNC_EN = 0x02
# TMST_WOM_CONFIG (0x23) bit5 TMST_RESOL: 0 = 1 us/tick, 1 = 16 us/tick.
# 16 us gives a 1.048 s 16-bit wrap (vs 65.5 ms), enough to decode a drained
# FIFO batch unambiguously even with a 128-record backlog.
TMST_WOM_CONFIG_RESOL_16US = 0x20
FIFO_TIMESTAMP_RESOLUTION_NS = 16_000
INTF_CONFIG0_VALUE = 0x40  # FIFO count in records, sensor data little-endian
# 2 KB FIFO at 16 B/record; config allows at most 128 records per batch.
FIFO_CAPACITY_RECORDS = 128
_MAX_RECORDS_PER_READ = 512
_MAX_BATCHES_PER_READ = 512


class RegisterTransport(Protocol):
    def read_regs(self, reg: int, length: int) -> bytes: ...

    def write_reg(self, reg: int, value: int) -> None: ...

    def read_bank(self, address: int) -> int: ...

    def write_bank(self, address: int, value: int) -> None: ...

    def close(self) -> None: ...


class SpiTransport:
    """spidev wrapper; SPI mode 0, MSB first, /dev/spidevB.C."""

    def __init__(self, bus: int = 0, cs: int = 0, speed_hz: int = 4_000_000,
                 mode: int = 0) -> None:
        try:
            import spidev  # type: ignore
        except ImportError as exc:
            raise ImuError(
                "需要 spidev（pip install spidev，且启用 SPI：sudo raspi-config）"
            ) from exc
        self._spi = spidev.SpiDev()
        opened = False
        try:
            self._spi.open(int(bus), int(cs))
            opened = True
            self._spi.max_speed_hz = int(speed_hz)
            self._spi.mode = int(mode)
            self._spi.bits_per_word = 8
        except BaseException:
            if opened:
                try:
                    self._spi.close()
                except Exception:
                    pass
            raise
        self._closed = False

    def _xfer(self, data: Sequence[int]) -> List[int]:
        return self._spi.xfer2(list(data))

    def read_regs(self, reg: int, length: int) -> bytes:
        n = int(length)
        if n < 0:
            raise ImuError(f"SPI 读取长度非法：{length}")
        tx = [int(reg) | 0x80] + [0] * n
        rx = self._xfer(tx)
        if len(rx) != len(tx):
            raise ImuError(
                f"SPI 短读：寄存器 0x{int(reg):02X} 期望 {len(tx)} 字节，收到 {len(rx)}"
            )
        return bytes(rx[1:])

    def write_reg(self, reg: int, value: int) -> None:
        self._xfer([int(reg) & 0x7F, int(value) & 0xFF])

    def _wait_ireg(self) -> None:
        for _ in range(10):
            if self.read_regs(REG_MISC2, 1)[0] & 0x01:
                return
            time.sleep(0.0001)
        raise ImuError("ICM-45686 IREG 未就绪")

    def read_bank(self, address: int) -> int:
        self._xfer([REG_IREG_ADDRH, (int(address) >> 8) & 0xFF, int(address) & 0xFF])
        self._wait_ireg()
        data = self.read_regs(REG_IREG_DATA, 1)
        if not data:
            raise ImuError("SPI 短读：IREG 数据为空")
        return data[0]

    def write_bank(self, address: int, value: int) -> None:
        self._xfer([
            REG_IREG_ADDRH,
            (int(address) >> 8) & 0xFF,
            int(address) & 0xFF,
            int(value) & 0xFF,
        ])
        self._wait_ireg()

    def close(self) -> None:
        if getattr(self, "_closed", False):
            return
        self._closed = True
        self._spi.close()


@dataclass(frozen=True)
class Icm45686Config:
    odr_hz: int = 3200
    accel_range_g: int = 32
    gyro_range_dps: int = 4000
    max_fifo_records: int = 64
    # UI low-pass filter bandwidth; default ODR/32 = 100 Hz at 3200 Hz ODR.
    # This cuts static gyro/accel noise by ~60% vs bypass while leaving the
    # 200 Hz stream rate and timestamps unchanged (first-order group delay
    # ~1.6 ms at 100 Hz).  Set both to "bypass" for raw sensor noise.
    gyro_ui_lpf: str = "odr/32"
    accel_ui_lpf: str = "odr/32"

    def __post_init__(self) -> None:
        object.__setattr__(self, "gyro_ui_lpf", str(self.gyro_ui_lpf).strip().lower())
        object.__setattr__(self, "accel_ui_lpf", str(self.accel_ui_lpf).strip().lower())
        if int(self.odr_hz) not in (3200, 6400):
            raise ValueError("ICM-45686 当前只支持 3200/6400 Hz FIFO ODR")
        if int(self.accel_range_g) != 32:
            raise ValueError("当前配置只支持 ±32 g")
        if int(self.gyro_range_dps) != 4000:
            raise ValueError("当前配置只支持 ±4000 dps")
        if not 1 <= int(self.max_fifo_records) <= 128:
            raise ValueError("max_fifo_records 必须在 1..128 内（2 KB FIFO / 16 B）")
        if self.gyro_ui_lpf not in UI_LPF_CODES:
            raise ValueError(
                f"gyro_ui_lpf={self.gyro_ui_lpf!r} 不支持；可选 {sorted(UI_LPF_CODES)}"
            )
        if self.accel_ui_lpf not in UI_LPF_CODES:
            raise ValueError(
                f"accel_ui_lpf={self.accel_ui_lpf!r} 不支持；可选 {sorted(UI_LPF_CODES)}"
            )

    @property
    def odr_code(self) -> int:
        return 0x04 if self.odr_hz == 3200 else 0x03

    @property
    def accel_scale_mps2(self) -> float:
        return 9.80665 * float(self.accel_range_g) / 32768.0

    @property
    def gyro_scale_rad_s(self) -> float:
        return math.radians(float(self.gyro_range_dps) / 32768.0)


class Icm45686:
    """ICM-45686 over a register transport (normally :class:`SpiTransport`)."""

    def __init__(self, transport: RegisterTransport, config: Optional[Icm45686Config] = None,
                 clock_ns: Callable[[], int] = host_clock_ns) -> None:
        self.transport = transport
        self.config = config or Icm45686Config()
        self._clock_ns = clock_ns
        self._seq = 0
        self._who_am_i: Optional[int] = None
        self._started = False
        self._closed = False
        # FIFO 健康计数：供诊断/探针读取，不改变样本语义。
        self.backlog_events = 0
        self.max_backlog_records = 0
        self.overflow_events = 0
        self.header_errors = 0
        self.short_reads = 0
        self.truncated_reads = 0
        self.max_fifo_count = 0
        # Number of batches whose raw timestamps were unusable (e.g. all zero
        # when timestamp insertion is off); those fall back to ODR anchoring.
        self.timestamp_fallback_batches = 0

    @classmethod
    def open_spi(cls, bus: int = 0, cs: int = 0, speed_hz: int = 4_000_000,
                 config: Optional[Icm45686Config] = None) -> "Icm45686":
        return cls(SpiTransport(bus, cs, speed_hz), config)

    def start(self) -> None:
        if self._started:
            return
        if self._closed:
            raise ImuError("ICM-45686 已关闭，不能复用同一对象；请重新创建")
        try:
            who = self.transport.read_regs(REG_WHO_AM_I, 1)[0]
            self._who_am_i = int(who)
            if who != WHO_AM_I_ICM45686:
                raise ImuError(
                    f"ICM-45686 WHO_AM_I=0x{who:02X}，期望 0x{WHO_AM_I_ICM45686:02X}"
                )
            self._configure()
        except BaseException:
            self._started = False
            self._closed = True
            try:
                self.transport.close()
            except Exception:
                pass
            raise
        self._seq = 0
        self._started = True

    def _configure(self) -> None:
        t = self.transport
        # Stop FIFO before changing ODR/range.
        t.write_reg(REG_FIFO_CONFIG3, 0x00)
        t.write_reg(REG_FIFO_CONFIG0, 0x00)
        # Re-enable the IPREG TOP1 hardware timestamp counter. This bit is
        # reset by power loss; without it the 16-byte records still carry
        # header 0x68 but their timestamp bytes stay 0x0000.
        t.write_bank(
            IPREG_TOP1_TMST_EN_ADDR,
            t.read_bank(IPREG_TOP1_TMST_EN_ADDR) | IPREG_TOP1_TMST_EN,
        )
        # Program gyro/accel UI low-pass filters while the sensors are still
        # off; keep bit7 (gyro HPF bypass) and other upper bits untouched.
        t.write_bank(
            IPREG_SYS1_GYRO_UI_LPF_ADDR,
            (t.read_bank(IPREG_SYS1_GYRO_UI_LPF_ADDR) & ~UI_LPF_SEL_MASK)
            | UI_LPF_CODES[self.config.gyro_ui_lpf],
        )
        t.write_bank(
            IPREG_SYS2_ACCEL_UI_LPF_ADDR,
            (t.read_bank(IPREG_SYS2_ACCEL_UI_LPF_ADDR) & ~UI_LPF_SEL_MASK)
            | UI_LPF_CODES[self.config.accel_ui_lpf],
        )
        # ±4000 dps / ±32 g, selected FIFO ODR.
        t.write_reg(REG_GYRO_CONFIG0, self.config.odr_code)
        t.write_reg(REG_ACCEL_CONFIG0, self.config.odr_code)
        # Accel + gyro low-noise mode.
        t.write_reg(REG_PWR_MGMT0, 0x0F)
        # Make the parser assumptions explicit: 16-byte records, little-endian
        # sensor fields, FIFO count in records (not bytes).
        t.write_reg(REG_INTF_CONFIG0, INTF_CONFIG0_VALUE)
        # Enable per-packet timestamp/FSYNC insertion and 16 us resolution.
        # Without FIFO_CONFIG4.TMST_FSYNC_EN the timestamp bytes in each
        # 16-byte record stay 0x0000 (observed on hardware before this fix).
        t.write_reg(
            REG_FIFO_CONFIG4,
            t.read_regs(REG_FIFO_CONFIG4, 1)[0] | FIFO_CONFIG4_TMST_FSYNC_EN,
        )
        t.write_reg(
            REG_TMST_WOM_CONFIG,
            t.read_regs(REG_TMST_WOM_CONFIG, 1)[0] | TMST_WOM_CONFIG_RESOL_16US,
        )
        # Accel + gyro + FIFO interface; 2 KB FIFO, stop on full.
        t.write_reg(REG_FIFO_CONFIG3, 0x07)
        t.write_reg(REG_FIFO_CONFIG0, 0x87)
        # Flush partial data.
        t.write_reg(REG_FIFO_CONFIG2, 0x80)
        t.write_reg(REG_FIFO_CONFIG2, 0x00)

    def info(self) -> ImuInfo:
        return ImuInfo(
            name="icm45686",
            who_am_i=self._who_am_i,
            odr_hz=float(self.config.odr_hz),
            accel_range_g=float(self.config.accel_range_g),
            gyro_range_dps=float(self.config.gyro_range_dps),
            timestamp_source=(
                "ICM-45686 FIFO timestamp (16 us) anchored to host CLOCK_BOOTTIME"
            ),
        )

    def read(self) -> List[ImuSample]:
        """排空当前 FIFO 中所有可用记录并返回样本。

        单次 ``read()`` 会按 ``max_fifo_records`` 分批循环读取，直到 FIFO
        计数为 0（或达到安全上限），因此积压不会被留到下一次调用。所有
        返回样本共用同一次读完后采样的 ``now``，按 ODR 周期从后向前锚定，
        避免积压分批时后一批旧样本被重新标成“现在”。

        读前计数 >= 2 KB FIFO 容量（128 条）时视为可能已溢出丢样并发出
        ``RuntimeWarning``；计数超过单批上限时累计 backlog 统计。
        """
        batches: List[bytes] = []
        total = 0
        first_count: Optional[int] = None
        max_count = 0
        remaining = 0
        while True:
            count = self._read_fifo_count()
            if count == 0:
                break
            if first_count is None:
                first_count = count
            max_count = max(max_count, count)
            if total >= _MAX_RECORDS_PER_READ or len(batches) >= _MAX_BATCHES_PER_READ:
                remaining = count
                break
            n = min(
                count,
                self.config.max_fifo_records,
                _MAX_RECORDS_PER_READ - total,
            )
            if n <= 0:
                remaining = count
                break
            data = self.transport.read_regs(REG_FIFO_DATA, n * FIFO_RECORD_SIZE)
            if data is None or len(data) < n * FIFO_RECORD_SIZE:
                self.short_reads += 1
                self._flush_fifo()
                got = 0 if data is None else len(data)
                raise ImuError(f"FIFO 数据不足：要 {n * FIFO_RECORD_SIZE} 字节，收到 {got}")
            batches.append(bytes(data[: n * FIFO_RECORD_SIZE]))
            total += n
        if first_count is None:
            return []
        self.max_fifo_count = max(self.max_fifo_count, max_count)
        if first_count >= FIFO_CAPACITY_RECORDS:
            self.overflow_events += 1
            warnings.warn(
                f"ICM-45686 FIFO 读前已有 {first_count} 条（容量 {FIFO_CAPACITY_RECORDS} 条/2KB），"
                f"可能已溢出丢样；本次已排空 {total} 条",
                RuntimeWarning,
                stacklevel=2,
            )
        if first_count > self.config.max_fifo_records:
            self.backlog_events += 1
            self.max_backlog_records = max(
                self.max_backlog_records,
                first_count - self.config.max_fifo_records,
            )
        if remaining:
            self.truncated_reads += 1
            warnings.warn(
                f"ICM-45686 FIFO 积压超过单次排空上限（本次 {total} 条，仍有约 {remaining} 条未读）",
                RuntimeWarning,
                stacklevel=2,
            )
        return self._parse(b"".join(batches), total)

    def _read_fifo_count_once(self) -> int:
        raw = self.transport.read_regs(REG_FIFO_COUNTH, 2)
        if raw is None or len(raw) < 2:
            self.short_reads += 1
            self._flush_fifo()
            got = 0 if raw is None else len(raw)
            raise ImuError(f"FIFO 计数读取不足：期望 2 字节，收到 {got}")
        return int.from_bytes(bytes(raw[:2]), "little")

    def _read_fifo_count(self) -> int:
        # AN-000364 2.2：FIFO_COUNT 的第一次读可能陈旧，连续读两次并取第二次。
        self._read_fifo_count_once()
        return self._read_fifo_count_once()

    def _flush_fifo(self) -> None:
        try:
            self.transport.write_reg(REG_FIFO_CONFIG2, 0x80)
            self.transport.write_reg(REG_FIFO_CONFIG2, 0x00)
        except Exception:
            pass

    def _parse(self, data: bytes, n: int) -> List[ImuSample]:
        if len(data) < n * FIFO_RECORD_SIZE:
            self.short_reads += 1
            raise ImuError(
                f"FIFO 数据不足：要 {n * FIFO_RECORD_SIZE} 字节，收到 {len(data)}"
            )
        now = self._clock_ns()
        period_ns = int(round(1_000_000_000.0 / self.config.odr_hz))
        # 性能：逐条切片 + 两次 unpack_from + 每条重复取 scale property 是
        # 3200 Hz FIFO 解析的主要 Python 开销。改为对整批 iter_unpack 一次
        # 解完（格式与逐字段 unpack 等价），scale 每批只取一次。输出样本/
        # 计数器/时间戳语义与旧实现逐字段一致（tests/test_edge_opt_imu_parse.py）。
        accel_scale = self.config.accel_scale_mps2
        gyro_scale = self.config.gyro_scale_rad_s
        raw_timestamps: List[int] = []
        rows = []
        append_row = rows.append
        append_ts = raw_timestamps.append
        # n<=0 时旧实现什么都不解析；不要用负切片（会从尾部取数据）。
        view = memoryview(data)[: n * FIFO_RECORD_SIZE] if n > 0 else b""
        for header, ax, ay, az, gx, gy, gz, temp_raw, raw_ts in struct.iter_unpack(
            "<B6hbH", view
        ):
            if (header & 0xFC) != FIFO_HEADER:
                self.header_errors += 1
                self._flush_fifo()
                raise ImuError(
                    f"ICM-45686 FIFO header 0x{header:02X}，期望 0x{FIFO_HEADER:02X}"
                )
            append_row((ax, ay, az, gx, gy, gz, temp_raw))
            append_ts(raw_ts)
        timestamps = self._reconstruct_timestamps(raw_timestamps, now, period_ns)
        out: List[ImuSample] = []
        append_out = out.append
        seq = self._seq
        for i, (ax, ay, az, gx, gy, gz, temp_raw) in enumerate(rows):
            append_out(
                ImuSample(
                    timestamp_ns=timestamps[i],
                    accel_mps2=(
                        ax * accel_scale,
                        ay * accel_scale,
                        az * accel_scale,
                    ),
                    gyro_rad_s=(
                        gx * gyro_scale,
                        gy * gyro_scale,
                        gz * gyro_scale,
                    ),
                    temperature_c=temp_raw * 0.5 + 25.0,
                    seq=seq,
                    sensor_timestamp=raw_timestamps[i],
                )
            )
            seq += 1
        self._seq = seq
        return out

    def _reconstruct_timestamps(self, raw: List[int], now: int, period_ns: int) -> List[int]:
        """把 FIFO 原始 16 位时间戳换算成 ns，并以读完成时刻锚定最后一条样本。

        典型路径：原始时间戳单调递增、每拍 16 us；用有符号 16 位差分可自然
        处理回绕（16 bit @ 16 us = 1.048 s，远大于 2 KB FIFO 的 40 ms 窗口）。
        若 raw 全 0（timestamp 未启用/老固件）或差分不是严格递增，则退回
        旧行为：按 ODR 周期从 ``now`` 向前等间隔锚定，并计入 fallback 计数。
        """
        n = len(raw)
        if n == 0:
            return []
        if not any(raw):
            self.timestamp_fallback_batches += 1
            return [now - (n - 1 - i) * period_ns for i in range(n)]
        # Validate strict forward progress across the batch (wrap-aware).
        it = iter(raw)
        prev = next(it)
        for cur in it:
            delta = (cur - prev) & 0xFFFF
            if delta >= 0x8000:
                delta -= 0x10000
            if delta <= 0:
                self.timestamp_fallback_batches += 1
                return [now - (n - 1 - i) * period_ns for i in range(n)]
            prev = cur
        last = raw[-1]
        timestamps: List[int] = []
        append_ts = timestamps.append
        for value in raw:
            delta = (value - last) & 0xFFFF
            if delta >= 0x8000:
                delta -= 0x10000
            append_ts(now + delta * FIFO_TIMESTAMP_RESOLUTION_NS)
        return timestamps

    def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._started = False
        self.transport.close()
