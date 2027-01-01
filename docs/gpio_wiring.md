# Raspberry Pi 5 GPIO 接线总表（2026-12-31 实测版）

本页集中列出**所有接到 Pi 5 GPIO 的线**（电机驱动逻辑、霍尔编码器、ICM-45686 IMU），
以及共用的 3.3V/GND、禁止/保留脚。2026-12-31 实测发现编码器有两根信号线插错一排；**当晚 22:03 已按 §2.3 改线并复测通过**：四路现均落在目标脚 GPIO20/21/26/27，旧脚 GPIO16/19 已空出（见 §2.3.1）。

![Pi 5 全部 GPIO 接线总图](images/gpio_all_wiring.png)

- 总图生成脚本：[hardware/make_gpio_wiring.py](../hardware/make_gpio_wiring.py) →
  [docs/images/gpio_all_wiring.png](images/gpio_all_wiring.png)
- IMU 细节图（独立大图）：[docs/images/imu_wiring.png](images/imu_wiring.png)，
  由 [hardware/make_imu_wiring.py](../hardware/make_imu_wiring.py) 生成，说明见 [imu.md](imu.md)
- 电机驱动/线色：[motor_drive.md](motor_drive.md)、[motor_at8236_wiring.png](images/motor_at8236_wiring.png)、
  [motor_encoder_wiring.png](images/motor_encoder_wiring.png)

> 线色约定：编码器黄/绿/蓝/黑来自电机自带 6-pin 线束（黄/绿=C1/C2 信号、蓝=3.3V、黑=GND）；
> 电机逻辑线与 IMU 的线色是图示/建议配色，实际杜邦线颜色可能不同，**以物理 Pin、网络和通断/万用表为准**。
> 物理 **Pin13 = BCM27**，不是 BCM13（BCM13 在物理 Pin33）。

## 1. 所有 GPIO 信号线（共 13 根）

| 子系统 | 信号 / 线色 | 物理 Pin | BCM GPIO | 对端 / 说明 |
|---|---|---|---|---|
| 电机驱动 | 左 IN1（建议黄） | Pin11 | GPIO17 | AT8236 AIN1（左电机正转输入） |
| 电机驱动 | 左 IN2（建议绿） | Pin12 | GPIO18 | AT8236 AIN2（左电机反转输入） |
| 电机驱动 | 右 IN1（建议蓝） | Pin15 | GPIO22 | AT8236 BIN1（右电机正转输入） |
| 电机驱动 | 右 IN2（建议紫） | Pin16 | GPIO23 | AT8236 BIN2（右电机反转输入） |
| 编码器左 | 黄 C1/A | Pin38 | GPIO20 | 左霍尔 A；2026-12-31 实测正确，22:03 复测通过 |
| 编码器左 | 绿 C2/B | **Pin40** | **GPIO21** | 左霍尔 B；**2026-12-31 22:03 已改线并复测通过**（原 Pin36/GPIO16 已空出） |
| 编码器右 | 黄 C1/A | **Pin37** | **GPIO26** | 右霍尔 A；**2026-12-31 22:03 已改线并复测通过**（原 Pin35/GPIO19 已空出） |
| 编码器右 | 绿 C2/B | Pin13 | GPIO27 | 右霍尔 B；2026-12-31 实测正确，22:03 复测通过 |
| IMU | SCL / SCLK（建议蓝） | Pin23 | GPIO11 | ICM-45686 SCL（SPI0 时钟） |
| IMU | SDA / MOSI（建议青） | Pin19 | GPIO10 | ICM-45686 SDA（SPI0 主机输出） |
| IMU | AD0 / MISO（建议紫） | Pin21 | GPIO9 | ICM-45686 AD0（SPI0 主机输入） |
| IMU | CS（建议橙） | Pin24 | GPIO8 | ICM-45686 CS（SPI0 CE0，`/dev/spidev0.0`） |
| IMU | INT1（可选，建议灰） | Pin22 | GPIO25 | ICM-45686 INT1；2026-12-25 已接，当前轮询驱动不依赖 |

三组 GPIO 互不重叠：IMU = GPIO8/9/10/11/25；电机 = GPIO17/18/22/23；编码器目标 = GPIO20/21/26/27。
IMU 的 SPI0 与电机/编码器无冲突；详细 IMU 接线与验证见 [imu.md](imu.md) 和 [imu_wiring.png](images/imu_wiring.png)。

## 2. 2026-12-31 实测、改线与复测

### 2.1 测法

