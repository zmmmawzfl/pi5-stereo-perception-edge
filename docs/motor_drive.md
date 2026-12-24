# AT8236 双路电机驱动（Pi 5 / Edge）

> 状态：**未上真实电机实测**。本轮完成了核心库、配置校验、CLI/探针、dry-run 单测与文档；
> 真实 PWM 输出路径（`lgpio` backend）只在代码/接口层面对齐，尚未在实车或实机上验证。
> 首次上电必须按本文「安全操作顺序」架空/悬空、限幅、有人值守。

本文覆盖：硬件与接线、AT8236 真值表、软件结构、配置、三重安全联锁、`motor_probe` / `cmd_vel_drive`
用法、与 Host bridge / Nav2 bench 的配合、看门狗/限幅/斜坡、常见问题与已知限制。

## 1. 硬件与接线

模块：**Yahboom AT8236 双路有刷电机驱动模块（标准版）**，2×AT8236，PH2.0-6P 电机口（含编码器），
电池 5–12V 供电，逻辑输入 3.3V 兼容，板载编码器 E1A/E1B/E2A/E2B。

### 1.1 默认引脚（Yahboom RPi 教程默认值，与模块丝印对应）

| 功能 | 模块丝印 | 默认 GPIO | 方向 | 说明 |
|---|---|---|---|---|
| 左电机方向/PWM | AIN1 | GPIO17 | 输出 | 对应配置 `pins.left.in1` |
| 左电机方向/PWM | AIN2 | GPIO18 | 输出 | 对应 `pins.left.in2` |
| 右电机方向/PWM | BIN1 | GPIO22 | 输出 | 对应 `pins.right.in1` |
| 右电机方向/PWM | BIN2 | GPIO23 | 输出 | 对应 `pins.right.in2` |
| 左编码器 A 相 | E1A | GPIO20 | 输入 | **仅配置预留**，本轮软件不读取 |
| 左编码器 B 相 | E1B | GPIO21 | 输入 | 仅预留 |
| 右编码器 A 相 | E2A | GPIO26 | 输入 | 仅预留 |
| 右编码器 B 相 | E2B | GPIO27 | 输入 | 仅预留 |

接线与供电要点：

- **必须共地**：Pi 的 GND 与 AT8236 模块 GND 连在一起，否则逻辑电平没有共同参考，电机可能不动或乱动。
- **电池 5–12V 只接模块电机电源（VM）**；**不要用 Pi 给电机供电**；**不要把模块 5V 输出与 Pi 5V 硬并**。
  Pi 与电机电源分开供电，只共地；模块若需逻辑电源，按模块说明使用其板载稳压输出给逻辑侧，不要反灌 Pi。
- **电机口顺序别反**：PH2.0-6P 线束按模块丝印 A/B 与电机一一对应；接反会导致左右对调或方向相反。
  A/B 通道与左右轮的对应关系以实车为准；如果只是单侧方向相反，优先改配置 `left_invert` / `right_invert`，不要改接线或两层同时反相。
- **上电前断电检查**：电池开关/急停可用、无短路、轮子悬空或模块架空、电机线不缠绕。
- **Pi 5 不要用 RPi.GPIO**：Pi 5 的 GPIO 架构与老版不同，`RPi.GPIO` 不可靠；本项目使用已安装的 `lgpio`（0.2.2）。
- `lgpio.tx_pwm` 是**软件定时 PWM**（0.1–10000Hz，可用于任意输出 GPIO），不是硬件 PWM；噪声/抖动见第 9 节。

### 1.2 保留/禁止使用的 GPIO

以下 GPIO 被系统或其他外设占用/保留，配置校验会直接拒绝（`drive.pins.*` / `drive.encoders.*`）：

| GPIO | 原因 |
|---|---|
| 0, 1 | 保留（ID EEPROM/UART 等），禁止使用 |
| 8, 9, 10, 11 | SPI0，已给 IMU 使用 |
| 12, 13 | 被内核 `pwm-2chan` 占用（将来若要硬件 PWM 只能在此方向上另行评估） |

电机 4 个引脚必须在 0..53 内且**互不相同**；编码器 4 个引脚（若配置）也必须 0..53、避开保留脚、彼此不冲突且不与电机引脚冲突。
本轮软件**不会占用/读取**编码器引脚，只在配置里预留并校验。

### 1.3 AT8236 真值表

| IN1 | IN2 | 功率输出 |
|---|---|---|
| PWM | L | 正转（占空比 = PWM） |
| L | PWM | 反转（占空比 = PWM） |
| L | L | 滑行（coast / 高阻） |
| H | H | 刹车（brake / 短接制动） |

驱动层映射（`pi/drive/at8236.py`）：

