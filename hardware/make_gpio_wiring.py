#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Raspberry Pi 5 全部 GPIO 接线总图（电机 + 霍尔编码器 + ICM-45686 IMU）。

2026-12-31 实测版：把当前所有接到 GPIO 的线（电机逻辑 4、编码器 4、IMU 5）
及 3.3V/GND/5V/保留脚画在一张图里；标出编码器 2026-12-31 改线后实测正确的 4 个引脚（旧 Pin35/36 已空出）。
输出：docs/images/gpio_all_wiring.png。
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'docs', 'images', 'gpio_all_wiring.png')
W, H = 1800, 1560

PAPER = (250, 248, 242)
INK = (32, 32, 36)
GREY = (110, 110, 116)
LINE = (190, 190, 196)
RED = (200, 48, 42)
DARKRED = (150, 30, 30)
BLACK = (38, 38, 42)
YELLOW = (214, 176, 0)
GOLD = (146, 108, 0)
GREEN = (38, 128, 74)
GREEN_D = (26, 92, 54)
BLUE = (34, 104, 176)
ORANGE = (200, 104, 24)
PURPLE = (126, 72, 160)
TEAL = (0, 128, 128)
TEAL_D = (0, 100, 104)
WHITE = (255, 255, 255)

L_RED = (252, 232, 232)
L_BLACK = (228, 228, 232)
L_YELLOW = (255, 247, 206)
L_GREEN = (232, 246, 236)
L_BLUE = (228, 240, 252)
L_ORANGE = (254, 238, 222)
L_PURPLE = (242, 234, 250)
L_GREY = (236, 236, 240)
L_TEAL = (228, 246, 244)
L_UNUSED = (252, 251, 247)
L_NOTE = (248, 246, 239)

FONT_R = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_B = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
BOXES = []


def font(size, bold=False):
    for p in ((FONT_B if bold else FONT_R), '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, int(round(size)))
            except Exception:
                pass
    return ImageFont.load_default()


def text(d, x, y, s, size=12, fill=INK, bold=False, anchor='la', panel=None, tag=None):
    f = font(size, bold)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)
    bb = d.textbbox((x, y), s, font=f, anchor=anchor)
    BOXES.append((tag or s[:26], panel, bb))
    return bb


def fit_text(d, x, y, s, size, fill=INK, bold=False, max_w=350, panel=None, tag=None):
    size = float(size)
    while True:
        f = font(size, bold)
        bb = d.textbbox((x, y), s, font=f)
        if bb[2] - bb[0] <= max_w or size <= 7.6:
            break
        size -= 0.25
    d.text((x, y), s, font=f, fill=fill)
    BOXES.append((tag or s[:26], panel, bb))
    return bb


def wrap(d, s, f, max_w):
    out = []
    for raw in s.split('\n'):
        cur = ''
        for ch in raw:
            if cur and d.textlength(cur + ch, font=f) > max_w:
                out.append(cur)
                cur = ch
            else:
                cur += ch
        out.append(cur)
    return out


def wrapped(d, x, y, s, size=10.2, fill=INK, max_w=500, line_h=19, bold=False, panel=None, tag='p'):
    f = font(size, bold)
    for i, ln in enumerate(wrap(d, s, f, max_w)):
        bb = d.textbbox((x, y), ln, font=f)
        d.text((x, y), ln, font=f, fill=fill)
        BOXES.append(('%s#%d' % (tag, i), panel, bb))
        y += line_h
    return y


def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1, radius=0):
    if radius:
        d.rounded_rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                            radius=radius, fill=fill, outline=outline, width=width)
    else:
        d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                    fill=fill, outline=outline, width=width)


def swatch(d, x, y, col, w=22, h=16, outline=None):
    rect(d, x, y, x + w, y + h, col, outline or INK, 1, radius=3)


