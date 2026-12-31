# IMU → Host ZMQ 发布（`pi.tools.imu_stream`）

把 Pi 侧 IMU 样本按协议 v1 通过 ZMQ `PUB` 发给 Host（Host 订阅后发布 ROS
`/imu/data`）。本工具只读 IMU 后端（`synthetic` 或 `icm45686`），不碰相机、
GPIO 或 `pi.service`；默认配置 `imu.enabled=false` 时不会自动启动，必须显式
`--backend` 或在配置中启用。

## 命令

```bash
cd raspberry-pi   # 本机目录名；仓库名 pi5-stereo-perception-edge

# 合成源（无需硬件；1000 Hz ODR，200 Hz 发布）
.venv/bin/python -m pi.tools.imu_stream \
  --backend synthetic --odr-hz 1000 --rate-hz 200 \
  --bind tcp://0.0.0.0:5561

# 真实 ICM-45686（先确认 WHO_AM_I/FIFO 探针通过；默认 3200 Hz ODR）
.venv/bin/python -m pi.tools.imu_stream \
  --backend icm45686 --spi-bus 0 --spi-cs 0 --speed-hz 4000000 \
  --odr-hz 3200 --max-fifo-records 64 --rate-hz 200 \
  --bind tcp://0.0.0.0:5561

# 定时/测试：0.5 s 后自动退出；临时端口；每 0.1 s 打一次周期统计
.venv/bin/python -m pi.tools.imu_stream --backend synthetic --odr-hz 1000 \
  --rate-hz 200 --bind tcp://127.0.0.1:* --duration-s 0.5 --stats-every 0.1
```

常用参数：`--config configs/default.yaml`、`--backend synthetic|icm45686`、
`--spi-bus/--spi-cs/--speed-hz/--odr-hz/--max-fifo-records`、`--bind`、
`--rate-hz`（默认 200）、`--stats-every`（默认 5 s，0 关闭）、`--duration-s`
（默认 0 = 一直运行）。未给 `--backend` 时取 `cfg.imu.backend`；若配置未启用
（`imu.enabled=false`）则报错并以 exit 2 退出。

日志（启动信息、周期统计、错误）全部写 stderr；stdout 只在退出时打印一份
JSON 统计摘要。`SIGINT`/`SIGTERM` 会优雅停止：`imu.stop()` + 关闭 ZMQ socket
（`linger=0`），然后打印摘要。退出码：0 正常停止；2 参数/配置/启动错误；
1 运行期读取或发送错误。

**启动顺序**：先绑定 ZMQ `PUB`，再 `imu.start()`。Pi 5 上创建 ZMQ context/socket
约需 80 ms，而 2 KB FIFO 在 3200 Hz 下约 40 ms 就会填满；若先启动 IMU，首次
`read()` 会看到 128 条满 FIFO 并误报一次启动 `overflow`。当前实现已按“先 bind、
后 start”执行；绑定失败时不会启动传感器。

## 线上协议（v1）

- ZMQ `PUB` socket，Pi `bind`（默认 `tcp://0.0.0.0:5561`，`--bind` 可改）；
  `SNDHWM=1000`，`LINGER=0`。
- 每个样本一条 **single-part UTF-8 JSON**（不是 multipart，不加 topic 前缀）；
  Host 用 `SUB` + `SUBSCRIBE b""` 订阅。
- 字段固定为以下 10 个，无额外字段：

```json
{"v":1,"type":"imu","seq":0,"t_ns":1000000000,"sensor_ts":null,
 "accel":[0.0,0.0,9.80665],"gyro":[0.0,0.0,0.0],"temp_c":25.0,
 "source":"synthetic","odr_hz":1000.0}
```

| 字段 | 类型 | 含义 |
|---|---|---|
| `v` | int | 协议版本，固定 `1` |
| `type` | str | 固定 `"imu"` |
| `seq` | int | 后端样本序号（`ImuSample.seq`），每次 `start()` 从 0 递增，不回绕；抽稀后不连续 |
| `t_ns` | int | `ImuSample.timestamp_ns`，Pi `CLOCK_BOOTTIME` ns 域 |
| `sensor_ts` | int \| null | 芯片原始时间戳（ICM 为 16 位 FIFO 原始值）；synthetic 为 `null` |
| `accel` | [float,float,float] | 加速度，m/s²，机体系 x 前/y 左/z 上 |
| `gyro` | [float,float,float] | 角速度，rad/s，同一机体系 |
| `temp_c` | float \| null | 温度，°C；无温度时为 `null` |
| `source` | str | `imu.info().name`：`"icm45686"` 或 `"synthetic"`（空则回退 backend 名） |
| `odr_hz` | float | 传感器 ODR（3200.0/6400.0/1000.0 等），**不是**发布速率 |

