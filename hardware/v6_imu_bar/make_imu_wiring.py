# -*- coding: utf-8 -*-
"""生成 ICM-45686 12 针模块 -> Raspberry Pi 5 GPIO 接线设计图。

输出 imu_pi5_wiring.png（与本 README 同目录）。这是接线/上电检查设计稿，
尚未接实物验证；物理引脚号按 Raspberry Pi 5 40-pin 标准排针。
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'imu_pi5_wiring.png')
W, H = 1800, 1250
PAPER = (250, 248, 242)
INK = (32, 32, 36)
GREY = (115, 115, 120)
LIGHT = (238, 235, 226)
RED = (200, 48, 42)
BLACK = (38, 38, 42)
BLUE = (38, 96, 200)
TEAL = (0, 140, 130)
PURPLE = (132, 62, 168)
ORANGE = (214, 126, 0)
DASHGREY = (120, 120, 126)
GOLD = (214, 176, 84)
GOLD_D = (125, 96, 34)
BOARD = (94, 44, 104)
BOARD_D = (58, 26, 66)
FONT_R = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_B = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
FONT_FALLBACKS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',)


def font(size, bold=False):
    for p in ((FONT_B if bold else FONT_R),) + FONT_FALLBACKS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def text(d, x, y, s, size=14, fill=INK, bold=False, anchor='la'):
    d.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)


def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1, radius=0):
    if radius:
        d.rounded_rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                            radius=radius, fill=fill, outline=outline, width=width)
    else:
        d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)],
                    fill=fill, outline=outline, width=width)


def line(d, pts, fill=INK, width=1):
    d.line(pts, fill=fill, width=width)


def dashed(d, p1, p2, fill=GREY, width=2, dash=7, gap=5):
    import math
    x1, y1 = p1
    x2, y2 = p2
    L = math.hypot(x2 - x1, y2 - y1)
    if L <= 0:
        return
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    t = 0.0
    while t < L:
        e = min(t + dash, L)
        line(d, [(x1 + ux * t, y1 + uy * t), (x1 + ux * e, y1 + uy * e)], fill, width)
        t += dash + gap


def wrapped(d, x, y, s, size=13, fill=INK, max_w=800, line_h=21, bold=False):
    f = font(size, bold)
    cur = ''
    for ch in s:
        if d.textlength(cur + ch, font=f) > max_w and cur:
            d.text((x, y), cur, font=f, fill=fill)
            y += line_h
            cur = ch
        else:
            cur += ch
    if cur:
        d.text((x, y), cur, font=f, fill=fill)
        y += line_h
    return y


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- 标题 ----------------
text(d, 36, 20, 'ICM-45686（12 针模块）→ Raspberry Pi 5 GPIO 接线设计（SPI0，3.3V，直接连接）', 27, INK, True)
text(d, 36, 62, '空面朝上 / 元件朝下 / 排针朝上（v6.1 托盘）；模块 3V3 只能接 3.3V；SPI mode 0；本图是设计稿，尚未接实物验证', 15, GREY)
line(d, [(36, 92), (W - 36, 92)], GREY, 1)

# ---------------- 左：模块俯视 ----------------
text(d, 36, 110, 'A 模块俯视（空面/丝印面朝上，排针朝上）', 19, INK, True)
TITLE_A_Y = 110
text(d, 36, 140, '内侧圆孔 2×6（Pitch 2.54 / 排距 10 mm）；外圈邮票孔不焊', 13, GREY)

scale = 25.0
cxm, cym = 292.0, 372.0
bw, bh = 15.14 * scale, 15.34 * scale
bx0, bx1 = cxm - bw / 2, cxm + bw / 2
by0, by1 = cym - bh / 2, cym + bh / 2
# 外圈邮票孔（灰，示意不焊）
row_ys = [cym + off * scale for off in (-6.35, -3.81, -1.27, 1.27, 3.81, 6.35)]
for yy in row_ys:
    for ex in (bx0, bx1):
        d.ellipse([ex - 13, yy - 13, ex + 13, yy + 13], fill=(196, 168, 100), outline=GREY, width=1)
# PCB
rect(d, bx0, by0, bx1, by1, BOARD, BOARD_D, 3, radius=6)
# 中央示意元件（背面，不可见）
text(d, cxm, cym - 4, '元件在背面', 12, (206, 170, 214), False, 'mm')
text(d, cxm, cym + 15, '（朝下）', 12, (206, 170, 214), False, 'mm')
# 内侧排针孔位
left_names = ['NC', 'INT2', 'INT1', 'SCX', 'SDX', 'CLK_CTL']
right_names = ['3V3', 'GND', 'SCL', 'SDA', 'CS', 'AD0']
left_colors = {'NC': GREY, 'INT2': GREY, 'INT1': DASHGREY, 'SCX': GREY, 'SDX': GREY, 'CLK_CTL': GREY}
right_colors = {'3V3': RED, 'GND': BLACK, 'SCL': BLUE, 'SDA': TEAL, 'CS': ORANGE, 'AD0': PURPLE}
for i, yy in enumerate(row_ys):
    # 左列
    lx = cxm - 5.0 * scale
    rx = cxm + 5.0 * scale
    for px in (lx, rx):
        d.ellipse([px - 13, yy - 13, px + 13, yy + 13], fill=GOLD, outline=GOLD_D, width=2)
        d.ellipse([px - 5, yy - 5, px + 5, yy + 5], fill=PAPER, outline=GOLD_D, width=1)
    ln, rn = left_names[i], right_names[i]
    lc, rc = left_colors[ln], right_colors[rn]
    text(d, lx + 20, yy, ln, 14, (255, 255, 255) if lc == GREY else lc, lc not in (GREY,), 'lm')
    text(d, rx - 20, yy, rn, 14, (255, 255, 255) if rc == GREY else rc, rc != GREY, 'rm')
# 模块说明
text(d, 40, 592, 'Pin1/方形焊盘与轴方向以实物丝印为准；上端为照片中 NC/3V3 一行', 12, RED, False, 'la')
ny = 616
for s in [
    '• 空面朝上、元件朝下、排针朝上；v6 托盘固定部分已旋转90°（两螺钉x=±9.75沿X∥相机基线；两排排针位于托盘 y=±5、沿X）；短针3.2mm穿板后伸出板底约2.0mm，落入Ø2.0深4.0定位盲孔（兼固定/防转）；长针6mm朝上。',
    '• 3V3 只能接 3.3V（Pi Pin1/17）；绝对不要接 5V（Pin2/4）。',
    '• 只焊内侧圆孔排针（2×6）；外圈邮票孔、NC/INT2/SCX/SDX/CLK_CTL 都悬空；',
    '  INT2 是 CLK_IN，不要拿来当普通中断；INT1 可选（见连接表）。',
]:
    ny = wrapped(d, 40, ny, s, 12, INK, 500, 20)

# ---------------- 中：连接表 ----------------
tx = 580
text(d, tx, 110, 'B 连接表（6 根必需 + 1 根可选）', 19, INK, True)
tx = 548
table_l, table_r = 540, 1042
cols = [tx, tx + 40, tx + 124, tx + 206, tx + 350]
headers = ['色', '网络', '模块丝印', 'Pi 物理 Pin', 'Pi GPIO / 功能']
hy = 150
rect(d, table_l, hy, table_r, hy + 32, (232, 228, 218), GREY, 1)
for x, h in zip(cols, headers):
    text(d, x + 4, hy + 6, h, 12, INK, True)
rows = [
    ('#c8302a', '3V3', '3V3', 'Pin 1（或 17）', '3.3V 电源（只能 3.3V）'),
    ('#26262a', 'GND', 'GND', 'Pin 6 或 9 等', 'GND（就近共地）'),
    ('#2660c8', 'SCLK', 'SCL', 'Pin 23', 'GPIO11 / SPI0 SCLK'),
    ('#008c82', 'MOSI', 'SDA', 'Pin 19', 'GPIO10 / SPI0 MOSI'),
    ('#843ea8', 'MISO', 'AD0', 'Pin 21', 'GPIO9 / SPI0 MISO'),
    ('#d67e00', 'CS', 'CS', 'Pin 24', 'GPIO8 / SPI0 CE0'),
    ('#78787e', 'INT1（可选）', 'INT1', 'Pin 22', 'GPIO25（FIFO 中断预留）'),
]
ry = hy + 36
for i, (col, net, mod, pin, gpio) in enumerate(rows):
    yy = ry + i * 40
    rect(d, table_l, yy, table_r, yy + 34, (247, 244, 236) if i % 2 == 0 else PAPER, (210, 206, 196), 1)
    d.ellipse([tx + 8, yy + 10, tx + 26, yy + 28], fill=col, outline=INK, width=1)
    text(d, cols[1] + 4, yy + 7, net, 12, INK, True)
    text(d, cols[2] + 4, yy + 7, mod, 12, INK)
    text(d, cols[3] + 4, yy + 7, pin, 11, INK)
    text(d, cols[4] + 4, yy + 8, gpio, 11, INK)
# 说明
ty = ry + len(rows) * 40 + 16
for s in [
    '• INT1 当前不接也能跑（轮询 FIFO）；要 FIFO 水位中断再接 Pin22/GPIO25。',
    '• 上表按模块空面丝印；板若旋转 180°，上下/左右对调，按丝印与 Pin1 重对。',
    '• GND 可用任一 GND：Pin 6/9/14/20/25/30/34/39；SPI0 用 Pin 19/21/23/24。',
    '• 只用 SPI0（/dev/spidev0.0）；SPI10 已被 nospi10 禁用。',
    '• 连接：用右排 1×6 母头杜邦线（或 6 根母对母单线）；不要用 2×6 一体母座（会碰小压板）；做应力释放，避免拉弯排针/压相机 FPC。',
]:
    ty = wrapped(d, tx, ty, s, 12, INK, 470, 20)

# ---------------- 右：Pi 5 40-pin 排针 ----------------
hx0 = 1090
text(d, hx0, 110, 'C Raspberry Pi 5 40-pin 排针（按物理 Pin 编号）', 19, INK, True)
text(d, hx0, 140, '左列奇数 1–39、右列偶数 2–40；Pin1 为方形焊盘，方向以实物/丝印为准', 12, GREY)
ox, ex = 1288, 1398
box_w, box_h, row_pitch = 42, 26, 31
y0 = 168
highlight_odd = {
    1: ('3V3', RED, 'Pin1 = 3V3'),
    9: ('GND', BLACK, 'GND'),
    17: ('3V3', RED, '备用 3V3'),
    19: ('MOSI', TEAL, 'GPIO10 / MOSI'),
    21: ('MISO', PURPLE, 'GPIO9 / MISO'),
    23: ('SCLK', BLUE, 'GPIO11 / SCLK'),
}
highlight_even = {
    6: ('GND', BLACK, 'GND'),
    22: ('INT1 可选', DASHGREY, 'GPIO25 / INT1'),
    24: ('CS', ORANGE, 'GPIO8 / CE0'),
}
for i in range(20):
    yy = y0 + i * row_pitch
    for which, px in (('odd', ox), ('even', ex)):
        num = 2 * i + (1 if which == 'odd' else 2)
        hl = highlight_odd.get(num) if which == 'odd' else highlight_even.get(num)
        if hl:
            net, col, lab = hl
            fill = tuple(min(255, int(c * 0.20 + 250 * 0.80)) for c in col) if col != BLACK else (222, 222, 224)
            rect(d, px, yy, px + box_w, yy + box_h, fill, col, 2, radius=4)
            text(d, px + box_w / 2, yy + box_h / 2, str(num), 11, col, True, 'mm')
            if which == 'odd':
                text(d, px - 8, yy + box_h / 2, lab, 11, col, True, 'rm')
            else:
                text(d, px + box_w + 8, yy + box_h / 2, lab, 11, col, True, 'lm')
        else:
            rect(d, px, yy, px + box_w, yy + box_h, (244, 242, 236), (196, 193, 186), 1, radius=4)
            text(d, px + box_w / 2, yy + box_h / 2, str(num), 10, GREY, False, 'mm')
# 右侧标签列与网络列可能重叠，把网络列移到更右
# （上面 net 文本放 hx0+6/142 会与左标签重叠；改为底部图例说明，不在此处堆叠）
# 遮盖/重画更简洁：用色块+编号即可，网络含义见连接表
# 加图例
ly = y0 + 20 * row_pitch + 16
text(d, hx0, ly, '高亮 = 接线相关 Pin；其余 Pin 悬空/不接。GND 可选任一 GND 引脚（6/9/14/20/25/30/34/39）。', 12, INK)
ly += 24
text(d, hx0, ly, '3V3：Pin1 或 Pin17（不要接 Pin2/4 的 5V）；SPI0：Pin19/21/23/24；INT1 可选 Pin22。', 12, INK)
ly += 24
text(d, hx0, ly, '颜色对应：红 3V3、黑 GND、蓝 SCLK、青 MOSI、紫 MISO、橙 CS、灰 INT1（可选）。', 12, INK)
ly += 24
text(d, hx0, ly, '接线前用万用表确认 Pin1=3.3V（对 Pin6/9 GND 约 3.3V）；不要凭排针位置猜。', 12, RED, True)

# ---------------- 底部说明 ----------------
line(d, [(36, 925), (W - 36, 925)], GREY, 1)
text(d, 36, 940, 'D 上电前检查 / SPI 启用 / 接线注意（设计稿，尚未上板验证）', 18, INK, True)
left_notes = [
    '• 连接方式：模块2×6排距10mm，不能直插Pi 40-pin；基本接线只需右排6针（3V3/GND/SCL/SDA/CS/AD0）用1×6母头杜邦线，INT1可选左排；不要用2×6一体母座（会碰小压板）。',
    '• 供电：模块只接 3.3V（Pi Pin1/17）；严禁接 Pin2/4 的 5V。先断电测通断/短路，再上电测 Pin1/Pin17 与 Pin6/9。',
    '• 线缆：建议 ≤10 cm；SCLK/MOSI 与 GND 并走/就近回流；杜邦线不要过长、松垮。线长或干扰大时先降到 2–4 MHz。',
    '• 去耦/串阻：模块 3V3–GND 就近加 100 nF（可并 10 µF）；若波形振铃/误码，SCLK/MOSI 串 22–33 Ω。',
    '• 不要热插拔；排母/杜邦线做应力释放；v6 托盘定位台顶 z=9.9（板底下方1.1）内 Ø2.0 深4.0 盲孔接收伸出板底的短针（伸入约0.9mm，孔底余3.1mm）并兼作定位；长针 6mm 朝上，不要压相机 FPC。',
    '• 只焊内侧圆孔 2×6（Pitch 2.54 / 排距 10 mm）；外圈邮票孔不焊；NC/INT2/SCX/SDX/CLK_CTL 悬空；模块空面朝上、元件朝下。',
    '• INT1 可选（Pin22/GPIO25），以后做 FIFO 水位中断；当前探针轮询 FIFO，不接也能跑。',
]
right_notes = [
    '• 启用 SPI0：备份 /boot/firmware/config.txt；把 #dtparam=spi=on 改成 dtparam=spi=on；dtoverlay=nospi10 只禁用 spi10，不影响 SPI0；重启后确认 /dev/spidev0.0，pip install spidev。',
    '• 首次探针：.venv/bin/python -m pi.tools.imu_probe --backend icm45686 --spi-bus 0 --spi-cs 0 --speed-hz 4000000 --seconds 2；确认 WHO_AM_I=0xE9 后再用 8 MHz，稳定后再试 24 MHz。',
    '• 时序测量：加 --stats --period-ms 5 --seconds 10（离线可用 --backend synthetic），看 loop_interval_ms / read_duration_ms / FIFO 计数；时序与 RT 内核方案见 docs/imu_timing.md。',
    '• 相机同步：Pi 相机服务 SensorTimestamp 用 CLOCK_BOOTTIME；IMU 默认时钟要对齐到同一时钟域（当前设计/待改），再标定偏移/漂移；不要用读 FIFO 时刻当曝光时刻。',
    '• 当前只是接线/时序设计稿 + 离线工具，硬件尚未连接；先验证 WHO_AM_I/FIFO/静态 1 g/轴方向，再谈 VIO。',
]
yy = 982
for s in left_notes:
    yy = wrapped(d, 42, yy, s, 12, INK, 820, 20)
yy = 982
for s in right_notes:
    yy = wrapped(d, 920, yy, s, 12, INK, 830, 20)

text(d, 36, H - 26, '设计稿 2026-12-24；ICM-45686 12 针模块（内侧圆孔/SPI0）；物理引脚按 Pi 5 40-pin 标准排针；实物丝印/万用表为准', 11, GREY)
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