def panel(d, box, title, sub=None, sub_size=10.5):
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0, y0, x1, y1], radius=10,
                        fill=(253, 252, 249), outline=(206, 206, 211), width=1)
    text(d, x0 + 18, y0 + 12, title, 16, INK, True, 'la', box, title[:30])
    if sub:
        text(d, x0 + 18, y0 + 40, sub, sub_size, GREY, False, 'la', box, title[:20] + '-sub')


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- Header ----------------
text(d, 34, 14, 'Raspberry Pi 5 全部 GPIO 接线总图（电机驱动 + 霍尔编码器 + ICM-45686 IMU）', 25, INK, True, 'la', None, 'H1')
text(d, 34, 54, '2026-12-31 22:03 改线复测版｜全部接到 GPIO 的线 = 13 根信号（电机逻辑 4 + 编码器 4 + IMU 5）+ 共用 3.3V/GND；紫=电机、黄/绿=编码器（均已复测）、青=IMU、蓝=3.3V、橙=5V 警告、灰=未接/保留（旧 Pin35/36 已空出）。', 11.0, GREY, False, 'la', None, 'H2')
d.line([(34, 86), (W - 34, 86)], fill=GREY, width=1)

# ================= Panel A: 40-pin header map =================
A = (30, 100, 902, 1508)
panel(d, A, 'A  Pi 5 40-pin 排针（物理 Pin 编号；左列奇数 / 右列偶数）',
      '每个格：上行 Pin 号 + 板载丝印/GPIO，下行接线去向；颜色对应右侧总表。Pin1 为方形焊盘，方向以实物为准。', 10.2)

STYLES = {
    'motor': (L_PURPLE, PURPLE, INK, PURPLE),
    'e_y': (L_YELLOW, GOLD, INK, GOLD),
    'e_g': (L_GREEN, GREEN_D, INK, GREEN_D),
    'e_warn': (L_RED, RED, DARKRED, RED),
    'imu': (L_TEAL, TEAL, INK, TEAL_D),
    'v33': (L_BLUE, BLUE, INK, BLUE),
    'gnd': (L_BLACK, BLACK, INK, INK),
    'v5': (L_ORANGE, ORANGE, (150, 70, 10), (150, 70, 10)),
    'reserved': (L_GREY, GREY, GREY, GREY),
    'unused': (L_UNUSED, (214, 211, 203), GREY, GREY),
}

PIN_INFO = {
    1: ('3V3', 'AT8236 VCC / 编码器蓝 / IMU 3V3', 'v33'),
    2: ('5V', '勿接编码器 / IMU（仅 5V 电源）', 'v5'),
    3: ('GPIO2', '未接', 'unused'),
    4: ('5V', '勿接编码器 / IMU（仅 5V 电源）', 'v5'),
    5: ('GPIO3', '未接', 'unused'),
    6: ('GND', '共地（AT8236 GND / 电池−）', 'gnd'),
    7: ('GPIO4', '未接', 'unused'),
    8: ('GPIO14', '未接', 'unused'),
    9: ('GND', '共地（IMU 可用）', 'gnd'),
    10: ('GPIO15', '未接', 'unused'),
    11: ('GPIO17', '电机左 IN1 (AIN1)', 'motor'),
    12: ('GPIO18', '电机左 IN2 (AIN2)', 'motor'),
    13: ('GPIO27', '编码器右绿 C2/B ✓', 'e_g'),
    14: ('GND', '共地', 'gnd'),
    15: ('GPIO22', '电机右 IN1 (BIN1)', 'motor'),
    16: ('GPIO23', '电机右 IN2 (BIN2)', 'motor'),
    17: ('3V3', '备用 3.3V（与 Pin1 同网）', 'v33'),
    18: ('GPIO24', '未接', 'unused'),
    19: ('GPIO10', 'IMU MOSI (SDA)', 'imu'),
    20: ('GND', '共地（IMU 可用）', 'gnd'),
    21: ('GPIO9', 'IMU MISO (AD0)', 'imu'),
    22: ('GPIO25', 'IMU INT1（可选，已接）', 'imu'),
    23: ('GPIO11', 'IMU SCLK (SCL)', 'imu'),
    24: ('GPIO8', 'IMU CS → CE0', 'imu'),
    25: ('GND', '共地（编码器黑线可用）', 'gnd'),
    26: ('GPIO7', '未接', 'unused'),
    27: ('GPIO0', 'HAT ID 保留', 'reserved'),
    28: ('GPIO1', 'HAT ID 保留', 'reserved'),
    29: ('GPIO5', '未接', 'unused'),
    30: ('GND', '共地', 'gnd'),
    31: ('GPIO6', '未接', 'unused'),
    32: ('GPIO12', 'pwm-2chan 未接线', 'reserved'),
    33: ('GPIO13', 'pwm-2chan 未接线', 'reserved'),
    34: ('GND', '共地', 'gnd'),
    35: ('GPIO19', '空出（原 Pin35 右黄误插，已改 Pin37）', 'reserved'),
    36: ('GPIO16', '空出（原 Pin36 左绿误插，已改 Pin40）', 'reserved'),
    37: ('GPIO26', '编码器右黄 C1/A ✓（22:03 已改）', 'e_y'),
    38: ('GPIO20', '编码器左黄 C1/A ✓', 'e_y'),
    39: ('GND', '共地', 'gnd'),
    40: ('GPIO21', '编码器左绿 C2/B ✓（22:03 已改）', 'e_g'),
}
assert set(PIN_INFO) == set(range(1, 41)), 'PIN_INFO 必须覆盖 1..40'

