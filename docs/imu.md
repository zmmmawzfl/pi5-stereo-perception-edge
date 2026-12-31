# IMU 接口（ICM-45686）

这一层定义 IMU 数据接口、SPI 传输和一个可运行的探针。2026-12-25 已完成首次
上电验证：4/8/24 MHz 均可读，8 MHz 连续 10 s FIFO 零错误（2026-12-25；2027-01-01 重接后当前接线 8 MHz 失败、4 MHz 稳定→默认改 4 MHz），FIFO 硬件时间戳已
启用并换算为 `timestamp_ns`。已提供独立发布工具 [`pi.tools.imu_stream`](imu_stream.md)
（ZMQ PUB `:5561`，默认 200 Hz）→ Host `pc.ros2.imu_node` → ROS `/imu/data`；
尚未接进 `pi.service` 的采集线程，也没有做 VIO、相机-IMU 时间对齐或标定。
默认 `imu.enabled=false`，不启动任何 IMU 线程，现有双目行为不变。

## 数据接口

样例单位固定为 SI：

- 加速度：m/s²，机体系 x 前、y 左、z 上；
- 角速度：rad/s，同一机体系；
- `timestamp_ns`：由 FIFO 硬件时间戳（16 µs/tick）按批内差分重建，并以读完成
  时刻的 host `CLOCK_BOOTTIME` 锚定最后一条样本；不是曝光/采样时刻的绝对标定值，
  批与批之间的交界会带少量读取调度抖动（见 [imu_timing.md](imu_timing.md)）。
- `sensor_timestamp`：芯片 FIFO 里的原始 16 位时间戳（16 µs/tick，65536 拍回绕
  约 1.048 s），保留用于诊断/校验；`timestamp_ns` 已由它重建。

`pi/imu/base.py` 定义 `ImuSample`、`ImuInfo` 和 `ImuBackend` 协议；
`pi/imu/synthetic.py` 是离线用的静止 1 g 源。

## 接线

本项目实际使用的是 **12 针 ICM-45686 模块**（PCB 15.14×15.34 mm，内侧圆孔 2×6、Pitch 2.54 mm、排距 10 mm；外圈邮票孔暂不使用）。模块一面是元件（传感器/晶振/阻容），另一面是空面丝印；按 `hardware/v6_imu_bar/` 的安装方式：**空面朝上、元件朝下、排针焊在空面朝上**，只焊内侧圆孔排针。v6.2 托盘的固定部分已整体旋转 90°（两螺钉 x=±9.75 连线沿 X，与两相机基线平行；排针两排改为 y=托盘中心±5、沿 X；托盘单边间隙 0.40 mm）；**模块随之旋转 90°，接线仍按丝印一一对应，但装好后 IMU 的 X/Y 轴相对相机也转 90°，需按实物记录并重标外参**。v6.3 起为车架安装版（底板 128 mm 宽 + 8×M3 孔）；v6.3.1 加 **Ø3.6 通孔 + 顶面 Ø7.4×1.6 沉台 + Ø11.2 加强耳**；v6.3.2 曾试加底面 Ø7.4×0.4 浅槽（悬空打印，已取消）；**当前 v6.3.3（2026-12-29）底面全平**，几何等同 v6.3.1：8,804 面 / 55.58 cm³；标称 128×38×48、最大 128×41.2×48；适配 M3 六角母-母 22mm 螺柱 + 上 M3×14（柱内螺纹浅改 M3×12）/ 下 M3×8（无底垫片入柱 5.0、加底垫片 4.1–4.5；M3×5 仅适合车底板≤2 mm 且无底垫片；直接穿无底垫片 12.3–12.7、加底垫片 12.8–13.6，偏紧建议 M3×16）；托盘/旋转/整组+4 不变。装法见 `hardware/v6_imu_bar/README.md` 与 `camera_mount_80_v633_washer_pockets.png`。

