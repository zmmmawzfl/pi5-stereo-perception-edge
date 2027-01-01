# MD-AT8236 V1.0 双路电机驱动（Raspberry Pi 5 / Edge）

> 状态：2026-12-30 按实物照片核对模块为 **MD-AT8236 V1.0**（2×AT8236、2×7 排针、无编码器接口/ENA/STBY）。**2026-12-31 已完成真实电机上电点动、首次霍尔编码器诊断，并于当晚改线复测四路正确（GPIO20/21/26/27）**：左右电机均可由对应侧驱动、四路霍尔均有正交输出；首次诊断发现两根信号线插错（左绿 B=Pin36 应改 Pin40/GPIO21；右黄 A=Pin35 应改 Pin37/GPIO26），现已改线并复测通过，详见 §5.4 与 [gpio_wiring.md](gpio_wiring.md)。
> 接线图（含线色/电机 6-pin 线色）：[motor_at8236_wiring.png](images/motor_at8236_wiring.png)（由 `hardware/make_motor_wiring.py` 生成）；编码器/6-pin 分流示意图：[motor_encoder_wiring.png](images/motor_encoder_wiring.png)（由 `hardware/make_encoder_wiring.py` 生成）；**全部 GPIO 总图（电机+编码器+IMU+电源）**：[gpio_all_wiring.png](images/gpio_all_wiring.png)（由 `hardware/make_gpio_wiring.py` 生成，说明见 [gpio_wiring.md](gpio_wiring.md)）；IMU 细节：[imu_wiring.png](images/imu_wiring.png)。
> 软件默认 **dry-run / enable_motors: false**：不初始化 lgpio、不输出真实 PWM；真实输出需三重联锁，见 §4.1。
> 说明：代码、dry-run 与测试已验证；**真实电机/霍尔已完成首次上电诊断**（§5.4；低占空比 8–12%，之后默认仍为 dry-run）。本机 lgpio 0.2.2 已装，`/dev/gpiochip0` 存在，用户 `chenai` 在 `gpio` 组。编码器只读软件已实现（§5.5，`pi.tools.encoder_read`），2027-01-01 已通过 0.20 duty 通电联动验证；里程计/速度闭环仍未实现。

## 1. 硬件与接线

### 1.1 模块引脚（以模块丝印为准）

实物为两列 7 针排针（面对丝印，上→下）：

| 左排 7 针 | 说明 | 右排 7 针 | 说明 |
|---|---|---|---|
| AOUT2 | 电机 A 输出 2 | GND | 电源地 |
| AOUT1 | 电机 A 输出 1 | VM | 电机电源 5–17V |
| BIN1 | 电机 B 输入 1 | VCC | 逻辑参考 3.3V |
| BIN2 | 电机 B 输入 2 | AIN2 | 电机 A 输入 2 |
| VCC | 逻辑参考 3.3V | AIN1 | 电机 A 输入 1 |
| VM | 电机电源 5–17V | BOUT1 | 电机 B 输出 1 |
| GND | 电源地 | BOUT2 | 电机 B 输出 2 |

- 规格（实物图）：VM 5–17V；逻辑输入 VIN 0–5.25V；逻辑参考 VCC 0–4V；PWM 0–100kHz；单路额定 3A、峰值 6A。
- 两侧的 VCC / VM / GND 各有一针；通常内部同名针相连（并联/备用），但接线前请用万用表/丝印复核。**从同一侧各取一针接线即可**（或仅用一侧）；只接 Pi 侧时，**另一侧同名 VCC/VM/GND 空着是正常的**。不要把两侧接成不同电压；GND 必须与 Pi、电池/电源负极共地。
- 模块**没有编码器接口**（无编码器输出、无 ENA/STBY）；旧文档里的 Yahboom/PH2.0-6P 编码器假设已作废。
- **电机自带 6-pin 编码器线**（按用户提供的电机照片图例）：红=电机电源 +（M2）、白=电机电源 −（M1）、蓝=编码器电源 + 3.3V、黑=编码器电源 − GND、黄/绿=信号反馈 C1/C2。6-pin 座照片方向 Pin1→6：Pin1 白(M−)、Pin2 黑(编码器−)、Pin3/4 黄/绿(C1/C2)、Pin5 蓝(3.3V)、Pin6 红(M+)；黄/绿具体 A/B 以实物通断为准。
- 2026-12-31 已实际接线：红/白→AOUT/BOUT；蓝/黑/黄/绿已按 §1.5 接 Pi（实测两根信号线插错，见 §5.4）。编码器只读软件见 §5.5（`encoder_read`）；蓝/黑/黄/绿不要碰 VM/电机输出。

### 1.2 与 Raspberry Pi 5 接线（本仓库默认配置）

