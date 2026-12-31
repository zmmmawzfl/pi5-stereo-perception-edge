#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MD-AT8236 电机 6-pin 线束（含霍尔编码器）→ Raspberry Pi 5 接线示意图。

2026-12-31：左/右电机各 1 个 6-pin 线束；红/白=电机电源接 AT8236 输出，
蓝/黑=编码器 3.3V/GND 接 Pi，黄/绿=C1/C2 接 Pi GPIO（当前软件仅预留、不读取）。
输出：docs/images/motor_encoder_wiring.png；配套 motor_at8236_wiring.png（驱动逻辑/VM）。
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'docs', 'images', 'motor_encoder_wiring.png')
W, H = 1800, 1440
PAPER = (250, 248, 242); INK = (32, 32, 36); GREY = (110, 110, 116); LINE = (190, 190, 196)
RED = (200, 48, 42); DARKRED = (150, 30, 30); BLACK = (38, 38, 42); YELLOW = (214, 176, 0); GOLD = (146, 108, 0)
GREEN = (38, 128, 74); GREEN_D = (26, 92, 54); BLUE = (34, 104, 176); ORANGE = (200, 104, 24); PURPLE = (126, 72, 160); WHITE = (255, 255, 255)
L_RED = (252, 232, 232); L_BLACK = (228, 228, 232); L_YELLOW = (255, 247, 206); L_GREEN = (232, 246, 236)
L_BLUE = (228, 240, 252); L_ORANGE = (254, 238, 222); L_PURPLE = (242, 234, 250); L_GREY = (236, 236, 240); L_TABLE = (248, 247, 243)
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


def wrap(d, s, f, max_w):
    out = []
    for raw in s.split('\n'):
        cur = ''
        for ch in raw:
            if cur and d.textlength(cur + ch, font=f) > max_w:
                out.append(cur); cur = ch
            else:
                cur += ch
        out.append(cur)
    return out


def wrapped(d, x, y, s, size=11, fill=INK, max_w=500, line_h=20, bold=False, panel=None, tag='p'):
    f = font(size, bold)
    for i, ln in enumerate(wrap(d, s, f, max_w)):
        bb = d.textbbox((x, y), ln, font=f)
        d.text((x, y), ln, font=f, fill=fill)
        BOXES.append(('%s#%d' % (tag, i), panel, bb))
        y += line_h
    return y


def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1, radius=0):
    if radius:
        d.rounded_rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], radius=radius, fill=fill, outline=outline, width=width)
    else:
        d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=fill, outline=outline, width=width)


def swatch(d, x, y, col, w=22, h=16):
    rect(d, x, y, x + w, y + h, col, INK if col != WHITE else GREY, 1, radius=3)


def panel(d, box, title, sub=None):
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=(253, 252, 249), outline=(206, 206, 211), width=1)
    text(d, x0 + 18, y0 + 12, title, 16, INK, True, 'la', box, title[:30])
    if sub:
        text(d, x0 + 18, y0 + 40, sub, 10.8, GREY, False, 'la', box, title[:20] + '-sub')


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- Header ----------------
text(d, 34, 16, 'MD-AT8236 + 霍尔编码器 → Raspberry Pi 5 接线示意图（预留：当前软件尚未读取编码器）', 26, INK, True, 'la', None, 'H1')
text(d, 34, 58, '2026-12-31｜线色严格对应原图图例：红=电机电源+、白=电机电源−、蓝=编码器电源+（3.3V）、黑=编码器电源−（GND）、黄/绿=信号反馈（C1/C2）。接法：红→AT8236 OUT1、白→OUT2；蓝→Pi 3.3V、黑→Pi GND；黄/绿→Pi GPIO（不接 AT8236）。', 11.6, GREY, False, 'la', None, 'H2')
d.line([(34, 94), (W - 34, 94)], fill=GREY, width=1)

# ================= Panel A: 6-pin harness split =================
A = (30, 106, 1050, 800)
panel(d, A, 'A  电机 6-pin 线束分流（Pin1→6 按原图主图引脚定义；左/右各一束）',
      '红/白=电机电源→AT8236 输出；蓝/黑=编码器 3.3V/GND；黄/绿=C1/C2→Pi GPIO；编码器线不接 AT8236。')
