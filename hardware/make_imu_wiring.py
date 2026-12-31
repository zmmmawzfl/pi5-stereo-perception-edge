#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ICM-45686（12 针模块）→ Raspberry Pi 5 接线图（2026-12-31 更新）。

输出：docs/images/imu_wiring.png。配套总图 docs/images/gpio_all_wiring.png。
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'docs', 'images', 'imu_wiring.png')
W, H = 1800, 1130

PAPER = (250, 248, 242)
INK = (32, 32, 36)
GREY = (110, 110, 116)
LINE = (190, 190, 196)
RED = (200, 48, 42)
DARKRED = (150, 30, 30)
BLACK = (38, 38, 42)
BLUE = (34, 104, 176)
ORANGE = (200, 104, 24)
PURPLE = (126, 72, 160)
TEAL = (0, 128, 128)
TEAL_D = (0, 100, 104)
GOLD = (214, 176, 0)
GOLD_D = (146, 108, 0)
BOARD = (94, 44, 104)
BOARD_D = (58, 26, 66)
L_RED = (252, 232, 232)
L_BLACK = (228, 228, 232)
L_BLUE = (228, 240, 252)
L_ORANGE = (254, 238, 222)
L_PURPLE = (242, 234, 250)
L_TEAL = (228, 246, 244)
L_GREY = (236, 236, 240)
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


def fit_text(d, x, y, s, size, fill=INK, bold=False, max_w=300, panel=None, tag=None):
    size = float(size)
    while True:
        f = font(size, bold)
        bb = d.textbbox((x, y), s, font=f)
        if bb[2] - bb[0] <= max_w or size <= 7.4:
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


def panel(d, box, title, sub=None, sub_size=10.2):
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0, y0, x1, y1], radius=10,
                        fill=(253, 252, 249), outline=(206, 206, 211), width=1)
    text(d, x0 + 18, y0 + 12, title, 16, INK, True, 'la', box, title[:30])
    if sub:
        text(d, x0 + 18, y0 + 40, sub, sub_size, GREY, False, 'la', box, title[:20] + '-sub')


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- Header ----------------
text(d, 34, 14, 'ICM-45686（12 针模块）→ Raspberry Pi 5 接线图（SPI0，已实物验证）', 25, INK, True, 'la', None, 'H1')
text(d, 34, 54, '2026-12-31 更新｜2026-12-25 已上板验证：WHO_AM_I=0xE9、SPI0 / FIFO 正常；IMU 用 5 根 GPIO（Pin23/19/21/24/22）+ 3.3V/GND；模块只接 3.3V，严禁 5V。', 11.0, GREY, False, 'la', None, 'H2')
d.line([(34, 88), (W - 34, 88)], fill=GREY, width=1)

# ================= Panel A: module view =================
A = (30, 102, 632, 760)
panel(d, A, 'A  ICM-45686 12 针模块（空面/丝印面朝上）',
      '内侧圆孔 2×6（Pitch 2.54 mm、排距 10 mm）；空面朝上、元件朝下、排针朝上；外圈邮票孔不焊。', 10.0)

cxm, cym = 331.0, 392.0
scale = 21.0
bw, bh = 15.14 * scale, 15.34 * scale
bx0, bx1 = cxm - bw / 2, cxm + bw / 2
by0, by1 = cym - bh / 2, cym + bh / 2
row_ys = [cym + off * scale for off in (-6.35, -3.81, -1.27, 1.27, 3.81, 6.35)]
# outer castellation (not soldered)
for yy in row_ys:
    for ex in (bx0, bx1):
        d.ellipse([ex - 11, yy - 11, ex + 11, yy + 11], fill=(196, 168, 100), outline=GREY, width=1)
# PCB
rect(d, bx0, by0, bx1, by1, BOARD, BOARD_D, 3, radius=6)
text(d, cxm, cym - 18, '元件在背面', 12, (222, 196, 230), True, 'mm', A, 'A-board1')
text(d, cxm, cym + 2, '（朝下）', 12, (222, 196, 230), False, 'mm', A, 'A-board2')
text(d, cxm, cym + 26, 'PCB 15.14 × 15.34 mm', 9.2, (222, 196, 230), False, 'mm', A, 'A-board3')

