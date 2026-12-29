# IMU 接线、采样时序与实时内核方案（ICM-45686 → Pi 5 GPIO, SPI0）

> 状态：**2026-12-25 已完成首次上电验证与上电复位回归**（4/8/24 MHz、8 MHz 10 s
> FIFO 零错误、FIFO 硬件时间戳已启用并换算为 ns；`0xA258` 时间戳使能每次 start
> 重写）；当前系统仍为 stock 内核，未刷 RT；轴/零偏/相机-IMU 时间对齐尚未标定。2026-12-28 起系统已装 chrony（`rtcsync`），RMS offset 约 1 ms。
> 接线图见 [hardware/v6_imu_bar/imu_pi5_wiring.png](../hardware/v6_imu_bar/imu_pi5_wiring.png)，
> 引脚/接线说明见 [imu.md](imu.md)，v6.3.3 机械安装见
> [hardware/v6_imu_bar/README.md](../hardware/v6_imu_bar/README.md)。

## 1. 结论先行：先测 FIFO 与 SPI 事务，再决定要不要 RT

**建议先用当前 stock 内核（当前 `6.18.65+rpt-rpi-v8`，`CONFIG_PREEMPT=y`，不是
`PREEMPT_RT`）完成接线、探针和带载测量；不要一开始就刷 RT 内核。** 但需要更新
两个认知（2026-12 核对）：

1. **Pi 5 上 RT 已不是“必须自己打补丁/编译”的问题**：Linux 6.12 起 PREEMPT_RT 已在
   主线；树莓派已有预编译 RT 内核包，例如 `rpi-update` 的 `next` 分支已有
   `6.18.15-v8-rt+`，官方 Debian beta 仓库也有 `linux-image-6.18.60+rpt-rpi-v8-rt`
   等包。切换成本主要是 A/B 验证与稳定性风险，不是编译时间。
   但 **Pi 4 有官方 `bcm2711_rt_defconfig`，Pi 5 目前没有 `bcm2712_rt_defconfig`**；
   社区/CI 的 Pi 5 RT 配置通常从 `bcm2712_defconfig` 派生，因此 Pi 5 的 RT 不是
   树莓派“一级 RT 目标”，RP1 外设相关的 RT 问题优先级和成熟度可能不如 Pi 4。
2. **RT 不解决 SPI 事务本身的耗时**：Pi 5 的 SPI 外设挂在 **RP1** 上，经 **PCIe**
   与主 SoC 相连，不是 CM4 那种直连外设。有实测（Pi 5 + PREEMPT_RT + SPI/DMAC
   中断线程优先级 70）显示，在 `stress-ng --cpu 3` + I2C + `iperf3` 重负载下，
   **2 KB SPI 事务有时会拉长到 1.5–2 ms**，作者归因于以太网流量经 PCIe 与 SPI 的
   DMA 通道竞争。3200 Hz 的采样周期只有 312.5 µs——一次 2 ms 的 SPI 事务已经超过
   6 个采样周期，这跟调度器是不是 RT 没有直接关系。

所以真正该先测的是两件事：**FIFO 是否溢出/时间戳是否有效**，以及**SPI 事务耗时
分布（p99/max）**；调度抖动只是其中一部分。FIFO 缓冲仍是“先不刷 RT”的核心依据：
2 KB FIFO = 128 帧 × 16 B，3200 Hz 下可缓冲 **40 ms**（6400 Hz 下 20 ms）；只要读取
间隔/SPI 事务最坏值远小于 40 ms，批读设计就能吸收 1–2 ms 的事务抖动而不丢样本
（采样时刻由传感器 FIFO 时间戳定义）。但这不意味着可以忽略总线竞争：如果事务
尾部接近 40 ms、FIFO overflow，或需要低延迟控制/逐样本硬实时，就必须处理它。

**决策顺序（详见第 5 节）**：
1. stock 内核带载测量 FIFO overflow / 有效时间戳数 / SPI 事务耗时分布；
2. FIFO 零溢出且时间戳全有效 → RT 的边际收益主要是调度尾部指标，可暂缓；
3. 出现 overflow 或 SPI max 接近 40 ms → 先查以太网/NVMe/USB 与 SPI 共享
   RP1→SoC PCIe 通道，尝试 SPI DMA + DMA 中断线程优先级、把读取拆成更小事务；
