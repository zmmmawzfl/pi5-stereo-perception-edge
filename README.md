# Pi 5 Stereo Perception — Edge

> 面向机器人感知的双 IMX219 采集端：双实例采集、时间戳相位锁定、ZMQ 推流与无损录制。

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%205-C51A4A?logo=raspberrypi&logoColor=white)
![Camera](https://img.shields.io/badge/Camera-2%C3%97%20IMX219-555555)

![双 IMX219 实机采集](docs/images/camera_check.jpg)

这是**双仓库双目感知系统**的边缘端（Edge）。主机端负责校正、SGBM、点云、物体 3D 与 ROS 2 输出：

- **Host / PC 端**：[`pi5-stereo-perception-host`](https://github.com/zmmmawzfl/pi5-stereo-perception-host)

两端通过 ZMQ + `SDP1` 协议通信；本仓库**不做** SGBM、点云或 ROS 2。

---

## 1. 它解决什么问题

两个 CSI 相机各自能出图，不等于能拼成立体对：

- 两台相机的启动相位是随机的，直接配对会差半帧到两帧；
- 简单按“先收到左、再收到右”配对，会在掉帧时错位；
- 时间戳差很小也不代表曝光同步，最终要看运动场景的 SGBM 抖动。

本仓库把这三件事分开处理：

1. **按 `pair_id` 配对**，不靠到达顺序；
2. **P 环调从动相机的 `FrameDurationLimits`**，把 `SensorTimestamp` 差压到亚毫秒；
3. **把时间戳、帧、同步状态一起送出去**，让主机端能判断这一对能不能用。

## 2. 系统位置

```mermaid
flowchart LR
    subgraph Pi["Raspberry Pi 5 · 本仓库"]
        L[IMX219 / cam0] --> CAP[Picamera2 双实例<br/>1640×1232 · 15 fps]
        R[IMX219 / cam1] --> CAP
        CAP --> SYNC[PhaseLockController<br/>FrameDurationLimits]
        SYNC --> PUB[ZMQ PUB :5555<br/>SDP1 + JPEG/raw + 时间戳<br/>推流前可缩到 640×480]
    end

    subgraph Host["macOS / PC · Host 仓库"]
        SUB[ZMQ SUB] --> RECT[校正]
        RECT --> SGBM[SGBM 自动视差 / ROI / scale]
        SGBM --> FUSE[LR + 路由（纹理门可选）]
        FUSE --> OBJ[检测 + 物体 3D]
        FUSE --> CLOUD[体素点云]
        OBJ --> OUT[PLY / JSON / ROS 2]
        CLOUD --> OUT
    end

    PUB -->|SDP1 / pair_id| SUB
```

## 3. 功能

- **双 IMX219 采集**：两个 Picamera2 实例请求 `RGB888`，给 OpenCV 的实际内存顺序是 BGR；[通道验证与旧数据说明](docs/rig_check.md)。`buffer_count>=3`；主线 **1640×1232@15 fps**（保视场），也支持 640×480@30；
- **时间戳同步**：P 控制环微调从动相机帧周期，不需要外部触发线；
- **配对与重组**：`pair_id` + 左右 `SensorTimestamp`，Host 端按 id 重组；
- **ZMQ 推流**：默认 JPEG 帧 + JSON header（可切 `raw_bgr8`），帧端口 `5555`，时间戳旁路 `5556`；
  主线在推流前把 1640 缩到 **640×480**（`stream.width/height`），jpeg 约 **48.7 KB/帧**；
- **无损录制**：PNG 序列 + `pairs.jsonl`，用于离线标定/复算；
- **第一天基线**：时间戳差中位数/IQR、P 环前后对比、坏对统计；
- **合成/回放后端**：没有相机也能跑通采集、配对、推流、统计链路。

## 4. 当前状态

| 能力 | 状态 | 说明 |
|---|---|---|
| 双 IMX219 枚举 | ✅ 实测 | `rpicam-hello` 看到 cam0/cam1（2026-11-27） |
| 双实例同时采集 | ✅ 实测 | 1640×1232@15（主线）与 640×480@30 都能成对出图 |
| 时间戳 P 环 | ✅ 实测 | 线程采集 + 最近帧配对：1640×1232@15 下 15.0 fps、0 drop、skew 中位 **<0.1 ms**；旧串行实现的历史问题见 §10 |
| ZMQ 推流 / 录制 | ✅ 实测（Mac 直连） | 千兆 943 Mbps；主线 640 降采样 jpeg **48.7 KB/帧**；采集 1200 对 0 丢、推流线程发出 2396/2398 帧 |
| 刚性固定 / 基线 | ✅ 已完成 | v4 支架已打印装配；卡尺量光心距 **80 mm**，`rig_check` 用画面里棋盘反推 **81.2 mm** |
| 真实标定 | ✅ 已完成 | fpc_down 新件 18 对（Host 端标定）：1640 **RMS 0.542 px / B 80.090 mm**；640 **0.204 px / B 79.993 mm** |
| 运动/曝光同步 | ⚠️ 时间戳已同步，曝光未测 | 15 fps、0 drop、skew 中位 <0.1 ms；曝光起始/滚动快门仍需运动纹理板验证 |

**83 个单元测试**（含两眼 BGR、JPEG 和 raw 线格式回归）：

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

## 5. 硬件与环境

| 项 | 建议 |
|---|---|
| 主机 | Raspberry Pi 5，8 GB 优先（4 GB 推流时余量偏紧） |
| 相机 | 2× IMX219，CSI 排线注意 cam0/cam1 方向；支架见 [hardware/README.md](hardware/README.md) |
| 电源 | 官方 27 W USB-C PD |
| 散热 | 主动风扇 + 散热片（采集 + 编码会持续占 CPU） |
| 系统 | Raspberry Pi OS 64-bit Bookworm |
| 网络 | 千兆网线直连 PC 或交换机，避免 WiFi |

`/boot/firmware/config.txt` 中需要两个相机 overlay：

```ini
camera_auto_detect=1
dtoverlay=imx219,cam0
dtoverlay=imx219,cam1
```

改完重启，再跑 `rpicam-hello --list-cameras`。两个相机都报 `Rotation=180`；如果画面方向不合适，采集/校正前统一转 180°。

## 6. 快速开始

### 6.1 安装

```bash
git clone https://github.com/zmmmawzfl/pi5-stereo-perception-edge.git
cd pi5-stereo-perception-edge

sudo apt install -y python3-opencv python3-picamera2 python3-zmq
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

### 6.2 无相机自检（合成后端）

```bash
# 消息协议 + 同步环测试
.venv/bin/python -m unittest discover -s tests -t .

# 合成时间戳基线
.venv/bin/python -m pi.tools.timestamp_baseline \
    --backend synthetic --frames 100 --out runs/day1_synthetic.json

# 录一段回放数据给 Host 端
.venv/bin/python -m pi.tools.record_pairs \
    --backend synthetic --frames 6 --out data/recordings/synth6
```

### 6.3 真实相机

```bash
rpicam-hello --list-cameras

# 先确认两张图都能出；cam1 若发虚再手动调焦（2026-11-27 已装好并调过）
rpicam-still --camera 0 --width 640 --height 480 --nopreview -t 500 -o /tmp/cam0.jpg
rpicam-still --camera 1 --width 640 --height 480 --nopreview -t 500 -o /tmp/cam1.jpg
```

相机已装到 fpc_down 支架（2026-12-02 换件）；v4 的旧标定已失效。**换支架、动过镜头或拆装模组后必须重跑**
`python -m pi.tools.rig_check` 与标定，不能沿用旧 npz。
装配体检与采标定板（主机端标定见 Host 仓库 `docs/calibration_capture.md`）：

```bash
# 装配体检：用画面里的棋盘/纹理判基线轴、装反、并反推基线长度
.venv/bin/python -m pi.tools.rig_check --width 1640 --height 1232 --fps 15 --frames 20 --ignore-skew

# 采标定板：当拍当验，覆盖 8/9 格且棋盘占宽 ≥35% 才收工；fpc_down 不要 --rotate
.venv/bin/python -m pi.tools.capture_calib \
    --out data/recordings/calib_board --target 20 --min-cells 8 --min-fill 0.35
```

### 6.4 时间戳基线

```bash
# 不控制：记录两台相机的原始相位差
.venv/bin/python -m pi.tools.timestamp_baseline \
    --frames 100 --out runs/day1_raw.json

# 开 P 环：对比收敛前后
.venv/bin/python -m pi.tools.timestamp_baseline \
    --frames 200 --with-control --out runs/day1_locked.json
```

### 6.5 启动采集服务

先启动 Host 端接收器，再启动 Pi（ZMQ PUB 不保留历史，慢加入会丢首帧）：

```bash
# Pi
.venv/bin/python -m pi.service \
    --config configs/pi_stream640.yaml \
    --record-root data/recordings/run1 \
    --duration 30

# Host（另一个仓库/机器）
python -m pc.receive.record_pairs \
    --endpoint tcp://<PI_IP>:5555 \
    --out data/recordings/day1 --max-pairs 100
```

服务启动阶段会丢弃尚未对齐的帧（`dropped`）。动态档用
`configs/pi_stream640_live.yaml`（`max_skew_ms: 30`、`min/max_frame_us: 64667/68667`）：
左右各一个采集线程，主线程按 `SensorTimestamp` 选最近一对。实测 15.0 fps、0 drop、skew 中位 <0.1 ms。
静态采集仍可用 `configs/pi_stream640.yaml`（门限 1000 ms）。

IMX219 mode 4（1640×1232 全视场 2×2）规格支持 0.1–40 fps，30/40 fps 不是硬件上限。
`configs/pi_stream640_live30.yaml` 是 30 fps 实验档：10 s 实测 301 对、30.0 fps、0 drop、
skew 中位 0.019 ms。`configs/pi_stream640_live40.yaml` 是 40 fps 上限档：10 s 实测 400 对、
40.0 fps、0 drop、skew 中位 -0.087 ms；640 JPEG 推流 32.2 KB/帧、0 丢。
但 30 fps 曝光预算 33.3 ms、40 fps 只有 25 ms，低光墙（实测 0.35 lux）会更暗；
Host 侧单管线也来不及处理（Mac 单帧 48–52 ms），30/40 fps 都不要当默认交付档。

两条与“归因”有关的实现细节：

- **推流默认在工作线程里编码+发送**（`stream.publish_threaded: true`，队列 `publish_queue: 2`）。
  队列满时丢**最旧**的待发帧、保留最新的，采集循环不会被 900 KiB/帧的 raw 拖慢；
  想回到同步发送（便于逐帧调试）就设 `stream.publish_threaded: false`；
- 统计 JSON 里的 `power` 字段来自 `vcgencmd get_throttled`：出现欠压/降频会在 stderr 打印一行告警，
  掉帧排查时先看它——**供电不足会直接表现成 skew 变大、帧率下降甚至整机掉电**。

`--backend synthetic` 也按 `camera.fps` **阻塞出帧**（`SyntheticBackend(realtime=True)`），
所以没有相机时跑出来的 fps/skew/丢帧统计同样是可信的；单元测试里可以传 `realtime=False` 关掉。

## 7. 数据协议

```text
MAGIC "SDP1" | header_len: uint32 LE | header: JSON | payload: JPEG/raw
```

关键字段：

| 字段 | 含义 |
|---|---|
| `pair_id` | 左右帧的配对键，绝不按到达顺序拼 |
| `left.sensor_ts_ns` / `right.sensor_ts_ns` | 两台相机的 `SensorTimestamp` |
| `seq` | 本端采集序号 |
| `width` / `height` / `enc` | 图像尺寸与实际载荷编码 |

端口：帧 `5555`，时间戳旁路 `5556`。完整契约见 [docs/interfaces.md](docs/interfaces.md)。

## 8. 目录

```text
raspberry-pi/
├── pi/
│   ├── capture/        # Picamera2 / synthetic / replay
│   ├── sync/           # PhaseLockController + 仿真
│   ├── stream/         # ZMQ PUB / 文件落盘 / Tee
│   ├── service.py      # 采集 → 同步 → 推流/录制
│   └── tools/          # 时间戳基线、录制、capture_calib、rig_check
├── shared/             # SDP1、配置、统计、合成场景、录制格式
├── configs/            # default / pi / pi_stream640（1640 采集 + 推流缩 640，主线）
├── hardware/           # 参数化双目支架 + 60/80/100 mm STL
├── tests/              # Pi 侧 unittest
└── docs/               # 第一天、接口、联调、相机检查
```

## 9. 实测记录

2026-11-04，Pi 5 + 2× IMX219，640×480@30 fps，未刚性固定：

| 项 | 结果 |
|---|---|
| 未控制时间戳差 | `median 52.7650 ms`，`IQR 0.0025`，`std 0.0043` |
| P 环 200 帧最后 10 帧 | `1.07 → 0.56 ms` |
| P 环最后 50 帧 | `median 3.622 ms`，`min 0.558`，`max 10.793` |
| 收敛时间 | 约 150–200 帧（5–7 s @30 fps） |
| 服务收敛期 | 前 ~131 对判坏对丢弃，之后稳定 |

> 这些是**未固定**状态的数字（2026-11-27 已装 v4 支架，见下一节）。

2026-11-14，Pi 5 ↔ x86 Ubuntu 直连（该 x86 已于 2026-11-28 移除，现役 Mac），640×480，**当时未固定/未标定**：

| 项 | 结果 |
|---|---|
| 网线换 CAT5e 后链路 | **1000 Mb/s** 全双工；TCP 实测 **943 Mbps**（500 MB / 4.45 s） |
| jpeg 300 对 | 600 帧 **0 丢**；左右时间戳差 median **0.218 ms** |
| raw_bgr8 80 对 | 160 帧 **0 丢**，单帧 900 KiB；但左右时间戳差 median **14.9 ms** |
| Pi 侧服务 | 380 对 dropped 80，skew median **0.219 ms**（300 帧后 P 环收敛） |

2026-11-27/28，v4 支架固定 + Mac（10.42.0.190）直连，主线 1640×1232@15 fps：

| 项 | 结果 |
|---|---|
| 装配体检 `rig_check` | 极线残差 **2.52 px**（0.15% 宽）、棋盘反推基线 **81.2 mm**（卡尺 80） |
| 标定（20 对，1640） | RMS **0.634 px**、B **80.196 mm**、f 1230.9 px、极线 0.50 px |
| 标定（同批缩到 640） | RMS **0.241 px**、B **80.195 mm**、f 482.8 px、极线 0.194 px |
| 640 实时档推流 | 15 fps 采集、jpeg 640×480 **48.7 KB/帧**、1200 对 0 丢、skew 中位 −25.6 ms |
| 推流线程 | `publish_threaded: true` 下 2396/2398 帧发出（丢 2 帧，队列满丢最旧） |
| 供电 | `get_throttled = 0x0`，本次开机 0 次欠压 |

> raw 的 14.9 ms 不是链路问题：raw 下边采集边拷贝 900 KiB/帧，P 环未能在 30 fps
> 节奏内收敛（period 一直贴在 33033 µs）。要跑 raw 需先解决采集侧拷贝开销。
> 统计 JSON 里的 `power` 字段记录 `vcgencmd get_throttled`：欠压/降频会打印告警。

## 10. 已知限制 / 路线图

**限制**

- 已用 v4 支架刚性固定（M2 螺钉 + 80 mm 基线）；**动过支架、拆装模组或碰过镜头后必须重跑 `rig_check` 与标定**，旧 npz 不能沿用；
- **旧串行采集 + 40 ms 上限**曾导致 1640×1232 下 P 环不收敛（period 恒 40000 µs、skew 中位 −25 ms）；2026-12-04 已改为线程采集 + 最近帧配对，动态档 15 fps、0 drop；
- P 环只对齐**时间戳**，不保证曝光起始时刻完全一致；
- 推流默认 JPEG over ZMQ（可 `raw_bgr8`），不是 H.264/WebRTC；压缩伪影需在 Host 端量化；
- **供电（2026-11-26 已解决）**：27 W 官方电源已上，`vcgencmd get_throttled` = `0x0`、开机 `Undervoltage detected` 0 次；历史：10 W 电源时长期 `0x50000`，2026-11-14 满载测试整机掉电一次（当时 10 W 电源不建议长时间满载，27 W 已无此限制）。
- **相机探测失败（历史）**：2026-11-15 掉电重启后两路 IMX219 报
  `imx219 10-0010: Error reading reg 0x0000: -121` / `probe with driver imx219 failed`。
  **2026-11-27 已插回并完成标定**；若再出现 `No cameras available`，先查 CSI 排线与 /boot/firmware/config.txt 里的两条 overlay。
- 千兆吞吐已测（943 Mbps），但 raw_bgr8 的采集侧拷贝仍是瓶颈；长时间满载/散热降频未测。

**路线图**

1. 刚性支架 + 两个模组锁死 + `cam1` 调焦；
2. 固定后重测 raw / controlled 时间戳分布；
3. 采 15–25 对棋盘格，交给 Host 端标定；
4. 量化推流压缩对 SGBM 的影响；
5. 用慢速运动纹理板测同步残差的实际几何影响。

## 11. 文档

| 内容 | 位置 |
|---|---|
| 第一天实机清单 | [docs/day1.md](docs/day1.md) |
| 相机检查记录 | [docs/camera_check.md](docs/camera_check.md) |
| H.264 CPU 实测 | [docs/h264_cpu.md](docs/h264_cpu.md) |
| 协议/坐标约定 | [docs/interfaces.md](docs/interfaces.md) |
| 装配体检（基线轴/装反/反推基线） | [docs/rig_check.md](docs/rig_check.md) |
| 两路颜色对不上 | [docs/camera_color.md](docs/camera_color.md) |
| 双目支架/基线选择 | [hardware/README.md](hardware/README.md) |
| Pi↔PC 联调排障 | [docs/runbook.md](docs/runbook.md) |
| Host 端（SGBM/点云/ROS 2） | [pi5-stereo-perception-host](https://github.com/zmmmawzfl/pi5-stereo-perception-host) |

## 12. 说明

- 本仓库是**边缘采集端**，不要在 Pi 上跑 SGBM/点云；
- 640×480 **不是 IMX219 的原生模式**：原生 640 是 1640×1232 网格的 1:1 中心裁切（FOV 只有 39%），
  **不要用它采集**；主线是 1640 采集 + 推流前 `INTER_AREA` 缩到 640。raw BGR 30 fps 约 590 Mbps，默认仍用 JPEG。
  链路预算与建议见 Host 仓库 `docs/transport.md`。
- `.venv` 是 Linux/aarch64 的，不要复制到 Mac；
- 模型权重不在本仓库；Host 端的模型许可见其 README。