| 线色（建议） | Pi 5 物理引脚/来源 | 功能 | 模块引脚 | 说明 |
|---|---|---|---|---|
| 细红 | Pin 1 | 3.3V | VCC | 逻辑参考 3.3V；**严禁接 5V**（Pin2/4） |
| 黑 | Pin 6 | GND | GND | 与电池/电源负极共地（同一节点） |
| 黄 | Pin 11 | GPIO17 | AIN1 | 左电机 A 输入 1（YAML `left.in1`） |
| 绿 | Pin 12 | GPIO18 | AIN2 | 左电机 A 输入 2（YAML `left.in2`） |
| 蓝 | Pin 15 | GPIO22 | BIN1 | 右电机 B 输入 1（YAML `right.in1`） |
| 紫 | Pin 16 | GPIO23 | BIN2 | 右电机 B 输入 2（YAML `right.in2`） |
| 粗红 | 电池/稳压电源 +（5–17V） | VM | VM | 电机电源；串开关/保险；**不要用 Pi 5V/3.3V 供电机** |
| 粗黑 | 电池/电源 − | GND | GND | 与 Pi Pin 6 共地（同一节点） |
| 电机红 | 左电机 M2+ | 电机 + | AOUT1 | 左电机电源 +（转向反可对调，或改 `left_invert`） |
| 电机白 | 左电机 M1− | 电机 − | AOUT2 | 左电机电源 − |
| 电机红 | 右电机 M2+ | 电机 + | BOUT1 | 右电机电源 +（转向反可对调，或改 `right_invert`） |
| 电机白 | 右电机 M1− | 电机 − | BOUT2 | 右电机电源 − |

> 线色为建议的杜邦线/导线颜色：**细红=Pi 3.3V→VCC、粗红=电池+→VM**，两种红色不能混用；实际线色以丝印、通断和万用表为准。完整线色图见 [motor_at8236_wiring.png](images/motor_at8236_wiring.png)。

> 引脚映射已写入 `configs/drive/motor_at8236.yaml` 与接线图；若改线，务必同步修改 YAML 的 `pins.left/right`。

### 1.3 保留/禁止占用的 GPIO

- 以下为 **BCM GPIO 编号**（括号为 Pi 5 物理 Pin）：0/1（Pin27/28）保留（HAT ID）；8/9/10/11（Pin24/21/23/19）SPI0 / IMU（CS/SCLK/MISO/MOSI）；12/13（Pin32/33）内核 pwm-2chan；25（Pin22）可作 IMU 可选 INT1（见 `docs/imu.md`）。
- 电机用 BCM 17/18/22/23（物理 Pin 11/12/15/16），不冲突。编码器目标 BCM 20/21/26/27（物理 Pin 38/40/37/13）；2026-12-31 已改线并复测四路正确（GPIO20/21/26/27；旧 Pin36/Pin35 空出），2026-12-31 深夜已有只读 `encoder_read`（§5.5），详见 [gpio_wiring.md](gpio_wiring.md)。

### 1.4 接线检查（断电操作）

1. 接线前断开电池/电源，先接逻辑与地，再接电机与 VM。
2. 核对模块丝印：VCC 只接 Pi 3.3V；VM 接 5–17V 电池/稳压源；GND 共地。
3. 核对电机线色：红线(+)→AOUT1/BOUT1，白线(−)→AOUT2/BOUT2；蓝/黑/黄/绿编码器线按 §1.5 接 Pi、**不接模块**；转向反了优先改软件 `left_invert`/`right_invert`。
4. 电池侧建议串开关/保险；上电前车轮架空、手边可立即断电。
5. 若板载电源灯/芯片发烫、VM 电压异常，立即断电复查；不要带电插拔排针。

### 1.5 霍尔编码器接线（2026-12-31 已接；软件只读计数见 §5.5）

电机自带的 6-pin 线中，红/白只接电机电源（AOUT/BOUT），**蓝/黑/黄/绿是编码器线，直接接 Raspberry Pi，不接 MD-AT8236**（模块没有编码器接口）。按当前配置预留的引脚（**2026-12-31 实测两根插错，见 §5.4；下面是目标脚**）：

> 接线示意图（6-pin 线束分流、Pi 5 40-pin 高亮、引脚对照表、PWM 选择）：[motor_encoder_wiring.png](images/motor_encoder_wiring.png)。图中色块严格对应原图线色：红=电机电源+、白=电机电源−、蓝=编码器电源+ 3.3V、黑=编码器电源− GND、黄/绿=信号反馈；紫/橙/灰仅表示 Pi 逻辑/5V 警告/预留，不是线束颜色。全部 GPIO（含 IMU/电机逻辑/编码器实测）总图见 [gpio_all_wiring.png](images/gpio_all_wiring.png) 与 [gpio_wiring.md](gpio_wiring.md)。

| 电机 6-pin 线 | 功能 | 接到哪里 | 说明 |
|---|---|---|---|
| 蓝 | 编码器电源 + | Pi **3.3V**（物理 Pin 1 或 17） | 按电机照片图例为 3.3V；接前确认电机编码器额定电压，**不要接 Pi 5V**（Pin 2/4）或电机 VM |
| 黑 | 编码器电源 − / GND | Pi **GND**（Pin 6/9/14/20/25/30/34/39 任一） | 与 Pi、电池/电机电源共地 |
| 黄 / 绿（左电机 C1 / C2） | 左轮霍尔 A/B 相信号 | **BCM GPIO20 / GPIO21** = 物理 **Pin 38 / Pin 40** | 按 `configs/drive/motor_at8236.yaml` 的 `encoders.left.a/b` |
| 黄 / 绿（右电机 C1 / C2） | 右轮霍尔 A/B 相信号 | **BCM GPIO26 / GPIO27** = 物理 **Pin 37 / Pin 13** | 按 `encoders.right.a/b`；**物理 Pin 13 对应 BCM27，不是 BCM13（Pin33）** |