left_names = ['NC', 'INT2', 'INT1', 'SCX', 'SDX', 'CLK_CTL']
right_names = ['3V3', 'GND', 'SCL', 'SDA', 'CS', 'AD0']
right_cols = {'3V3': RED, 'GND': BLACK, 'SCL': BLUE, 'SDA': TEAL, 'CS': ORANGE, 'AD0': PURPLE}
left_cols = {'NC': GREY, 'INT2': GREY, 'INT1': TEAL_D, 'SCX': GREY, 'SDX': GREY, 'CLK_CTL': GREY}
light_left = {'NC': (214, 214, 220), 'INT2': (214, 214, 220), 'INT1': (140, 232, 224), 'SCX': (214, 214, 220), 'SDX': (214, 214, 220), 'CLK_CTL': (214, 214, 220)}
light_right = {'3V3': (255, 170, 170), 'GND': (214, 214, 220), 'SCL': (150, 198, 255), 'SDA': (130, 230, 222), 'CS': (255, 192, 132), 'AD0': (220, 174, 255)}
lx = cxm - 5.0 * scale
rx = cxm + 5.0 * scale
for i, yy in enumerate(row_ys):
    for px in (lx, rx):
        d.ellipse([px - 11, yy - 11, px + 11, yy + 11], fill=GOLD, outline=GOLD_D, width=2)
        d.ellipse([px - 4, yy - 4, px + 4, yy + 4], fill=PAPER, outline=GOLD_D, width=1)
    ln, rn = left_names[i], right_names[i]
    text(d, lx + 17, yy, ln, 11.2, light_left[ln], ln == 'INT1', 'lm', A, 'A-l-' + ln)
    text(d, rx - 17, yy, rn, 11.2, light_right[rn], True, 'rm', A, 'A-r-' + rn)
    if ln == 'INT1':
        d.ellipse([lx - 11, yy - 11, lx + 11, yy + 11], outline=(140, 232, 224), width=3)

# callout brackets
text(d, 48, 176, '左排 6 针：仅 INT1（可选）接出', 10.2, TEAL_D, True, 'la', A, 'A-leftnote')
text(d, 452, 176, '右排 6 针：全部接 Pi（1×6 母头）', 10.2, BLUE, True, 'la', A, 'A-rightnote')
text(d, 48, 204, 'NC / INT2 / SCX / SDX / CLK_CTL 悬空', 9.4, GREY, False, 'la', A, 'A-leftnote2')

NB = (46, 606, 616, 748)
d.rounded_rectangle([NB[0], NB[1], NB[2], NB[3]], radius=8, fill=L_NOTE, outline=LINE, width=1)
ny = NB[1] + 10
for s, col in (
    ('• 只焊内侧圆孔 2×6 排针；外圈邮票孔、NC / INT2 / SCX / SDX / CLK_CTL 悬空。', INK),
    ('• INT2=CLK_IN，不能当普通中断；INT1 可选（已接 Pin22/GPIO25），当前驱动轮询 FIFO、不依赖中断。', INK),
    ('• 3V3 只能接 3.3V（Pin1 或 17）；严禁接 Pin2/4 的 5V（可能损坏芯片）。', DARKRED),
    ('• 不要用 2×6 一体母座（会碰压板）；右排用 1×6 母头杜邦线 + INT1 单线，线长 ≤10 cm。', INK),
):
    ny = wrapped(d, NB[0] + 12, ny, s, 9.3, col, NB[2] - NB[0] - 24, 17, False, NB, 'A-note')

# ================= Panel B: connection table =================
B = (652, 102, 1168, 760)
panel(d, B, 'B  连接表（6 根必需 + INT1 可选）', '按模块空面丝印；网络/线色见第一列。', 10.0)
COL = [684, 760, 850, 976, 1070]
CW = [76, 90, 126, 94, 78]
HEAD = ['网络 / 线色', '丝印', 'Pi 物理 Pin', 'GPIO / 功能', '说明']
TY = 174
for x, w, htxt in zip(COL, CW, HEAD):
    hb = (x, TY, x + w, TY + 28)
    rect(d, x, TY, x + w, TY + 28, (232, 228, 218), GREY, 1)
    fit_text(d, x + 4, TY + 7, htxt, 9.8, INK, True, w - 8, hb, 'B-h')