L_ROWS = [
    ('white', '白', 'M− 电机−', 'AT8236 左 AOUT2（电机−）', DARKRED),
    ('black', '黑', '编码器−', 'Pi GND（Pin6/9/14/20/25/30/34/39）', GREY),
    ('yellow', '黄', 'C1 / A', 'Pi Pin38 · GPIO20（左编码器 A）', GOLD),
    ('green', '绿', 'C2 / B', 'Pi Pin40 · GPIO21（左编码器 B）', GREEN_D),
    ('blue', '蓝', '编码器+', 'Pi 3.3V（Pin1 或 Pin17）', BLUE),
    ('red', '红', 'M+ 电机+', 'AT8236 左 AOUT1（电机+）', DARKRED),
]
R_ROWS = [
    ('white', '白', 'M− 电机−', 'AT8236 右 BOUT2（电机−）', DARKRED),
    ('black', '黑', '编码器−', 'Pi GND（Pin6/9/14/20/25/30/34/39）', GREY),
    ('yellow', '黄', 'C1 / A', 'Pi Pin37 · GPIO26（右编码器 A）', GOLD),
    ('green', '绿', 'C2 / B', 'Pi Pin13 · GPIO27（右编码器 B）', GREEN_D),
    ('blue', '蓝', '编码器+', 'Pi 3.3V（Pin1 或 Pin17）', BLUE),
    ('red', '红', 'M+ 电机+', 'AT8236 右 BOUT1（电机+）', DARKRED),
]
ROWH = 56
Y0 = 196
for label, col, rows in (('左电机（left）6-pin 线束', 56, L_ROWS), ('右电机（right）6-pin 线束', 540, R_ROWS)):
    text(d, col, 168, label, 12.6, BLUE, True, 'la', A, label[:12])
    rect(d, col - 8, Y0 - 6, col + 48, Y0 + 6 * ROWH + 8, fill=L_GREY, outline=GREY, width=1, radius=7)
    for j, (cname, czh, func, dest, dcol) in enumerate(rows):
        cy = Y0 + j * ROWH + ROWH / 2
        colmap = {'white': WHITE, 'black': BLACK, 'yellow': YELLOW, 'green': GREEN, 'blue': BLUE, 'red': RED}
        swatch(d, col, int(cy - 16), colmap[cname], 32, 32)
        text(d, col + 58, cy - 17, 'Pin%d %s' % (j + 1, czh), 10.8, INK, True, 'la', A, 'A-%s-%d-pin' % (label[0], j))
        text(d, col + 58, cy + 2, func, 9.4, GREY, False, 'la', A, 'A-%s-%d-fn' % (label[0], j))
        text(d, col + 150, cy, dest, 10.2, dcol, False, 'lm', A, 'A-%s-%d-dst' % (label[0], j))
n1 = '• 原图主图 Pin1→6：Pin1 白(M−)、Pin2 黑(编码−)、Pin3 黄(C1)、Pin4 绿(C2)、Pin5 蓝(3.3V)、Pin6 红(M+)。'
n2 = '• 原图右下插头照片是翻转视角（红在上、白在下）；接线以 Pin 定义/通断为准，黄/绿 C1/C2 可交换，编码器线不接 AT8236。'
text(d, 56, 548, n1, 10.1, INK, False, 'la', A, 'A-n1')
text(d, 56, 572, n2, 10.1, INK, False, 'la', A, 'A-n2')
d.rounded_rectangle([48, 604, 1032, 786], radius=8, fill=(248, 246, 239), outline=LINE, width=1)
text(d, 64, 616, '电机电源线 vs 编码器线（不要混接）', 12.0, INK, True, 'la', A, 'A-note-title')
yy = 642
for s in (
    '• 红/白 = 电机电源：只接 AT8236 的 AOUT1/AOUT2（左）或 BOUT1/BOUT2（右）；由 VM 电池供电，不接 Pi GPIO。',
    '• 蓝/黑 = 编码器电源：按图例接 Pi 3.3V/GND；先确认电机编码器额定电压，严禁接 Pi 5V（Pin2/4）或 VM。',
    '• 黄/绿 = 霍尔信号：直连 Pi GPIO（3.3V 逻辑），不接 AT8236；驱动逻辑/VM 接线见主图 motor_at8236_wiring.png。',
    '• 电机 6-pin 座 Pin1→6 顺序按照片方向；若线束插头反插或批次不同，以实物丝印、通断和万用表为准。',
):
    yy = wrapped(d, 64, yy, s, 10.2, INK, 940, 20, False, A, 'A-note')

# ================= Panel B: Pi 5 40-pin header =================
B = (1068, 106, 1770, 800)
panel(d, B, 'B  Raspberry Pi 5 40-pin 排针（高亮本图用到的引脚）',
      '物理 Pin 编号，左奇右偶；颜色对应原图线色：蓝=编码器3.3V、黑=编码器GND、黄/绿=信号、紫=AT8236逻辑、橙=5V警告、灰=预留。')