4. 只有确认剩余抖动来自调度唤醒而不是总线竞争，再切官方预编译 RT 内核。

## 2. 数据路径与时钟域

```
ICM-45686 --SPI0(mode0, /dev/spidev0.0)--> Pi 5 RP1 --(PCIe)--> spidev(userspace)
   --> 采样线程每 5–10 ms read(): FIFO_COUNT -> FIFO_DATA(16B*n) -> 解析
   --> ImuSample(timestamp_ns, sensor_timestamp, seq, accel, gyro, temp)
相机：picamera2 -> SensorTimestamp(CLOCK_BOOTTIME) -> 按时间戳配对/发布
```

- **相机时钟域**：Edge 的 `pi/capture/picamera2_backend.py` 用
  `CLOCK_BOOTTIME` 读取/比较 `SensorTimestamp`（无该时钟的环境退回 monotonic）。
- **IMU 主机时钟域（已对齐）**：`pi/imu/base.py:host_clock_ns()` 默认用
  `CLOCK_BOOTTIME`，无该时钟时退回 `monotonic_ns`；`Icm45686` 与 `SyntheticImu`
  默认使用它。`CLOCK_BOOTTIME` 和 `CLOCK_MONOTONIC` 步进速率相同，只差系统挂起
  时间；统一到同一域后，相机与 IMU 的主机时间戳不再有常量偏移。
- **强制要求**：不要把“读 FIFO 的时刻”当成“传感器曝光/采样时刻”。2026-12-25
  已启用 `FIFO_CONFIG4.TMST_FSYNC_EN=1` + `TMST_WOM_CONFIG.TMST_RESOL=1`（16 µs/
  tick）+ **IPREG TOP1 `0xA258` bit0=1**（硬件时间戳计数器使能，每次 start 重写，
  掉电复位后必须恢复；直接 `0x58` 的 bit0 不是等价使能）；`_parse()` 用批内原始时间戳的有符号 16 位差分重建每条样本的
  `timestamp_ns`，并以读完成时刻 `now` 锚定最后一条；raw 全 0/非递增时回退 ODR
  等间隔锚定（`timestamp_fallback_batches`）。这样批内间隔来自传感器时钟，批边界
  仍带 host 读调度抖动，且 absolute 时间仍是 host 锚定；**不是曝光时刻**。
- **跨机时间（2026-12-28）**：Pi 已安装软件 `chrony`（默认 `rtcsync`，4 个 NTP 源在线，
  RMS offset 约 1.2 ms，安装前 systemd-timesyncd 偏移约 +48 ms）；同一 clock 域内的
  相机/IMU 主机时间戳不受 NTP 影响，但多机 ROS 时间戳、日志与后续 VIO/导航对齐依赖它。
- **验证**：静止/敲击/转动模块，记录 `sensor_timestamp` 增量和 `timestamp_ns`；
  与相机 `SensorTimestamp` 做偏移/漂移统计（同一 clock 域，偏移应近似常量）。
  当前没有 VIO，也不声称硬件同步；相机-IMU 偏移/漂移测量待做。

### 2026-12-25 首次实测（8 MHz，3200 Hz，10 s，`--period-ms 5 --stats`）

- FIFO：`overflow_events=0`、`backlog_events=0`、`header_errors=0`、
  `short_reads=0`、`truncated_reads=0`、`max_fifo_count=28`；
- 时间戳：`effective_ratio=1.0`，`delta_raw min/p50/max=19/20/20`，
  `zero_delta_count=0`，`wrap_count=10`，`timestamp_fallback_batches=0`；
- host 时间戳：`host_span_ms=10000.273`，`max_gap_ms=2.794`，
  `gaps_over_1.5x_odr=37`（批边界读调度抖动；批内 raw 间隔稳定）；
- 调度/事务：`loop_interval_ms p50=5.000 p95=5.011 p99=5.260 max=9.154`；
  `read_duration_ms p50=0.578 p95=0.760 p99=1.463 max=8.952`；
  `spi_reads.fifo_data count=4585 p50=0.053 p95=0.326 p99=0.375 p99.9=0.608 max=4.807 ms`；
- 4 MHz / 24 MHz 各 2 s 也通过（WHO_AM_I=0xE9、FIFO 全 0 错误）。

### 2026-12-25 21:38 重启后时间戳回归与最终修复