空面丝印（照片核对，实际以你的板子为准）：左列 `NC / INT2 / INT1 / SCX / SDX / CLK_CTL`，右列 `3V3 / GND / SCL / SDA / CS / AD0`。
卖家引脚说明给出的是“I2C 或 SPI 复用”命名：SPI 模式下 `SCL=SCLK`、`SDA=MOSI`、`AD0=MISO`、`CS=片选`。

| 模块丝印 | Pi 5 物理 Pin | GPIO / 功能 | 说明 |
|---|---|---|---|
| 3V3 | **Pin 1（或 17）** | 3.3 V | **只能 3.3 V 供电，严禁接 Pin 2/4 的 5 V**；以实物丝印为准 |
| GND | Pin 6/9/14/20/25/30/34/39（任一） | GND | 就近共地；SCLK/MOSI 与地线并走/短回流 |
| SCL | **Pin 23** | GPIO11 / SPI0 SCLK | SPI 时钟 |
| SDA | **Pin 19** | GPIO10 / SPI0 MOSI | SPI 主机输出 |
| AD0 | **Pin 21** | GPIO9 / SPI0 MISO | SPI 主机输入（I2C 模式下是地址选择） |
| CS | **Pin 24** | GPIO8 / SPI0 CE0（`/dev/spidev0.0`） | 片选 |
| INT1 | Pin 22（可选） | GPIO25 | 2026-12-25 已接；当前驱动仍轮询 FIFO，未启用 GPIO 中断；接/不接均可运行 |
| NC / INT2 / SCX / SDX / CLK_CTL | 不接 | — | 悬空；INT2=CLK_IN，SCX/SDX=扩展 I2C，CLK_CTL=时钟控制；当前轮询不用 |

![ICM-45686 12 针模块 → Raspberry Pi 5 GPIO 接线图](images/imu_wiring.png)

> 2026-12-31 重绘并核对全部 GPIO 连接；与电机、编码器三组 GPIO 互不重叠，总图见 [gpio_wiring.md](gpio_wiring.md) 与 [gpio_all_wiring.png](images/gpio_all_wiring.png)。旧设计稿 [hardware/v6_imu_bar/imu_pi5_wiring.png](../hardware/v6_imu_bar/imu_pi5_wiring.png) 保留作历史。

> 2026-12-25 已按对应关系接实物验证（右排 6 针；INT1 也已接 Pin 22/GPIO25，当前轮询驱动不依赖它），`WHO_AM_I=0xE9`、SPI0 与 FIFO 均正常。2026-12-31 更新为 [images/imu_wiring.png](images/imu_wiring.png)（由 `hardware/make_imu_wiring.py` 生成，含与电机/编码器 GPIO 无冲突核对）。实物方向/丝印以模块和 Pi 板为准。

> **注意**：卖家文字里可能写 VCC 5V / 3V3 二选一，但本模块实物丝印是 3V3 且无 VCC 焊盘；接 5 V 可能损坏芯片，按 3.3 V 接。探针只验证 SPI 轮询，不依赖 INT1/INT2。

建议先把模块装进当前 v6.3.3 车架版的 IMU 托盘（托盘几何自 v6.2 起）干装确认高度/排针方向（见 `hardware/v6_imu_bar/README.md`），再用 **右排 1×6 母头杜邦线**（或 6 根母对母杜邦线）做探针——模块排距 10 mm 不能直插 Pi 40-pin；**不要用 2×6 一体母座**（会碰两排针间的小压板）。不要带电插拔。接线前用万用表确认 Pi Pin1/Pin17 对 Pin6/9 为 3.3 V、Pin2/4 是 5 V，不要凭排针位置猜。