left_pins = ['1 3V3', '3 GPIO2', '5 GPIO3', '7 GPIO4', '9 GND', '11 GPIO17', '13 GPIO27', '15 GPIO22', '17 3V3', '19 GPIO10', '21 GPIO9', '23 GPIO11', '25 GND', '27 GPIO0', '29 GPIO5', '31 GPIO6', '33 GPIO13', '35 GPIO19', '37 GPIO26', '39 GND']
right_pins = ['2 5V', '4 5V', '6 GND', '8 GPIO14', '10 GPIO15', '12 GPIO18', '14 GND', '16 GPIO23', '18 GPIO24', '20 GND', '22 GPIO25', '24 GPIO8', '26 GPIO7', '28 GPIO1', '30 GND', '32 GPIO12', '34 GND', '36 GPIO16', '38 GPIO20', '40 GPIO21']
GND_PINS = {6, 9, 14, 20, 25, 30, 34, 39}
V33_PINS = {1, 17}
V5_PINS = {2, 4}
MOTOR_PINS = {11, 12, 15, 16}
ENC_A = {37, 38}   # 右 C1/A=37, 左 C1/A=38
ENC_B = {13, 40}   # 右 C2/B=13, 左 C2/B=40
RESERVED = {19, 21, 23, 24, 27, 28, 32, 33}  # SPI0/IMU, HAT ID, pwm-2chan
PX_L, PX_R = 1264, 1410
PW = 128
PY0, PRH = 190, 22
for colx, plist in ((PX_L, left_pins), (PX_R, right_pins)):
    for i, lab in enumerate(plist):
        pin = int(lab.split()[0])
        y = PY0 + i * PRH
        if pin in ENC_A:
            fill, out, tc = L_YELLOW, GOLD, INK
        elif pin in ENC_B:
            fill, out, tc = L_GREEN, GREEN_D, INK
        elif pin in V33_PINS:
            fill, out, tc = L_BLUE, BLUE, BLUE
        elif pin in GND_PINS:
            fill, out, tc = L_BLACK, BLACK, INK
        elif pin in V5_PINS:
            fill, out, tc = L_ORANGE, ORANGE, (150, 70, 10)
        elif pin in MOTOR_PINS:
            fill, out, tc = L_PURPLE, PURPLE, PURPLE
        elif pin in RESERVED:
            fill, out, tc = L_GREY, GREY, GREY
        else:
            fill, out, tc = WHITE, LINE, INK
        rect(d, colx, y + 1, colx + PW, y + PRH - 1, fill=fill, outline=out, width=1, radius=3)
        text(d, colx + PW / 2, y + PRH / 2, lab, 8.7, tc, pin in (ENC_A | ENC_B | V33_PINS | V5_PINS), 'mm', B, 'B-pin%d' % pin)
# callouts
CY = lambda row: PY0 + row * PRH + PRH / 2
callouts_left = [
    (0, 'Pin1  3V3 → 编码器+（蓝线）', BLUE),
    (6, 'Pin13=BCM27 → 右 C2/B', GREEN_D),
    (8, 'Pin17 3V3 → 编码器+（蓝线）', BLUE),
    (18, 'Pin37=BCM26 → 右 C1/A', GOLD),
]
for row, s, col in callouts_left:
    text(d, PX_L - 8, CY(row), s, 9.6, col, True, 'rm', B, 'B-co-L%d' % row)
callouts_right = [
    (0, 'Pin2 5V（勿接编码器）', ORANGE),
    (1, 'Pin4 5V（勿接编码器）', ORANGE),
    (18, 'Pin38=BCM20 → 左 C1/A', GOLD),
    (19, 'Pin40=BCM21 → 左 C2/B', GREEN_D),
]
for row, s, col in callouts_right:
    text(d, PX_R + PW + 10, CY(row), s, 9.6, col, True, 'lm', B, 'B-co-R%d' % row)
# legend + notes
LEG_ROWS = [
    [('黄', L_YELLOW, GOLD, 'C1/A：Pin38左、Pin37右'), ('绿', L_GREEN, GREEN_D, 'C2/B：Pin40左、Pin13右')],
    [('蓝', L_BLUE, BLUE, '编码器 3.3V：Pin1/17'), ('黑', L_BLACK, BLACK, 'GND：Pin6/9/14/20/25/30/34/39')],
    [('紫', L_PURPLE, PURPLE, 'AT8236 逻辑：Pin11/12/15/16'), ('橙', L_ORANGE, ORANGE, '5V（勿接）：Pin2/4'), ('灰底', L_GREY, GREY, '预留/占用')],
]
ly = 646
for row in LEG_ROWS:
    lx = 1084
    for zh, fill, out, desc in row:
        lab = zh + '=' + desc
        tw = int(d.textlength(lab, font=font(9.0)))
        rect(d, lx, ly + 2, lx + 18, ly + 14, fill=fill, outline=out, width=1, radius=2)
        tc = INK
        if zh == '红':
            tc = DARKRED
        elif zh == '橙':
            tc = (150, 70, 10)
        text(d, lx + 22, ly, lab, 9.0, tc, False, 'la', B, 'B-leg')
        lx += 22 + tw + 16
    ly += 20