- 21:38 整机重启（接 INT1 后）复现 `sensor_timestamp` raw 全 0：8 MHz 2 s 共 6434
  samples，`delta_raw p50=0/max=0`、`zero=6433`、`timestamp_fallback_batches=398`。
- 根因：`FIFO_CONFIG4.TMST_FSYNC_EN` 与 `TMST_WOM_CONFIG.TMST_RESOL` 只决定“是否把
  时间戳写进记录/刻度”，硬件时间戳计数器本身由 **IPREG TOP1 `0xA258` bit0** 使能；
  该位掉电复位为 0。首轮修复（13:51/14:04）删掉了旧驱动的 `0xA258 |= 1`，当时因
  芯片未掉电、该位仍为 1 而看起来正常；重启后复位为 0 就再次全 0。
- 实测：直接 `SMC_CONTROL_0`（`0x58`）bit0 不是等价使能（`0x58=0x05` 时 raw 仍全 0）；
  写 `0xA258 |= 1`（`0x61`）后 raw 立即递增。`0x58` 保持默认 `0x04`。
- 修复：`_configure()` 每次 start 读-改-写 `0xA258 |= 0x01`；用“先写回
  `0xA258=0x60` 模拟上电复位，再 start”验证恢复（`A258→0x61`，raw 递增）。
- 修复后 8 MHz 10 s（`--period-ms 5 --stats`，工作区根 `runs/imu/after_fix_8mhz_10s.json`，下同）：
  `samples=32158`、`rate=3215.35 Hz`、FIFO 全 0 错误、`max_fifo_count=46`、
  `timestamp_fallback_batches=0`、`effective_ratio=1.0`、`delta_raw min/p50/max=19/20/20`、
  `zero_delta_count=0`、`wrap_count=10`；`loop p50=4.999 p95=5.055 p99=6.949 max=20.74 ms`、
  `read p50=0.674 p95=1.237 p99=4.472 max=20.723 ms`、
  `spi_fifo_data p99=0.523 p99.9=4.335 max=11.506 ms`。
- 尚未再次真实重启；下一次断电/重启后需确认 `A258=0x61` 且 `fallback=0`。5 次 1 s
  探针 fallback 均为 0；刚恢复后的第一次 2 s 探针曾出现 1 次首启回退（之后未复现）。

### 负载与事务粒度（2026-12-25 补充，8 MHz / 3200 Hz）

- **CPU 负载**（`stress-ng --cpu 2` 17 s + 探针 16 s）：`samples=51440`、
  FIFO 全 0 错误、`max_fifo_count=32`、`timestamp_fallback_batches=0`、
  `effective=1.0`、`zero=0`；`loop p50=4.999 p95=6.397 p99=7.583 max=10.346`；
  `read p50=0.556 p95=1.081 p99=2.099 max=8.056`；
  `spi_fifo_data p99=0.492 max=3.895 ms`。
- **合成 30 fps 推流负载**（`pi.service --backend synthetic --duration 18`，
  450 对/15 s = 30.0 fps；探针 12 s）：`samples=38587`、FIFO 全 0 错误、
  `max_fifo_count=57`、`effective=1.0`、`zero=0`；`loop p50=4.999 p95=6.019
  p99=7.705 max=18.263`；`read p99=5.027 max=18.236`；
  `spi_fifo_data p99=0.892 max=6.770 ms`。
- **注意**：实测时相机未被系统识别（`rpicam-hello --list-cameras` 无相机；
  `imx219 10/11-0010` probe `-121`），所以以上是 CPU+合成服务负载，不是真实
  相机采集+JPEG+ZMQ 负载；相机 FPC 恢复后需重做真实 30 fps 推流带载测试。
- **事务粒度**（`--period-ms 30`，约 96 条/读，6 s/档）：`max_fifo_records=16/
  32/64/128` 时，`fifo_data` p99 分别约 0.376 / 0.675 / 1.265 / 1.673 ms，
  max 分别约 0.681 / 2.531 / 4.777 / 1.878 ms；全部无 overflow。
  `max_fifo_records<96` 时每轮 `backlog_events` 计数（已被分多批排空），
  128 档 backlog=0；默认 5 ms 轮询（约 16 条/批）+ 64 档空闲无 backlog/overflow。
  数据见 `/home/chenai/桌面/深度/runs/imu/gran_*.json`。

