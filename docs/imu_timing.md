# IMU 接线、采样时序与实时内核方案（ICM-45686 → Pi 5 GPIO, SPI0）

> 状态：**设计稿 + 离线工具**，硬件尚未接线验证。接线图见
> [hardware/v6_imu_bar/imu_pi5_wiring.png](../hardware/v6_imu_bar/imu_pi5_wiring.png)，
> 引脚/接线说明见 [imu.md](imu.md)，v6 机械安装见
> [hardware/v6_imu_bar/README.md](../hardware/v6_imu_bar/README.md)。

## 1. 结论先行：先别刷 RT 内核

**建议先用当前 stock 内核（当前 `6.18.65+rpt-rpi-v8`，`CONFIG_PREEMPT=y`，不是
`PREEMPT_RT`）完成接线、探针和负载下抖动测量；不要一开始就编译/刷 RT 内核。**
理由：

1. **FIFO 缓冲把“读取抖动”和“采样时刻”分开**：ICM-45686 有 2 KB FIFO = 128 条
   16 B 记录，3200 Hz 下可缓冲 **40 ms**（6400 Hz 下 20 ms）。只要轮询间隔远小于
   40 ms（建议 5–10 ms），调度/读取抖动不会丢样本；真正决定采样时刻的是传感器
   FIFO 时间戳，而不是 Linux 什么时候被唤醒。
2. **当前最大的时间误差不在 IMU 读线程**：相机没有硬件触发，左右目靠
   `SensorTimestamp` 最近配对、默认 `max_skew_ms=10`；相机曝光/读出、ISP、JPEG、
   网络和 Host 解码才是同步/延迟的主要来源。RT 内核不会修正这些。
3. **直连 GPIO SPI 走 `spidev` 用户态 + 内核 SPI 驱动**：RT 能改善调度最坏延迟，
   但不能让 RP1/SPI 总线、Python/OpenCV/picamera2 或网络变成硬实时；它也不提供
   硬件时间戳。首版 VIO 需要的是**稳定 30 fps + 可验证的相机-IMU 时间戳**，不是
   硬实时控制环。
4. **改内核有成本/风险**：Linux 6.12 起 PREEMPT_RT 已并入主线，但 Pi 官方默认镜像
   仍不是 RT；要在 Pi 5 上得到 `PREEMPT_RT` 需要自己编译/使用社区 `-rt` 内核
   （Pi 上编译通常要数小时），还要回归测试 30 fps 相机、ISP、ZMQ、网络、温度和
   SPI 驱动。建议放到**备用 SD 卡**上做 A/B，不要先动现用系统。

**什么时候再考虑 RT**：上板后按第 4 节实测，在相机 30 fps + 解码/预览/网络负载下，
如果 `sleep_jitter_ms`/`loop_interval_ms` 的 p99/p99.9 出现持续数毫秒以上尖峰、
出现 `over_1.5x/2x` 或 FIFO backlog/overflow，并且这些尖峰确实影响样本连续性或
相机-IMU 对齐，再 A/B 试 RT 内核；否则优先用线程优先级/绑核/读取周期/INT1 中断
解决，收益更直接。

## 2. 数据路径与时钟域

```
ICM-45686 --SPI0(mode0, /dev/spidev0.0)--> Pi 5 RP1 --> spidev(userspace)
   --> 采样线程每 5–10 ms read(): FIFO_COUNT -> FIFO_DATA(16B*n) -> 解析
   --> ImuSample(timestamp_ns, sensor_timestamp, seq, accel, gyro, temp)
相机：picamera2 -> SensorTimestamp(CLOCK_BOOTTIME) -> 按时间戳配对/发布
```

- **相机时钟域**：Edge 的 `pi/capture/picamera2_backend.py` 用
  `CLOCK_BOOTTIME` 读取/比较 `SensorTimestamp`（无该时钟的环境退回 monotonic）。