> v6.2 起（v6.3.3 沿用）已按反馈把托盘间隙从 0.10 放宽到 **0.40 mm/边**（总 0.8），定位盲孔改为 **Ø2.0 深 4.0**（z=5.9–9.9；y=托盘中心±5，x=±1.27/±3.81/±6.35），兼作 PCB 定位/防转；支撑条托边 1.2。短端 **3.2 mm** 若指总长（穿 1.2 板后伸出 2.0），针尖 z=9.0、伸入孔 0.9（余 3.1）；若指插板后伸出 3.2，针尖 z=7.8、伸入 2.1（余 1.9），孔深都够。长端 **6 mm** 朝上、上方开放无遮挡。装板时先让 12 根短针对准盲孔，再让板边落到前后支撑条上。 v6.2 保留镜头/立板/排线槽**整组 +4 上移**（镜头 z=30、槽前口 14.5–18.0 / 后口 12.0–15.5），槽截面与到镜头中心距离同旧版；IMU 托盘/压板不随之上移（仍 z=8 起）。v6.3.3 仅底板底面改平，托盘/压板/整组+4 均不变。

接线注意：

- 线尽量短（建议 ≤10 cm）；SCLK/MOSI 与 GND 并走/就近回流；杜邦线过长或干扰大时先降到 2–4 MHz。
- 模块 3V3–GND 就近加 100 nF（可并 10 µF）去耦；如波形振铃/误码，SCLK/MOSI 串 22–33 Ω。
- 排母/杜邦线做应力释放，避免拉弯排针或压到相机 FPC；当前 v6.3.3 托盘（几何自 v6.2 起）只托板边 1.2mm，板下净空 3.0mm、定位台顶 z=9.9（板底下方 1.1mm）给焊点/元件留空，短针落入深 4.0mm 盲孔；长针 6mm 朝上不要压到相机 FPC。模块在托盘中随固定部分旋转 90°，两螺钉 x=±9.75 连线沿 X，与两相机连线（基线80）平行。
- 只焊内侧圆孔 2×6 排针（长端 6mm 朝上、短端约 3.2mm）；外圈邮票孔、NC/INT2/SCX/SDX/CLK_CTL 悬空。

先启用 SPI0（**2026-12-25 已在本机启用**：`/boot/firmware/config.txt` 的 `dtparam=spi=on` 已取消注释，备份 `/boot/firmware/config.txt.bak-20261225-1342`；重启后 `/dev/spidev0.0`、`/dev/spidev0.1` 已生成；`dtoverlay=nospi10` 只禁用 spi10、不影响 SPI0）：

```bash
sudo cp /boot/firmware/config.txt /boot/firmware/config.txt.bak-$(date +%F-%H%M)
sudo sed -i 's/^#dtparam=spi=on/dtparam=spi=on/' /boot/firmware/config.txt
grep -n 'dtparam=spi=on' /boot/firmware/config.txt
sudo reboot
# 重启后
ls -l /dev/spidev0.0
.venv/bin/python -m pip install spidev
```

也可以用 `sudo raspi-config`（Interface Options -> SPI -> Yes）达到同一效果；改完必须重启。SPI 用 mode 0：先 4 MHz 确认 WHO_AM_I/FIFO，再 8 MHz，稳定后再试 24 MHz。

## 2026-12-25 首次上电验证

接线：模块右排 6 针（3V3/GND/SCL/SDA/CS/AD0）用 1×6 母头杜邦线接 Pi 物理 Pin 1/6/23/19/21/24；INT1 也已接 Pin 22/GPIO25（GPIO25 为 input/pull-down；当前轮询驱动不使用中断，保留接线不影响 SPI）。`vcgencmd get_throttled` = `0x0`，系统日志无 SPI 报错。

| 测试 | 结果 |
|---|---|
| 4 MHz 开机自动探针 | `WHO_AM_I=0xE9`，`samples=6426/2 s`；FIFO backlog/overflow/header/short/truncated 全 0，`max_fifo_count=22`；`PROBE_EXIT=0` |
| 8 MHz 2 s | `samples=6433/2 s`，FIFO 全 0 错误，`max_fifo_count=54`，exit 0 |
| 8 MHz 10 s `--period-ms 5 --stats` | `samples=32151/10 s`，`rate=3214.89 Hz`；FIFO 全 0 错误，`max_fifo_count=28`，`backlog=0`；`loop_interval_ms p50=5.000 p95=5.011 p99=5.260 max=9.154`；`read_duration_ms p50=0.578 p95=0.760 p99=1.463 max=8.952`；`spi_fifo_data count=4585 p50=0.053 p95=0.326 p99=0.375 max=4.807 ms` |
| 24 MHz 2 s | `samples=6427/2 s`，FIFO 全 0 错误，`max_fifo_count=41`，exit 0 |