X_L, X_R = 64, 468
BW, BH, PITCH, Y0 = 394, 44, 54, 190
text(d, X_L + 4, 170, '奇数 Pin（左列）', 10.8, INK, True, 'la', A, 'A-colL')
text(d, X_R + 4, 170, '偶数 Pin（右列）', 10.8, INK, True, 'la', A, 'A-colR')

for i in range(20):
    for pin, xx in ((2 * i + 1, X_L), (2 * i + 2, X_R)):
        sig, role, cat = PIN_INFO[pin]
        fill, border, tcol, rcol = STYLES[cat]
        yy = Y0 + i * PITCH
        box = (xx, yy, xx + BW, yy + BH)
        rect(d, xx, yy, xx + BW, yy + BH, fill, border, 2 if cat in ('e_warn', 'motor') else 1, radius=5)
        fit_text(d, xx + 8, yy + 4, 'Pin%d · %s' % (pin, sig), 11.3, tcol, True, BW - 18, box, 'pin%d-l1' % pin)
        fit_text(d, xx + 8, yy + 23, role, 9.3, rcol, cat in ('e_warn',), BW - 16, box, 'pin%d-role' % pin)

# Notes box inside A
NB = (48, 1274, 884, 1492)
d.rounded_rectangle([NB[0], NB[1], NB[2], NB[3]], radius=8, fill=L_NOTE, outline=LINE, width=1)
text(d, NB[0] + 14, NB[1] + 10, '图例 / 关键说明', 12.2, INK, True, 'la', NB, 'A-note-t')
yy = NB[1] + 34
for s in (
    '• 共 13 根 GPIO 信号线：电机逻辑 4（Pin11/12/15/16）+ 编码器 4（Pin38/40/37/13，22:03 已改线并复测；旧 Pin36/35 已空出）+ IMU 5（Pin23/19/21/24/22）。',
    '• 2026-12-31 实测：左驱动只带动 A 通道（原 left）、右驱动只带动 B 通道（原 right）；两组霍尔均为正交有效（0 非法跳步）。',
    '• 已改线（2026-12-31 22:03）：左绿 Pin36→Pin40、右黄 Pin35→Pin37；复测四路在 GPIO20/21/26/27，旧 Pin36/Pin35 全程 0、已空出。',
    '• 电机电源 VM（5–17V）不接 GPIO；编码器蓝/黑接 3.3V/GND；IMU 只接 3.3V，严禁 5V（Pin2/4）。',
    '• 物理 Pin13=BCM27，不是 BCM13/Pin33；IMU 细节看 docs/images/imu_wiring.png，编码器线色看 motor_encoder_wiring.png。',
):
    yy = wrapped(d, NB[0] + 14, yy, s, 9.7, INK, NB[2] - NB[0] - 28, 17, False, NB, 'A-note')