- **IMU 主机时钟域（本次已对齐）**：`pi/imu/base.py:host_clock_ns()` 默认用
  `CLOCK_BOOTTIME`，无该时钟时退回 `monotonic_ns`；`Icm45686` 与 `SyntheticImu`
  默认使用它。`CLOCK_BOOTTIME` 和 `CLOCK_MONOTONIC` 步进速率相同，只差系统挂起
  时间；统一到同一域后，相机与 IMU 的主机时间戳不再有常量偏移。
- **强制要求**：不要把“读 FIFO 的时刻”当成“传感器曝光/采样时刻”。当前
  `_parse()` 把一批样本按 ODR 周期从读完成时刻 `now` 向前锚定，并把 FIFO 里的
  原始 16 位时间戳存到 `sensor_timestamp`；**还没有**把原始时间戳换算成 ns
  （时钟刻度/回绕待 datasheet + 上板实测确认）。上板先看探针输出里的
  `sensor_timestamp: delta_raw ...`（是否稳定、是否每样本递增、wrap 是否合理），
  确认后再做“由 FIFO 时间戳重建采样时刻 + host 时钟对齐”的第二版解析。
- **验证**：静止/敲击/转动模块，记录 `sensor_timestamp` 增量和 `timestamp_ns`；
  与相机 `SensorTimestamp` 做偏移/漂移统计（同一 clock 域，偏移应近似常量）。
  当前没有 VIO，也不声称硬件同步。

## 3. FIFO 读取周期与线程设计

| 项 | 值 / 建议 |
|---|---|
| 记录格式 | 16 B：header(1) + accel(6) + gyro(6) + temp(1) + timestamp(2) |
| FIFO 容量 | 2 KB = 128 条；3200 Hz 约 40 ms，6400 Hz 约 20 ms |
| `max_fifo_records` | 当前 64（3200 Hz 下 20 ms）；单次 read 会循环排空 |
| 轮询周期 | 正常 5–10 ms（每周期约 16–32 条 @3200 Hz）；抖动测量用 2–10 ms |
| 溢出判定 | 读前 FIFO_COUNT ≥128 → `overflow_events`；>64 → `backlog_events` |
| 线程（后续服务） | 独立 IMU 线程；`SCHED_FIFO` 高优先级 + 固定到一个核（如 core 3）；避免与相机采集/预览/解码抢同一核 |
| INT1（可选） | 接 Pin22/GPIO25 后可用 FIFO 水位中断；当前探针轮询 FIFO，INT1 不接也可跑 |

**注意**：当前 `imu_probe` 默认（`--period-ms 0`）是“有空就读”的不定周期循环，
只适合快速探针；做抖动评估要显式 `--period-ms 2` 或 `5`，让循环按固定节奏睡眠，
才能看出调度抖动。

## 4. 实测方法：用 `imu_probe --stats`

先完成 [imu.md](imu.md) 的接线/SPI 启用/WHO_AM_I 检查，再测：

```bash
# 离线自检（不需要硬件，验证工具和输出字段）
.venv/bin/python -m pi.tools.imu_probe --backend synthetic \
  --seconds 2 --period-ms 5 --stats

# 真实模块：先 4 MHz 确认 WHO_AM_I/FIFO，再 8 MHz
.venv/bin/python -m pi.tools.imu_probe --backend icm45686 \
  --spi-bus 0 --spi-cs 0 --speed-hz 4000000 --seconds 5 \
  --period-ms 5 --stats --json > /tmp/imu_timing_idle.json

# 加负载：Pi 推流 30 fps + Mac 在线 pipeline / 预览 / 终端负载，再跑同一命令
.venv/bin/python -m pi.tools.imu_probe --backend icm45686 \
  --spi-bus 0 --spi-cs 0 --speed-hz 8000000 --seconds 10 \
  --period-ms 5 --stats --json > /tmp/imu_timing_loaded.json
```

输出字段（`timing`）：`loop_interval_ms`（循环开始间隔）、`sleep_jitter_ms`
（相对 `--period-ms` 的偏差、`over_1.5x/2x_period`）、`read_duration_ms`
（一次 read 排空 FIFO 的耗时）、`batch_size`、`effective_rate_hz`、
`sample_timestamp`（主机时间戳跨度/最大间隔/超 1.5×ODR 的空隙）、
`sensor_timestamp`（原始时间戳增量 min/p50/max、0 增量、回绕次数；仅硬件有）。
同时看 `fifo` 的 `overflow_events/backlog_events/max_fifo_count/header_errors`。