- 逻辑占空比 > 0（正转）：`IN1 = PWM`，`IN2 = L`；
- 逻辑占空比 < 0（反转）：`IN1 = L`，`IN2 = PWM`；
- `stop(brake=False)`（默认，退出/看门狗）：两路 L + PWM=0 → **滑行**；
- `stop(brake=True)`：两路 H → 刹车（仅核心库 API 提供，CLI/探针默认不使用刹车，避免急停时车轮抱死）。
  - 构造 `At8236Driver(...)` 时会立即把四脚写 L 进入滑行安全态（真实模式下即此时打开 gpiochip 并 claim 引脚；失败会清理并 `exit 2`）；
  - `close()` 先尽力滑行停车再关闭 backend，幂等；`last_output` / `states` 可查看最近实际物理 duty 与每侧状态（coast/forward/reverse/brake）。

方向修正：配置 `left_invert: true` / `right_invert: true` 会映射到驱动层 `MotorPins.invert`，
把该侧逻辑占空比取反（正转指令变成反转）。**只启用这一层**；自定义代码不要再叠加几何/混控层反相。

## 2. 软件结构

| 文件 | 作用 |
|---|---|
| `pi/drive/at8236.py` | 引脚模型、`DryRunBackend`、`LgpioBackend`、`At8236Driver`（真值表/PWM/限幅/反相/stop/close） |
| `pi/drive/diff_drive.py` | `DriveGeometry`、`clamp_cmd_vel`、`mix_cmd_vel`（差速混控：`v_l = v - ω·track/2`，`v_r = v + ω·track/2`） |
| `pi/drive/controller.py` | `ControllerConfig`、`MotorController`（看门狗、斜坡、限幅/混控、stats、安全 close） |
| `pi/drive/config.py` | 独立 YAML 配置加载/严格校验、命令行覆盖合并、三重联锁判定（`load_drive_config` / `apply_overrides` / `resolve_runtime_mode`） |
| `pi/tools/cmd_vel_drive.py` | ZMQ PULL 接收 `/cmd_vel` → 控制器 → 电机；替代 `cmd_vel_sink` 的真实底盘入口 |
| `pi/tools/motor_probe.py` | 单/双电机安全探针（直接给一侧/两侧小占空比若干秒），首次上电/排障用 |
| `configs/drive/motor_at8236.yaml` | 默认配置（放在 `configs/drive/` 子目录，避免被相机配置加载测试遍历 `configs/*.yaml`） |
| `tests/test_drive_config.py` 等 | 配置校验、CLI/探针 dry-run、看门狗/去重/退出停车单测 |

既有 `pi/tools/cmd_vel_sink.py` **保留不动**，继续作为纯链路验收工具；`cmd_vel_drive` 复用它的
`validate_cmd` 与协议/去重/看门狗语义，但会真正驱动电机（dry 模式下只记录）。两者默认绑同一端口
`tcp://127.0.0.1:5560`，**不要同时运行**（会 bind 冲突）。

### 2.1 控制链路与语义

```
Host: Nav2 /cmd_vel ──> pc.ros2.cmd_vel_bridge ──ZMQ PUSH──> Pi: cmd_vel_drive (PULL)
                                                              │ validate_cmd（超速/类型/seq 去重）
                                                              │ controller.apply_command（记录目标/时间）
                                                              │ controller.tick（看门狗/斜坡/clamp+mix/写 driver）
                                                              └─> At8236Driver ─> DryRunBackend 或 LgpioBackend
```

- 协议保持 v1 明文 JSON：`{v:1, lin, ang, stamp, seq}`（与 `cmd_vel_sink` / Host bridge 完全一致）。
- `seq`：与上一条相同 → 拒收（疑似重放/重复包）；比上一条小 → 允许并计入 `seq_regressions`（兼容 Host bridge 重启后 seq 重新从 1 计数）。
- 限幅：`validate_cmd` 用配置 `max_linear_mps` / `max_angular_rps` 拒绝超限帧（计入 `rejected`）；
  控制器 `apply_command` 用 `clamp_cmd_vel` 对线速度/角速度分别独立限幅（超限才夹到边界）；
  `tick` 里先按 `ramp_s` 斜坡，再用 `mix_cmd_vel` 混控（若单轮超过 `max_wheel_speed_mps`，两轮等比缩放保留转向比）；
  最后 `At8236Driver.set_motors` 应用 `deadband` → `max_duty` → `invert`，返回**实际物理有符号 duty**。
- 退出/异常/超时：`cmd_vel_drive` 在 `finally` 里 `controller.stop()`（滑行）+ `controller.close()`；
  真实硬件下 `LgpioBackend.close()` 还会把各脚 PWM=0、拉低、释放并关闭 gpiochip。

## 3. 配置（`configs/drive/motor_at8236.yaml`）

默认 `--config` 为 `configs/drive/motor_at8236.yaml`（相对仓库根 `raspberry-pi/`）。
**不要**把电机配置放到 `configs/` 顶层：`tests/test_config_fixes.py` 会把 `configs/*.yaml` 当相机配置遍历加载。