# ================= Panel B: measured status =================
B = (920, 100, 1770, 640)
panel(d, B, 'B  2026-12-31 实测现状（22:03 已改线并复测）', '测法：8–12% 占空比单侧点动 + 四路/扫描 GPIO 边沿计数与正交解码；编码器只读监视工具 pi.tools.encoder_watch（不驱动电机）。', 10.2)

cards = [
    (936, 178, 'A 通道 · 左黄 C1/A', 'Pin38 / GPIO20', '✓ 实测正确', '与目标一致；config left.a=20', 'ok'),
    (1352, 178, 'A 通道 · 左绿 C2/B', 'Pin40 / GPIO21', '✓ 已改线并复测', '2026-12-31 22:03；config left.b=21', 'ok'),
    (936, 284, 'B 通道 · 右黄 C1/A', 'Pin37 / GPIO26', '✓ 已改线并复测', '2026-12-31 22:03；config right.a=26', 'ok'),
    (1352, 284, 'B 通道 · 右绿 C2/B', 'Pin13 / GPIO27', '✓ 实测正确', '与目标一致；config right.b=27', 'ok'),
]
for (cx, cy, head, big, status, small, kind) in cards:
    cbox = (cx, cy, cx + 400, cy + 94)
    if kind == 'ok':
        cfill, cedge, ctitle, cstatus = L_GREEN, GREEN_D, GREEN_D, GREEN_D
    else:
        cfill, cedge, ctitle, cstatus = L_RED, RED, DARKRED, RED
    rect(d, cbox[0], cbox[1], cbox[2], cbox[3], cfill, cedge, 2, radius=7)
    text(d, cx + 12, cy + 7, head, 11.4, ctitle, True, 'la', cbox, 'B-card-h')
    text(d, cx + 12, cy + 28, big, 12.8, INK, True, 'la', cbox, 'B-card-big')
    text(d, cx + 12, cy + 50, status, 11.0, cstatus, True, 'la', cbox, 'B-card-status')
    text(d, cx + 12, cy + 71, small, 9.4, GREY, False, 'la', cbox, 'B-card-small')

by = 402
for s, col in (
    ('• 电机：左右驱动通道各自只带动同侧电机与编码器（没有整体接反）；四路霍尔均正交有效，invalid=0。', INK),
    ('• 改线（2026-12-31 22:03 完成并复测）：左绿 Pin36→Pin40；右黄 Pin35→Pin37；与 configs/drive/motor_at8236.yaml 一致（左 A20/B21，右 A26/B27）；旧 Pin36/Pin35 空出。', INK),
    ('• 复测：右转→GPIO26/27、左转→GPIO20/21；旧 GPIO16/19 全程 0；电源蓝→3.3V（Pin1/17）、黑→GND，不接 AT8236。', INK),
    ('• 低占空比（8%）接近启动死区，复测可能因 VM 供电/电量偶发慢/停；建议 0.15–0.25 起步、车轮架空并确认共地。', DARKRED),
    ('• 只读监视：pi.tools.encoder_watch（GPIO16/19/20/21/26/27，内部上拉、不驱动电机）→ 手动转轮/拔线定位；结论以实测边沿计数为准。', INK),
    ('• 详图：docs/images/imu_wiring.png（IMU 5 根 GPIO 线 + 3.3V/GND）；docs/motor_drive.md §5.4 记录本次诊断；motor_encoder_wiring.png 给出 6-pin 线束线色。', INK),
):
    by = wrapped(d, 936, by, s, 10.1, col, 812, 18, False, B, 'B-note')