by = 714
for s in (
    '• 物理 Pin13 = BCM27（不是 BCM13 / Pin33）；Pin37=BCM26、Pin38=BCM20、Pin40=BCM21。',
    '• 编码器信号为 3.3V 逻辑；若为开漏输出，按规格在 C1/C2 与 3.3V 间加上拉（常见 4.7–10kΩ），不要上拉到 5V。',
    '• 当前 config.txt 的 pwm-2chan 用 BCM12/13（物理 Pin32/33），与编码器物理 Pin13（BCM27）无关；SPI0 用于 IMU；本图不改 overlay。',
    '• 当前软件只预留编码器引脚、不读取编码器；详见 configs/drive/motor_at8236.yaml 与 docs/motor_drive.md。',
):
    by = wrapped(d, 1084, by, s, 9.8, INK, 660, 19, False, B, 'B-note') + 2

# ================= Panel C: wire/pin table =================
C = (30, 812, 1770, 1078)
panel(d, C, 'C  6-pin 线序与去向对照表（左/右线色相同；Pin1→6 按原图主图引脚定义）')
TX = [44, 180, 360, 800, 1230, 1742]
TH = ['线色 / 6-pin Pin', '功能', '左电机（left）→', '右电机（right）→', '说明']
TY = 858
rect(d, 44, TY, 1742, TY + 28, fill=(238, 237, 232), outline=LINE, width=1, radius=4)
for i, h in enumerate(TH):
    text(d, TX[i] + 8, TY + 7, h, 10.8, INK, True, 'la', C, 'C-h%d' % i)
TABLE = [
    ('white', '白 Pin1', '电机电源 −', 'AOUT2（AT8236 左输出）', 'BOUT2（AT8236 右输出）', '功率线；与红线成对，不接 Pi'),
    ('black', '黑 Pin2', '编码器电源 −', 'Pi GND（Pin6/9/14/20/25/30/34/39 任一）', 'Pi GND（同左）', '共地；读编码器时必须接 GND'),
    ('yellow', '黄 Pin3', '信号 C1 / A', 'Pi Pin38 · GPIO20', 'Pi Pin37 · GPIO26', 'C1/C2 线色以实物通断为准；方向反时交换或软件取反'),
    ('green', '绿 Pin4', '信号 C2 / B', 'Pi Pin40 · GPIO21', 'Pi Pin13 · GPIO27', '物理 Pin13=BCM27，不是 BCM13；与黄线成对'),
    ('blue', '蓝 Pin5', '编码器电源 +', 'Pi 3.3V（Pin1 或 Pin17）', 'Pi 3.3V（Pin1 或 Pin17）', '按原图图例 3.3V；先确认编码器额定电压；严禁接 5V（Pin2/4）或 VM'),
    ('red', '红 Pin6', '电机电源 +', 'AOUT1（AT8236 左输出）', 'BOUT1（AT8236 右输出）', '功率线；不接 Pi；VM 5–17V 由电池供电，见主接线图'),
]
colmap = {'red': RED, 'white': WHITE, 'blue': BLUE, 'black': BLACK, 'yellow': YELLOW, 'green': GREEN}
ry = TY + 32
for ri, row in enumerate(TABLE):
    rh = 27
    if ri % 2 == 0:
        rect(d, 44, ry, 1742, ry + rh, fill=L_TABLE, outline=None)
    swatch(d, TX[0] + 8, ry + 6, colmap[row[0]], 16, 14)
    text(d, TX[0] + 30, ry + 6, row[1], 10.2, INK, True, 'la', C, 'C-r%d-c0' % ri)
    for ci in range(1, 5):
        text(d, TX[ci] + 8, ry + 6, row[ci + 1], 10.0, INK, False, 'la', C, 'C-r%d-c%d' % (ri, ci))
    ry += rh