- 黄/绿哪根是 C1/A、哪根是 C2/B 以实物通断和转向为准；如果计数方向相反，交换该轮 A/B 两根线或以后在软件里取反，不必改电机线。
- Pin1→6 的线序按原图主图引脚定义（Pin1 白/电机−、Pin2 黑/编码器−、Pin3 黄/C1、Pin4 绿/C2、Pin5 蓝/3.3V、Pin6 红/电机+）；插头若从另一面看线序会镜像（红在最上、白在最下），接线以 Pin 定义、丝印和通断为准。
- 霍尔编码器常见为开漏/集电极开路输出：`encoder_read` 会对这 4 个 GPIO claim input 并打开 **Pi 内部上拉**；不要把信号线接到 5V 或 VM。
- 2026-12-31 已接编码器：`encoder_read` 只读四倍频计数/方向（§5.5），`encoder_watch` 做逐脚边沿诊断（§5.4）；**不写 PWM、不参与速度闭环/里程计**（`pi/drive/config.py` 只做范围/保留/冲突校验）。

## 2. 真值表与 PWM 模式

| IN1 | IN2 | 功能（模块真值表） | 本代码 |
|---|---|---|---|
| 0 | 0 | 滑行/休眠（coast） | `stop(brake=False)`：两脚 L + PWM=0 |
| 1 | 0 | 正转（PWM 快衰减：IN1=PWM，IN2=L） | 前进/正占空比 |
| 0 | 1 | 反转（PWM 快衰减：IN1=L，IN2=PWM） | 后退/负占空比 |
| 1 | 1 | 刹车（brake） | `stop(brake=True)`：两脚 H |
| PWM | 0 / 0 | PWM 正/反转调速 | 默认快衰减 |

- 代码默认**快衰减**：正转 IN1=PWM、IN2=L；反转 IN1=L、IN2=PWM；停转先将 PWM 置 0 再把两脚拉 L（滑行）。
- 模块也支持慢衰减（IN1=1/IN2=PWM 或 IN1=PWM/IN2=1），当前代码不启用，保持默认。
- PWM 频率：模块支持 0–100kHz；lgpio 软件 PWM 默认 **500Hz**（可调 0.1–10000Hz）。500Hz 可能有轻微可闻啸叫；50Hz 更明显；过高增加 CPU/抖动。内核 PWM GPIO12/13 当前被占用，未使用。
- 输入高电平 3.3V（Pi GPIO）即可；VIN 虽耐压 5.25V，但不要用 5V 驱动 Pi 输入。

### 2.1 要不要改用硬件 PWM？

**结论：现阶段不用改硬件 PWM，继续用 lgpio 软件 PWM；先把 500Hz 作为基线，若啸叫明显可把 `pwm_frequency_hz` 调到 1–5kHz 试。** 等以后做编码器速度闭环/高精度调速、实测软件 PWM 抖动成为瓶颈时，再评估硬件 PWM 并单独做 A/B 与验证。依据（2026-12-31 在 Pi 5 上核对）：

- **当前实现**：`LgpioBackend` 调 `lgpio.tx_pwm` 软件 PWM，默认 500Hz、允许 0.1–10000Hz；引脚为 BCM17/18（左）与 22/23（右）。模块支持 0–100kHz；500Hz 可能有轻微可闻啸叫，软件频率越高 CPU 占用/抖动越大。
- **Pi 5 硬件 PWM 可用脚**：硬件 PWM0/PWM1 只能路由到 **GPIO12/13**（alt0）或 **GPIO18/19**（alt5）等固定脚（见 `/boot/firmware/overlays/README`）；当前 `/boot/firmware/config.txt` 已有 `dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4`，`pinctrl 12/13` 显示 PWM0_CHAN0/1；**GPIO17/22/23 不支持硬件 PWM**，GPIO18 当前是左电机 IN2、GPIO19 未启用 PWM。
- **为什么不能只改一个开关**：当前快衰减方案中，正转 PWM 加在 IN1、反转 PWM 加在 IN2，每个电机两脚都可能需要 PWM；两路硬件 PWM 通道无法直接覆盖四路输入。若改接线/overlay 把两路电机各挪到一个硬件 PWM 脚，还要重设方向脚与慢衰减/使能逻辑；`pwm-pio` overlay 虽可在 Pi 5 任意 GPIO0–27 出最多 4 路 PIO PWM，但需要新的内核 PWM 后端，不是现有 lgpio 代码的配置项。
- **当前收益/风险**：真实电机已做 8–12% 短时点动诊断（§5.4），但转向/载重/温升/闭环尚未验证；此时改接线和 overlay 只会增加新变量。软件 PWM 在 500Hz–5kHz 足够完成首次点动、差速混控与低速度闭环验证；等编码器读取、测速和速度环做完，再用实测抖动/噪声决定是否切换。
- 如果以后切换：必须同步修改 `configs/drive/motor_at8236.yaml` 的 `pins.left/right`、overlay/启动配置、`at8236.py` 后端（或新增硬件 PWM 后端），并重新跑 dry-run/点动/看门狗/限幅/编码器闭环测试；不要只改一行频率就上电。