### UI 低通滤波与静态噪声（2026-12-25 22:11–22:23，8 MHz / 3200 Hz）

- 片内 UI LPF：`GYRO_UI_LPFBW`（`0xA4AC` bits2:0）和 `ACCEL_UI_LPFBW`
  （`0xA583` bits2:0）；`000` bypass、`001/010/011/100/101/110` 分别为
  ODR/4、ODR/8、ODR/16、ODR/32、ODR/64、ODR/128（3200 Hz ODR 时
  800/400/200/100/50/25 Hz）。驱动在 sensors off 前读-改-写，保留 gyro bit7
  `HPF bypass`；配置键 `imu.gyro_ui_lpf` / `imu.accel_ui_lpf`，默认 `odr/32`
  （100 Hz）；`bypass` 可关闭。
- **反平衡 ABBA**（4×2 s bypass 与 4×2 s 100 Hz 交错，桌面 DSH 负载，`--period-ms 1`；
  见 `../runs/opt_20261225/imu_noise/abba_*.json`）：加速度计 std 中位数
  `0.0435/0.0449/0.0443 → 0.0195/0.0208/0.0189 m/s²`（约降 52–57%）；陀螺
  `0.00619/0.00376/0.00499 → 0.00386/0.00216/0.00226 rad/s`（约降 38–55%）。
  8 段全部 `overflow_events=0`、`timestamp_fallback_batches=0`、`max_fifo_count<=58`。
- **较早单段 8 s**（较低负载）：bypass 加速度计 std `0.0476/0.0489/0.0451`、
  陀螺 `0.00399/0.00333/0.00380`；100 Hz 时 `0.0194/0.0202/0.0183` 和
  `0.00165/0.00126/0.00146`。50/25 Hz 可进一步降低，但群延迟约 3.2/6.4 ms，默认不启用。
- **生产路径复验**：寄存器 `0xA4AC=0x84`、`0xA583=0x04`、`0xA258=0x61`；
  3 s `imu_probe --period-ms 1` 得 `samples=9661`、FIFO 全 0、`fallback=0`、
  `effective=1.0`、raw delta 19/20/20；3 s 硬件 `imu_stream --rate-hz 200` 得
  `samples_read=9660`、`samples_published=604`、`overflow=0`、`max_fifo_count=45`。
- **负载注意**：DSH 桌面本身占用 CPU 且可能引起风扇/桌面振动；ABBA 用于抵消
  负载漂移。DSH 重载时 5 ms 轮询的 8 s 单段曾出现 1 次 FIFO 满（`overflow=1`），
  1 ms 轮询的 ABBA/探针为 0；真实小车装车后需重测振动与 30 fps 相机并发负载。
- **动态未验证**：100 Hz 一阶群延迟约 1.6 ms（200 Hz 输出间隔 5 ms，30 fps 帧
  33 ms）；未做转台/手摇频率响应。高动态可改 `odr/16`（200 Hz）或 `bypass`。

## 3. FIFO 读取周期、事务粒度与线程设计

| 项 | 值 / 建议 |
|---|---|
| 记录格式 | 16 B：header(1) + accel(6) + gyro(6) + temp(1) + timestamp(2) |
| FIFO 容量 | 2 KB = 128 条；3200 Hz 约 40 ms，6400 Hz 约 20 ms |
| `max_fifo_records` | 默认 64（3200 Hz 下 20 ms 数据 / 1 KB SPI 事务）；单次 read 会循环排空 |
| 事务粒度实验 | `--max-fifo-records` 可设 1..128：16/32/64/128 对应 256 B/512 B/1 KB/2 KB FIFO_DATA 事务；分别测耗时分布与溢出 |
| 轮询周期 | 正常 5–10 ms（每周期约 16–32 条 @3200 Hz）；抖动测量用 2–10 ms |
| 溢出判定 | 读前 FIFO_COUNT ≥128 → `overflow_events`；>64 → `backlog_events` |
| 线程（后续服务） | 独立 IMU 线程；`SCHED_FIFO` 高优先级 + 固定到一个核（如 core 3）；避免与相机采集/预览/解码抢同一核 |
| 总线/DMA（上板后评估） | 若 SPI 耗时尾部大：先减少同 RP1→PCIe 的以太网/NVMe/USB 流量；再试 SPI DMA 并把 DMA/SPI 中断线程提优先级；拆小事务（降低 `max_fifo_records`） |
| INT1（可选） | 2026-12-25 已接 Pin22/GPIO25；可用 FIFO 水位中断；当前探针/驱动仍轮询 FIFO，不依赖 INT1 |