ROWS = [
    ('3V3 / 红', '3V3', '1 或 17', '3.3V 电源', '只能 3.3V', RED, L_RED),
    ('GND / 黑', 'GND', '6/9/14/20/25/30/34/39', 'GND', '就近共地', BLACK, L_BLACK),
    ('SCLK / 蓝', 'SCL', '23', 'GPIO11', 'SPI0 SCLK', BLUE, L_BLUE),
    ('MOSI / 青', 'SDA', '19', 'GPIO10', 'SPI0 MOSI', TEAL, L_TEAL),
    ('MISO / 紫', 'AD0', '21', 'GPIO9', 'SPI0 MISO', PURPLE, L_PURPLE),
    ('CS / 橙', 'CS', '24', 'GPIO8', 'CE0 片选', ORANGE, L_ORANGE),
    ('INT1 / 灰', 'INT1', '22', 'GPIO25', '可选；已接', GREY, L_GREY),
]
ry = TY + 28
RH = 42
for i, (net, silk, pin, gpio, note, col, fill) in enumerate(ROWS):
    row_box = (660, ry, 1158, ry + RH)
    rect(d, 660, ry, 1158, ry + RH, (250, 249, 245) if i % 2 == 0 else PAPER, (214, 210, 201), 1)
    rect(d, 666, ry + 11, 678, ry + 31, col, INK, 1, radius=3)
    vals = [net, silk, pin, gpio, note]
    for j, (x, w, val) in enumerate(zip(COL, CW, vals)):
        cbox = (x, ry, x + w, ry + RH)
        fit_text(d, x + 4, ry + 13, val, 9.8, INK, j == 0, w - 8, cbox, 'B-r%d-c%d' % (i, j))
    ry += RH

vy = ry + 16
for s, col in (
    ('• 2026-12-25 已上电实测：WHO_AM_I=0xE9；4/8/24 MHz 可读；8 MHz FIFO 连续 10 s 零错误；硬件时间戳已启用。', INK),
    ('• SPI0 已启用：/boot/firmware/config.txt 的 dtparam=spi=on；设备 /dev/spidev0.0；SPI10 用 nospi10 禁用。', INK),
    ('• 当前驱动轮询 FIFO（不依赖 INT1）；IMU 默认 imu.enabled=false；独立发布工具 pi.tools.imu_stream → ZMQ :5561（默认 200 Hz）→ Host imu_node → /imu/data。', INK),
    ('• 尚未做：轴映射/零偏/温漂、相机-IMU 时间对齐、VIO/导航。', DARKRED),
):
    vy = wrapped(d, 666, vy, s, 9.5, col, 482, 17, False, B, 'B-note')

# ================= Panel C: Pi 5 header =================
C = (1188, 102, 1770, 760)
panel(d, C, 'C  Pi 5 40-pin（高亮 IMU 用到的脚）', '左列奇数 / 右列偶数；物理 Pin 编号。高亮颜色=功能；灰色=未接/其它用途。', 10.0)

IMU_SIG = {19, 21, 22, 23, 24}
V33 = {1, 17}
GND = {6, 9, 14, 20, 25, 30, 34, 39}
PIN_FUNC = {}
for p in range(1, 41):
    if p in IMU_SIG:
        PIN_FUNC[p] = 'imu'
    elif p in V33:
        PIN_FUNC[p] = 'v33'
    elif p in GND:
        PIN_FUNC[p] = 'gnd'
    else:
        PIN_FUNC[p] = 'unused'
STD = {
    1: '3V3', 2: '5V', 3: 'GPIO2', 4: '5V', 5: 'GPIO3', 6: 'GND', 7: 'GPIO4', 8: 'GPIO14',
    9: 'GND', 10: 'GPIO15', 11: 'GPIO17', 12: 'GPIO18', 13: 'GPIO27', 14: 'GND', 15: 'GPIO22',
    16: 'GPIO23', 17: '3V3', 18: 'GPIO24', 19: 'GPIO10', 20: 'GND', 21: 'GPIO9', 22: 'GPIO25',
    23: 'GPIO11', 24: 'GPIO8', 25: 'GND', 26: 'GPIO7', 27: 'GPIO0', 28: 'GPIO1', 29: 'GPIO5',
    30: 'GND', 31: 'GPIO6', 32: 'GPIO12', 33: 'GPIO13', 34: 'GND', 35: 'GPIO19', 36: 'GPIO16',
    37: 'GPIO26', 38: 'GPIO20', 39: 'GND', 40: 'GPIO21',
}
STYLEC = {
    'imu': (L_TEAL, TEAL, TEAL_D),
    'v33': (L_BLUE, BLUE, INK),
    'gnd': (L_BLACK, GREY, INK),
    'unused': ((252, 251, 247), (214, 211, 203), GREY),
}
PX_L, PX_R, PW, PH, PP = 1200, 1478, 264, 21, 23
Y0C = 176
for i in range(20):
    for pin, xx in ((2 * i + 1, PX_L), (2 * i + 2, PX_R)):
        sig = STD[pin]
        cat = PIN_FUNC[pin]
        fill, edge, tc = STYLEC[cat]
        yy = Y0C + i * PP
        box = (xx, yy, xx + PW, yy + PH)
        rect(d, xx, yy, xx + PW, yy + PH, fill, edge, 1, radius=4)
        fit_text(d, xx + 6, yy + 3, 'Pin%d · %s' % (pin, sig), 9.4, tc, cat != 'unused', PW - 12, box, 'C-p%d' % pin)