**建议验收线（首版，软目标）**：

- 空载/负载下 **没有** `overflow_events`、`backlog_events`、`header_errors`；
- 负载下 `sleep_jitter_ms` p99 不持续超过约 2–5 ms、`over_2x_period` 为 0 或极少；
- `sensor_timestamp` 原始增量稳定（先记录实际增量值，确认时钟刻度和 wrap）；
- 相机 30 fps 仍稳定、无丢帧/明显降频；温控不降频（`vcgencmd get_throttled` 为 0）。

若不满足：先做线程绑核/优先级、缩短读取周期、减少同核负载、接 INT1、检查 SPI
速率/线长；仍不满足再 A/B 试 PREEMPT_RT。

## 5. PREEMPT_RT 方案（如果确实要试）

当前系统：`Linux 6.18.65+rpt-rpi-v8`，`CONFIG_PREEMPT=y`（完整抢占，但非 RT）。
Linux 6.12 起 PREEMPT_RT 已进主线；树莓派官方镜像默认仍非 RT，社区有 Pi 5 的 RT
编译记录（如 [Raspberry5-RT](https://github.com/pbosetti/Raspberry5-RT)、
[RT-Kernel](https://github.com/by/RT-Kernel)）。真要做时：

1. **备用 SD 卡/备份**：保留现用 stock 内核可启动；不要覆盖唯一系统。
2. **构建**：按 Raspberry Pi 官方内核构建流程，选与当前 Pi OS 匹配的 6.12+/6.18+
   分支，在配置里启用 `CONFIG_PREEMPT_RT=y`（RT 与 `PREEMPT` 是互斥的抢占模型），
   编 `Image`/modules/dtbs 并安装；Pi 上编译可能数小时，建议交叉编译。
   具体分支/包名以当前 Raspberry Pi OS 文档为准，不照搬旧教程。
3. **核验**：`uname -v` 或 `grep PREEMPT_RT /boot/config-$(uname -r)` 确认为 RT；
   `cyclictest` 看空载/带载最坏延迟。
4. **回归**：30 fps 双 IMU219 采集、ISP、pair skew、ZMQ 推流、预览/ROS、温度/风扇；
   再跑同一套 `imu_probe --stats` 与相机-IMU 对齐统计，和 stock 内核对比。
5. **采用标准**：只有 RT 在**实际负载**下把 p99/p99.9 抖动/丢样/对齐误差明显降低，
   且 30 fps 与系统稳定性不退化，才把它写进部署说明；否则保留 stock 内核。

**不要指望 RT 解决的事**：相机曝光/读出没有硬件触发、10 ms 左右配对门限、Python
采集服务/预览/解码的调度、SPI/RP1 总线、FIFO 时间戳刻度、网络延迟、Host 侧负载。

## 6. 上板顺序与待办

1. 按 [imu_pi5_wiring.png](../hardware/v6_imu_bar/imu_pi5_wiring.png) 断电接线，
   核对 Pin1/3V3/GND、3V3 不接 5V、无短路；启用 SPI0（`dtparam=spi=on`）。
2. `imu_probe --backend icm45686 --spi-bus 0 --spi-cs 0 --speed-hz 4000000 --seconds 2`：
   WHO_AM_I=0xE9、FIFO 头/FIFO 计数、无 short read；再试 8 MHz / 24 MHz。
3. 静态 1 g、轴方向（丝印 X/Y/Z 与机体系）、温度；记录 `sensor_timestamp` 增量。
4. 空载/负载 `--stats --period-ms 5` 对比，决定是否需要绑核/INT1/RT。
5. 相机-IMU 时间偏移/漂移测量，再设计 VIO/时间对齐；当前**没有** VIO/外参/标定。

尚未做：FIFO 原始时间戳换算 ns 并重建采样时刻、服务内独立 IMU 线程、INT1 中断、
相机-IMU 在线对齐、Kalibr/OpenVINS、PREEMPT_RT 编译/实测。