**注意**：
- `imu_probe` 默认（`--period-ms 0`）是“有空就读”的不定周期循环，只适合快速
  探针；做抖动评估要显式 `--period-ms 2` 或 `5`，让循环按固定节奏睡眠。
- 大事务（2 KB）在重载下更容易被 PCIe/DMA 竞争拉长；小事务单次耗时尾部可能更小，
  但会增加事务次数/CPU 开销。用探针的 `spi_reads` 对比，不要凭直觉选。
- 2 KB 事务拉长到 1.5–2 ms 在“批读 + 40 ms FIFO”下不一定丢样本，但会直接增加
  该批数据的处理/发布延迟；如未来做低延迟控制环或逐样本中断，这一尾部是关键指标。

## 4. 实测方法：用 `imu_probe --stats` 测 FIFO + SPI 事务 + 调度

先完成 [imu.md](imu.md) 的接线/SPI 启用/WHO_AM_I 检查，再测。`--stats` 现在除了
调度/读取/FIFO 统计，还会给每个 `read_regs` SPI 事务计时，并分别汇总
`fifo_data`（REG 0x14，含记录数/字节数）与 `fifo_count`（REG 0x12）。

```bash
# 离线自检（不需要硬件，验证工具和输出字段）
.venv/bin/python -m pi.tools.imu_probe --backend synthetic \
  --seconds 2 --period-ms 5 --stats

# 真实模块空闲：先 4 MHz 确认 WHO_AM_I/FIFO，再 8 MHz
.venv/bin/python -m pi.tools.imu_probe --backend icm45686 \
  --spi-bus 0 --spi-cs 0 --speed-hz 8000000 --seconds 30 \
  --period-ms 5 --max-fifo-records 64 --stats --json > /tmp/imu_idle.json

# 带载：stress-ng + 网络流量（ZMQ 30fps 推流 / iperf3 / scp 大文件）同时跑
stress-ng --cpu 3 --io 2 --vm 1 --timeout 30m &
iperf3 -c <Mac-IP> -t 1800 >/tmp/iperf.log 2>&1 &
.venv/bin/python -m pi.tools.imu_probe --backend icm45686 \
  --spi-bus 0 --spi-cs 0 --speed-hz 8000000 --seconds 600 \
  --period-ms 5 --max-fifo-records 64 --stats --json > /tmp/imu_loaded_64.json

# 事务粒度对比：16 / 32 / 64 / 128，至少各跑空闲 + 重载，关注 fifo_data p99/max 与 overflow
```

输出字段（`timing`）：
- `loop_interval_ms` / `sleep_jitter_ms`（按 `--period-ms` 的偏差、
  `over_1.5x/2x_period`）：调度唤醒尾部；
- `read_duration_ms`：一次 `read()` 排空 FIFO（可能含多个 SPI 事务）的总耗时；
- `spi_reads`：**每个 SPI read_regs 事务**的耗时分布；
  `fifo_data` 给 count / records_total / records_max / duration_ms；
  `fifo_count`、`other` 分别汇总；这是看 RP1/PCIe 竞争尾部的主字段；
- `batch_size` / `effective_rate_hz`；
- `sample_timestamp`（主机时间戳跨度/最大间隔/超 1.5×ODR 的空隙）；
- `sensor_timestamp`：`samples/samples_total/effective_ratio`、原始增量
  min/p50/max、0 增量、回绕次数（仅硬件有）；
- `fifo`：`overflow_events/backlog_events/max_fifo_count/header_errors/
  short_reads/truncated_reads`。

**建议验收线（首版，软目标）**：
- 空载/负载下 **0 次** `fifo.overflow_events`、**0 次** `header_errors`；
  如出现 `backlog_events` 要看是否只是瞬时接近 64 条；
- `sensor_timestamp.effective_ratio == 1.0`（所有样本带有效原始时间戳），
  原始增量稳定可解释；
- `spi_reads.fifo_data.duration_ms` 的 p99/max 记录在案：首版要求 max 明显小于
  40 ms（3200 Hz FIFO 窗口）；重载下即使出现 1–2 ms 尾部也先记录并评估是否影响
  相机-IMU 对齐/延迟，不直接等同于丢样本；
