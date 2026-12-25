# IMU 接口（ICM-45686）

这一层只定义 IMU 数据接口、SPI 传输和一个可运行的探针；还没有接进
`pi.service` 的采集线程，也没有做 VIO、时间对齐或标定。默认 `imu.enabled=false`，
不启动任何 IMU 线程，现有双目行为不变。

## 数据接口

样例单位固定为 SI：

- 加速度：m/s²，机体系 x 前、y 左、z 上；
- 角速度：rad/s，同一机体系；
- `timestamp_ns`：Pi 读到该批数据的时间；
- `sensor_timestamp`：芯片 FIFO 里的原始 16 位时间戳，只用于相对排序/诊断，
  目前没有换算成纳秒。

`pi/imu/base.py` 定义 `ImuSample`、`ImuInfo` 和 `ImuBackend` 协议；
`pi/imu/synthetic.py` 是离线用的静止 1 g 源。

## 接线

本项目实际使用的是 **12 针 ICM-45686 模块**（PCB 15.14×15.34 mm，内侧圆孔 2×6、Pitch 2.54 mm、排距 10 mm；外圈邮票孔暂不使用）。模块一面是元件（传感器/晶振/阻容），另一面是空面丝印；按 `hardware/v6_imu_bar/` 的安装方式：**空面朝上、元件朝下、排针焊在空面朝上**，只焊内侧圆孔排针。v6.2 托盘的固定部分已整体旋转 90°（两螺钉 x=±9.75 连线沿 X，与两相机基线平行；排针两排改为 y=托盘中心±5、沿 X；托盘单边间隙 0.40 mm）；**模块随之旋转 90°，接线仍按丝印一一对应，但装好后 IMU 的 X/Y 轴相对相机也转 90°，需按实物记录并重标外参**。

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
| INT1 | Pin 22（可选） | GPIO25 | 以后做 FIFO 水位中断；当前轮询 FIFO，不接也能跑 |
| NC / INT2 / SCX / SDX / CLK_CTL | 不接 | — | 悬空；INT2=CLK_IN，SCX/SDX=扩展 I2C，CLK_CTL=时钟控制；当前轮询不用 |

![ICM-45686 12 针模块 → Raspberry Pi 5 GPIO 接线设计](../hardware/v6_imu_bar/imu_pi5_wiring.png)

> 图是接线设计稿（2026-12-24），尚未接实物验证；画的是逻辑映射与物理 Pin 号，实物方向/丝印以模块和 Pi 板为准。

> **注意**：卖家文字里可能写 VCC 5V / 3V3 二选一，但本模块实物丝印是 3V3 且无 VCC 焊盘；接 5 V 可能损坏芯片，按 3.3 V 接。探针只验证 SPI 轮询，不依赖 INT1/INT2。

建议先把模块装进 v6.2 托盘干装确认高度/排针方向（见 `hardware/v6_imu_bar/README.md`），再用 **右排 1×6 母头杜邦线**（或 6 根母对母杜邦线）做探针——模块排距 10 mm 不能直插 Pi 40-pin；**不要用 2×6 一体母座**（会碰两排针间的小压板）。不要带电插拔。接线前用万用表确认 Pi Pin1/Pin17 对 Pin6/9 为 3.3 V、Pin2/4 是 5 V，不要凭排针位置猜。

> v6.2 已按反馈把托盘间隙从 0.10 放宽到 **0.40 mm/边**（总 0.8），定位盲孔改为 **Ø2.0 深 4.0**（z=5.9–9.9；y=托盘中心±5，x=±1.27/±3.81/±6.35），兼作 PCB 定位/防转；支撑条托边 1.2。短端 **3.2 mm** 若指总长（穿 1.2 板后伸出 2.0），针尖 z=9.0、伸入孔 0.9（余 3.1）；若指插板后伸出 3.2，针尖 z=7.8、伸入 2.1（余 1.9），孔深都够。长端 **6 mm** 朝上、上方开放无遮挡。装板时先让 12 根短针对准盲孔，再让板边落到前后支撑条上。 v6.2 保留镜头/立板/排线槽**整组 +4 上移**（镜头 z=30、槽前口 14.5–18.0 / 后口 12.0–15.5），槽截面与到镜头中心距离同旧版；IMU 托盘/压板不随之上移（仍 z=8 起）。