### 3.1 字段与默认值

```yaml
drive:
  backend: dry              # dry | lgpio；默认 dry
  enable_motors: false      # 真实输出必须显式改为 true（仍需命令行 --enable）
  pwm_frequency_hz: 500.0   # 0.1..10000；lgpio 软件 PWM
  max_duty: 0.85            # 0 < max_duty <= 1；轮端占空比硬上限
  deadband: 0.0             # 0 <= deadband < 1；|duty| 小于该值按 0 处理
  ramp_s: 0.0               # >= 0；0=不限制；>0 为 0→满量程(1.0) 的线性秒数
  timeout_s: 0.6            # >= 0；看门狗；0=关闭（危险，仅调试）
  max_linear_mps: 0.35      # > 0；指令限幅（比 Host 默认 0.6 保守）
  max_angular_rps: 1.2      # > 0；指令限幅（比 Host 默认 1.5 保守）
  left_invert: false        # 左轮方向取反
  right_invert: false       # 右轮方向取反
  pins:
    left: {in1: 17, in2: 18}
    right: {in1: 22, in2: 23}
  encoders:                 # 可选、仅预留；本轮未实现
    left: {a: 20, b: 21}
    right: {a: 26, b: 27}
  geometry:
    wheel_radius_m: 0.0325      # 占位！按实车轮胎半径实测修改
    track_width_m: 0.16         # 占位！按两轮中心距实测修改
    max_wheel_speed_mps: 0.35   # 单轮线速度上限
```

几何参数说明：

- `wheel_radius_m`：当前仅作元数据/为后续编码器里程计预留；本轮差速混控只用 `track_width_m` 与 `max_wheel_speed_mps`。
- `track_width_m`：两轮中心距；转向时左右轮速度差取决于它。没有实测就用于实车转向会导致转弯半径偏差。
- `max_wheel_speed_mps`：混控后单轮线速度上限；超过时按比例缩放。
- **以上均为占位值，必须实测后再用于真实底盘**；文档与启动摘要都会提示。

### 3.2 严格校验规则（`pi/drive/config.py`）

- 顶层必须是 mapping；仅允许 `drive` 字段；`drive` 内仅允许上述字段；**未知字段、YAML 重复键、多文档 YAML 一律拒绝**。
- 除 `encoders` 可选外，`drive` 下所有字段**必填**（不提供“缺省默认”）；`encoders` 若出现则必须完整（left/right 的 a/b）。
- 类型严格：`backend` 只能是 `"dry"` 或 `"lgpio"`；布尔字段只接受 YAML `true/false`（拒绝 `0/1`/字符串）；
  数值只接受有限 int/float（拒绝 bool、字符串、null、`.nan`、`.inf`）；引脚只接受整数。
- 范围：`pwm_frequency_hz ∈ [0.1, 10000]`；`max_duty ∈ (0, 1]`；`deadband ∈ [0, 1)`（与 `DriveGeometry`/`At8236Driver` 一致）；`ramp_s/timeout_s >= 0`；
  `max_linear_mps/max_angular_rps > 0`；几何三项均 `> 0`；引脚 `0..53`、4 个电机引脚互异、编码器引脚互异且不与电机冲突、
  所有引脚避开保留 GPIO `{0,1,8,9,10,11,12,13}`。
- 失败抛 `DriveConfigError`（`ValueError` 子类），消息带**文件路径 + 字段路径**，如
  `configs/drive/motor_at8236.yaml: drive.pins.left.in1: GPIO12 为内核 pwm-2chan 保留，禁止用于电机/编码器`。
- 命令行覆盖值（`--max-duty`、`--pwm-frequency-hz` 等）走同一套范围校验；非法值 `exit 2`。

### 3.3 安全联锁：dry-run 与真实输出

**默认配置（`backend: dry` + `enable_motors: false`）永远只做 dry-run**：不 import/构造 `lgpio`、不 `gpiochip_open`、
不 claim 引脚、不输出任何 PWM；`DryRunBackend` 只记录逻辑/引脚占空比。

真实输出（armed）必须**同时**满足三个条件，缺一 `exit 2` 并给出明确提示（不会构造 `LgpioBackend`）：

1. 生效 backend 为 `lgpio`：YAML `backend: lgpio` 或命令行显式 `--backend lgpio`（命令行覆盖 YAML）；
2. YAML `enable_motors: true`（默认 `false`，必须显式修改配置）；
3. 命令行显式 `--enable`。

另外：`--enable` 与 `dry` backend 同时出现也会 `exit 2`（防矛盾/误用）；`--backend dry` 可强制把配置为 `lgpio` 的
场景压回 dry-run（需同时去掉 `--enable`）。

切到真实输出的最小步骤（先别接电机，或保持轮子悬空）：