text(d, 44, 1054, '注：原图图例 红=电机+、白=电机−、蓝=编码器3.3V+、黑=编码器GND−、黄/绿=信号反馈；Pin1→6 按原图主图引脚定义（白/黑/黄/绿/蓝/红）；插头翻转视角看时线序会相反，以 Pin 定义/通断为准。', 9.4, GREY, False, 'la', C, 'C-note')

# ================= Panel D: checks / software / PWM =================
D = (30, 1090, 1770, 1402)
panel(d, D, 'D  接线核对 / 当前软件状态 / PWM 选择（结论：现阶段用软件 PWM，不改硬件 PWM）')
cols = [
    (48, 540, '接线前核对', [
        '• 红/白只接 AT8236 电机输出（AOUT/BOUT）；蓝/黑/黄/绿只接 Pi，编码器不接 AT8236。',
        '• 蓝/黑按图例给编码器 3.3V/GND；先确认编码器额定电压，禁止 5V/VM；黄/绿为 3.3V 逻辑信号。',
        '• 黄/绿为 C1/C2 霍尔信号；方向反可交换 C1/C2；开漏输出可能需 3.3V 上拉。',
        '• 物理 Pin13=BCM27（非 BCM13=Pin33）；Pin37=BCM26、Pin38=BCM20、Pin40=BCM21。',
        '• 2026-12-31 已做真实电机/霍尔上电诊断；VM 供电/载重/温升/堵转保护仍未验证；首次上电仍需架空、小占空比、手边断电。',
    ]),
    (604, 540, '当前软件状态（2026-12-31）', [
        '• 编码器配置已预留：左 A/B=GPIO20/21，右 A/B=GPIO26/27（configs/drive/motor_at8236.yaml）。',
        '• 尚无编码器读取/计数/测速/里程计代码；接上线不会自动生效。',
        '• 2026-12-31 22:03 已改线并复测：左黄 Pin38、左绿 Pin40、右黄 Pin37、右绿 Pin13 全部正确（GPIO20/21/26/27，旧 Pin36/Pin35 空出）；详见 docs/gpio_wiring.md。',
        '• 电机驱动：lgpio 软件 PWM 默认 500Hz，GPIO17/18/22/23；真实输出需 backend=lgpio + enable_motors:true + --enable。',
        '• 真实电机已做 8–12% 短时点动与四路霍尔正交诊断；转向、载重、温升、电流、堵转保护未验证；未做编码器闭环、速度 PID、odom/Nav2。',
    ]),
    (1160, 600, '要不要改硬件 PWM？', [
        '• 结论：现阶段不建议改硬件 PWM，软件 PWM 足够；500Hz 若啸叫，可把 pwm_frequency_hz 调到 1–5kHz（代码上限 10kHz）试用。',
        '• Pi 5 硬件 PWM 可路由到 GPIO12/13/18/19；当前 overlay pwm-2chan 占 12/13，GPIO18 当前是左 IN2；GPIO17/22/23 不支持硬件 PWM。',
        '• 改硬件 PWM 需改接线/引脚配置/overlay（或 Pi 5 pwm-pio 任意 GPIO）；两路电机方向脚也需重新设计，当前无收益且增加验证风险。',
        '• 等编码器读取/速度闭环需要更低抖动时，再评估硬件 PWM 并做 A/B、实测后切换。',
    ]),
]
for cx, cw, heading, bullets in cols:
    text(d, cx, 1128, heading, 12.0, INK, True, 'la', D, 'D-h-' + heading[:8])
    yy = 1156
    for b in bullets:
        yy = wrapped(d, cx, yy, b, 9.8, INK, cw, 18, False, D, 'D-b') + 3

# ---------------- Footer ----------------
text(d, 34, 1412, '2026-12-31｜由 hardware/make_encoder_wiring.py 生成｜配套：motor_at8236_wiring.png（驱动逻辑/VM）与 docs/motor_drive.md §1.5｜不按图直接通电；线色以实物丝印、通断和万用表为准。', 10.2, GREY, False, 'la', None, 'F1')

# ---------------- Layout self-check ----------------
issues = []
for tag, pbox, bb in BOXES:
    if pbox is None:
        if bb[0] < 20 or bb[2] > W - 20 or bb[1] < 8 or bb[3] > H - 8:
            issues.append('OUT-OF-CANVAS %s %s' % (tag, bb))
        continue
    x0, y0, x1, y1 = pbox
    if bb[0] < x0 + 4 or bb[2] > x1 - 4 or bb[1] < y0 + 4 or bb[3] > y1 - 4:
        issues.append('OUT-OF-PANEL %s %s panel=%s' % (tag, bb, pbox))
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
if issues:
    for it in issues:
        print('LAYOUT', it)
    raise SystemExit(1)