接线注意：

- 线尽量短（建议 ≤10 cm）；SCLK/MOSI 与 GND 并走/就近回流；杜邦线过长或干扰大时先降到 2–4 MHz。
- 模块 3V3–GND 就近加 100 nF（可并 10 µF）去耦；如波形振铃/误码，SCLK/MOSI 串 22–33 Ω。
- 排母/杜邦线做应力释放，避免拉弯排针或压到相机 FPC；v6.2 托盘只托板边 1.2mm，板下净空 3.0mm、定位台顶 z=9.9（板底下方 1.1mm）给焊点/元件留空，短针落入深 4.0mm 盲孔；长针 6mm 朝上不要压到相机 FPC。模块在托盘中随固定部分旋转 90°，两螺钉 x=±9.75 连线沿 X，与两相机连线（基线80）平行。
- 只焊内侧圆孔 2×6 排针（长端 6mm 朝上、短端约 3.2mm）；外圈邮票孔、NC/INT2/SCX/SDX/CLK_CTL 悬空。

先启用 SPI0（当前 2026-12-24 检查：`/boot/firmware/config.txt` 里的 `#dtparam=spi=on` 还是注释状态，`dtoverlay=nospi10` 只禁用 spi10、不影响 SPI0；`/dev/spidev*` 尚未生成）：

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

## 探针

合成源，不需要硬件：

```bash
cd raspberry-pi   # 或你的仓库 clone 目录
.venv/bin/python -m pi.tools.imu_probe --backend synthetic --seconds 1
```

真实模块：

```bash
# 先 4 MHz 确认 WHO_AM_I/FIFO，再升到 8 MHz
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
  --spi-bus 0 --spi-cs 0 --speed-hz 8000000 --seconds 30 --period-ms 5 \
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
  spi_speed_hz: 8000000
  odr_hz: 3200
  accel_range_g: 32
  gyro_range_dps: 4000
  max_fifo_records: 64
```

当前 ICM 后端只支持 3200/6400 Hz、±32 g、±4000 dps；FIFO 每条 16 字节，
2 KB FIFO 最多 128 条。`max_fifo_records` 限制单次读取量，避免一次 SPI
事务过长。

配置时会显式写 `INTF_CONFIG0`（`0x2C=0x40`）：FIFO 计数按记录而不是字节，
传感器字段按小端解析；这两点与驱动里的 16 字节记录格式一致。

## 还没做

- 没有把 IMU 样本发布到 ROS，也没有和图像做时间对齐；当前 `timestamp_ns` 以
  `CLOCK_BOOTTIME` 主机时间（与相机 `SensorTimestamp` 同域）从读完成时刻按 ODR
  锚定，**不是曝光时刻**；FIFO 原始时间戳只存 `sensor_timestamp`，尚未换算成 ns。
  详见 [imu_timing.md](imu_timing.md)（含 FIFO/SPI 事务实测方法与“先测再决定是否 RT”的决策路径）。
- 没有陀螺零偏、轴对齐、温漂、安装旋转标定；这些要等模块固定到 v6.2 托盘/底盘后再做。**模块在 v6.2 托盘中已随固定部分旋转 90°**：IMU 的 X/Y 轴相对相机也转 90°（Z 轴不变），装好后必须按实物丝印记录轴方向并重新标定，不要假定与机体系一致。
- 没有 VIO/IMU 融合；OpenVINS/VINS-Fusion 需要连续图像、IMU 和相机-IMU 外参。
- ICM-45686 的寄存器序列参考公开 ArduPilot 驱动，**尚未在本项目硬件上验证**；
  第一次上机只做探针和静态 1 g 检查，不要直接接 VIO。
