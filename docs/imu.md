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

本项目实际使用的是 **12 针 ICM-45686 模块**（PCB 15.14×15.34 mm，内侧圆孔 2×6、Pitch 2.54 mm、排距 10 mm；外圈邮票孔暂不使用）。模块一面是元件（传感器/晶振/阻容），另一面是空面丝印；按 `hardware/v6_imu_bar/` 的安装方式：**空面朝上、元件朝下、排针焊在空面朝上**，只焊内侧圆孔排针。

空面丝印（照片核对，实际以你的板子为准）：左列 `NC / INT2 / INT1 / SCX / SDX / CLK_CTL`，右列 `3V3 / GND / SCL / SDA / CS / AD0`。
卖家引脚说明给出的是“I2C 或 SPI 复用”命名：SPI 模式下 `SCL=SCLK`、`SDA=MOSI`、`AD0=MISO`、`CS=片选`。

| 模块丝印 | Raspberry Pi 5 | 说明 |
|---|---|---|
| 3V3 | 3.3 V | **只能 3.3 V 供电，不要接 5 V**；以实物丝印为准 |
| GND | GND | 就近去耦 |
| SCL | GPIO11 / SPI0 SCLK | SPI 时钟 |
| SDA | GPIO10 / SPI0 MOSI | SPI 主机输出 |
| AD0 | GPIO9 / SPI0 MISO | SPI 主机输入（I2C 模式下是地址选择） |
| CS | GPIO8 / SPI0 CE0（`/dev/spidev0.0`） | 片选 |
| INT1 | 可选；当前轮询 FIFO，不接也能跑 | 中断 |
| NC / INT2 / SCX / SDX / CLK_CTL | 先不接 | INT2=CLK_IN，SCX/SDX=扩展 I2C，CLK_CTL=时钟控制；当前轮询不用 |

> **注意**：卖家文字里可能写 VCC 5V / 3V3 二选一，但本模块实物丝印是 3V3 且无 VCC 焊盘；接 5 V 可能损坏芯片，按 3.3 V 接。探针只验证 SPI 轮询，不依赖 INT1/INT2。

建议先把模块装进 v6 托盘干装确认高度/排针方向（见 `hardware/v6_imu_bar/README.md`），再用杜邦线或排针转接做探针；不要带电插拔。

先启用 SPI：

```bash
sudo raspi-config   # Interface Options -> SPI -> Yes，然后重启
ls -l /dev/spidev0.0
.venv/bin/python -m pip install spidev
```

SPI 先用 8 MHz、mode 0；确认 WHO_AM_I 和 FIFO 稳定后再试 24 MHz。
线尽量短，3.3 V 和 GND 就近去耦。

## 探针

合成源，不需要硬件：

```bash
cd raspberry-pi   # 或你的仓库 clone 目录
.venv/bin/python -m pi.tools.imu_probe --backend synthetic --seconds 1
```

真实模块：

```bash
.venv/bin/python -m pi.tools.imu_probe \
  --backend icm45686 --spi-bus 0 --spi-cs 0 --speed-hz 8000000 --seconds 2
```

探针会先读 `WHO_AM_I`（寄存器 `0x72`，ICM-45686 应为 `0xE9`），再配置
±32 g / ±4000 dps、3200 Hz FIFO，读 16 字节记录并打印最后一条加速度/角速度。
如果报 `WHO_AM_I` 不对，先查 CS、SPI 模式、3.3 V 和地线，不要继续改量程。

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

- 没有把 IMU 样本发布到 ROS，也没有和图像做时间对齐；`timestamp_ns` 是 Pi
  读 FIFO 的时间，不是曝光时刻。
- 没有陀螺零偏、轴对齐、温漂、安装旋转标定；这些要等模块固定到 v6 托盘/底盘后再做。模块丝印的 X/Y/Z 轴方向需按实物记录，不要假定与机体系一致。
- 没有 VIO/IMU 融合；OpenVINS/VINS-Fusion 需要连续图像、IMU 和相机-IMU 外参。
- ICM-45686 的寄存器序列参考公开 ArduPilot 驱动，**尚未在本项目硬件上验证**；
  第一次上机只做探针和静态 1 g 检查，不要直接接 VIO。