```bash
# 1) 编辑 configs/drive/motor_at8236.yaml：
#    enable_motors: true        （必需）
#    backend: lgpio             （可选；也可以在命令行 --backend lgpio）
# 2) 首次真实探针务必小占空比、短时间、轮子悬空：
cd raspberry-pi
.venv/bin/python -m pi.tools.motor_probe --config configs/drive/motor_at8236.yaml \
    --backend lgpio --enable --side left --duty 0.15 --seconds 2.0
```

默认配置下执行 `--backend lgpio --enable` 会被拒绝并提示先把 `configs/drive/motor_at8236.yaml` 的 `enable_motors` 改为 `true`——这是刻意设计的双保险。

## 4. 工具用法

所有命令在仓库根 `raspberry-pi/` 下用 `.venv/bin/python` 运行。`--quiet` 只静默普通 stdout 信息；**安全警告和错误始终输出到 stderr**。

### 4.1 `pi.tools.motor_probe`（单/双电机探针）

```bash
.venv/bin/python -m pi.tools.motor_probe \
  [--config configs/drive/motor_at8236.yaml] \
  [--side left|right|both]          # 默认 left（单轮更保守）
  [--duty -1..1]                    # 默认 0.15；正=IN1 PWM 正转，负=反转
  [--seconds 0..30]                 # 默认 2.0；0=不输出 PWM，仅初始化/校验后立即停车
  [--backend dry|lgpio] [--enable] \
  [--pwm-frequency-hz 0.1..10000] [--max-duty 0..1] [--ramp-s >=0] [--quiet]
```

- 默认 dry-run；真实必须 `--backend lgpio --enable` 且 YAML `enable_motors: true`（三重联锁同 `cmd_vel_drive`）。
- `--duty` 超过 `max_duty` 时驱动层会限幅（stderr 警告，打印的 `applied duty` 是实际物理值）；`|--duty| > 1` 或非法参数 `exit 2`。
- `--ramp-s > 0`：在探针窗口内从 0 线性软启动到目标（`slew = 1/ramp_s` 满量程/秒）；`seconds < ramp_s` 时不会到目标、绝不超调，并给 stderr 警告。
- 配置的 `left_invert/right_invert` 通过驱动层 `MotorPins.invert` 生效；探针不经过几何/混控层，因此不会双重反相。
- 打印 `applied duty: left=+0.150 right=+0.000 (physical pin-layer; ...)`；dry-run 下可查看 `DryRunBackend.calls` 核对引脚级输出：
  元素为 `("pwm", gpio, freq_hz, duty)` 或 `("level", gpio, high)`（正转应写 `IN1=PWM, IN2=L`；反转写 `IN1=L, IN2=PWM`；停车写两脚 L）。
- 任何退出（到点/SIGINT/SIGTERM/异常）都会 `driver.stop()`（滑行）+ `driver.close()`；退出后 PWM 置 0。
- 退出码：正常/中断 0；参数/配置/初始化失败 2。

### 4.2 `pi.tools.cmd_vel_drive`（ZMQ → 电机）

```bash
.venv/bin/python -m pi.tools.cmd_vel_drive \
  [--config configs/drive/motor_at8236.yaml] \
  [--bind tcp://127.0.0.1:5560] \
  [--backend dry|lgpio] [--enable] \
  [--max-duty 0..1] [--pwm-frequency-hz 0.1..10000] [--timeout >=0] \
  [--max-linear >0] [--max-angular >0] [--ramp-s >=0] \
  [--left-invert] [--right-invert] \
  [--log /tmp/cmd_vel_drive.jsonl] [--duration 0] [--quiet]
```

- 协议/校验/去重/看门狗语义与 `cmd_vel_sink` 一致（复用 `validate_cmd`），额外驱动电机。
- 参数默认值优先取 YAML；显式命令行覆盖（`--max-linear` 等同时作用于 `validate_cmd`、`DriveGeometry`、`ControllerConfig`，保证三者一致）。
- `--left-invert/--right-invert` 只能打开（覆盖为 true）；要关闭请改 YAML。
- 启动打印摘要（backend/armed/bind/timeout/限幅/斜坡/max_duty/频率/引脚/反相/几何）；真实模式额外给 stderr 安全警告。
- 每收到合法命令：`apply_command`（记录目标/时间）→ 每轮 `tick`（看门狗/斜坡/混控/写 driver）→ 打印/JSONL：
  `{"ts":<monotonic>,"lin":...,"ang":...,"seq":...,"left_duty":...,"right_duty":...}`（JSONL 追加写、逐行 flush）。
- `lin/ang` 是已通过校验/限幅的接受指令；`left_duty/right_duty` 是 **tick 当拍实际下发的物理轮端有符号 duty**
  （`At8236Driver.set_motors` 返回值，已含 `deadband`/`max_duty`/`invert`）。