编码用 `allow_nan=False`，`accel`/`gyro` 必须是 3 个有限数；非有限值/非法样本
不会上线，会计入 `encode_errors` 并跳过。

## 发布速率与 stride

`stride = max(1, round(odr_hz / rate_hz))`，只发布 `seq % stride == 0` 的样本；
实际发布速率 `rate_hz_actual = odr_hz / stride`。`--rate-hz 0` 或
`--rate-hz >= odr_hz` 表示全发（`stride=1`）。`--rate-hz` 允许 `0`、`1..1000`，
或 `>= odr_hz` 的全发值；`>1000` 且 `< odr_hz` 会被拒绝（防止手误静默抽稀）。
`round` 为 Python `round`（恰好 .5 时取偶，如 1000/400=2.5 → stride 2）。

速率/步长对照（CSV）：

```csv
odr_hz,rate_hz,stride,actual_hz,note
3200,200,16,200.000,默认
3200,100,32,100.000,
3200,500,6,533.333,round(6.4)=6
3200,1000,3,1066.667,round(3.2)=3，实际略高于 1000
3200,0,1,3200.000,全发
3200,3200,1,3200.000,>=odr 全发
6400,200,32,200.000,
1000,200,5,200.000,synthetic 示例
1000,1000,1,1000.000,
1000,1001,1,1000.000,>=odr 全发
```

注意：`seq` 是后端样本序号，不是发布计数；默认 3200 Hz / 200 Hz 时线上 `seq`
为 `0,16,32,...`。Host 不应把 `seq` 间隔当作丢包，只做统计/告警即可。

## 兼容性说明（Host 侧）

- **订阅方式**：`SUB` + `SUBSCRIBE b""`；消息为 single-part，`recv()` 直接得到
  JSON 字节，`recv_multipart()` 长度为 1。不要按 topic 前缀过滤。
- **慢连接**：PUB/SUB 无握手确认；Host 晚连或重连会丢开头若干条，属正常现象。
  需要严格对齐时先启动 Host 订阅端，再启动 Pi 发布端。
- **无订阅者**：PUB 不阻塞，libzmq 静默丢弃；`samples_published` 仍计数（表示
  已交给 ZMQ），`send_dropped` 只在 HWM 满/`EAGAIN` 时增加。
- **seq 语义**：从 0 开始、不回绕、抽稀后不连续；Host 侧不要要求连续，也不要
  把 `seq` 当发布计数。
- **时间域**：`t_ns` 为 Pi `CLOCK_BOOTTIME` ns；synthetic 为 host 时钟；ICM 为
  FIFO 原始时间戳重建并锚定到 host `CLOCK_BOOTTIME`（不是 read 完成时刻）。
  `sensor_ts` 是原始 16 位值（ICM），仅用于相对排序/诊断，未换算成 ns。
- **单位/空值**：`accel` m/s²、`gyro` rad/s、`temp_c` °C；`sensor_ts`/`temp_c`
  可为 `null`；`odr_hz` 是传感器 ODR，发布速率用 `odr_hz / stride` 或统计里的
  `rate_hz_actual`。
- **严格校验**：`v=1`、`type="imu"`、`source` 非空、`odr_hz` 有限正数、
  `accel`/`gyro` 严格 3 个有限数；无额外字段。
- **背压**：PUB 不阻塞读循环；`SNDHWM=1000`，慢订阅者/满队列时可能丢消息，
  统计 `send_dropped` 可诊断。

## 统计摘要

退出时 stdout 打印 JSON（示例字段）：

```json
{
  "ok": true, "exit_code": 0, "stop_reason": "duration",
  "elapsed_s": 0.5, "bind": "tcp://127.0.0.1:43103",
  "endpoint": "tcp://127.0.0.1:43103",
  "backend": "synthetic", "source": "synthetic",
  "odr_hz": 1000.0, "rate_hz_requested": 200.0, "stride": 5,
  "rate_hz_actual": 200.0,
  "samples_read": 500, "samples_published": 100,
  "samples_filtered": 400, "samples_dropped": 400,
  "send_dropped": 0, "encode_errors": 0, "send_errors": 0,
  "bytes_sent": 16000, "batches": 90, "empty_reads": 0,
  "loop_interval_ms": {"count": 90, "min": 4.9, "p50": 5.0, "p95": 5.2, "p99": 5.3, "max": 6.0},
  "read_ms": {"count": 90, "min": 0.01, "p50": 0.02, "p95": 0.05, "p99": 0.08, "max": 0.1},
  "fifo": null,
  "imu": {"name": "synthetic", "who_am_i": null, "odr_hz": 1000.0, ...},
  "last_error": null, "error": null
}
```