## 3. 软件结构

### 3.1 文件

- `pi/drive/at8236.py`：真值表输出、`DryRunBackend`、`LgpioBackend`、`At8236Driver`（限幅/方向/停止）。
- `pi/drive/diff_drive.py`：差速运动学与限幅（纯逻辑）：`v_left = v - ω·track/2`，`v_right = v + ω·track/2`；任一轮超过 `max_wheel_speed_mps` 时按比例同时缩小；占空比 = 轮速 / `max_wheel_speed_mps`。
- `pi/drive/controller.py`：`MotorController`（指令限幅、混合、看门狗、斜坡、空闲/停车状态）。
- `pi/drive/config.py`：YAML 严格校验（未知字段/重复键/类型/范围/GPIO 保留冲突均报带路径错误）。
- `pi/drive/encoder.py`：`QuadratureDecoder` 正交四倍频状态机 + `monitor_encoders` 轮询汇总（纯逻辑、可注入读脚/时钟）。
- `pi/tools/encoder_read.py`：只读编码器 CLI（四倍频计数/方向/invalid，可选 CPR→rpm；不驱动电机）。
- `pi/tools/motor_probe.py`：单/双电机点动探针。
- `pi/tools/cmd_vel_drive.py`：ZMQ PULL 接收 Host `/cmd_vel` 桥接 JSON → 电机。
- 配置：`configs/drive/motor_at8236.yaml`；测试：`tests/test_at8236_drive.py`、`test_drive_config.py`、`test_diff_drive.py`、`test_motor_controller.py`、`test_motor_probe.py`、`test_cmd_vel_drive.py`、`test_encoder_read.py`。

### 3.2 控制链路

Host（ROS 2/Nav2）→ `cmd_vel_bridge`（/cmd_vel → ZMQ PUSH）→ Pi `cmd_vel_drive.py`（ZMQ PULL；默认只绑定 127.0.0.1:5560）→ `MotorController` → `At8236Driver` → `LgpioBackend` → MD-AT8236。

- 协议 v1 JSON：`{"v":1,"lin":<m/s>,"ang":<rad/s>,"stamp":<ms>,"seq":<int>}`；`validate_cmd` 校验版本/类型/有限性/限幅；重复 `seq` 拒绝，允许 `seq` 回退（Host 重启后从 1 重计，计入 `seq_regressions`）。
- 指令限幅：默认 `max_linear_mps=0.35`、`max_angular_rps=1.2`，超限帧拒绝（`rejected`）；Host bridge 默认 0.6/1.5，两者独立，实际受 Pi 更严限制。
- 看门狗：`timeout_s=0.6` 内无合法指令（严格大于超时）→ 一次 `stop(brake=False)`（滑行）+ 打印 `WATCHDOG stop`；`timeout_s=0` 关闭（危险，仅调试并会告警）。
- 斜坡：`ramp_s=0` 立即响应；`ramp_s>0` 时，**每个活动段的第一帧直接到目标**（避免起步延迟），后续 tick 按 `dt/ramp_s * 限幅` 线性逼近；新活动段（stop/看门狗后重新收到指令）同样第一帧直接到目标。非单调时钟回退不会误触发看门狗，也不给斜坡积分。
- deadband（占空比死区）、max_duty（占空比上限）、invert（方向）在 driver 层应用；`mix_cmd_vel` 只做运动学与轮速比例限幅。
- 任何退出路径（正常/`--duration`/SIGINT/SIGTERM/异常/看门狗）都会 `controller.stop()`（滑行）并 `close()`。
- 空闲语义：首条指令前/stop 后/看门狗后不写硬件，仅首个空闲 tick 写一次 `(0,0)` 同步安全态。

## 4. 配置（`configs/drive/motor_at8236.yaml`）

| 字段 | 默认 | 说明 |
|---|---|---|
| `backend` | `dry` | `dry` 或 `lgpio`；dry 只记录逻辑值，不初始化 lgpio |
| `enable_motors` | `false` | 真实输出必须显式改 `true` |
| `pwm_frequency_hz` | 500 | lgpio 软件 PWM，0.1–10000Hz |
| `max_duty` | 0.85 | 0 < max_duty ≤ 1；留余量保护 |
| `deadband` | 0.0 | ≥0；占空比小于该值按 0 |
| `ramp_s` | 0.0 | ≥0；见 §3.2 斜坡语义 |
| `timeout_s` | 0.6 | 看门狗；0=关闭（危险） |
| `max_linear_mps / max_angular_rps` | 0.35 / 1.2 | 指令限幅；超限拒绝 |
| `left_invert / right_invert` | false | 方向反了改这里（不改接线） |
| `pins.left` / `pins.right` | 17/18、22/23 | 左 AIN1/AIN2、右 BIN1/BIN2 |
| `encoders.left/right` | BCM 20/21、26/27（物理 Pin38/40/37/13） | **只读软件**（§5.5，`encoder_read`）；2026-12-31 已改线并复测四路正确（四路在 GPIO20/21/26/27；旧 Pin36/Pin35 空出），不参与闭环（§5.4） |
| `geometry.wheel_radius_m / track_width_m` | 0.0325 / 0.16 | **占位值**，必须实测后修改；track 参与混控，半径当前仅校验/预留 |
| `geometry.max_wheel_speed_mps` | 0.35 | 单轮线速度上限；占空比 = 轮速 / 该值 |