- 看门狗：超过 `timeout_s` 没有新合法指令 → `tick` 触发滑行停车并打印一次 `WATCHDOG stop (no cmd > 0.6s)`；
  收到下一条合法指令后恢复；`--timeout 0` 关闭看门狗（stderr 警告，**危险，仅调试**）。
- 退出：`--duration` 到点正常退出；`SIGINT`/`SIGTERM` 只置停止标志（约 50ms 轮询内响应）；所有路径 `finally` 执行
  `controller.stop()` + `controller.close()`；最后打印 `received=… rejected=… timeouts=… seq_regressions=…`。
- 退出码：正常/中断 0；参数/配置/联锁/初始化（含 lgpio 打开失败）/`--log` 打开失败/bind 失败 = 2。
- `--bind` 默认仅本机 `127.0.0.1`；跨机需显式 `tcp://0.0.0.0:5560`（stderr 警告：明文无认证，仅限隔离实验网/SSH 隧道）。
- 日志字段 `left_duty/right_duty` 是 **tick 当拍实际下发的轮端物理占空比**（`At8236Driver.set_motors` 返回，已含 `deadband`/`max_duty`/`invert`）。

快速本机 dry-run 验收（另开终端发一帧）：

```bash
# 终端 A（在 raspberry-pi/ 下）：dry-run 接收端
.venv/bin/python -m pi.tools.cmd_vel_drive --bind tcp://127.0.0.1:5560 --duration 5 --log /tmp/drive.jsonl

# 终端 B（同样在 raspberry-pi/ 下）：用 .venv 里的 pyzmq 直接发一条 v1 JSON；与 Host encode_cmd 输出同格式
.venv/bin/python -c "import json,time,zmq; c=zmq.Context(); s=c.socket(zmq.PUSH); s.connect('tcp://127.0.0.1:5560'); s.send(json.dumps({'v':1,'lin':0.2,'ang':0.0,'stamp':time.monotonic(),'seq':1}).encode()); time.sleep(0.2); s.close(); c.term()"
```

 上面这条已在本仓库环境实测：dry-run 终端收到 1 帧（`received=1`），JSONL 记录 `left_duty/right_duty≈0.5714`；0.6s 后打印 `WATCHDOG stop`。
Host 侧同格式编码可在 `macos-pc/` 下验证（纯 Python，不需要 pyzmq）：`python3 -c "from pc.ros2.cmd_protocol import encode_cmd; print(encode_cmd(0.2, 0.0, seq=1))"`；
实际发送请用装有 `rclpy` 与 `pyzmq` 的 Host 环境运行 `cmd_vel_bridge`（见 6.1），或任意 ZMQ PUSH 客户端。

## 5. 安全操作顺序（首次上电/新底盘）

> 原则：**先软件 dry-run，再真实小占空比，再闭环链路；全程轮子悬空/模块架空、有人值守、急停可达。**

1. **断电接线核对**：电池 5–12V 只接模块 VM；Pi 与模块共地；电机口 A/B 按丝印；不用 Pi 给电机供电；
   模块 5V 不硬并 Pi 5V；确认电机 4 脚（17/18/22/23）未被 SPI0/IMU（8-11）、`pwm-2chan`（12/13）、0/1 占用。
2. **软件 dry-run 自检**：运行 `tests/test_drive_config.py`、`tests/test_cmd_vel_drive.py`、`tests/test_motor_probe.py`；
   再跑 `motor_probe`（默认 dry）与 `cmd_vel_drive`（默认 dry），确认打印/JSONL 正常、超速/重复 seq 被拒、看门狗打印、退出后无残留。
3. **架空/轮子悬空**：把底盘垫高或拆下轮子；确认电池开关/急停在手边。
4. **真实探针（单轮、小占空比、短时间）**：先在 YAML 设 `enable_motors: true`；
   `motor_probe --backend lgpio --enable --side left --duty 0.15 --seconds 1.0 --max-duty 0.4`；观察轮子转向/声音/电流/发热；
   若方向相反：断电，把配置 `left_invert` 改 `true`（推荐）或对调该电机两根线；再测 `--side right`；
   确认左右都正确后，可 `--side both --duty 0.15 --seconds 1.0` 检查两侧同向。**不要一上来用大 duty 或长时间堵转。**
5. **真实 `cmd_vel_drive`（轮子仍悬空、低速限幅）**：
   `cmd_vel_drive --backend lgpio --enable --bind tcp://127.0.0.1:5560 --max-linear 0.1 --max-angular 0.4 --max-duty 0.4 --timeout 0.6 --duration 10`；
   用本机 PUSH 或 Host bridge 发小指令；验证正/反转、左右转向、看门狗（停发 → `WATCHDOG stop`、轮子滑行停）、
   `Ctrl-C`/`SIGTERM` 退出停车、超速/重复 seq 被拒、`--duration` 到点停车。