- 驱动：直接使用 `At8236Driver` + `LgpioBackend` 对单侧施加 +0.08 / −0.08 占空比、0.6–0.8 s，随后滑行停止；
  四路候选编码器输入上拉并轮询边沿（另扫描 14 个其他候选 GPIO，无其他跳变）。
- 正交解码：用黄=A、绿=B 记录边沿；实际两路均有计数、invalid=0（无非法跳步）。
- 环境：Pi 5 `/dev/gpiochip0`，测试时无服务/端口占用；测试后已释放 GPIO，未启动后台服务。

### 2.2 发现

1. **电机驱动通路正常**：驱动左电机通道只带动左侧电机与左编码器；驱动右电机通道只带动右侧电机与右编码器，没有整体接反。
   左电机约 180 Hz 边沿、右电机约 465 Hz 边沿（0.08 占空比首次测试；低占空比接近启动死区，复测会因 VM 供电/电量变慢或停顿）。
2. **四个霍尔通道都正常**：两路信号均有等量边沿且正交，不是单路或串扰。
3. **两根信号线插错**（首次实测接线；已于 22:03 改线，见 §2.3.1）：
   - 左绿 C2/B：在 **Pin36 / GPIO16**（应为 **Pin40 / GPIO21**）
   - 右黄 C1/A：在 **Pin35 / GPIO19**（应为 **Pin37 / GPIO26**）
   - 左黄 C1/A 在 Pin38/GPIO20 正确；右绿 C2/B 在 Pin13/GPIO27 正确。

### 2.3 改线清单（2026-12-31 22:03 已完成）

| 线 | 现在 | 改到 | 改后配置 |
|---|---|---|---|
| 左绿 C2/B | Pin36 / GPIO16 | **Pin40 / GPIO21**（Pin38 下方、Pin39 GND 旁边） | `encoders.left.b = 21` |
| 右黄 C1/A | Pin35 / GPIO19 | **Pin37 / GPIO26**（Pin39 GND 正上方） | `encoders.right.a = 26` |

- 左黄 C1/A 保持 **Pin38 / GPIO20**（`encoders.left.a = 20`）；右绿 C2/B 保持 **Pin13 / GPIO27**（`encoders.right.b = 27`）。
- 改线后 Pin36、Pin35 空出；与 [configs/drive/motor_at8236.yaml](../configs/drive/motor_at8236.yaml) 预留一致。
- 如果暂时不想改线，可临时把配置改为 `left.b=16`、`right.a=19`，但这与接线图/文档不一致，不推荐。
- 左右转向符号：以黄=A、绿=B 计，左电机正占空比 A 超前 B，右电机正占空比 B 超前 A（相位相反）。
  这通常与左右镜像安装或右侧电源/信号线对调有关；**不能单凭此判为接错**。装车后目测两轮在相同命令下是否同向，
  再决定 `left_invert`/`right_invert` 或软件交换 A/B；若只想让编码器计数方向与前进方向一致，也可在读数时按侧取反。

### 2.3.1 改线与复测结果（2026-12-31 22:03）

- 已按上表改线（断电操作）：左绿 Pin36→Pin40、右黄 Pin35→Pin37；左黄 Pin38、右绿 Pin13 不动。
- `encoder_watch` 复测（`runs/motor_hall_test_20261231/encoder_watch_left_check.json`，165.69 s）：右轮转动时 **GPIO26=363、GPIO27=362**；左轮转动时 **GPIO20=589、GPIO21=589**；旧脚 **GPIO16=0、GPIO19=0**。四路均在目标脚且正交计数相等。
- 结论：改线成功；`left a/b=20/21`、`right a/b=26/27` 与实物一致，不需要软件迁就错误脚位。

### 2.4 只读监视工具（手动转轮/拔线定位）

[`pi/tools/encoder_watch.py`](../pi/tools/encoder_watch.py) 只读 GPIO（内部上拉），不驱动电机、不改接线：

```bash
.venv/bin/python -m pi.tools.encoder_watch --seconds 180 --out runs/encoder_watch/latest.json
```

- 默认监视 GPIO16、19、20、21、26、27（目标 4 路 20/21/26/27 + 历史旧脚 16/19，便于确认旧脚无残留）；每 0.5 s 打印区间/累计边沿与“活动脚”，结束时输出汇总。
- 用途：手动转某个轮子 → 看哪组引脚计数（左=GPIO20/21，右=GPIO26/27）；拔掉某根霍尔线 → 看哪个 GPIO 停止计数。
- 工具只做边沿计数，不做方向解码；方向/相位用 `At8236Driver` 单侧点动 + 四路解码确认。