校验：除 `encoders` 外所有字段必填；未知字段/重复键/类型/范围/保留或冲突 GPIO 均报错；`load_drive_config` / `apply_overrides` 见 `pi/drive/config.py`。

### 4.1 安全联锁（三重，缺一不可）

真实输出必须同时满足：

1. YAML `enable_motors: true`；
2. 命令行 `--backend lgpio`（或 YAML `backend: lgpio`）；
3. 命令行显式 `--enable`。

缺任一即拒绝并退出（exit 2），不初始化 lgpio。`--enable` 与 dry 同时出现也报错。默认配置下直接运行任何工具都是 dry-run。

## 5. 工具用法

均在 `raspberry-pi/` 下执行；用项目 venv：`.venv/bin/python -m ...`（或先激活 venv 后用 `python3`）。当前 lgpio 0.2.2 已安装、`/dev/gpiochip0` 存在、用户已在 `gpio` 组。

### 5.1 `pi.tools.motor_probe`（单/双电机点动）

参数：`--config`（默认 `configs/drive/motor_at8236.yaml`）、`--side left|right|both`（默认 left）、`--duty`（默认 0.15，符号=方向）、`--seconds`（默认 2.0）、`--backend dry|lgpio`、`--enable`、`--pwm-frequency-hz`、`--max-duty`、`--ramp-s`、`--quiet`。

```bash
# 1) dry-run（默认；不碰 GPIO；输出逻辑占空比/零值）
.venv/bin/python -m pi.tools.motor_probe --side left --duty 0.12 --seconds 0.5

# 2) 真实输出前先改 YAML: enable_motors: true
#    首次：车轮悬空、手边防急停、小占空比、每次一侧
.venv/bin/python -m pi.tools.motor_probe --side left --duty 0.12 --seconds 2 --backend lgpio --enable
.venv/bin/python -m pi.tools.motor_probe --side right --duty 0.12 --seconds 2 --backend lgpio --enable
```

dry-run 实测输出（2026-12-29）：

```text
[motor-probe] backend=dry armed=False mode=dry-run（不初始化 lgpio、不输出真实 PWM，仅 DryRunBackend 记录逻辑/引脚值）
[motor-probe] side=left logical_duty=+0.120 seconds=0.5 ramp_s=0 max_duty=0.85 pwm_frequency=500Hz deadband=0
[motor-probe] pins: left(in1=17,in2=18,invert=False) right(in1=22,in2=23,invert=False)
[motor-probe] applied duty: left=+0.120 right=+0.000 ...
[motor-probe] stop: coast（双 L 滑行 + PWM=0）; elapsed=0.50s
```

未设 `enable_motors: true` 就传 `--backend lgpio` 会被拒绝，例如：
`backend=lgpio 但命令行未指定 --enable：拒绝真实输出（安全）`（或 YAML 未启用时对应报错），退出码 2。

### 5.2 `pi.tools.cmd_vel_drive`（ZMQ → 电机）

参数：`--config`、`--bind`（默认 `tcp://127.0.0.1:5560`）、`--backend dry|lgpio`、`--enable`、`--max-duty`、`--pwm-frequency-hz`、`--timeout`、`--max-linear`、`--max-angular`、`--ramp-s`、`--left-invert`、`--right-invert`、`--log`、`--duration`、`--quiet`。

```bash
# dry-run 接收端（不碰 GPIO）
.venv/bin/python -m pi.tools.cmd_vel_drive --bind tcp://127.0.0.1:5560

# 真实输出（改 YAML enable_motors: true；轮子悬空；小限幅）
.venv/bin/python -m pi.tools.cmd_vel_drive --bind tcp://127.0.0.1:5560 \
  --backend lgpio --enable --max-linear 0.15 --max-angular 0.6 --log /tmp/cmd_vel.jsonl
```

- 若 Host 与 Pi 跨机通信，必须显式 `--bind tcp://0.0.0.0:5560`（默认仅本机回环；跨机暴露无认证，仅限隔离实验网）。
- 退出时打印统计（received/rejected/timeouts/seq_regressions）；dry-run 链路测试（2026-12-29 既有测试）可收到 v1 JSON 并正确换算，看门狗在停发后 0.6s 打印 `WATCHDOG stop`。
- 快速手工发一帧（与 Host `encode_cmd` 输出同格式；先启动接收端）：
```bash
.venv/bin/python -c "import zmq,json,time; s=zmq.Context().socket(zmq.PUSH); s.connect('tcp://127.0.0.1:5560'); s.send_string(json.dumps({'v':1,'lin':0.1,'ang':0.0,'stamp':int(time.time()*1000),'seq':1})); time.sleep(0.2); s.close()"
```

### 5.3 2026-12-30 首次接线检测与“能否检测到模块”

