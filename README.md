# Pi 5 Stereo Perception — Edge

双 IMX219 的边缘采集端：负责相机、时间戳配对、缩放、JPEG 编码和 ZMQ 推流。深度、点云和 ROS 2 在 Host 端完成。

![Raspberry Pi 5](https://img.shields.io/badge/Raspberry%20Pi-5-C51A4A?logo=raspberrypi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)

## 功能

- 双 IMX219 同步采集：默认配置用 libcamera `SyncMode`（左目 Server/右目 Client，`sync_frames: 100`），保留 `p_controller` 回退；按时间戳选最近帧配对；
- 1640×1232 全视场 2×2 合并；默认由 ISP 直接输出 640×480，Python 不再 resize；
- JPEG 编码 + ZMQ 发布；
- 可选手动曝光/增益，关闭 AE 后用于真值验收和弱纹理 A/B；
- 可选 IMU 接口（ICM-45686 SPI0：探针/时序、`pi.tools.imu_stream` ZMQ PUB `:5561` 默认 200 Hz，Host `pc.ros2.imu_node` 发布 `/imu/data`；默认关闭，未接 VIO/导航）；
- MD-AT8236 V1.0 双路电机驱动（2×7 排针，模块无编码器接口/ENA/STBY；电机自带 6-pin 编码器线已接 Pi，2026-12-31 完成首次驱动与霍尔诊断并已改线复测四路正确（左黄 Pin38、左绿 Pin40、右黄 Pin37、右绿 Pin13 → GPIO20/21/26/27；旧 Pin36/Pin35 空出）；含线色实物接线图 [docs/images/motor_at8236_wiring.png](docs/images/motor_at8236_wiring.png)、编码器/6-pin 分流图 [docs/images/motor_encoder_wiring.png](docs/images/motor_encoder_wiring.png)、全部 GPIO 总图 [docs/images/gpio_all_wiring.png](docs/images/gpio_all_wiring.png) 与 [docs/gpio_wiring.md](docs/gpio_wiring.md)）：真值表底层、差速混控、看门狗/斜坡控制器 + `motor_probe`/`cmd_vel_drive`（默认 dry-run，真实输出需三条件联锁；见 [docs/motor_drive.md](docs/motor_drive.md)；四路霍尔有效，已改线复测正确（旧 Pin36/Pin35 空出）；**PWM 结论：现阶段用 lgpio 软件 PWM，不改硬件 PWM**，见 §2.1）；
- 棋盘格采集、装配体检、录制和诊断工具；
- 可选 15 / 18 / 30 / 40 fps 配置（18/15 Hz 为 A/B 实验档，见配置表）。

## 架构

```text
双 IMX219
   │  CSI
   ▼
Raspberry Pi 5 (本仓库)
  采集 → 配对 → ISP 缩放到 640 → JPEG → ZMQ
  ICM-45686 ─SPI0→ imu_stream → ZMQ :5561（可选独立进程）
   │
   ▼
Host：校正、SGBM、点云、ROS 2
```

Host 仓库：[pi5-stereo-perception-host](https://github.com/zmmmawzfl/pi5-stereo-perception-host)。

## 硬件

- Raspberry Pi 5，建议 27 W 官方电源；
- 两路 IMX219，80 mm 基线刚性支架；
- 千兆有线连接到 Host；
- 主动散热，避免长时间推流降频；
- 可选：MD-AT8236 V1.0 双路电机驱动 + 5–17V 电池/稳压电源 + 带 6-pin 编码器线的减速电机（2026-12-31 已接线并完成首次电机/霍尔诊断；接线见 [docs/motor_drive.md](docs/motor_drive.md)、[主接线图（含线色）](docs/images/motor_at8236_wiring.png)、[霍尔编码器接线示意图](docs/images/motor_encoder_wiring.png) 与 [全部 GPIO 总图](docs/images/gpio_all_wiring.png)）；另有 ICM-45686 IMU（SPI0，见 [docs/imu.md](docs/imu.md) 与 [IMU 接线图](docs/images/imu_wiring.png)）。

IMX219 的 1640×1232 是 2×2 合并全视场模式，支持宽帧率范围；原生 640×480 是中心裁切，视场明显变窄，不建议用它采集。

默认档让 ISP 把整幅 1640×1232 缩到 640×480：视场不变，只是分辨率降低，缩放由 PiSP 硬件完成。需要对比旧路径时，把 `camera.isp_output` 设为 `false`，主输出会回到 1640×1232，再由发布端 `INTER_AREA` 缩放。

`hardware/` 包含支架 STL、装配说明和尺寸图；**当前主打印件在 [hardware/v6_imu_bar/](hardware/v6_imu_bar/README.md)**：v6.3.3 车架版主体（标称 128×38×48，+8×Ø11.2 加强耳最大 128×41.2×48；8×M3 顶面垫片沉台 Ø7.4×1.6 + Ø3.6 通孔，**底面全平**；IMU 平放托盘、整组 +4、无需支撑；适配 M3 六角母-母 22mm 螺柱 + 上 M3×14（柱内螺纹浅改 M3×12）/ 下 M3×8（无底垫片入柱 5.0、加底垫片 4.1–4.5；M3×5 仅适合车底板≤2 mm 且无底垫片；直接穿无底垫片 12.3–12.7、加底垫片 12.8–13.6，偏紧建议 M3×16）；8,804 面/55.58 cm³）+ 小压板（6.0×26.5×3.0，260 面）；前/后组装法、三轮+Ø25 万向轮核对见该 README，**尚未打印试装**；底板 8 孔位置/孔距与 2026-12-31 实测对照见 `hardware/v6_imu_bar/camera_mount_80_mount_holes.png`（STL 设计 24×30、内距 56、外跨 104 mm；实测约 2.5×3 / 5.5 / 10.5 cm，差 ≤1 mm，原始底板图标注同侧 24、排距 30）；`hardware/README.md` 里的旧 fpc_down 件（含 `hardware/stl/` 同名旧 STL 5,208 面）仅保留历史说明，不再作为主打印件。换支架、换镜头或动过相机后必须重新标定。

## 安装

```bash
git clone https://github.com/zmmmawzfl/pi5-stereo-perception-edge.git
cd pi5-stereo-perception-edge
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -t .
```

没有相机时可用合成后端：

```bash
python -m pi.service --backend synthetic
```

## 相机检查与标定采集

```bash
rpicam-still -n --width 1640 --height 1232 --timeout 1000 -o /tmp/left.jpg
python -m pi.tools.rig_check --out runs/rig_check
```

`rig_check` 检查基线方向、是否装反，并可反推基线长度；判读见 [装配体检](docs/rig_check.md)。

采集标定板：

```bash
python -m pi.tools.capture_calib \
  --out data/recordings/calib_board --target 20 --attempts 600
```

当前 v6.3.3 车架版（fpc_down 布局）不需要 `--rotate`；旧 v4 竖基线才使用 90°。采集完成后把目录交给 Host 标定，流程见 Host 的 [标定文档](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/calibration_capture.md)。

## 推流

```bash
# 默认 30 fps
python -m pi.service

# 40 fps 实验档：曝光约 25 ms，低光更暗
python -m pi.service --config configs/pi_stream640_live40.yaml
```

Host 先起订阅端，再起 Edge；PUB/SUB 不保留历史。默认帧端口 5555，时间戳旁路 5556。

同步模式：`configs/pi_stream640_live.yaml` 自 2026-12-28 起用 `sync.mode: libcamera`（`SyncMode=1/2`），
实测 30 s A/B（900 对、0 掉帧、30.0 fps）skew 中位 -0.017 ms、p95 0.020 ms；90 s 带载 2700 对
0 掉帧、p95 0.028 ms。旧相机/驱动不支持时把 `sync.mode` 改回 `p_controller`（或 `--sync-mode p_controller`）
即恢复逐对 P 环。Pi 已安装 `chrony`（`rtcsync`）；多机时间戳/IMU 融合前用 `timedatectl` 和
`chronyc tracking` 确认 NTP 同步（当前 RMS offset 约 1 ms）。

### 后台启动与停止

```bash
# 启动（默认 configs/pi_stream640_live.yaml，nice -n -10）
./scripts/start_service.sh

# 停止
./scripts/stop_service.sh
```

日志默认 `/tmp/pi_service.log`，PID 文件在 `/tmp/pi_service/pi_service.pid`；可用
`CONFIG`、`PY`、`LOG`、`RUN_DIR`、`NICE_LEVEL` 覆盖。Mac 侧一键启动 Nav2 演示见 Host 仓库的
[启动/停止脚本](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/tools/start_nav2_demo.sh)。

也可以使用持续运行的交互式控制台：

```bash
./scripts/pi_service_menu.sh
```

菜单里可以选择启动/停止/重启 Pi 服务、查看状态和最近日志；按 `q` 退出菜单（后台服务保持运行）。

常用配置：

| 配置 | 用途 |
|---|---|
| `configs/pi_stream640_live.yaml` | 30 fps、10 ms 配对门限、ISP 直出 640、libcamera SyncMode，默认 |
| `configs/pi_stream640_live30.yaml` | 30 fps A/B 副本（P 环） |
| `configs/pi_stream640_live40.yaml` | 40 fps，曝光约 25 ms，低光更暗 |
| `configs/pi_stream640_18.yaml` | 18 Hz A/B 实验档（P 环、max_skew_ms=1000 宽门限；非主线） |
| `configs/pi_stream640_sync15.yaml` | 15 Hz A/B 实验档（P 环、max_skew_ms=1000 宽门限；非主线） |
| `configs/pi_stream640.yaml` | 旧 15 fps 保守基线（历史；当前默认用 live 30 fps） |

## 参考性能

以下为 Raspberry Pi 5、双 IMX219、30 fps 输入下的参考值；不同散热、存储和网络环境会有差异。

| 档位 | 结果 |
|---|---|
| 15 fps | 0 drop，skew 约 -0.02 ms |
| 30 fps，旧 1640 主输出 | 0 drop，skew 中位小于 0.1 ms，周期约 33.3 ms；推流约 25 fps |
| 30 fps，ISP 直出 640 | 稳态 29.99 fps，age p50 约 18 ms，0 drop |
| 30 fps，ISP 直出 640 + SyncMode | 0 drop，30.0 fps，skew 中位约 -0.017 ms、p95 约 0.028 ms |
| 40 fps | 0 drop，skew 约 -0.09 ms |
| 640 JPEG | 30 fps 约 24–33 KB/帧 |

这些是采集和传输指标，不代表 Host 端到端帧率或深度精度。

## 已知限制

- 两路相机没有硬件触发；默认 live 配置用 libcamera SyncMode（驱动不支持时回退 p_controller），仍依赖时间戳配对；快速运动场景有残余时差，启动最初若干帧可能有约 1–3 ms 瞬态。
- 40 fps 曝光预算只有约 25 ms，低光噪声明显；默认 30 fps，弱光可退回 15 fps。
- raw BGR 带宽高，只用于离线 A/B；生产默认 JPEG。
- 更换镜头、支架或相机位置后必须重新标定。
- MD-AT8236 V1.0 驱动（2026-12-30 按实物核对；2×7 排针、模块无编码器接口/ENA/STBY；电机自带 6-pin 编码器线已接 Pi）2026-12-30 首次仅 Pi 侧接线通过 GPIO 高阻/无短路、lgpio 初始化与左右 5% 短时 PWM 检查（`docs/motor_drive.md` §5.3）；**2026-12-31 已完成真实电机上电点动、霍尔诊断，并改线复测四路正确**：左右电机均由对应侧正常驱动，四路霍尔均有正交输出；改线后四路在目标脚 GPIO20/21/26/27（旧 Pin36/Pin35 空出，`docs/motor_drive.md` §5.4）。编码器只读软件 `pi.tools.encoder_read` 已实现（`docs/motor_drive.md` §5.5，16 tests；2027-01-01 已通过 0.20 duty 通电联动验证）；仍无速度闭环/里程计；低占空比 8% 接近启动死区，建议 0.15–0.25 起步并确认 VM 供电/共地。**PWM：现阶段用 lgpio 软件 PWM（默认 500Hz），不改硬件 PWM**（依据见 `docs/motor_drive.md` §2.1）。真实输出必须同时满足 `backend=lgpio`、配置 `enable_motors: true`、命令行 `--enable`，首次上电必须架空车轮、小占空比、手边可断电。
- IMU 原始流已验证（4 s 805 条、201 Hz、Host 0 坏消息）；Host 已有可选姿态/零偏估计（`pc/imu/attitude.py`、`imu_node --estimate-orientation/--remove-gyro-bias`）与可选语义 SLAM 偏航融合。相机已恢复并实测 30 fps + SyncMode（skew 中位 -0.017 ms、p95 0.028 ms）；IMU 与相机同时带载、轴/零偏/安装外参标定、`/imu/data` 接入 robot_localization/Nav2 仍待做。

## Makefile 快捷目标

| 目标 | 作用 |
|---|---|
| `make help` | 列出全部目标 |
| `make test` | `unittest discover` 跑全部 Pi 侧测试 |
| `make day1` | 第一天时间戳基线（无相机时 synthetic） |
| `make service` | 前台启动采集/同步/推流（默认 `configs/pi_stream640_live.yaml`） |
| `make service-bg` / `make service-stop` | 后台启动/停止 Pi 服务 |
| `make motor-probe` | MD-AT8236 安全探针（默认 dry-run） |
| `make drive-dry` | ZMQ→电机 dry-run 接收端（默认 `tcp://127.0.0.1:5560`） |

## 文档

- [接口与坐标](docs/interfaces.md)
- [装配体检](docs/rig_check.md)
- [联调运行手册](docs/runbook.md)
- [IMU 接口（ICM-45686）](docs/imu.md)
- [IMU ZMQ 发布工具（Pi → Host）](docs/imu_stream.md)
- [IMU 接线、采样时序与 SPI 事务/RT 方案](docs/imu_timing.md)
- [MD-AT8236 V1.0 双路电机驱动（接线图 / dry-run / 真实输出联锁）](docs/motor_drive.md)
- [全部 GPIO 接线总表（电机/编码器/IMU，2026-12-31 实测）](docs/gpio_wiring.md)
- [编码器只读监视工具（手动转轮/拔线定位，不驱动电机）](pi/tools/encoder_watch.py)
- [编码器只读读取（四倍频计数/方向/invalid，可选 CPR→rpm；不驱动电机）](pi/tools/encoder_read.py)
- [Host 文档](https://github.com/zmmmawzfl/pi5-stereo-perception-host)
- [支架与硬件](hardware/README.md)
- [v6.3.3 车架版打印说明](hardware/v6_imu_bar/README.md)