- `samples_read`：后端 `read()` 返回的样本总数；`samples_published`：成功交给 ZMQ
  的条数；`samples_filtered`：被 stride 抽稀的条数；`samples_dropped = read - published`
  （正常时 = filtered + send_dropped + encode_errors + send_errors）。
- `loop_interval_ms` / `read_ms`：最近最多 50000 次循环的 nearest-rank 统计；
  `fifo`：后端有 FIFO 健康计数时给出（`backlog_events`、`max_backlog_records`、
  `overflow_events`、`header_errors`、`short_reads`、`truncated_reads`、
  `max_fifo_count`），synthetic 为 `null`。
- `stop_reason`：`duration`、`signal:SIGINT`、`signal:SIGTERM`、`error`、
  `startup_error`、`keyboard_interrupt`。
- 周期统计（stderr）形如：`[imu_stream] t=5.0s read=... pub=... filtered=... dropped=...`。

## 限制

- 只做 Pi→Host 的 IMU 发布；不做 ROS 发布、VIO、标定、时间对齐或软件二次滤波。
  ICM-45686 片内 UI 低通默认开启（`imu.gyro_ui_lpf`/`imu.accel_ui_lpf` 默认
  `odr/32` = 100 Hz；详见 [imu.md](imu.md)），这是传感器硬件设置；设为 `bypass`
  可输出未滤波原始噪声。
- 无认证/加密/压缩；默认 `0.0.0.0` 监听，仅在可信局域网使用，或改 `--bind`。
- 单进程单 PUB；不支持多路复用/重连/持久化；Host 重连会丢开头消息。
- ICM 仅支持 3200/6400 Hz、±32 g、±4000 dps（与 `Icm45686Config` 一致）；
  `--odr-hz` 对 ICM 只接受 3200/6400。
- **真实硬件已验证**（2026-12-25 复验）：
  `--backend icm45686 --spi-bus 0 --spi-cs 0 --speed-hz 4000000 --bind tcp://127.0.0.1:5561 --rate-hz 200 --duration-s 5`
  → 4.004 s 发布 805 条、201.034 Hz、Host 解析 0 坏消息。
- **时间戳/启动回归复验**（2026-12-25 22:02，恢复 `0xA258` 后）：3 s `--rate-hz 200`
  → `samples_read=9654`、`samples_published=604`、FIFO `overflow_events=0`、
  `backlog_events=0`、`max_fifo_count=17`；`loop p50=5.058 p99=5.307 max=6.182 ms`。
  10 s `imu_probe --period-ms 5 --stats` 见 `docs/imu.md`：`fallback=0`、raw delta 19/20 tick。
- **默认 UI LPF（100 Hz）复验**（2026-12-25 22:24）：3 s `--rate-hz 200`
  → `samples_read=9660`、`samples_published=604`（200 Hz）、`overflow_events=0`、
  `max_fifo_count=45`；寄存器 `0xA4AC=0x84`、`0xA583=0x04`；静态噪声对比见
  `docs/imu.md` 与 `../runs/opt_20261225/imu_noise/`。
- **仍待验证**：真实相机 30 fps 采集与 IMU 发布同时带载（IMU + 相机并发）下的
  稳定性、循环抖动与丢样；本仓库测试套件本身只用 synthetic/fake backend，
  不访问 SPI/GPIO/相机。

## 测试

```bash
# 需要 pyzmq（仓库 .venv 已装；系统 python3 可能没有）
.venv/bin/python -m unittest tests.test_imu_stream -v
# 或显式把 .venv/bin 放到 PATH 前面：
PATH="$PWD/.venv/bin:$PATH" python3 -m unittest tests.test_imu_stream -v
```

当前共 **44 个用例**（最近一次实际运行：`Ran 44 tests in 2.511s — OK`；
`PATH="$PWD/.venv/bin:$PATH" python3 -m unittest tests.test_imu_stream -v` 同样 44 OK）。
测试覆盖：JSON 字段/类型/空值、stride 与 rate 规则、ZMQ loopback single-part、
无订阅者不阻塞、fake backend 收发循环、CLI 参数校验、SIGINT/SIGTERM 清理、
启动/读取/绑定失败诊断、子进程端到端 SIGTERM。测试套件不访问 SPI/GPIO/相机。