# ================= Panel C: full signal connection table =================
C = (920, 655, 1770, 1168)
panel(d, C, 'C  GPIO 信号连接总表（目标接线；所有 GPIO 信号线）',
      'BCM 编号为代码/YAML 使用值；物理 Pin 为排针编号。改线后以 Pin38/40/37/13 为准。', 10.2)

COL_X = [934, 1032, 1208, 1272, 1356]
COL_W = [96, 174, 62, 82, 396]
HEADERS = ['子系统', '信号 / 线色', '物理 Pin', 'BCM', '对端 / 说明']
TBL_Y = 714

def cell_text(x, y, w, h, s, size=10.2, fill=INK, bold=False, panel_box=None, tag=None):
    text(d, x + 4, y + 7, s, size, fill, bold, 'la', panel_box or (x, y, x + w, y + h), tag)

for x, w, htxt in zip(COL_X, COL_W, HEADERS):
    hb = (x, TBL_Y, x + w, TBL_Y + 28)
    rect(d, x, TBL_Y, x + w, TBL_Y + 28, (232, 228, 218), GREY, 1)
    cell_text(x, TBL_Y, w, 28, htxt, 10.4, INK, True, hb, 'C-h')

C_ROWS = [
    ('电机', '左 IN1 (AIN1)', 'Pin11', 'GPIO17', '→ AT8236 AIN1（左逻辑，建议黄线）', 'motor'),
    ('电机', '左 IN2 (AIN2)', 'Pin12', 'GPIO18', '→ AT8236 AIN2（左逻辑，建议绿线）', 'motor'),
    ('电机', '右 IN1 (BIN1)', 'Pin15', 'GPIO22', '→ AT8236 BIN1（右逻辑，建议蓝线）', 'motor'),
    ('电机', '右 IN2 (BIN2)', 'Pin16', 'GPIO23', '→ AT8236 BIN2（右逻辑，建议紫线）', 'motor'),
    ('编码器左', '黄 C1/A', 'Pin38', 'GPIO20', '→ 左霍尔 A；2026-12-31 实测正确', 'e_y'),
    ('编码器左', '绿 C2/B', 'Pin40', 'GPIO21', '→ 左霍尔 B；22:03 已改线并复测', 'e_g'),
    ('编码器右', '黄 C1/A', 'Pin37', 'GPIO26', '→ 右霍尔 A；22:03 已改线并复测', 'e_y'),
    ('编码器右', '绿 C2/B', 'Pin13', 'GPIO27', '→ 右霍尔 B；2026-12-31 实测正确', 'e_g'),
    ('IMU', 'SCL / SCLK', 'Pin23', 'GPIO11', '→ ICM-45686 SCL（SPI0 时钟）', 'imu'),
    ('IMU', 'SDA / MOSI', 'Pin19', 'GPIO10', '→ ICM-45686 SDA（SPI0 主出）', 'imu'),
    ('IMU', 'AD0 / MISO', 'Pin21', 'GPIO9', '→ ICM-45686 AD0（SPI0 主入）', 'imu'),
    ('IMU', 'CS', 'Pin24', 'GPIO8', '→ ICM-45686 CS（/dev/spidev0.0 片选）', 'imu'),
    ('IMU', 'INT1（可选）', 'Pin22', 'GPIO25', '→ ICM-45686 INT1（已接；当前轮询不用）', 'imu'),
]
assert len(C_ROWS) == 13
ry = TBL_Y + 28
RH = 29
for i, (sub, sig, pin, bcm, dest, cat) in enumerate(C_ROWS):
    row_box = (930, ry, 1758, ry + RH)
    rect(d, 930, ry, 1758, ry + RH, (250, 249, 245) if i % 2 == 0 else PAPER, (214, 210, 201), 1)
    fill, border, _, _ = STYLES[cat]
    rect(d, 934, ry + 7, 942, ry + 21, fill, border, 1, radius=2)
    vals = [sub, sig, pin, bcm, dest]
    for j, (x, w, val) in enumerate(zip(COL_X, COL_W, vals)):
        cbox = (x, ry, x + w, ry + RH)
        cell_text(x, ry, w, RH, val, 10.0, INK, j in (0, 1), cbox, 'C-r%d-c%d' % (i, j))
    ry += RH