**FIFO 时间戳修复（2026-12-25，含上电复位回归）**：首轮实测发现 `sensor_timestamp` 原始增量恒为 0（`zero=32164/32165`）。完整根因有两层：

1. 需要 `FIFO_CONFIG4`（`0x22`）bit1 `TMST_FSYNC_EN=1` 才会把时间戳写入 16 字节记录；`TMST_WOM_CONFIG`（`0x23`）bit5 `TMST_RESOL=1` 把分辨率设为 16 µs/tick（默认 1 µs 时 16 位仅 65.5 ms 回绕；16 µs 为 1.048 s，覆盖 2 KB FIFO 的 40 ms 窗口）。
2. 芯片的硬件时间戳计数器由 **IPREG TOP1 `0xA258` bit0** 使能；该位在掉电/重启后复位为 0。只写 `0x22/0x23` 时，短暂运行可能因之前写过的 `0xA258=1` 仍有效而正常；整机重启后会再次全 0。**不能**用直接地址 `SMC_CONTROL_0`（`0x58`）bit0 代替：实测 `0x58=0x05` 时 raw 仍全 0，写 `0xA258=0x61` 后立即恢复；`0x58` 保持默认 `0x04`。

最终驱动 `_configure()` 每次 start 都读-改-写 `0xA258 |= 0x01`，并保留 `0x22/0x23` 配置；`_parse()` 按批内原始时间戳有符号 16 位差分重建 `timestamp_ns`（自然处理 1.048 s 回绕），最后一条用读完成时刻的 host `CLOCK_BOOTTIME` 锚定；raw 全 0 或非严格递增时回退 ODR 等间隔锚定并计 `timestamp_fallback_batches`。

2026-12-25 21:38 整机重启后曾复现 raw 全 0；21:52 恢复 `0xA258` 写后，用“先写回 `0xA258=0x60` 模拟上电复位，再 start”验证：`A258` 变为 `0x61`，raw 时间戳立即递增。8 MHz 2 s 探针：`samples=6441/2 s`、FIFO 全 0 错误、`fallback=0`；5 次 1 s 复测 `fallback` 也均为 0（刚恢复后的第一次 2 s 探针曾出现 1 次首启回退，之后未复现，属首启首个小批回退，不影响稳态）。10 s `--period-ms 5 --stats`：`samples=32158/10 s`、`rate=3215.35 Hz`、FIFO 全 0 错误、`max_fifo_count=46`、`timestamp_fallback_batches=0`、`effective_ratio=1.0`、`delta_raw min/p50/max=19/20/20`、`zero_delta_count=0`、`wrap_count=10`；`loop_interval_ms p50=4.999 p95=5.055 p99=6.949 max=20.74`；`read_duration_ms p50=0.674 p95=1.237 p99=4.472 max=20.723`；`spi_fifo_data p99=0.523 p99.9=4.335 max=11.506 ms`；`sample_timestamp host_span_ms=10003.137`、`max_gap_ms=4.342`、`gaps_over_1.5x_odr=62`（主要为批边界 host 读调度抖动；批内 raw 间隔 19–20 tick 稳定）。本次尚未再重启，**下一次真实断电/重启后仍需确认 `A258=0x61` 且 `fallback=0`**。

日志：`/home/chenai/桌面/深度/imu_boot_probe.log`（4 MHz 开机探针）、`/home/chenai/桌面/深度/imu_probe_8mhz_stats_20261225.log`、`/home/chenai/桌面/深度/runs/imu_ts_fix_8mhz_10s.json`（首次修复 10 s）、`/home/chenai/桌面/深度/runs/imu/after_fix_8mhz_10s.json`（恢复 `0xA258` 后 10 s）。临时开机探针服务已移除，配置备份保留。