- 相机 30 fps 仍稳定、无丢帧/明显降频；温控不降频（`vcgencmd get_throttled` 为 0）。

**不满足时先做什么**：
1. 若 overflow / 接近 40 ms：先排查以太网/NVMe/USB 是否与 SPI 共享 RP1→PCIe；
   停掉/分流大流量，再试 SPI DMA + DMA/SPI 中断线程优先级、拆小事务、缩短轮询
   周期/绑核；这些在 stock 内核下也可能显著改善；
2. 若 SPI max 远小于 40 ms 且 FIFO 零溢出，只是 `sleep_jitter_ms` 尾部不好看：
   RT 的收益主要是统计尾部，先按需决定是否 A/B，不必为了指标刷内核；
3. 若上述手段后仍有明显调度唤醒抖动且影响对齐/控制：再进入第 5 节 RT A/B。

## 5. PREEMPT_RT：现状、边界与决策路径

**现状（2026-12 核对）**：
- 当前系统：`Linux 6.18.65+rpt-rpi-v8`，`CONFIG_PREEMPT=y`（完整抢占，非 RT）。
- Linux 6.12 起 PREEMPT_RT 已进主线；树莓派已提供预编译 RT 内核包：
  `rpi-update` 的 `next` 分支已有 `6.18.15-v8-rt+`，官方 Debian beta 仓库有
  `linux-image-6.18.60+rpt-rpi-v8-rt` 等（具体版本/包名以当时仓库为准）。
- **Pi 4 有官方 `bcm2711_rt_defconfig`；Pi 5 没有 `bcm2712_rt_defconfig`**，Pi 5
  的 RT 内核通常从 `bcm2712_defconfig` 派生（社区/CI），不是树莓派一级 RT 目标；
  RP1 相关的 RT 问题可能需要自行跟踪。

**RT 能改善**：调度唤醒/最坏情况延迟。社区在 Pi 5 上的数据：PREEMPT_RT 下
`cyclictest` 带载典型约 50–80 µs，`timerlat` 线程延迟约 60 µs；相比非 RT 内核
极端负载下可能出现的毫秒级调度延迟，尾部确实收窄。

**RT 不一定改善**：**SPI 事务持续时间**。Pi 5 的 SPI 经 RP1/PCIe；有实测在
PREEMPT_RT + SPI/DMAC 中断线程优先级 70 + `stress-ng --cpu 3` + I2C + `iperf3`
下，2 KB SPI 事务有时拉长到 **1.5–2 ms**（作者归因于以太网经 PCIe 与 SPI 的 DMA
通道竞争）。所以：
- 3200 Hz 采样周期 312.5 µs；2 ms 事务已超过多个采样周期，靠调度器无法消除；
- 在“FIFO 批读（5–10 ms 周期）+ 40 ms 缓冲”架构下，1–2 ms 事务通常只是推迟该批
  处理，只要不累计到 40 ms/不 overflow、时间戳仍有效，样本不丢；但它限制了逐样本
  硬实时/低延迟控制，并会抬高这批数据的端到端延迟；
- 不要用 RT 去掩盖总线竞争：先做 DMA/中断优先级/拆事务/分流 PCIe 流量。

**决策路径**：
1. **stock 内核带载测量**（不是先跑 cyclictest 就下结论）：
   - FIFO 溢出次数/有效时间戳比例：`stress-ng --cpu 3` + 网络流量下连续跑几十分钟；
   - SPI 事务耗时分布：记录每次 128 帧（或所设批量）的 `spi_reads.fifo_data`
     p99/max，看是否接近 40 ms/读取周期。
2. **FIFO 零溢出 + 时间戳全部有效**：RT 主要让调度尾部统计更好看，对姿态/振动
   数据实际质量影响可能可忽略；把 RT 留作“未来需要更低延迟控制回路”的选项。
3. **FIFO 溢出或 SPI max 接近 40 ms**：先不要归因调度器；查以太网/NVMe/USB 与 SPI
   共享 RP1→SoC PCIe 通道；尝试 SPI DMA + DMA 中断线程优先级、拆小批量、减少
   PCIe 竞争流量；这些在非 RT 内核下也可能显著改善。