- 背景：用户只接了模块↔Pi 的 6 根逻辑线（Pin1 3.3V→VCC、Pin6 GND→GND、Pin11/12→AIN1/AIN2、Pin15/16→BIN1/BIN2）；**VM/电池、电机和编码器线未接**，模块另一侧同名 VCC/VM/GND 空置属正常。
- **不能像 USB/I2C 设备那样“检测到模块”**：MD-AT8236 没有 I2C/SPI/ID/枚举，Pi 只能做电气、GPIO 与输出功能检查。2026-12-30 实测：
  - `gpiochip0` 正常打开；GPIO17/18/22/23 可 claim 为输入/输出；输入内建上拉→1、下拉→0（高阻、未发现对地/3.3V 短路）；输出低回读 0；
  - 用临时配置（`enable_motors: true`，不写入仓库）执行 `motor_probe --backend lgpio --enable`：`seconds=0` 初始化/停车正常；左右各 `--duty 0.05 --seconds 0.4` 正常输出 500Hz PWM，结束时 coast，无报错；
  - 因 VM 5–17V 与电机未接，**无法验证模块功率级、AOUT/BOUT、电机转向/温升**；这不算“检测到模块/电机已工作”，只证明 Pi 逻辑侧、接线无短路与 lgpio 输出链路正常。
- 后续接好 VM+电机后按 §6：车轮架空、低占空比单侧点动并观察/听/摸温升；若两轮都不动，先查 VM、共地、电机红/白线。
- 原始记录：`runs/motor_detect_20261230/{gpio_check.json,probe.log}`（工作区根，不入库）。


### 5.4 2026-12-31 真实电机/霍尔首次诊断

- **方法**：`At8236Driver` + `LgpioBackend` 单侧 ±0.08（复测 ±0.12）占空比 0.6–0.8 s，stop 滑行；编码器 GPIO 内部上拉轮询/扫描（另扫 14 个候选脚，无其他跳变）；正交解码以黄=A、绿=B。
- **电机**：左/右驱动通道各自只带动同侧电机与编码器（无整体接反）。低占空比 8% 接近启动死区，复测时可能因 VM 供电/电量变慢或停顿；建议 0.15–0.25 占空比、架空车轮并确认共地。
- **首次诊断接线与改线**（2026-12-31；22:03 已改线并复测，见下）：
  - 左黄 C1/A：Pin38 / GPIO20（正确）；左绿 C2/B：首次在 **Pin36 / GPIO16**（应改 Pin40 / GPIO21）
  - 右黄 C1/A：首次在 **Pin35 / GPIO19**（应改 Pin37 / GPIO26）；右绿 C2/B：Pin13 / GPIO27（正确）
  - 左驱动只影响 GPIO20/16，右驱动只影响 GPIO19/27；GPIO21、GPIO26 全程 0 跳变。
- **正交解码**（四路实际脚，0 非法跳步）：左正/反转 signed +264 / −159，右正/反转 −64 / +130；两路边沿数相等，说明四个霍尔通道均正常。
- **改线（2026-12-31 22:03 已完成并复测）**：左绿 Pin36→Pin40；右黄 Pin35→Pin37；左黄 Pin38、右绿 Pin13 不动。改后与 YAML（left a/b=20/21，right a/b=26/27）一致；改线务必断电。
- **改线后复测（2026-12-31 22:03，`encoder_watch`，165.69 s）**：右转 → GPIO26=363、GPIO27=362；左转 → GPIO20=589、GPIO21=589；旧 GPIO16/19 全程 0；四路均在目标脚、正交正常；记录见本机 `runs/motor_hall_test_20261231/encoder_watch_left_check.json`。
- **只读定位工具**：`python -m pi.tools.encoder_watch --seconds 180` 只读监视 GPIO16/19/20/21/26/27（内部上拉、不驱动电机），每 0.5 s 输出区间/累计边沿，适合手动转轮/拔线定位；改线后重测应见四路（20/21/26/27）均有计数。
- **方向**：左正占空比 A 超前 B、右正占空比 B 超前 A；通常与左右镜像安装或右侧电源/信号线对调有关。装车后目测同号命令下两轮方向，再设 `left_invert`/`right_invert` 或读数取反，不能仅凭相位判为接错。
- **仍未完成**：减速比/轮径/CPR 标定、速度闭环/里程计、载重/温升/长时间运行、真实底盘/VIO/Nav2。
- **总表/总图**：[gpio_wiring.md](gpio_wiring.md)、[gpio_all_wiring.png](images/gpio_all_wiring.png)。

### 5.5 `pi.tools.encoder_read`（编码器只读读取，2026-12-31 新增）

`pi/drive/encoder.py` 的 `QuadratureDecoder` 是两相 2-bit 四倍频状态机：正向序列 00→01→11→10→00，每步 ±1；两位同时变化记 `invalid`、不计数；`invert` 取反，`swap` 交换 A/B（CLI 未暴露 swap）。`monitor_encoders` 用可注入的读脚/时钟做轮询，并汇总每侧 `count` / `valid_edges` / `invalid` / `direction`（forward/reverse/idle）/ `counts_per_s`。

```bash
cd /home/chenai/桌面/深度/raspberry-pi
.venv/bin/python -m pi.tools.encoder_read --seconds 10 --interval 1 --out runs/encoder_read.json
# 方向反了加 --left-invert / --right-invert；已知每转四倍频计数时加 --left-cpr 44 --right-cpr 44 换算 rpm
```