结论：接线/供电/SPI0/WHO_AM_I/FIFO/硬件时间戳读取正常；4/8/24 MHz 均可读。**尚未做轴映射/零偏/温漂/相机-IMU 时间对齐标定，也未接入 VIO/导航。**

## 探针

合成源，不需要硬件：

```bash
cd raspberry-pi   # 或你的仓库 clone 目录
.venv/bin/python -m pi.tools.imu_probe --backend synthetic --seconds 1
```

真实模块：

```bash
# 2027-01-01 当前接线：4 MHz 稳定；8 MHz 曾 WHO/FIFO 错，先别升
.venv/bin/python -m pi.tools.imu_probe \
  --backend icm45686 --spi-bus 0 --spi-cs 0 --speed-hz 4000000 --seconds 2
```

探针会先读 `WHO_AM_I`（寄存器 `0x72`，ICM-45686 应为 `0xE9`），再配置
±32 g / ±4000 dps、3200 Hz FIFO，读 16 字节记录并打印最后一条加速度/角速度。
如果报 `WHO_AM_I` 不对，先查 CS、SPI 模式、3.3 V 和地线，不要继续改量程。

做时序/抖动与 SPI 事务评估（判断是否需要处理总线竞争/RT）：

```bash
# 离线自检
.venv/bin/python -m pi.tools.imu_probe --backend synthetic --seconds 2 --period-ms 5 --stats
# 真实模块：空载/重载各跑一次，比较 timing 字段；--max-fifo-records 可测 16/32/64/128
.venv/bin/python -m pi.tools.imu_probe --backend icm45686 \
  --spi-bus 0 --spi-cs 0 --speed-hz 4000000 --seconds 30 --period-ms 5 \
  --max-fifo-records 64 --stats --json
```

输出 `timing` 里的 `loop_interval_ms / sleep_jitter_ms / read_duration_ms / spi_reads / batch_size / sensor_timestamp` 和 `fifo` 的溢出/backlog；重点看 `fifo_data` SPI 事务耗时 p99/max 与 `effective_ratio`。完整方法、FIFO 预算、Pi 5 RP1/PCIe 风险与 RT 决策路径（官方已有预编译 RT，但 Pi 5 无 `bcm2712_rt_defconfig`，RT 不解决 SPI 事务尾部）见 [imu_timing.md](imu_timing.md)。

## 配置

```yaml
imu:
  enabled: true
  backend: icm45686
  spi_bus: 0
  spi_cs: 0
  spi_speed_hz: 4000000
  odr_hz: 3200
  accel_range_g: 32
  gyro_range_dps: 4000
  max_fifo_records: 64
  gyro_ui_lpf: "odr/32"     # bypass|odr/4|odr/8|odr/16|odr/32|odr/64|odr/128
  accel_ui_lpf: "odr/32"    # 3200 Hz ODR 时 odr/32 = 100 Hz；bypass 关闭
```

当前 ICM 后端只支持 3200/6400 Hz、±32 g、±4000 dps；FIFO 每条 16 字节，
2 KB FIFO 最多 128 条。`max_fifo_records` 限制单次读取量，避免一次 SPI
事务过长。

配置时会显式写 `INTF_CONFIG0`（`0x2C=0x40`）：FIFO 计数按记录而不是字节，
传感器字段按小端解析；这两点与驱动里的 16 字节记录格式一致。时间戳配置为
`FIFO_CONFIG4`（`0x22`）bit1 `TMST_FSYNC_EN=1`（插入 16 位时间戳字段）+
`TMST_WOM_CONFIG`（`0x23`）bit5 `TMST_RESOL=1`（16 µs/tick）+ **IPREG TOP1
`0xA258` bit0=1**（硬件时间戳使能；每次 start 重写，掉电复位后必须恢复）。
直接地址 `SMC_CONTROL_0`（`0x58`）的 bit0 不是等价使能；只写 `0x58=0x05`
时时间戳字段仍为 `0x0000`。