6. **接 Host bridge**：见第 6 节；先本机/SSH 隧道，再隔离实验网直连；先低速，确认看门狗与零速帧；
   落地前确认周围安全、急停可达、有人监护；先慢速直线/原地转，再逐步提速。

**禁止**：跳过 dry-run 直接上电；轮子落地无人值守运行；用大 duty 首次测试；把模块 5V 与 Pi 5V 硬并；
用 Pi 给电机供电；运行中改接线；在没有急停/监护的情况下用 Nav2 自动跑真实底盘。

## 6. 与 Host bridge / Nav2 bench 配合

Host 侧（`macos-pc/pc/ros2/`）：

- `cmd_vel_bridge.py`：订阅 ROS 2 `/cmd_vel`，按 Host 侧 `--max-linear`（默认 0.6）/`--max-angular`（默认 1.5）做 `clamp_twist`，
  编码成同一 v1 JSON 经 ZMQ PUSH 发给 Pi；退出时补发一帧零速（`seq+1`，`LINGER=300`），并提示若零速帧发送失败。
- `fake_base.py`：**bench 用假底盘**，订阅 `/cmd_vel` 积分发布 `/odom` 与 `odom->base_link` TF，让 Nav2 在没有底盘时完成规划-控制-里程计闭环；它**不是电机驱动**。

### 6.1 bench（无真实底盘）

```bash
# Host（macos-pc/，需在已 source ROS 2 且装有 rclpy/pyzmq 的环境中）：
#   fake_base 负责 /odom；bridge 把 /cmd_vel 发给 Pi 的 cmd_vel_drive（dry-run 或真实）
python -m pc.ros2.fake_base --max-linear 0.35 --max-angular 1.2
python -m pc.ros2.cmd_vel_bridge --endpoint tcp://127.0.0.1:5560 --max-linear 0.35 --max-angular 1.2
# Pi（raspberry-pi/）：先用 dry-run 验证链路；真实底盘时轮子必须悬空，且 fake_base 的 odom 只能当 bench 参考，不是真实里程计
.venv/bin/python -m pi.tools.cmd_vel_drive --bind tcp://127.0.0.1:5560 --duration 60
```

注意：Host bridge 默认限幅 0.6/1.5 大于 Pi 配置 0.35/1.2；**直接把 Host 默认值发到 Pi 会被判超速拒收**。
接真实 Pi 时请让 Host `cmd_vel_bridge`（以及 `fake_base`）用 `--max-linear 0.35 --max-angular 1.2`，或同步调整两侧限幅并保持一致。

### 6.2 真实底盘与 Nav2（当前限制）

- 真实底盘**目前没有编码器读取、没有 `/odom`、没有 TF、没有速度闭环**；`cmd_vel_drive` 只做开环 `/cmd_vel → 占空比`。
- 因此 **Nav2 不能直接用于真实底盘闭环**：Nav2 需要 `/odom` + TF；`fake_base` 的里程计是假的，只能用于 bench，
  不能代表真实底盘位置。当前真实底盘只适合手动 `/cmd_vel`（`ros2 topic pub` 或速度遥操作）低风险验证。
- 后续接入真实里程计/闭环时：实现编码器读取（GPIO20/21/26/27 已在配置预留）→ 轮速/里程计 → 发布 `/odom` + TF，
  再替换 `fake_base` 接入 Nav2；届时也需重新评估 PID/限幅/看门狗与机械安全。
- 联调时 Pi 端跨机监听：`--bind tcp://0.0.0.0:5560`（有明文无认证风险警告）；更推荐 SSH 隧道/隔离实验网，
  Host 侧 `--endpoint tcp://<pi-ip>:5560`。Pi 防火墙/网络连通性、同网段/路由需先确认。

## 7. 看门狗、限幅、斜坡、去重

### 7.1 看门狗

- Pi 侧 `timeout_s` 默认 0.6s；Host 侧 `fake_base --cmd-timeout` 默认也是 0.6s，但**最终安全由 Pi 端负责**。
- `MotorController.tick` 检测到超过 `timeout_s` 没有合法指令时：`driver.stop(brake=False)`（滑行）+ 目标归零 + `watchdog_stops` 计数；
  `cmd_vel_drive` 主循环只打印一次 `WATCHDOG stop (no cmd > 0.6s)` 并计入 `timeouts`；收到下一条合法指令后恢复。
- 如果最后一条指令本身是零速帧（Host bridge 正常退出/停止发送），电机已停；之后静默超过 `timeout_s` 仍会打印一次 WATCHDOG 作为链路静默提示，
  不会产生运动。
- `--timeout 0` / `timeout_s: 0` 关闭看门狗（stderr 警告）；链路断/ Host 掉线时**不会自动停车**，仅用于调试，禁止真实底盘无人值守。
- Host bridge 退出会补发零速帧；若增强链路可用性，可增加心跳/重连/看门狗，但本轮未做。

