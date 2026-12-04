# Pi 5 Stereo Perception — Edge

双 IMX219 的边缘采集端：负责相机、时间戳配对、缩放、JPEG 编码和 ZMQ 推流。深度、点云和 ROS 2 在 Host 端做。

## 现在是什么状态

- 1640×1232 全视场、2×2 合并，**30 fps 默认**；40 fps 也能采，但 Host 端到端还没跟上。
- 线程采集 + 最近帧配对，30 fps 0 drop，skew 中位小于 0.1 ms。
- 推流前用 `INTER_AREA` 缩到 640×480；640 JPEG q90 约 24–33 KB/帧。
- fpc_down 支架，rotation 0；标定在 Host 上做。
- 低光是硬限制：0.35 lux 的墙只有约 10% 有效深度。
- 3.0 GHz 超频 + 主动散热；20 s 30 fps 探针约 65.3°C，`throttled=0x0`。

## 硬件

- Raspberry Pi 5，27 W 官方电源；`vcgencmd get_throttled` 应为 `0x0`。
- 两路 IMX219，fpc_down 支架，光心距约 80 mm，刚性固定。
- 千兆有线到 Mac；Pi 地址 `10.42.0.1`，Mac `10.42.0.190`。
- IMX219 的 1640×1232 是 2×2 合并全视场模式，支持 0.1–40 fps；原生 640×480 是中心裁切，视场只有约 39%，不要用它采集。

`hardware/` 里有支架 STL 和装配说明；换支架要重新标定，不要沿用旧 npz。

两路 IMX219 的颜色顺序在采集端已经校正；如果 Host 预览红蓝反了，先查点云的 packed-rgb 解包，不要改相机。

## 安装

```bash
cd ~/桌面/深度/raspberry-pi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -t .
```

没有相机时先用合成后端：

```bash
python -m pi.service --backend synthetic --config configs/pi_synthetic.yaml
```

## 真实相机

```bash
rpicam-still -n --width 1640 --height 1232 --timeout 1000 -o /tmp/left.jpg
python -m pi.tools.rig_check --out runs/rig_check
```

`rig_check` 看基线方向、是否装反、反推基线长度；判读见 [docs/rig_check.md](docs/rig_check.md)。

采标定板：

```bash
python -m pi.tools.capture_calib \
  --out data/recordings/calib_board --target 20 --attempts 600
```

当前 fpc_down 不要加 `--rotate`；旧 v4 竖基线才用 90°。拍完把目录交给 Host 标定，见 Host 的 [标定文档](https://github.com/zmmmawzfl/pi5-stereo-perception-host/blob/main/docs/calibration_capture.md)。

## 推流

```bash
# 默认 30 fps，不需要参数
python -m pi.service

# 40 fps 实验（低光明显更暗）
python -m pi.service --config configs/pi_stream640_live40.yaml
```

Host 先起接收端，再起 Pi；PUB/SUB 不保留历史。端口 5555 是帧，5556 是时间戳旁路。

常用配置：

| 配置 | 用途 |
|---|---|
| `configs/pi_stream640_live.yaml` | 30 fps、20 ms 配对门限，默认 |
| `configs/pi_stream640_live30.yaml` | 30 fps A/B 副本 |
| `configs/pi_stream640_live40.yaml` | 40 fps，曝光约 25 ms，低光更暗 |
| `configs/pi_stream640.yaml` | 更保守的 15 fps 基线 |

## 当前实测

| 档位 | 结果 |
|---|---|
| 15 fps | 451/451 对，15.0 fps，0 drop，skew -0.022 ms |
| 30 fps 默认 | 601 对 / 20 s，30.0 fps，0 drop，skew 中位 0.018 ms，周期 33332 µs |
| 40 fps | 400 对 / 10 s，40.0 fps，0 drop，skew -0.087 ms |
| 640 JPEG | 30 fps 约 24–33 KB/帧；40 fps 约 32.2 KB/帧 |
| 链路 | 千兆 TCP 943 Mbps；raw BGR 30 fps 约 590 Mbps |

这些是采集和传输数字，不代表 Host 端到端帧率或深度精度。

## 已知限制

- 40 fps 曝光只有 25 ms，低光噪声明显；默认用 30 fps，弱光场景可以退回 15 fps。
- 两路相机没有硬件触发，靠时间戳配对；运动场景的残余时差要靠 Host 端测量。
- 风扇曲线写在 `/boot/firmware/config.txt`，改完要重启；旧备份是 `config.txt.bak-20261205`。
- raw BGR 带宽高，只用于离线 A/B；生产默认 JPEG。
- 换镜头、换支架、动过相机后必须重标；旧标定不能继续用。

## 文档

- [接口与坐标](docs/interfaces.md)
- [装配体检](docs/rig_check.md)
- [联调运行手册](docs/runbook.md)
- [Host 文档](https://github.com/zmmmawzfl/pi5-stereo-perception-host)
- [支架与硬件](hardware/README.md)