### 2.5 软件/待办状态

- 当前驱动默认仍 **dry-run + enable_motors: false**；编码器 4 个 GPIO 已有只读 `pi.tools.encoder_read`（只 claim input + 内上拉，见 `docs/motor_drive.md` §5.5）；**不参与速度闭环/里程计**。
- 已完成：真实电机/霍尔低占空比点动诊断、改线（20/21/26/27）、四路复测、`encoder_watch` 只读工具；2027-01-01 已通过 `encoder_read` 0.20 duty 通电联动（左 1644 / 右 1611 计数，invalid=0）。
- 尚未做（完整清单见根 `PROJECT_PLAN.md` §3.1）：方向相位/测速标定、减速比/轮径标定、里程计、速度 PID/闭环、载重/温升/电流/堵转保护/长时间运行；v6.3.3 卡尺复核/打印；硬件 PWM 评估；IMU/VIO/SLAM/Nav2 真机验收；弱纹理补测。编码器只读软件 `encoder_read` 已完成（`docs/motor_drive.md` §5.5）；Mac 全量/check_docs/A-B/真实在线见根 `RESULTS_ARCHIVE.md` §50–§51；2027-01-01 0.20 duty 通电联动：左 +1644 / 右 +1611，invalid=0（`runs/encoder_live_20270101/`）。
- 2026-12-31 实测记录（含原始计数/步骤）保存在本机工作区 `runs/motor_hall_test_20261231/README.md` 与 `encoder_watch_*.json`；仓库内以本页和 `docs/motor_drive.md` §5.4 为准。

## 3. 电源、地与保留脚（非 GPIO 信号）

| 电源/地 | Pi 物理 Pin | 用途 | 注意 |
|---|---|---|---|
| 3.3V | Pin1、Pin17（同网） | AT8236 VCC（细红）；编码器蓝线 ×2；IMU 3V3 | **只接 3.3V**；严禁把 5V 接编码器/IMU/逻辑 VCC |
| GND | Pin6/9/14/20/25/30/34/39（任一） | AT8236 GND、编码器黑线 ×2、IMU GND、电池/稳压负极 | 必须共地（同一节点） |
| 5V | Pin2、Pin4 | 仅 5V 电源输出 | 本系统未使用；**禁止接编码器/IMU** |
| VM | 非 Pi 脚（电池/稳压 +，5–17V） | AT8236 VM | 电机电源，**不接 Pi 5V/3.3V**；建议串开关/保险 |

保留 / 未接：

- **Pin2/4**：5V（见上）；**Pin27/28**：GPIO0/1 HAT ID 保留。
- **Pin32/33**：GPIO12/13，当前 `/boot/firmware/config.txt` 配了 `pwm-2chan` alt0，但**未接线**；电机目前用 lgpio 软件 PWM（GPIO17/18/22/23），见 [motor_drive.md](motor_drive.md) §2.1。
- 未接脚：Pin3/5/7/8/10/18/26/29/31/35/36（GPIO2/3/4/14/15/24/7/5/6/19/16；Pin8=GPIO14、Pin10=GPIO15；Pin7=GPIO4）。
- IMU 不接脚：NC / INT2 / SCX / SDX / CLK_CTL（INT2=CLK_IN，勿作中断）。
- 旧误插脚 Pin35（GPIO19）与 Pin36（GPIO16）现已空出，不再使用。

## 4. 相关文件

| 内容 | 文件 |
|---|---|
| 全部 GPIO 总图 | [images/gpio_all_wiring.png](images/gpio_all_wiring.png)（脚本 [hardware/make_gpio_wiring.py](../hardware/make_gpio_wiring.py)） |
| IMU 接线图 | [images/imu_wiring.png](images/imu_wiring.png)（脚本 [hardware/make_imu_wiring.py](../hardware/make_imu_wiring.py)） |
| 电机驱动/线色/PWM | [motor_drive.md](motor_drive.md)、[images/motor_at8236_wiring.png](images/motor_at8236_wiring.png) |
| 编码器 6-pin 分流图 | [images/motor_encoder_wiring.png](images/motor_encoder_wiring.png) |
| IMU 接口与验证 | [imu.md](imu.md)、[hardware/v6_imu_bar/](../hardware/v6_imu_bar/) |
| 编码器只读监视 | [pi/tools/encoder_watch.py](../pi/tools/encoder_watch.py)、[tests/test_encoder_watch.py](../tests/test_encoder_watch.py) |
| 电机驱动配置 | [configs/drive/motor_at8236.yaml](../configs/drive/motor_at8236.yaml) |