### 7.2 限幅

- 协议入口：`validate_cmd` 用 `max_linear_mps` / `max_angular_rps` 拒绝超限帧（`rejected++`，不改变电机输出）。
- 控制器：`apply_command` 用 `clamp_cmd_vel` 对线速度/角速度**分别独立限幅**；实际生效上限取 `min(ControllerConfig.max_*, DriveGeometry.max_*)`；
  本工具把同一组命令限幅同时传给 `DriveGeometry` 与 `ControllerConfig`，保证一致。`tick` 中的 `mix_cmd_vel` 再做单轮
  `max_wheel_speed_mps` 等比缩放（保留转向比），此时轮端逻辑 duty 可到 `±1.0`。
- 驱动层：`deadband`（默认 0，`0 <= deadband < 1`）死区 → `max_duty`（默认 0.85）硬上限 → `invert`；
  `At8236Driver.set_motor/set_motors` 返回并写入实际物理有符号 duty（`last_output` 可查；`states` 为 coast/forward/reverse/brake）。
- Host bridge 的 0.6/1.5 只是 Host 侧限幅，**不会**放大 Pi 侧；请两侧配置一致（见 6.1）。

### 7.3 斜坡

- `ramp_s`（`--ramp-s`）默认 0=不限速，直接到位；`>0` 时每秒最多变化 `1/ramp_s` 的满量程（按归一化比例线性逼近），左右轮各自限速；
  看门狗/显式 stop 不受斜坡限制，立即停车。
- `cmd_vel_drive` 的斜坡在 `MotorController.tick` 中完成；`motor_probe` 不经过控制器，自带的 `--ramp-s` 是在探针窗口内线性软启动。
- 斜坡不等于电流/力矩限制；堵转保护仍依靠 `max_duty`、`timeout_s`、机械急停与人工监护。

### 7.4 seq 去重

- 与上一条合法命令 `seq` 相同：拒收（`rejected++`），不更新输出；
- `seq` 回退（小于上一条）：允许（Host bridge 重启后从 1 重新计数），计入 `seq_regressions`；
- 协议 v1 明文无认证：seq 只能防重复包，不能防恶意伪造/重放；默认只监听 127.0.0.1。

## 8. 常见问题（排查）

**Q1：真实模式下轮子完全不动？** 按顺序查：

1. 是否真的 armed？stderr 是否提示真实输出已启用；`backend=lgpio armed=True` 是否出现在启动摘要；确认 YAML `enable_motors: true` 且命令行 `--enable`。
2. 电池 5–12V 是否接好/开关打开/电量足够；模块电源灯；**Pi 与模块是否共地**。
3. 电机口是否插牢、A/B 通道与丝印是否对应、线序是否接反；轮子是否被机械卡住。
4. 配置引脚（17/18/22/23）与接线是否一致；是否误用了保留 GPIO 导致配置/初始化失败（stderr 有报错，exit 2）。
5. 命令是否被拒：看 stdout `reject: 超速指令…` / `重复 seq`；检查 Host 限幅是否超过 Pi `max_linear/max_angular`。
6. 先跑 `motor_probe --backend lgpio --enable --side left --duty 0.15 --seconds 1` 隔离问题：探针能转说明驱动/接线 OK，问题在 ZMQ/参数/联锁。
7. 真实初始化失败（lgpio 打不开 gpiochip/claim 失败）：`LgpioBackend` 本身惰性打开，但 `At8236Driver` 初始化会立即写四脚 L，
   从而打开 gpiochip/claim；失败时工具会清理已建资源并 `exit 2`，stderr 有具体错误。检查是否有其他进程占用这些 GPIO
   （如别的服务/上一次未退出进程）、`lgpio` 版本与权限，以及 `/dev/gpiochip0` 是否存在。
8. `max_duty`/`deadband` 是否设置过小导致占空比被限到接近 0；`--duty 0` 或 `--seconds 0` 不会输出 PWM。

**Q2：某个轮子转向反了？** 断电后把配置对应侧 `left_invert` / `right_invert` 改为 `true`（推荐，便于追溯），或对调该电机两根线。
不要同时用 `left_invert` 和接线反相，也不要在自定义代码里再叠加一层反相（只使用 `MotorPins.invert` 这一层）。

**Q3：电机有啸叫/抖动/发热？** `lgpio.tx_pwm` 是软件定时 PWM（非硬件 PWM），Pi 5 上频率/占空比会有抖动和 CPU 调度噪声；
500Hz 默认值较安静，50Hz 会明显可闻；过高频率（数千 Hz 以上）可能抖动更大/占 CPU。可尝试 500–2000Hz 折中；
低速小 duty 时电机可能因静摩擦/死区不转或抖动（可适当设 `deadband` 或略提高 duty，但注意发热）。软件 PWM 下电机啸叫属预期限制，
不能与硬件 PWM/专用驱动芯片相比。若需更好性能，可评估硬件 PWM（GPIO12/13 目前被内核 `pwm-2chan` 占用，改动需另行评估设备树/启动配置，本轮不做）
或换用 I2C/SPI PWM 驱动板（如 PCA9685）——均需重新验证。