4. **上述都做过、剩余抖动确实来自调度唤醒而非总线竞争**：再 A/B 官方预编译 RT：
   - 备份/备用 SD 卡，保留 stock 内核可启动；
   - 按官方/社区核对的方式切换（如 `rpi-update` 的 RT 包、`WANT_RT=1 sudo rpi-update`
     或 Debian beta 仓库安装；版本/命令以当时官方说明为准）；
   - 核验：`uname -v`、`grep PREEMPT_RT /boot/config-$(uname -r)`；`cyclictest`
     看空载/带载；
   - 回归：30 fps 双 IMX219 采集、ISP、pair skew、ZMQ 推流、预览/ROS、温度/风扇；
     再跑同一套 `imu_probe --stats`（重点 `spi_reads`、FIFO、有效时间戳）与
     相机-IMU 对齐统计；接受 Pi 5 RT 非一级目标、RP1 问题需自行跟踪。
   - 采用标准：只有 RT 在实际负载下把丢样/对齐误差/所需延迟明显降低，且 30 fps
     与系统稳定性不退化，才写进部署说明；否则保留 stock 内核。

**不要指望 RT 解决的事**：相机无硬件触发、10 ms 配对门限、Python 采集/预览/解码的
调度、**RP1/PCIe/DMA 总线竞争导致的 SPI 事务尾部**、FIFO 时间戳刻度、网络延迟、
Host 侧负载。

## 6. 上板顺序与待办

1. ~~按 [imu_pi5_wiring.png](../hardware/v6_imu_bar/imu_pi5_wiring.png) 断电接线，
   启用 SPI0~~（2026-12-25 已完成：右排 1×6 杜邦线；INT1 也已接 Pin22/GPIO25，当前仍轮询；SPI0 已启用）。
2. ~~4/8/24 MHz 探针与 FIFO/时间戳验证~~（2026-12-25 已完成：WHO_AM_I=0xE9，
   8 MHz 10 s FIFO 0 错误，时间戳 `effective=1.0`、raw delta 19/20 tick、fallback=0；
   并修复掉电后 `0xA258` 时间戳使能复位导致 raw 全 0 的回归）。
3. ~~静态噪声与 UI LPF 对比~~（2026-12-25 已完成静态 ABBA/生产路径验证；
   默认 100 Hz）。仍需：静态 1 g、轴方向（丝印 X/Y/Z 与机体系，注意模块随托盘
   旋转 90° 且元件朝下）、零偏/温漂；记录 `sensor_timestamp` 增量与
   `timestamp_ns`/相机偏移。
4. ~~空闲/重载、事务粒度对比~~（2026-12-25 已完成，见上）；装车后补真实相机
   30 fps + 电机振动带载；验证 LPF 动态频率响应/群延迟与 VIO 效果。
5. 根据第 5 节决策路径决定是否 A/B RT；相机-IMU 时间偏移/漂移测量后再设计 VIO/
   时间对齐；当前**没有** VIO/外参/标定。

尚未做：静态 1 g/轴/零偏标定、真实相机+电机带载与振动、LPF 动态频率响应、
服务内独立 IMU 线程、INT1 中断、SPI DMA/中断线程优先级实测、相机-IMU 在线对齐、
Kalibr/OpenVINS、RT 内核 A/B。

## 7. 参考（外部资料，2026-12 核对）

- Raspberry Pi 论坛：*Applying PREEMPT_RT in 2026?*（`rpi-update` next 分支
  `6.18.15-v8-rt+`）：
  <https://forums.raspberrypi.com/viewtopic.php?p=2366177>
- Raspberry Pi 论坛：*Pi 5 SPI transaction latency under PREEMPT_RT and heavy loads*
  （`stress-ng` + I2C + `iperf3`，2 KB SPI 事务 1.5–2 ms，PCIe/DMA 竞争）：
  <https://forums.raspberrypi.com/viewtopic.php?p=2208171>
- `stratuMAK/linux-rt`：Pi 4/5 PREEMPT_RT 构建说明；提到 Pi 4 有
  `bcm2711_rt_defconfig`、Pi 5 无 `bcm2712_rt_defconfig`（由
  `bcm2712_defconfig` 派生）：<https://github.com/stratuMAK/linux-rt>
- `pbosetti/Raspberry5-RT`：Pi 5 RT 编译记录（旧路径，仅作参考）：
  <https://github.com/pbosetti/Raspberry5-RT>