- 脚位取自 YAML `encoders`（left a/b=20/21、right a/b=26/27）；lgpio claim input + **内部上拉**，退出时释放。**只读，不写 PWM、不驱动电机、不需要 `--enable`**。
- 有 `--left-cpr/--right-cpr` 时每侧增加 `counts_per_rev`、`rev_per_s`、`rpm`；JSON 顶层为 `tool`、`requested_seconds`、`elapsed_s`、`left`、`right`、`stopped_by_signal`、`started_at`。
- 单测 `tests/test_encoder_read.py` 16 tests OK。2026-12-31 真机：静态 2 s 四路全 0；重启后 `motor_probe` 报 applied duty，但 0.2 / 0.5 / 1.0 占空比下 `encoder_read` / `encoder_watch` 都是 0 边沿（当时电机不转；重启前 23:34 全速可转）→ 当时 **通电电机→编码器联动仍未验证**。**后经用户确认当时误关了电机电源；2027-01-01 正确上电后已通过（见 §5.5.1）。**
- 已知用户口述：两电机 170 rpm、减速比 35；每转计数（PPR/CPR）未知，暂不写 `--left-cpr/--right-cpr` 的实测值。

#### 5.5.1 2027-01-01 首次通过通电驱动下联动验证

用户开启电机电源后，mac-dsh 用 `encoder_read --seconds 9 --interval 0.5` 同步单侧 `motor_probe --duty 0.20 --seconds 2.0 --backend lgpio --enable`（临时 enabled 配置在 runs 内，未改仓库主配置）：

- 左：`count=+1644`，`valid_edges=1644`，`invalid=0`，`direction=forward`（2 s 脉冲期间约 822 counts/s）
- 右：`count=+1611`，`valid_edges=1611`，`invalid=0`，`direction=forward`（2 s 脉冲期间约 805 counts/s）
- 停止后计数保持稳定；前几次 0 边沿是用户误关电机电源，不是软件故障。
- 原始记录：`raspberry-pi/runs/encoder_live_20270101/retry_duty020.json`、`retry_encoder_020.log`、`retry_left_020.log`、`retry_right_020.log`。
- 仍未做：CPR/转速（rpm）标定、速度闭环、里程计；`encoder_read` 仍只读、不参与控制。

## 6. 首次上电与安全顺序

1. **只做 dry-run**：先跑 `motor_probe --backend dry` 与 `cmd_vel_drive` 链路测试，确认代码/日志/方向逻辑。
2. 断电接线 → 万用表/目视复核 VCC=3.3V、VM=5–17V、GND 共地、AIN/BIN 对应 Pin 11/12/15/16、AOUT/BOUT 接电机红/白线；蓝/黑/黄/绿编码器线按 §1.5 接 Pi（左黄 Pin38、左绿 Pin40、右黄 Pin37、右绿 Pin13），不接模块。
3. 车轮**架空**、手边可立即断电池/急停；先把 YAML `enable_motors: true`、`backend: lgpio` 或命令行显式传。
4. 低占空比单侧点动：`--side left --duty 0.12 --seconds 2 --backend lgpio --enable`；听/观察电机与轮子方向，摸驱动/电机温升。
5. 方向反了：改 YAML `left_invert/right_invert`（或 `cmd_vel_drive --left-invert/--right-invert`），不要改接线；单侧正常后再双侧同时。
6. 链路：Host 发小速度 → Pi `cmd_vel_drive`；确认 0.6s 停发后自动停车；确认退出程序会滑行停车。
7. 落地前先量轮径/轮距并改 `geometry`（当前 0.0325/0.16 是占位），否则 `cmd_vel` 的速度换算无物理意义。

**禁止**：用 Pi 5V/3.3V 给电机供电；VCC 接 5V；电池反接；不共地；带电插拔；无人看管/车轮着地直接上高占空比；同时打开多个 `cmd_vel_drive` 抢 GPIO。

## 7. 与 Host bridge / Nav2 配合

- bench 无真实底盘：Host `tools/nav2_goal.py` + `cmd_vel_bridge.py`（默认 `tcp://10.42.0.1:5560` 或配置）把 `/cmd_vel` 转 ZMQ；Pi `cmd_vel_drive.py` 接收。bench 的 `/odom` 来自 `fake_base`，**不是真实里程计**。
- 当前无编码器/IMU 融合里程计、无闭环速度控制、无真实底盘 TF；不要据 fake odom 做真实导航。
- Host bridge 默认限幅 0.6 m/s、1.5 rad/s 与 Pi 默认 0.35/1.2 不一致；真实底盘时建议两侧对齐，或仅依赖 Pi 更严限制。
- 真实底盘 Nav2 仍缺：里程计（编码器/视觉/IMU）、真实外参、定位/地图与闭环；见 Host `macos-pc/docs/ROS2.md` 与工作区根 `PROJECT_PLAN.md`。

## 8. 常见问题