### UI 低通滤波与噪声（2026-12-25 新增）

ICM-45686 的陀螺/加速度计自带 UI 低通滤波器，由 IPREG 寄存器控制：
`GYRO_UI_LPFBW`（`0xA4AC`，bits2:0）和 `ACCEL_UI_LPFBW`（`0xA583`，bits2:0）。
编码：`000` bypass、`001` ODR/4、`010` ODR/8、`011` ODR/16、`100` ODR/32、
`101` ODR/64、`110` ODR/128；3200 Hz ODR 时分别对应 800/400/200/100/50/25 Hz。
驱动在传感器仍关闭时读-改-写这两个寄存器（保留 gyro bit7 `HPF bypass` 和保留位），
配置项为 `imu.gyro_ui_lpf` / `imu.accel_ui_lpf`，默认都是 `odr/32`（100 Hz）；
`bypass` 可恢复原始噪声。

实测（工作区根 `../runs/opt_20261225/imu_noise/`）：

- **反平衡 ABBA**（4×2 s bypass 与 4×2 s 100 Hz 交错，桌面 DSH 负载下，8 MHz/
  3200 Hz；每段 1 ms 轮询）：加速度计三轴 std 中位数从
  `0.0435/0.0449/0.0443` 降到 `0.0195/0.0208/0.0189 m/s²`（约降 52–57%）；
  陀螺三轴 std 中位数从 `0.00619/0.00376/0.00499` 降到
  `0.00386/0.00216/0.00226 rad/s`（约降 38–55%）。所有段 `overflow_events=0`、
  `timestamp_fallback_batches=0`、`max_fifo_count<=58`；逐轴原始 JSON 见
  `abba_*.json`。
- **较早的单段 8 s 测量**（负载较低时）：bypass 加速度计 std 约
  `0.0476/0.0489/0.0451`、陀螺约 `0.00399/0.00333/0.00380`；100 Hz 时
  加速度计约 `0.0194/0.0202/0.0183`、陀螺约 `0.00165/0.00126/0.00146`。
  50 Hz/25 Hz 可进一步降噪，但一阶群延迟更长（约 3.2/6.4 ms），默认不启用。
- **生产路径复验**（`configs/default.yaml` → `build_imu` → 驱动）：寄存器实际为
  `0xA4AC=0x84`（bit7=1 保留 + LPF=100 Hz）、`0xA583=0x04`、`0xA258=0x61`。
  3 s `imu_probe --period-ms 1`：`samples=9661`、FIFO 全 0 错误、
  `timestamp_fallback_batches=0`、`effective_ratio=1.0`、raw delta 19/20/20、
  `wrap_count=3`；3 s 硬件 `imu_stream --rate-hz 200`：`samples_read=9660`、
  `samples_published=604`（200 Hz）、FIFO `overflow_events=0`、`max_fifo_count=45`。
- **限制/待验证**：以上是**静态**噪声与寄存器/时序验证。100 Hz 一阶 LPF 的
  群延迟约 1.6 ms（200 Hz 输出间隔 5 ms；30 fps 帧间隔 33 ms），但尚未用
  转台/手摇做频率响应，也未在真实小车上验证电机振动下的效果；DSH 桌面负载
  本身会带来 CPU/风扇振动，正式装车后应重测。高动态场景可改 `odr/16`
  （200 Hz，群延迟约 0.8 ms）或 `bypass`，然后重新评估噪声与延迟。

## FIFO 批量解析优化（2026-12-28）

`Icm45686._parse` 改为整批 `struct.iter_unpack("<B6hbH")` + 每批只取一次 scale；
`_reconstruct_timestamps` 去掉切片/中间列表。输出样本、`seq`/时间戳/异常文本/计数逐字段不变
（`tests/test_edge_opt_imu_parse.py`，15 项含 300-trial fuzz；`tests/test_edge_opt_service.py`
覆盖 `pi/service.py` capture 统计只首次创建 deque）。

