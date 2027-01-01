# -*- coding: utf-8 -*-
"""MD-AT8236 V1.0 → Raspberry Pi 5 接线图（IMU 图同风格，含线色/电机 6-pin 线色）。"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'docs', 'images', 'motor_at8236_wiring.png')
W, H = 1800, 1200
PAPER = (250, 248, 242); INK = (32, 32, 36); GREY = (112, 112, 118); LINE = (190, 190, 196)
RED = (200, 48, 42); DARKRED = (150, 30, 30); BLACK = (38, 38, 42); YELLOW = (214, 176, 0); GOLD = (156, 114, 0)
GREEN = (38, 128, 74); BLUE = (34, 104, 176); PURPLE = (132, 62, 168); ORANGE = (200, 104, 24); WHITE = (255, 255, 255)
BOARD = (40, 96, 66); BOARD_D = (24, 60, 42); PIN_GOLD = (214, 168, 54); PIN_GOLD_D = (120, 90, 20)
L_RED = (252, 232, 232); L_BLACK = (224, 224, 228); L_YELLOW = (255, 247, 206); L_GREEN = (232, 246, 236)
L_BLUE = (228, 240, 252); L_PURPLE = (240, 232, 250); L_ORANGE = (254, 238, 222); L_GREY = (236, 236, 240)
FONT_R = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_B = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
BOXES = []

def font(size, bold=False):
    for p in ((FONT_B if bold else FONT_R), '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if os.path.exists(p):
            try: return ImageFont.truetype(p, int(size))
            except Exception: pass
    return ImageFont.load_default()

def text(d, x, y, s, size=12, fill=INK, bold=False, anchor='la', tag=None):
    f = font(size, bold)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)
    bb = d.textbbox((x, y), s, font=f, anchor=anchor)
    BOXES.append((tag or s[:24], bb))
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

def wrapped(d, x, y, s, size=12, fill=INK, max_w=800, line_h=19, bold=False, tag='p'):
    f = font(size, bold)
    for i, ln in enumerate(wrap(d, s, f, max_w)):
        bb = d.textbbox((x, y), ln, font=f)
        d.text((x, y), ln, font=f, fill=fill)
        BOXES.append(('%s#%d' % (tag, i), bb))
        y += line_h
    return y

def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1, radius=0):
    if radius:
        d.rounded_rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], radius=radius, fill=fill, outline=outline, width=width)
    else:
        d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=fill, outline=outline, width=width)

def swatch(d, x, y, col, w=22, h=16, thick=False):
    rect(d, x, y, x + w, y + h, col, INK if col != WHITE else GREY, 1, radius=3)
    if thick:
        rect(d, x + 2, y + 5, x + w - 2, y + 11, (255, 255, 255), None, 0, radius=1) if col == RED else rect(d, x + 2, y + 5, x + w - 2, y + 11, (255, 255, 255), None, 0, radius=1)

im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- Header ----------------
text(d, 34, 16, 'MD-AT8236 V1.0 双路电机驱动 → Raspberry Pi 5 接线图（含线色 / 电机 6-pin 线色）', 26, INK, True, 'la', 'H1')
text(d, 34, 58, '2026-12-30｜2×7 排针；无 ENA/STBY；VM 5–17V；逻辑 VCC=3.3V；线色仅作接线索引，通电前以模块/电机丝印、通断和万用表为准。', 12.5, GREY, False, 'la', 'H2')
d.line([(34, 90), (W - 34, 90)], fill=GREY, width=1)

# ================= A: module pinout ===================
text(d, 36, 108, 'A  模块 2×7 排针（面对丝印，上→下）', 17, INK, True, 'la', 'A-title')
text(d, 36, 136, '两侧同名 VCC / VM / GND 任选一侧，另一侧空置正常；文字颜色对应引脚网络', 11.5, GREY, False, 'la', 'A-sub')
bx0, by0, bx1, by1 = 170, 158, 470, 626
rect(d, bx0, by0, bx1, by1, BOARD, BOARD_D, 3, radius=8)
text(d, (bx0 + bx1) / 2, 276, 'MD-AT8236', 25, WHITE, True, 'mm', 'A-name')
text(d, (bx0 + bx1) / 2, 316, 'V1.0', 21, WHITE, True, 'mm', 'A-ver')
text(d, (bx0 + bx1) / 2, 354, '双路有刷电机驱动', 13, (215, 232, 220), False, 'mm', 'A-desc1')
text(d, (bx0 + bx1) / 2, 382, '2×7 排针 · 无编码器/ENA/STBY', 11.5, (215, 232, 220), False, 'mm', 'A-desc2')
left = [('AOUT2', ORANGE), ('AOUT1', ORANGE), ('BIN1', BLUE), ('BIN2', PURPLE), ('VCC', RED), ('VM', DARKRED), ('GND', BLACK)]
right = [('GND', BLACK), ('VM', DARKRED), ('VCC', RED), ('AIN2', GREEN), ('AIN1', GOLD), ('BOUT1', ORANGE), ('BOUT2', ORANGE)]
ys = [190, 254, 318, 382, 446, 510, 574]
for (lab, col), yy in zip(left, ys):
    rect(d, 186, yy - 10, 214, yy + 10, PIN_GOLD, PIN_GOLD_D, 1, radius=2)
    text(d, 160, yy, lab, 13, col, True, 'rm', 'A-L' + lab)
for (lab, col), yy in zip(right, ys):
    rect(d, 426, yy - 10, 454, yy + 10, PIN_GOLD, PIN_GOLD_D, 1, radius=2)
    text(d, 476, yy, lab, 13, col, True, 'lm', 'A-R' + lab)

y = 640
y = wrapped(d, 36, y, '• 左电机 A：红线(+)→AOUT1，白线(−)→AOUT2；右电机 B：红线(+)→BOUT1，白线(−)→BOUT2。', 11.5, INK, 538, 18, False, 'A-n1')
y = wrapped(d, 36, y + 2, '• 转向反了优先改 YAML left_invert / right_invert，或对调该电机红/白两线；不要带电插拔。', 11.5, INK, 538, 18, False, 'A-n2')
y = wrapped(d, 36, y + 2, '• VCC 任一侧←Pi 3.3V（严禁 5V）；VM 任一侧←电池 5–17V；GND 与 Pi、电池负极共地。', 11.5, INK, 538, 18, False, 'A-n3')

# ================= B: connection table ===================
text(d, 608, 108, 'B  接线表（线色 → 连接；12 根线）', 17, INK, True, 'la', 'B-title')
text(d, 608, 136, '红线分细/粗两种用途；线色为建议，实际以丝印和通断为准', 11.5, RED, False, 'la', 'B-sub')
tx, ty0 = 608, 160
cw = [84, 122, 104, 224]
cx = [tx]
for w in cw: cx.append(cx[-1] + w)
headers = ['线色', '从 / 源', '到 / 模块', '说明']
rect(d, cx[0], ty0, cx[4], ty0 + 30, (232, 228, 218), GREY, 1)
for i, h in enumerate(headers):
    text(d, cx[i] + 6, ty0 + 15, h, 11.5, INK, True, 'lm', 'B-h%d' % i)
rows = [
    ('red', '细红', 'Pi Pin1 3.3V', 'VCC', '逻辑参考 3.3V；严禁 5V', False),
    ('black', '黑', 'Pi Pin6 GND', 'GND', '与电池负极共地', False),
    ('yellow', '黄', 'Pin11 GPIO17', 'AIN1', '左电机 IN1（left.in1）', False),
    ('green', '绿', 'Pin12 GPIO18', 'AIN2', '左电机 IN2（left.in2）', False),
    ('blue', '蓝', 'Pin15 GPIO22', 'BIN1', '右电机 IN1（right.in1）', False),
    ('purple', '紫', 'Pin16 GPIO23', 'BIN2', '右电机 IN2（right.in2）', False),
    ('red', '粗红', '电池 + 5–17V', 'VM', '电机电源；串开关/保险', True),
    ('black', '粗黑', '电池 −', 'GND', '必须与 Pi GND 同一节点', True),
    ('red', '电机红', '左电机 M2+', 'AOUT1', '左电机电源 + 线', True),
    ('white', '电机白', '左电机 M1−', 'AOUT2', '左电机电源 − 线', False),
    ('red', '电机红', '右电机 M2+', 'BOUT1', '右电机电源 + 线', True),
    ('white', '电机白', '右电机 M1−', 'BOUT2', '右电机电源 − 线', False),
]
cmap = {'red': RED, 'black': BLACK, 'yellow': YELLOW, 'green': GREEN, 'blue': BLUE, 'purple': PURPLE, 'white': WHITE}
rowh = 38
ry = ty0 + 32
for i, (col, clab, src, dst, desc, thick) in enumerate(rows):
    y = ry + i * rowh
    rect(d, cx[0], y, cx[4], y + rowh - 2, (249, 247, 240) if i % 2 == 0 else (245, 243, 236), (208, 204, 196), 1)
    swatch(d, cx[0] + 6, y + 10, cmap[col], 22, 16, thick)
    text(d, cx[0] + 34, y + 18, clab, 11, INK, True, 'lm', 'B-c%d' % i)
    text(d, cx[1] + 6, y + 18, src, 10.5, INK, False, 'lm', 'B-s%d' % i)
    text(d, cx[2] + 6, y + 18, dst, 10.5, BLUE if dst not in ('GND',) else BLACK, True, 'lm', 'B-d%d' % i)
    text(d, cx[3] + 6, y + 18, desc, 10.5, INK, False, 'lm', 'B-e%d' % i)

y = ry + len(rows) * rowh + 8
y = wrapped(d, 608, y, '• 细红=Pi 3.3V→VCC、粗红=电池+→VM，两种红色不能混用；黑线细/粗最终共地。', 11, RED, 546, 17, False, 'B-n1')
y = wrapped(d, 608, y + 2, '• 电机 6-pin 其余四线（蓝/黑/黄/绿）是编码器线，接 Pi（2026-12-31 已接并实测，详见 docs/gpio_wiring.md）；线色与 6-pin 顺序见 D 区。', 11, INK, 546, 17, False, 'B-n2')
y = wrapped(d, 608, y + 2, '• 两侧 VCC/VM/GND 任选一侧，另一侧空置正常；不要两侧接不同电压；Pin2/4 的 5V 严禁接 VCC。', 11, INK, 546, 17, False, 'B-n3')

# ================= C: Pi header ===================
text(d, 1170, 108, 'C  Raspberry Pi 5 40-pin 排针', 17, INK, True, 'la', 'C-title')
text(d, 1170, 136, '物理 Pin 编号；左奇右偶；高亮 = 本次使用', 11.5, GREY, False, 'la', 'C-sub')
left_pins = ['1 3V3', '3 GPIO2', '5 GPIO3', '7 GPIO4', '9 GND', '11 GPIO17', '13 GPIO27', '15 GPIO22', '17 3V3', '19 GPIO10', '21 GPIO9', '23 GPIO11', '25 GND', '27 GPIO0', '29 GPIO5', '31 GPIO6', '33 GPIO13', '35 GPIO19', '37 GPIO26', '39 GND']
right_pins = ['2 5V', '4 5V', '6 GND', '8 GPIO14', '10 GPIO15', '12 GPIO18', '14 GND', '16 GPIO23', '18 GPIO24', '20 GND', '22 GPIO25', '24 GPIO8', '26 GPIO7', '28 GPIO1', '30 GND', '32 GPIO12', '34 GND', '36 GPIO16', '38 GPIO20', '40 GPIO21']
odd_x, even_x, pw, ph, pitch, y0 = 1396, 1502, 88, 26, 26, 166
used = {
    1: (L_RED, RED, '细红线 → VCC'),
    6: (L_BLACK, BLACK, '黑线 → GND'),
    11: (L_YELLOW, GOLD, '黄线 → AIN1'),
    12: (L_GREEN, GREEN, '绿线 → AIN2'),
    15: (L_BLUE, BLUE, '蓝线 → BIN1'),
    16: (L_PURPLE, PURPLE, '紫线 → BIN2'),
}
reserved = {19, 21, 23, 24, 22, 13, 37, 38, 40}
for i in range(20):
    yy = y0 + i * pitch
    for which, px, pins, num in (('odd', odd_x, left_pins, 1), ('even', even_x, right_pins, 2)):
        pin = num + 2 * i
        label = pins[i]
        if pin in used:
            fill, tcol, lab = used[pin]
            rect(d, px, yy, px + pw, yy + ph, fill, tcol, 2, radius=4)
            text(d, px + pw / 2, yy + ph / 2, label, 8.8, tcol, True, 'mm', 'C-pin%d' % pin)
            if which == 'odd':
                text(d, px - 8, yy + ph / 2, lab, 10.5, tcol, True, 'rm', 'C-lab%d' % pin)
            else:
                text(d, px + pw + 8, yy + ph / 2, lab, 10.5, tcol, True, 'lm', 'C-lab%d' % pin)
        else:
            fill = L_GREY if pin in reserved else (244, 242, 236)
            tcol = GREY if (pin in reserved or pin not in (2, 4)) else RED
            rect(d, px, yy, px + pw, yy + ph, fill, (198, 195, 186), 1, radius=4)
            text(d, px + pw / 2, yy + ph / 2, label, 8.5, tcol, pin in (2, 4), 'mm', 'C-pin%d' % pin)

y = y0 + 20 * pitch + 10
y = wrapped(d, 1170, y, '• 本次使用：Pin1(3V3)、Pin6(GND)、Pin11/12、Pin15/16。Pin2/4 的 5V 严禁接 VCC。', 11, INK, 596, 17, False, 'C-n1')
y = wrapped(d, 1170, y + 1, '• 灰底预留：19/21/23/24（IMU SPI0）、22（INT1 可选）、13/37/38/40（编码器 BCM27/26/20/21，本阶段不接）。', 11, INK, 596, 17, False, 'C-n2')
y = wrapped(d, 1170, y + 1, '• 其它 GND：Pin9/14/20/25/30/34/39；Pin1 方形焊盘，方向以实物为准。', 11, INK, 596, 17, False, 'C-n3')

# ================= dividers ===================
d.line([(34, 764), (W - 34, 764)], fill=GREY, width=1)

# ================= D: truth table + motor connector colors ===================
text(d, 36, 776, 'D  真值表 / 电机 6-pin 线色（按电机实物图例）', 17, INK, True, 'la', 'D-title')
# truth table left
tcols = [36, 100, 164, 438]
thead = ['IN1', 'IN2', '功能（AT8236 真值表）']
trows = [('0', '0', '滑行 / 休眠（coast）'), ('1', '0', '正转（PWM 快衰减）'), ('0', '1', '反转（PWM 快衰减）'), ('1', '1', '刹车（brake）'), ('PWM', '0', '正转调速（快衰减）'), ('0', 'PWM', '反转调速（快衰减）')]
ty = 812
rect(d, tcols[0], ty, tcols[3], ty + 30, (225, 238, 246), GREY, 1)
for i, h in enumerate(thead):
    text(d, (tcols[i] + tcols[i + 1]) / 2, ty + 15, h, 11.5, INK, True, 'mm', 'D-h%d' % i)
ty += 32
for i, row in enumerate(trows):
    y = ty + i * 31
    rect(d, tcols[0], y, tcols[3], y + 29, (255, 255, 255) if i % 2 == 0 else (245, 245, 247), (205, 205, 212), 1)
    d.line([(tcols[1], y), (tcols[1], y + 29)], fill=(205, 205, 212), width=1)
    d.line([(tcols[2], y), (tcols[2], y + 29)], fill=(205, 205, 212), width=1)
    text(d, (tcols[0] + tcols[1]) / 2, y + 14, row[0], 11.5, INK, False, 'mm', 'D-a%d' % i)
    text(d, (tcols[1] + tcols[2]) / 2, y + 14, row[1], 11.5, INK, False, 'mm', 'D-b%d' % i)
    text(d, tcols[2] + 8, y + 14, row[2], 11, INK, False, 'lm', 'D-c%d' % i)
ty = ty + len(trows) * 31 + 8
ty = wrapped(d, 36, ty, '代码默认快衰减：正转 IN1=PWM/IN2=L，反转 IN1=L/IN2=PWM；停转先 PWM=0 再两脚 L。', 11.3, INK, 402, 17, False, 'D-n1')
ty = wrapped(d, 36, ty + 2, 'PWM 支持 0–100kHz，lgpio 软件 PWM 默认 500Hz；逻辑高 3.3V（VIN 耐压 5.25V 但不要用 5V 驱 GPIO）。', 11.3, INK, 402, 17, False, 'D-n2')

# motor connector legend right
mx = 466
text(d, mx, 810, '电机 6-pin 线色（照片图例）', 13, INK, True, 'la', 'D-mtitle')
mrows = [
    ('红', RED, '电机电源 +（M2）', '接 AOUT1 / BOUT1'),
    ('白', WHITE, '电机电源 −（M1）', '接 AOUT2 / BOUT2'),
    ('蓝', BLUE, '编码器电源 +（3.3V）', '本阶段不接，绝缘'),
    ('黑', BLACK, '编码器电源 −（GND）', '本阶段不接，绝缘'),
    ('黄', YELLOW, '信号反馈（C1 / C2）', '本阶段不接，绝缘'),
    ('绿', GREEN, '信号反馈（C1 / C2）', '本阶段不接，绝缘'),
]
my = 842
for i, (clab, col, func, note) in enumerate(mrows):
    y = my + i * 29
    swatch(d, mx, y + 5, col, 22, 16)
    text(d, mx + 30, y + 13, clab, 11.5, INK, True, 'lm', 'D-mc%d' % i)
    text(d, mx + 56, y + 13, func, 11, INK, False, 'lm', 'D-mf%d' % i)
    text(d, mx + 246, y + 13, note, 10.5, GREY if '不接' in note else INK, False, 'lm', 'D-mn%d' % i)
my = my + len(mrows) * 29 + 8
my = wrapped(d, mx, my, '6-pin 座（按照片方向，Pin1→6）：Pin1 白(M−)、Pin2 黑(编码器−)、Pin3/4 黄/绿(C1/C2)、Pin5 蓝(3.3V)、Pin6 红(M+)。黄/绿具体 A/B 以实物/通断为准。', 10.8, INK, 382, 16, False, 'D-mn1')
my = wrapped(d, mx, my + 2, '红/白两根电机线接 AOUT/BOUT；蓝/黑/黄/绿编码器线接 Pi（2026-12-31 已接；当前接线见 docs/gpio_wiring.md），不要碰 VM 或电机输出。', 10.8, INK, 382, 16, False, 'D-mn2')

# ================= E: safety / first power ===================
text(d, 874, 776, 'E  上电前检查 / 首次点动 / 软件联锁', 17, INK, True, 'la', 'E-title')
ey = 812
notes = [
    '• 接线前断电：先接逻辑与地，再接电机与 VM；电池串开关/保险；车轮架空、手边可断电。',
    '• 上电前核对：VCC=3.3V（对 GND）、VM=5–17V、GND 共地；Pin2/4 的 5V 严禁接 VCC；电机红线→AOUT1/BOUT1，白线→AOUT2/BOUT2。',
    '• 编码器四线（蓝/黑/黄/绿）接 Pi 3.3V/GND 与 GPIO20/21/26/27（Pin38/40/37/13）；2026-12-31 22:03 已改线并复测正确：左绿 Pin36→Pin40、右黄 Pin35→Pin37，四路在 GPIO20/21/26/27（旧 Pin36/Pin35 空出）。',
    '• 默认 dry-run / enable_motors: false；真实输出三重联锁：YAML enable_motors: true + --backend lgpio + --enable（缺一退出 2）。',
    '• 先 dry-run：.venv/bin/python -m pi.tools.motor_probe --side left --duty 0.12 --seconds 2；架空车轮后真点动再追加 --backend lgpio --enable。',
    '• 首次只点一侧、低占空比、≤2 秒；手边急停；有异味/发烫/异响立即断电；正常后再试另一侧和 both。',
    '• 方向反：优先改 YAML left_invert/right_invert（或对调该电机红/白线），不要改逻辑线；停止/看门狗自动滑行。',
    '• 编码器只读软件 encoder_read 已实现并已通过通电联动（2027-01-01）；无速度闭环/里程计；真实电机/霍尔已完成首次上电诊断并改线复测四路正确（2026-12-31）；详见 docs/gpio_wiring.md。',
]
for s in notes:
    ey = wrapped(d, 880, ey, s, 11.8, INK, 858, 19, False, 'E-n') + 3

# ================= Footer ===================
d.line([(34, 1112), (W - 34, 1112)], fill=GREY, width=1)
text(d, 36, 1120, '2026-12-31 更新实测状态｜按 MD-AT8236 V1.0 实物丝印与用户电机 6-pin 线色图重绘；颜色仅作接线索引，可能因线束批次不同；务必以模块/电机丝印、通断与万用表为准。', 10.8, GREY, False, 'la', 'F1')
text(d, 36, 1142, '本图由 hardware/make_motor_wiring.py 生成；接线前先断电；模块无编码器接口，编码器线不接入 AT8236（接 Pi，详见 docs/gpio_wiring.md）。', 10.8, GREY, False, 'la', 'F2')

im.save(OUT, optimize=True)
print('saved', OUT, im.size)

# ---- layout checks ----
issues = []
for tag, bb in BOXES:
    x0, y0, x1, y1 = bb
    if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
        issues.append('OUT-OF-CANVAS %s %s' % (tag, bb))
for i in range(len(BOXES)):
    for j in range(i + 1, len(BOXES)):
        t1, b1 = BOXES[i]; t2, b2 = BOXES[j]
        if b1[0] < b2[2] - 1.5 and b2[0] < b1[2] - 1.5 and b1[1] < b2[3] - 1.5 and b2[1] < b1[3] - 1.5:
            issues.append('OVERLAP %r %r' % (t1, t2))
panels = {'A': (30, 100, 596, 760), 'B': (604, 100, 1156, 760), 'C': (1164, 100, 1774, 760), 'D': (30, 770, 862, 1334), 'E': (870, 770, 1774, 1334), 'F': (30, 1116, 1774, 1196)}
for tag, bb in BOXES:
    if tag in ('H1', 'H2'): continue
    x0, y0, x1, y1 = bb
    cx0 = (x0 + x1) / 2; cy0 = (y0 + y1) / 2
    pname = None
    for k, (px0, py0, px1, py1) in panels.items():
        if px0 <= cx0 <= px1 and py0 <= cy0 <= py1:
            pname = k; break
    if pname is None:
        issues.append('NO-PANEL %s %s' % (tag, bb)); continue
    px0, py0, px1, py1 = panels[pname]
    if x0 < px0 - 2 or y0 < py0 - 2 or x1 > px1 + 2 or y1 > py1 + 2:
        issues.append('OUT-OF-PANEL %s %s panel=%s' % (tag, bb, pname))
print('layout issues:', len(issues))
for s in issues:
    print(' ', s)