- **dry-run 正常、真实输出不动？** 检查三重联锁（YAML true + `--backend lgpio` + `--enable`）；确认 lgpio 导入、`/dev/gpiochip0` 存在、用户在 `gpio` 组；查 YAML 引脚与物理接线；看电机电源 VM 5–17V 与共地；看是否被看门狗/限幅/重复 seq 拒绝。
- **某侧反转？** 改 `left_invert/right_invert` 或 `--left-invert`/`--right-invert`；不要改接线。
- **声音大/啸叫？** lgpio 软件 PWM 默认 500Hz，可试 1000–5000Hz（`--pwm-frequency-hz`），但别超过 10000；要不要改硬件 PWM 见 §2.1（结论：现阶段不改）。
- **限幅/看门狗/斜坡怎么调？** YAML 或 CLI 覆盖；`timeout 0` 会告警关看门狗，仅调试。
- **怎么只测逻辑不发 PWM？** 保持默认（dry + enable_motors false），或显式 `--backend dry`；`--enable` 配 dry 会报错。
- **编码器接口？** 模块实物无编码器接口；电机自带的 6-pin 编码器线（蓝/黑/黄/绿）直接接 Pi（2026-12-31 已接、完成只读诊断，并于当晚改线复测四路正确：左黄 Pin38、左绿 Pin40、右黄 Pin37、右绿 Pin13 = GPIO20/21/26/27；见 §5.4 与 [gpio_wiring.md](gpio_wiring.md)）；YAML 的 `encoders` 为 BCM GPIO（20/21、26/27 = 物理 Pin38/40/37/13）；2026-12-31 已有只读工具 `pi.tools.encoder_read`（§5.5），仍无速度闭环/里程计。
- **为什么另一侧 VCC/VM/GND 还空着？** 模块两侧各有一组同名电源/地针，通常内部并联；只接一侧即可，另一侧空置正常。不要把两侧接不同电压（如一侧 3.3V、另一侧 5V）。
- **Pi 能检测到 MD-AT8236 吗？** 不能枚举：模块没有 I2C/SPI/ID；只能靠 GPIO/万用表/低占空比点动验证（见 §5.3、§5.4）。2026-12-30 仅 Pi 侧接线时电机未接未转；2026-12-31 接上 VM/电机后已低占空比点动并读到霍尔信号。

## 9. 已知限制与未验证项

- **真实电机仅完成低占空比短时点动、霍尔诊断与改线后四路复测**（2026-12-31，§5.4）：左右驱动通路、四路霍尔正交输出及改线后脚位（20/21/26/27）已验证；但转向、通电驱动+编码器联动、载重、温升、电流、堵转保护、长时间运行仍未验证，载重/装车测试需按 §6 架空起步。
- 2026-12-31 已接编码器、完成只读诊断并改线复测四路正确（GPIO20/21/26/27，§5.4），并新增只读软件解码 `pi.tools.encoder_read`（§5.5，16 项单测）；2027-01-01 0.20 duty 通电联动首次通过（左 +1644 / 右 +1611，invalid=0），但 CPR/转速标定、速度闭环、真实里程计仍无；`geometry` 是占位值，需实测轮径/轮距与减速比。
- lgpio 软件 PWM 有 CPU/抖动限制；高频率/低实时性下占空比可能抖动；不适合高精度速度控制（硬件 PWM 取舍见 §2.1）。
- 无硬件过流/过温/反接保护（依赖模块与外部保险）；单路 3A/峰值 6A，电机堵转可能触发模块保护/损坏。
- ZMQ 无认证/加密；默认仅本机 `127.0.0.1`；跨机需显式绑定且限隔离网络。
- 无真实底盘 Nav2 闭环；`fake_base` 只用于 bench。

## 10. 相关文件

- 接线图（含线色/电机 6-pin 线色）：[images/motor_at8236_wiring.png](images/motor_at8236_wiring.png) / 生成脚本 `hardware/make_motor_wiring.py`
- 编码器/6-pin 分流接线图：[images/motor_encoder_wiring.png](images/motor_encoder_wiring.png) / 生成脚本 `hardware/make_encoder_wiring.py`
- 全部 GPIO 接线总图：[images/gpio_all_wiring.png](images/gpio_all_wiring.png) / 脚本 `hardware/make_gpio_wiring.py`；总表 [gpio_wiring.md](gpio_wiring.md)
- IMU 接线图：[images/imu_wiring.png](images/imu_wiring.png) / 脚本 `hardware/make_imu_wiring.py`
- 编码器只读监视：[pi/tools/encoder_watch.py](../pi/tools/encoder_watch.py) / 测试 [tests/test_encoder_watch.py](../tests/test_encoder_watch.py)
- 编码器软件读取：[pi/drive/encoder.py](../pi/drive/encoder.py)、[pi/tools/encoder_read.py](../pi/tools/encoder_read.py) / 测试 [tests/test_encoder_read.py](../tests/test_encoder_read.py)
- 配置：`configs/drive/motor_at8236.yaml`
- 代码：`pi/drive/`、`pi/tools/`
- 测试：`tests/test_at8236_drive.py`、`test_drive_config.py`、`test_diff_drive.py`、`test_motor_controller.py`、`test_motor_probe.py`、`test_cmd_vel_drive.py`、`test_encoder_read.py`
- Host 侧：Host `macos-pc/docs/ROS2.md`（cmd_vel 桥接）、Host `macos-pc/docs/ROS2.md` Nav2 bench 说明
- 根文档：`../../PROJECT_PLAN.md`、`../../RESULTS_ARCHIVE.md`