- 真实 FIFO 数据回放（6 轮交替）：解析+时间戳 **3.56 → 2.38 µs/sample（1.50×）**，
  2240 样本/批中位 7.98 → 5.33 ms；3200 Hz 下约省 3.8 ms CPU/s。
- 在线同进程交替：解析 **5.71 → 4.23 µs/sample（1.35×）**，解析占 IMU 线程 CPU
  36.7% → 32.9%；整进程 CPU 被启动/SPI ioctl 与桌面负载噪声淹没（差异在 ~0.3% 内），
  不宣称整进程收益。JPEG/SPI drain/sleep 语义按约束未改。

## Host 可选姿态与零偏（2026-12-28）

- 新增 `pc/imu/attitude.py`（Mahony 互补滤波，启动静止窗口标定零偏，运行中仅对 tilt 两轴慢积分，
  `axis_map`/`signs` 适配安装方向）；`imu_node --estimate-orientation` 输出姿态四元数与启发式协方差，
  `--remove-gyro-bias` 可独立开启；默认仍输出原始六轴且 `orientation_covariance[0]=-1`。
- 自检：15 s@200 Hz 无偏 RMS(roll,pitch,yaw)≈(4.5e-4, 2.4e-4, 1.0e-3) rad；0.5 s 校准后 yaw RMS 8.6e-4 rad、
  bias_est=(0.030,-0.020,0.040) rad/s；不校准 yaw RMS 0.333 rad；单次 update 约 120 µs。
- 限制：无磁力计，yaw 相对启动且依赖静止校准；轴映射/外参未标定；强机动加速度污染 tilt；
  尚未接 robot_localization/VIO。语义 SLAM 节点可直接使用原始 gyro 偏航增量，不需要 `imu_node` 姿态。

## 还没做

- 已能通过 [`imu_stream.md`](imu_stream.md) 的 ZMQ 工具 + Host `pc.ros2.imu_node` 发布
  ROS `/imu/data`，但还没有和图像做时间对齐，也未接入 `robot_localization`/Nav2；
  当前 `timestamp_ns` 由 FIFO
  16 位硬件时间戳（16 µs/tick）按批内差分重建，并以读完成时刻的 `CLOCK_BOOTTIME`
  锚定最后一条样本（与相机 `SensorTimestamp` 同域，但**不是曝光时刻**）；批边界
  有读取调度抖动，尚未做相机-IMU 偏移/漂移标定。详见 [imu_timing.md](imu_timing.md)
  （含 FIFO/SPI 事务实测方法与“先测再决定是否 RT”的决策路径）。
- 没有硬件级陀螺零偏、轴对齐、温漂、安装旋转标定；Host 的 `--remove-gyro-bias`/`--estimate-orientation` 只是可选软件估计，不等同硬件标定。这些要等模块固定到 v6.3.3 托盘/底盘后再做。**模块在托盘中已随固定部分旋转 90°**：IMU 的 X/Y 轴相对相机也转 90°（Z 轴不变），装好后必须按实物丝印记录轴方向并重新标定，不要假定与机体系一致。
- 没有 VIO/IMU 融合；OpenVINS/VINS-Fusion 需要连续图像、IMU 和相机-IMU 外参；
  `/imu/data` 默认是原始六轴（无姿态），打开 `--estimate-orientation` 才有启发式姿态与协方差；
  语义 SLAM 的偏航融合已可选接入，但与相机时间偏移/漂移标定、真实底盘 EKF 仍未验收。
- 已启用 ICM 片内 UI LPF（默认 100 Hz，`odr/32`）并验证静态噪声下降、FIFO/
  时间戳/200 Hz 流不变；动态频率响应、真实小车振动与相机-IMU 融合效果尚未验证。
- ICM-45686 的 WHO_AM_I、FIFO 头、8 MHz 连续读取与硬件时间戳已在本机验证；
  轴方向（模块随托盘旋转 90°，且元件朝下时 Z 轴方向需实测确认）、零偏、
  温漂和安装外参尚未标定，不要直接接 VIO/控制。