# ================= Panel D: power / reserved / warnings =================
D = (920, 1178, 1770, 1508)
panel(d, D, 'D  电源 / 地、保留脚与禁止项', '这些不是 GPIO 信号线，但同属必须接/禁接清单；VM 电机电源不经过 Pi。', 10.2)
dy = 1242
for s, col in (
    ('• 3.3V（Pin1/17）：→ AT8236 VCC（细红）+ 编码器蓝线×2 + IMU 3V3；严禁把 5V（Pin2/4）接到编码器 / IMU / 逻辑 VCC。', INK),
    ('• GND（Pin6/9/14/20/25/30/34/39 任一）：→ AT8236 GND、编码器黑线×2、IMU GND；必须与电池/稳压电源负极共地（同一节点）。', INK),
    ('• VM（5–17V，非 GPIO）：电池/稳压 + → AT8236 VM；粗红/粗黑不经过 Pi 5V/3.3V，不要与逻辑电源混接。', INK),
    ('• 保留/未接：Pin2/4=5V；Pin27/28=GPIO0/1 HAT ID；Pin32/33=GPIO12/13 pwm-2chan（未接线，当前电机用软件 PWM）；未接脚：Pin3/5/7/8/10/18/26/29/31。', INK),
    ('• IMU 不接脚：NC / INT2 / SCX / SDX / CLK_CTL；INT2 是 CLK_IN，不能当中断用；IMU 细节见 docs/images/imu_wiring.png。', INK),
    ('• 线色：编码器黄/绿/蓝/黑按原图线束；电机逻辑与 IMU 的线色为图示建议配色（实物可能不同，以 Pin/网络与通断为准）。', INK),
    ('• 软件状态：真实电机/霍尔已完成诊断、改线与四路复测（20/21/26/27）；驱动默认仍是 dry-run + enable_motors:false；编码器引脚仅预留，当前软件不读取、不参与闭环/里程计。', INK),
    ('• 下一步：编码器软件读取/测速/里程计 → 速度闭环；再做通电驱动+编码器联动、载重/温升/长时运行与硬件 PWM 评估。', INK),
):
    dy = wrapped(d, 936, dy, s, 9.8, col, 812, 18, False, D, 'D-note')

# Footer
text(d, 34, 1528, '2026-12-31｜hardware/make_gpio_wiring.py 生成｜配套：docs/images/imu_wiring.png、docs/gpio_wiring.md｜22:03 已改线并复测四路正确（GPIO20/21/26/27）；后续接线改动仍须断电核对并用 pi.tools.encoder_watch 复测。', 9.6, GREY, False, 'la', None, 'F1')

# ---------------- Layout self-check ----------------
issues = []
MARGIN = 3
for tag, pbox, bb in BOXES:
    if pbox is None:
        if bb[0] < 20 or bb[2] > W - 20 or bb[1] < 8 or bb[3] > H - 8:
            issues.append('OUT-OF-CANVAS %s %s' % (tag, bb))
        continue
    x0, y0, x1, y1 = pbox
    if bb[0] < x0 + MARGIN or bb[2] > x1 - MARGIN or bb[1] < y0 + MARGIN or bb[3] > y1 - MARGIN:
        issues.append('OUT-OF-PANEL %s %s panel=%s' % (tag, bb, pbox))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
if issues:
    for it in issues:
        print('LAYOUT', it)
    raise SystemExit(1)
