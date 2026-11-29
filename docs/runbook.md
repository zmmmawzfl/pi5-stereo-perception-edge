# Pi ↔ PC 联调运行手册

按顺序做四件事：**最短链路 → 标定 → 在线处理 → 离线复算**。
每一步都有明确的"看到什么才算通"。

> 当前实机是 Pi 5 + 双 IMX219 直连 Mac M2，已完成采集、JPEG、深度、浏览器和 ROS 2 验收。现用 640 推流见[本手册 §3](#pi640-send)；同时看二维与 ROS 点云请按 [Host 共享节点与回环 bridge](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/ros2_foxglove.md#mac-start) 操作，不再起独立在线预览进程。

> **需要恢复 Mac 项目时**：Pi 上的私有快照保留了实机标定和未提交文件，GitHub clone 不含这些数据。先在 Pi 的快照目录执行 `sha256sum -c SHA256SUMS`，再按 [Host 恢复手册](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/mac_project_restore.md) 在 Mac 的空目录试解。

## 0. 一次性准备

**Pi：**

```bash
hostname -I                     # 记下 IP，例如 192.168.1.10
ip -4 addr | grep inet
sudo apt install -y python3-opencv python3-picamera2 python3-zmq
python -c "import cv2, picamera2, zmq; print(cv2.__version__)"
```

**PC：**

```bash
ping <PI_IP>                    # 先确认二层可达
python -c "import cv2, zmq; print(cv2.__version__)"
```

**macOS PC：** 现役 Mac 用原生 robostack Humble 运行共享预览和 ROS 节点，见 [Host 原生安装手册](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/ros2_macos.md)。单独做视觉处理可用 Host 视觉 venv；Docker 是备选，不是必须同时运行的服务。

**端口：** Pi 绑定 `5555`（视频帧）和 `5556`（时间戳旁路）。两端防火墙都要放行 TCP 5555/5556。
PC 是客户端（SUB connect），不需要开放入站。Docker 里访问宿主机用
`host.docker.internal:5555`，不要写 `127.0.0.1`。

## 1. 最短链路：先不要标定

目的：确认"Pi 能发、PC 能按 pair_id 收"。

**Pi：**

```bash
cd /path/to/raspberry-pi
python -m pi.service --config configs/pi.yaml \
    --record-root data/recordings/smoke --frames 300
```

**PC（建议先启动它，SUB 连接后 Pi 再发，避免 PUB/SUB 慢加入丢首帧）：**

```bash
cd /path/to/macos-pc
python -m pc.receive.record_pairs --endpoint tcp://<PI_IP>:5555 \
    --out data/recordings/smoke_pc --max-pairs 100 --idle-timeout 30
```

看到什么才算通：

- PC 端 `summary.json` 里 `emitted > 0`，`orphans ≈ 0`，`duplicates ≈ 0`；
- `ts_diff_ms.median` 有具体数字；
- `data/recordings/smoke_pc/pairs.jsonl` 每行左右文件名都存在，打开看是同一时刻的左右图。

如果 `emitted=0`：先查 Pi 是否真的 bind 成功（`ss -ltnp | grep 5555`）、IP/端口、防火墙。
如果 `orphans` 很多：左右 `pair_id` 没对齐，或 PC 启动太晚错过了同一对的另一侧。

## 2. 标定

### 2a. 采棋盘格（Pi，当拍当验）

先花 30 秒确认两只模组没装反（v4 支架的孔位对称，模组可以 0°/180° 两种装法）：

```bash
# 没有棋盘格就 --board none；有的话顺手反推基线长度（应 80 mm ±25%）
python -m pi.tools.rig_check --out runs/rig_check   # 判据与判读见 docs/rig_check.md
```

- `baseline_along_x`：装对了，往下走。
- `flipped_180`：其中一只模组原地转 180° 重装（两只排线座要朝同一侧）。
- `baseline_along_y`：两只彼此是对的，只是整机侧躺着 —— 立起来再测，不用拆。
- `tilted`：俯仰/滚转不一致，查四角有没有拧到底。
- `too_few_matches`：换有纹理、0.8–1.5 m 的场景重测。

把棋盘格放在 **0.6–0.8 m**（A3 板要占到画面宽的 35% 以上，太小标不出可信参数），
缓慢平移/倾斜，覆盖画面四角和不同距离。**推荐用采集工具而不是裸录**：
它只在两只眼都检出完整 9x6 棋盘时才落盘，并实时提示 3x3 网格里还缺哪个方位
（裸录 150 对、到 PC 上一标定才发现只有 9 对能用，是很常见的返工）。

```bash
python -m pi.tools.capture_calib --out data/recordings/calib_board \\
    --target 20 --attempts 600 --width 1640 --height 1232
```

**开跑之后就要一直挪板**：平移换格子、前后换大小、倾斜换角度。工具每 `--interval 0.4` 秒
才取一帧，就是留给你挪板的；连续跳过 5 次会打印「下一步往哪挪、更近还是更远」。

判重第一层是 `--min-move 20`，
与已存任意一帧的棋盘角点平均位移不足 20 px 的帧会被跳过（静止场景反复按快门
只会存进同一个姿态，标定时等于白拍），打印里会写「和已存帧几乎同一姿态」。
第二层是「同一格 + 同一距离 + 同一倾角」（尺寸差 <12%、朝向差 <8°）；
另外 `--min-cells 8`（默认，对齐 PC 端体检的 8/9 要求）会在收够对数但覆盖格子不够时继续拍，
`--min-fill 0.35` 则要求板的长边至少占画面宽度的 35%，不够就提示「先把板拿近」。

覆盖不够**别删**，补拍缺的格子就行：

```bash
python -m pi.tools.capture_calib --out data/recordings/calib_board --resume
```

`--resume` 先恢复上次已存的姿态（`capture.json` 里每帧 54 个角点，旧版只有四角就逐张重检左图），
打印「已有 N 对、覆盖 M/9 格、最大占宽 X%」，再只补缺的那几格；帧编号接着往下排，不会覆盖旧的。

只想要原始素材（不带检测）时仍可用 `pi.tools.record_pairs --frames 150`。

采完先体检，再标定。**体检和标定都要在 PC（Mac）上跑**：Pi 5 上 `findChessboardCornersSB`
实测 2 分钟不返回（`pc.calib.cli calibrate` 第一步就是它）。体检用 classic 检测器，
Pi 上也能跑，命令见 [Host 标定手册](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/calibration_capture.md)。

### 2b. 在 PC 上直接标定（无需手工分左右目录）

```bash
python -m pc.calib.cli calibrate --replay-root data/recordings/calib_board \
    --pattern 9x6 --square-mm 30.0 --out data/calib/stereo_calib.npz
python -m pc.calib.cli inspect --calib data/calib/stereo_calib.npz
```

没有棋盘格的帧会被自动跳过（日志会列出下标），所以多录一些没关系。
方格尺寸用卡尺实测，**不要用标称值**。

通过标准：

- 单目 RMS < 0.3 px，双目 RMS < 0.5 px；
- 极线 `|dy|` 中位数接近 0；
- `B` 与卷尺量到的基线接近（差 1% 以内）；
- 不达标先重采，不要改算法。

> 也可以用 `--left data/calib/left --right data/calib/right` 读两个目录（文件名排序一一对应）。

<a name="pi640-send"></a>

## 3. 在线联动：v4 640 主线

先在 Mac 启动[共享节点](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/ros2_foxglove.md#mac-start)接收，再从 Pi 仓库目录执行（只启动一个采集服务）：

```bash
.venv/bin/python -m pi.service --backend picamera2 --config configs/pi_stream640.yaml
```

主线在 1640×1232 全视场采集、缩到 640×480 后才 JPEG 推流，沿用旧 v4 匹配的 640 标定。`camera.fps: 15` 是配置值，不是实收对数或 ROS 发布率；不要用传感器原生裁切 640 替代这个缩放。

**可选采集档（2026-11-29 实机 20 秒对照）**：下面两档只改 `camera.fps` 和 `sync.min/max_frame_us`（标称周期 ±2 ms），采集尺寸、640 推流、q90、`max_skew_ms: 1000` 和 ±300 µs 调节步长都与主线一致（`tests/test_stream640_profiles.py`）。它们不是默认启动命令，日志里仍要按小节的读数口径看实际值。

```bash
.venv/bin/python -m pi.service --backend picamera2 --config configs/pi_stream640_18.yaml
.venv/bin/python -m pi.service --backend picamera2 --config configs/pi_stream640_sync15.yaml
```

| 配置（Pi 5，同一场景、20 s） | 实收对数 | 帧周期 | 曝光差绝对值中位 | p90 | 最大 | 丢弃 |
|---|---:|---|---:|---:|---:|---:|
| `pi_stream640.yaml`（主线 15） | 302（15.1 对/s） | 恒 40000 µs | 25.3 ms | — | 80.8 ms | 0 |
| `pi_stream640_18.yaml`（18） | 361（18.1 对/s） | 55256–55553 µs | 16.9 ms | 59.0 ms | 67.8 ms | 0 |
| `pi_stream640_sync15.yaml`（限幅 15） | 301（15.0 对/s） | 66367–66660 µs | 27.3 ms | 62.5 ms | 69.5 ms | 0 |

三档 `get_throttled` 均为 0x0、每个相机 `test_pattern=0`。18Hz 档在这 20 秒内能稳定发完不丢帧，但曝光差分布和另外两档不同，**不能**由帧率、放行率或这组 skew 推断运动同步变好；`max_skew_ms` 是放行阈值，不是同步精度。要测运动精度得另做带真值运动的实验。

**可选 q95 对照**：停掉上一轮后，用同一条 Pi 命令追加 `--jpeg-quality 95`；不加时沿用[主线配置](../configs/pi_stream640.yaml)的 **q90**。该参数只覆盖本次 JPEG 推流，合法值 1–100，不用于 `raw_bgr8`，不改 YAML、帧率或视场。q95 通常少一些压缩痕迹，也可能增加编码负载和每帧字节数，并不保证深度更准。对照时保持机位、照明、配置和接收端相同，可用 `--out` 给两次运行各写一份统计，比较 `report.publisher.avg_kb`、发送队列丢弃、Host 配对缺号与同场景深度，而不只看画面是否更清晰。

例如，已停主线且 Host 已就绪时，单独跑一轮 q95；要复测 q90 则省略质量参数，并换一个输出文件名：

```bash
.venv/bin/python -m pi.service --backend picamera2 --config configs/pi_stream640.yaml \
    --jpeg-quality 95 --duration 30 --out "runs/q95-$(date +%Y%m%d-%H%M%S).json"
```

**Host 两种用法择一：** 共享节点以 `--preview-port 8080 --publish-hz 10` 在一次订阅/计算后同时供预览和 ROS（§7）。若不需要 ROS、只看二维或要落盘，才在 Host 仓库**单独**运行独立工具，例如：

```bash
python -m pc.receive.live --endpoint tcp://10.42.0.1:5555 \
    --calib data/calib/stereo_calib_640.npz --config configs/pc640.yaml \
    --out "runs/live-$(date +%Y%m%d-%H%M%S)" --save-every 30 \
    --preview-host 127.0.0.1 --preview-port 8080
```

独立工具每帧输出一行 `[live] pair=... objects=... total=...ms`，并在 `--out` 目录写：

- `objects.jsonl`：每帧物体列表（`center_3d`、`bbox_2d`、`depth_source`、`valid_ratio`）；
- `overlay_00030.png`：检测框 + 质心 + 深度；
- `source_00030.png`：每像素来源（绿=SGBM，蓝=学习型）；
- `summary.json`：帧数、fps、各阶段耗时。

先看 overlay 里的框和深度是否合理，再看 `objects.jsonl` 的数字。
**第一次联调不要求精度**，先要求"稳定出物体、不漏帧、深度不跳飞"。

## 4. 离线复算（同一份数据反复调参）

```bash
python -m pc.receive.live --replay-root data/recordings/smoke_pc \
    --calib data/calib/stereo_calib.npz --out runs/replay

python -m tools.compression_report --replay-root data/recordings/smoke_pc \
    --calib data/calib/stereo_calib.npz --out runs/compression --max-frames 200

python -m tools.motion_jitter --replay-root data/recordings/static \
    --calib data/calib/stereo_calib.npz --out runs/jitter_static.json
```

## 5. 端口与常见故障

| 现象 | 检查 |
|---|---|
| PC 一帧都收不到 | Pi `ss -ltnp \| grep 5555`；`ping <PI_IP>`；防火墙；endpoint 是否写成 Pi 的 IP 而不是 127.0.0.1 |
| 只有 orphan | PC 启动晚于 Pi；`--stale` 太小；左右 pair_id 生成逻辑 |
| 有 pair 但解码失败 | JPEG 载荷损坏；检查 MTU/网络；先降 `jpeg_quality` |
| 物体框对但深度离谱 | 是否用了 `pc.calib.cli synthetic` 的假内参；`--calib` 是否指向实机标定 |
| 框的位置整体偏移 | 标定分辨率与运行分辨率不一致；看 pipeline 启动告警 |
| 只有右目/左目 | Pi 侧 `rpicam-hello --list-cameras`；CSI 排线 |
| 在线 fps 低 | PC 端 SGBM 参数、检测器；先 `--detect` 换成 color 排除 YOLO |

## 6. 第一次联调的验收清单

- [ ] 两个相机都能单独出图；
- [ ] PC 收到成对帧，`orphans=0`；
- [ ] 标定 RMS 达标，极线 `|dy|` 接近 0；
- [ ] 在线跑 100 对不崩，overlay 正常；
- [ ] 静止目标深度抖动 < 基线 1–2%；
- [ ] 记录 Pi 全开时的 CPU/温度/是否降频；
- [ ] 记录一段已知距离（0.5 m / 1 m）做绝对误差表。

## 7. ROS 2 / Foxglove 联调（在装了 ROS 2 的 PC 上）

如需先做离线对照，可在 Host 仓库用已有录制确认纯 Python 管线能出点云（不需要 ROS 2）；正常联调不必同时启动另一套处理：

```bash
python -m pc.receive.live --replay-root data/recordings/day1 \
    --calib data/calib/stereo_calib.npz --out runs/live --save-cloud-every 10
```

旧 v4 的实时 640 档使用与 640 对应的 90° 标定。两个终端的环境和显示机步骤见 [Host 手册](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/ros2_foxglove.md)；以下在 Host 仓库中运行：

```bash
source /opt/ros/humble/setup.bash  # 仅 Linux；现役 Mac 激活 robostack ros
python -m pc.ros2.pointcloud_node --config configs/pc640.yaml --calib data/calib/stereo_calib_640.npz \
    --endpoint tcp://10.42.0.1:5555 --publish-hz 10 --cloud-colors packed-rgb --preview-port 8080
# 另一 ROS 终端；只监听回环。SDK 客户端连 18765，Studio 1.87 通过只读中继连 18766
ros2 run foxglove_bridge foxglove_bridge --ros-args -p address:=127.0.0.1 -p port:=18765
```

检查顺序：

1. 共享节点的预览默认只绑 Mac 回环。在 Mac 或转发了 8080 的授权显示机打开 `http://127.0.0.1:8080/`；每个已处理图像对更新预览。可加 `--preview-depth-range .5 4` 固定伪彩，默认自适应，不改测距。ROS 另取最新结果，`ros2 topic hz /stereo/points` 测的是实收，不等于 Pi 配置帧率或 10 Hz 上限；
2. `ros2 topic echo /stereo/left/camera_info --once` 的 `width/height` 与深度图一致；
3. 在原生布局中看 `/stereo/points`，Studio 1.87 的界面选 **BGR (packed)**（布局值 `colorMode=rgb`），不要选带 alpha 的模式；
4. 固定坐标系选消息头的 `camera_left`，不需要 TF。仅在需要别的坐标系时提供真实变换；
5. 分别记录源端丢弃、预览处理和 ROS 实收；旧 `live` 与 ROS 双进程仅作独立对照，不能当成当前共享节点的性能。

常见故障：

| 现象 | 检查 |
|---|---|
| Foxglove 点云全白/全黑 | 节点用 `--cloud-colors packed-rgb`；字段 `rgb`，Studio 1.87 选 **BGR (packed)**，不要 BGRA |
| 点云不动/重叠 | TF 是否重复发布；decay 是否过大 |
| RTAB-Map 不同步 | 图像、深度、camera_info 是否同一 `stamp`、同一尺寸 |
| 代价地图 CPU 高 | 是否绕过体素直接喂了稠密点云；`/stereo/points` 应已降采样 |