ly = Y0C + 20 * PP + 10
for txt, cat in (('青=IMU 信号（SPI0 + INT1）', 'imu'), ('蓝=3.3V', 'v33'), ('灰底=GND', 'gnd'), ('浅色=未接/其它', 'unused')):
    fill, edge, tc = STYLEC[cat]
    rect(d, 1200, ly, 1222, ly + 14, fill, edge, 1, radius=2)
    text(d, 1228, ly - 2, txt, 9.4, tc, False, 'la', C, 'C-leg')
    ly += 18

# ================= Panel D: no conflict / notes =================
D = (30, 780, 1770, 1090)
panel(d, D, 'D  GPIO 分配无冲突核对 / 已验证状态 / 接线注意', 'IMU 与电机、编码器三组 GPIO 互不重叠；本图只列与 IMU 相关接线。', 10.2)
col_x = [48, 614, 1180]
col_w = [540, 540, 550]

# Column 1: GPIO groups
y = 850
text(d, col_x[0] + 8, y, 'GPIO 分配（三组互不重叠）', 12.2, INK, True, 'la', D, 'D-col1-t')
y += 26
for s, col in (
    ('IMU：GPIO8 / 9 / 10 / 11 / 25（Pin24 / 21 / 19 / 23 / 22）', TEAL_D),
    ('电机逻辑：GPIO17 / 18 / 22 / 23（Pin11 / 12 / 15 / 16）', PURPLE),
    ('编码器目标：GPIO20 / 21 / 26 / 27（Pin38 / 40 / 37 / 13）', GOLD),
    ('3V3 共用：Pin1 / 17；GND 共用：Pin6/9/14/20/25/30/34/39；5V Pin2/4 未用', BLUE),
    ('保留/未接：GPIO0/1 HAT ID（Pin27/28）；GPIO12/13 pwm-2chan（Pin32/33）', GREY),
):
    y = wrapped(d, col_x[0] + 8, y, '• ' + s, 10.0, col, col_w[0] - 20, 19, False, D, 'D-col1')

# Column 2: verified / current state
y = 850
text(d, col_x[1] + 8, y, '已验证 / 当前状态', 12.2, INK, True, 'la', D, 'D-col2-t')
y += 26
for s, col in (
    ('2026-12-25 上电验证：WHO_AM_I=0xE9；SPI0 正常；4/8/24 MHz 可读；8 MHz FIFO 连续 10 s 零错误；硬件时间戳已启用。', INK),
    ('当前驱动轮询 FIFO；INT1 虽已接 Pin22/GPIO25，但未启用中断；imu.enabled=false 默认不启动。', INK),
    ('独立发布工具 pi.tools.imu_stream（ZMQ :5561，默认 200 Hz）→ Host pc.ros2.imu_node → ROS /imu/data；未接入 pi.service 主采集线程。', INK),
    ('尚未完成：轴映射/零偏/温漂、相机-IMU 时间对齐与标定、VIO/导航。', DARKRED),
):
    y = wrapped(d, col_x[1] + 8, y, '• ' + s, 10.0, col, col_w[1] - 20, 19, False, D, 'D-col2')

# Column 3: wiring cautions
y = 850
text(d, col_x[2] + 8, y, '接线 / 上电注意', 12.2, INK, True, 'la', D, 'D-col3-t')
y += 26
for s, col in (
    ('只接 3.3V（Pin1/17）；严禁接 5V（Pin2/4）；接线前用万用表确认电压。', DARKRED),
    ('右排 1×6 母头杜邦线 + INT1 单线；不要用 2×6 一体母座（会碰压板）；断电接线，勿热插拔。', INK),
    ('线长 ≤10 cm；SCLK/MOSI 与 GND 并走/就近回流；3V3–GND 就近加 100 nF（可并 10 µF）；波形振铃时 SCLK/MOSI 串 22–33 Ω。', INK),
    ('不要接 NC / INT2 / SCX / SDX / CLK_CTL；INT2 是 CLK_IN。', INK),
    ('总图与电机/编码器接线见 docs/images/gpio_all_wiring.png、docs/gpio_wiring.md。', INK),
):
    y = wrapped(d, col_x[2] + 8, y, '• ' + s, 10.0, col, col_w[2] - 20, 19, False, D, 'D-col3')

# Footer
text(d, 34, 1102, '2026-12-31｜hardware/make_imu_wiring.py 生成｜配套：docs/images/gpio_all_wiring.png、docs/gpio_wiring.md、docs/imu.md｜引脚/丝印以实物与万用表为准。', 9.6, GREY, False, 'la', None, 'F1')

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