**Q4：为什么不能把 `motor_at8236.yaml` 放 `configs/` 顶层？** `tests/test_config_fixes.py` 会遍历 `configs/*.yaml` 并用相机 `load_config()` 加载；
电机配置放在 `configs/drive/` 子目录即可避免误加载。默认 `--config` 已指向 `configs/drive/motor_at8236.yaml`。

**Q5：`--backend lgpio --enable` 被拒绝 / exit 2？** 默认配置 `enable_motors: false`；先把 `configs/drive/motor_at8236.yaml` 的 `enable_motors` 改为 `true`。
如果只传 `--backend lgpio` 没有 `--enable`，也会拒绝（安全）；`--enable` 配 `dry` 同样拒绝。错误信息会说明缺哪一条。

**Q6：看门狗没停车/一直不动？** 确认 `timeout_s > 0`（`--timeout 0` 会关闭看门狗）；确认 Host 端没有再持续发指令；
`WATCHDOG stop` 只打印一次是正常设计（同一段静默只提示一次），收到新指令后重新布防。

**Q7：Host bridge 连不上 / 收不到帧？** 跨机时 Pi 必须 `--bind tcp://0.0.0.0:5560`（或指定网卡 IP），Host `--endpoint tcp://<pi-ip>:5560`；
检查网络连通/防火墙；确认 Pi 未同时运行 `cmd_vel_sink`（同端口 bind 冲突）；Pi 端 `received` 是否增长、`rejected` 是否增长（限幅/格式/seq）。

## 9. 已知限制与未验证项

- **未上真实电机实测**：本轮只有 dry-run/单元测试与接口对齐；真实 `lgpio` PWM 输出、转向、频率、噪声、发热、电流、
  机械安装、实际看门狗停车均需实机按第 5 节验证。**不要宣称已实车验证。**
- **无编码器/无里程计/无闭环**：编码器引脚仅预留；没有轮速反馈、没有 `/odom`、没有 TF、没有 PID/速度环、没有堵转/过流检测；
  `fake_base` 只能 bench，Nav2 真实底盘闭环必须等编码器/里程计实现。
- **几何参数为占位值**：`wheel_radius_m=0.0325`、`track_width_m=0.16`、`max_wheel_speed_mps=0.35` 必须按实车实测修改；
  `wheel_radius_m` 本轮仅元数据/预留；错误的 `track_width_m`/`max_wheel_speed_mps` 会导致转向/速度不准确。
- **软件 PWM 限制**：`lgpio.tx_pwm` 软件定时，频率/抖动/噪声/CPU 占用受限；Pi 5 不使用 `RPi.GPIO`；GPIO12/13 硬件 PWM 当前不可用。
- **安全边界**：默认滑行停车（非刹车）；无硬件急停/电源切断反馈；无电流/温度保护；`--timeout 0` 可关闭看门狗；
  真实运行必须有人值守、机械急停可达、轮子不得无人看管落地运行。
- **通信安全**：ZMQ 明文 JSON、无认证/加密/防重放；默认只 bind 127.0.0.1；`0.0.0.0` 仅隔离实验网/SSH 隧道。
- **Host 侧未改动**：`cmd_vel_bridge.py` / `fake_base.py` 的默认限幅为 0.6/1.5，需命令行显式设为 0.35/1.2 或与 Pi 配置对齐；
  本轮未修改 Host 侧文件；其零速帧/看门狗/seq 行为沿用既有实现。
- **单实例/静态配置**：同一端口只能一个接收端；配置修改需重启工具；无热加载/动态重配。
- **不适用于安全关键场景**；本模块与文档不构成任何实车安全认证。

## 10. 参考与相关文件

- 配置：`configs/drive/motor_at8236.yaml`
- 核心：`pi/drive/at8236.py`、`pi/drive/diff_drive.py`、`pi/drive/controller.py`、`pi/drive/config.py`
- 工具：`pi/tools/cmd_vel_drive.py`、`pi/tools/motor_probe.py`；链路验收参考 `pi/tools/cmd_vel_sink.py`
- Host：`macos-pc/pc/ros2/cmd_vel_bridge.py`、`fake_base.py`、`cmd_protocol.py`
- 测试：`tests/test_drive_config.py`、`tests/test_cmd_vel_drive.py`、`tests/test_motor_probe.py`（及核心库对应测试）
- 其他 Pi 文档：`docs/runbook.md`、`docs/interfaces.md`、`docs/imu.md`、`docs/imu_timing.md`
