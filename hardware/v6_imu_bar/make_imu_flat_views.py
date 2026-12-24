# -*- coding: utf-8 -*-
"""生成 v6 平放 IMU 托盘（空面朝上 + 两排排针间小压板 + 底部螺钉）尺寸示意图。

几何对应 camera_mount.scad（fpc_down=1, imu_mount=1）与
stl/camera_mount_b80_fpc_down_imu.stl + stl/imu_bar_plate.stl。
输出 ../docs/images/camera_mount_80_imu_flat_dims.png
"""
import os, math
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_imu_flat_dims.png')
W, H = 1800, 1800
PAPER = (250, 248, 242)
INK = (34, 34, 38)
DIM = (38, 78, 160)
RED = (188, 40, 40)
GREEN = (56, 130, 88)
GREEN_D = (30, 86, 56)
GREY = (120, 120, 124)
TAN = (214, 180, 92)
TAN_D = (105, 84, 38)
BLUE_FILL = (112, 160, 224)
BLUE_EDGE = (38, 78, 160)
PLASTIC = (176, 176, 180)
STEEL = (92, 96, 104)
DARK = (58, 60, 66)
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


def text(d, x, y, s, size=16, fill=INK, bold=False, anchor='la'):
    d.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)


def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1):
    d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=fill, outline=outline, width=width)


def line(d, p1, p2, fill=INK, width=1):
    d.line([p1[0], p1[1], p2[0], p2[1]], fill=fill, width=width)


def dashed(d, p1, p2, fill=GREY, width=1, dash=7, gap=5):
    x1, y1 = p1
    x2, y2 = p2
    L = math.hypot(x2 - x1, y2 - y1)
    if L <= 0:
        return
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    t = 0.0
    while t < L:
        e = min(t + dash, L)
        line(d, (x1 + ux * t, y1 + uy * t), (x1 + ux * e, y1 + uy * e), fill, width)
        t += dash + gap


def arrow(d, p1, p2, fill=DIM, width=2, head=8):
    line(d, p1, p2, fill, width)
    x1, y1 = p1
    x2, y2 = p2
    ang = math.atan2(y2 - y1, x2 - x1)
    for a in (ang + math.radians(150), ang - math.radians(150)):
        q = (x2 + head * math.cos(a), y2 + head * math.sin(a))
        line(d, p2, q, fill, width)


def dim_h(d, x1, x2, y, label, size=14, color=DIM, tick=5, above=True):
    line(d, (x1, y - tick), (x1, y + tick), color, 1)
    line(d, (x2, y - tick), (x2, y + tick), color, 1)
    arrow(d, (x1, y), (x2, y), color, 2, 6)
    arrow(d, (x2, y), (x1, y), color, 2, 6)
    if label:
        text(d, (x1 + x2) / 2, y - 5 if above else y + 5, label, size, color,
             False, 'mb' if above else 'mt')


def dim_v(d, y1, y2, x, label, size=14, color=DIM, tick=5, side='right'):
    line(d, (x - tick, y1), (x + tick, y1), color, 1)
    line(d, (x - tick, y2), (x + tick, y2), color, 1)
    arrow(d, (x, y1), (x, y2), color, 2, 6)
    arrow(d, (x, y2), (x, y1), color, 2, 6)
    if label:
        if side == 'right':
            text(d, x + 7, (y1 + y2) / 2, label, size, color, False, 'lm')
        else:
            text(d, x - 7, (y1 + y2) / 2, label, size, color, False, 'rm')


def marker(d, x, y, n, color=RED):
    d.ellipse([x - 11, y - 11, x + 11, y + 11], fill=color, outline=PAPER, width=2)
    text(d, x, y, str(n), 13, (255, 255, 255), True, 'mm')


def wrapped(d, x, y, s, size=13, fill=INK, max_w=830, line_h=21, bold=False):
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


def overlay_poly(points, fill_rgba, outline=None, width=1):
    global im, d
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.polygon(points, fill=fill_rgba, outline=outline)
    im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
    d = ImageDraw.Draw(im)


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- 标题 ----------------
text(d, 36, 22, 'v6 平放 IMU 托盘（空面朝上 + 排针朝上 + 两排针间小压板）', 30, INK, True)
text(d, 36, 66, 'ICM-45686 模块 15.14×15.34 mm；元件朝下、空面朝上；排针焊在空面朝上；小压板 6.4×25×3.0 单独打印，两端 M2 螺母槽，螺丝由底部装入', 16, DIM)
line(d, (36, 96), (W - 36, 96), GREY, 1)

# 公共尺寸
cy = -17.9
screw_y = 9.35
bar_half = 12.5
bar_w = 6.4
bar_t = 3.0
z0, z1 = 11.0, 12.2
bar_z1 = 15.2
head_cb = 5.0
head_d = 4.0
screw_d = 2.2
rail_x = 6.57
wall_y_in = 7.77

# ================= Panel A: 侧剖（x=0 穿过小压板和前后螺钉） =================
text(d, 44, 106, 'A 侧剖示意（沿 X 看，单位 mm；取 x=0 穿过小压板与前后螺钉）', 20, INK, True)
SA = 10.1
OXA, OYA = 150.0, 790.0

def ax(y):
    return OXA + (y + 30) * SA

def az(z):
    return OYA - z * SA

# 底板（实心，无贯穿排针槽）
rect(d, ax(-30), az(8), ax(8), az(0), TAN, TAN_D, 2)
text(d, ax(-29), az(1.2), '底板实心（无排针槽）', 12, TAN_D)
# 相机立板 + PCB + 镜头
rect(d, ax(-6), az(48), ax(0), az(6), TAN, TAN_D, 2)
rect(d, ax(0), az(42), ax(1.4), az(18), GREEN, GREEN_D, 2)
cxL, cyL = ax(-2.8), az(30)
d.ellipse([cxL - 21, cyL - 21, cxL + 21, cyL + 21], fill=PAPER, outline=TAN_D, width=2)
d.ellipse([cxL - 8, cyL - 8, cxL + 8, cyL + 8], fill=GREEN, outline=GREEN_D, width=1)
line(d, (ax(-6), az(30)), (ax(22), az(30)), RED, 1)
dashed(d, (ax(-6), az(26)), (ax(16), az(26)), GREY, 1, 6, 4)
# 排线斜槽（前口 y=0 z=14.5..18，后口 y=-6 z=12..15.5）
slot = [(ax(-6), az(12)), (ax(0), az(14.5)), (ax(0), az(18)), (ax(-6), az(15.5))]
d.polygon(slot, fill=PAPER, outline=DIM, width=2)
cable = [(ax(1.4), az(19)), (ax(0), az(17.2)), (ax(-3), az(15.0)), (ax(-6), az(13.8)),
         (ax(-10), az(10.6)), (ax(-28.5), az(9.4))]
d.line(cable, fill=INK, width=3, joint='curve')

# 托盘：立壁、支撑条、前后凸台
for yb, yt in ((-30, -9.28), (-27.22, -29)):  # 前后立壁（只画示意中的前后壁）
    pass
# 前/后立壁
rect(d, ax(cy + wall_y_in), az(z1), ax(cy + 8.97), az(8), TAN, TAN_D, 2)
rect(d, ax(cy - 8.97), az(z1), ax(cy - wall_y_in), az(8), TAN, TAN_D, 2)
# 支撑条（左右在 x=±6.57..8.87，本剖面 x=0 不切到；画虚线表示）
dashed(d, (ax(cy - 7.67), az(8)), (ax(cy + 7.67), az(8)), GREY, 1, 4, 4)
# PCB 平放：z 11..12.2（板厚 1.2），元件朝下（含元件总厚≤2.0）
rect(d, ax(cy - 7.67), az(z1), ax(cy + 7.67), az(z0), GREEN, GREEN_D, 2)
# 元件朝下（示意小方块）
for yc, w in ((-2.2, 2.8), (1.0, 2.2), (4.2, 1.8)):
    rect(d, ax(cy + yc - w / 2), az(z0), ax(cy + yc + w / 2), az(z0 - 0.9), DARK, INK, 1)
text(d, ax(cy - 1), az(9.2), '元件朝下', 11, DARK, False, 'ma')
# 小压板（单独打印，蓝色）放在两排排针之间
rect(d, ax(cy - bar_half), az(bar_z1), ax(cy + bar_half), az(z1), BLUE_FILL, BLUE_EDGE, 2)
# 小压板两端：螺钉孔 + 顶部六角螺母槽 + 螺母
for sy in (-1, 1):
    yy = cy + sy * screw_y
    # 螺母槽/螺母（顶面往下 1.9）
    rect(d, ax(yy - 2.45), az(bar_z1), ax(yy + 2.45), az(bar_z1 - 2.0), PAPER, BLUE_EDGE, 1)
    rect(d, ax(yy - 1.7), az(bar_z1 - 0.2), ax(yy + 1.7), az(bar_z1 - 1.7), STEEL, INK, 1)
    # 螺杆（M2x10，从底部沉孔 z=5 到 z=15）
    rect(d, ax(yy - 0.45), az(15.0), ax(yy + 0.45), az(head_cb), STEEL, INK, 1)
    # 底部沉孔与螺钉头
    rect(d, ax(yy - head_d / 2), az(head_cb), ax(yy + head_d / 2), az(0), PAPER, TAN_D, 1)
    rect(d, ax(yy - 1.8), az(head_cb), ax(yy + 1.8), az(head_cb - 1.7), STEEL, INK, 1)
    # 前后凸台
    rect(d, ax(yy - 2.35), az(z1), ax(yy + 2.35), az(8), TAN, TAN_D, 2)

# 相机/槽标注
text(d, 500, 292, '立板高 42，顶 z=48', 14, TAN_D)
line(d, (ax(-3), az(46)), (496, 300), TAN_D, 1)
text(d, 500, 360, '排线斜槽：前口 z=14.5–18.0', 14, DIM)
line(d, (ax(-1), az(16.2)), (496, 368), DIM, 1)
text(d, 500, 388, '后口 z=12.0–15.5（整体 +4）', 14, DIM)
line(d, (ax(-5.5), az(13.8)), (496, 396), DIM, 1)
# 尺寸线
dim_v(d, az(48), az(0), 865, '总高 48\n(原 44, +4)', 13, DIM, 5, 'right')
dim_v(d, az(30), az(0), 745, '镜头中心 z=30\n(原 26)', 13, RED, 5, 'right')
# IMU 标注块
labels = [
    ('PCB 空面朝上、元件朝下', GREEN_D, (ax(cy - 4), az(z0))),
    ('两侧 6+6 长排针焊在空面，针朝上（在 x=±5）', GREY, (ax(cy - 7), az(14.5))),
    ('小压板放在两排排针之间，压住板中央', BLUE_EDGE, (ax(cy), az(15.2))),
    ('压板两端 M2 六角螺母槽：对边 4.3 / 对角 4.97，深 2.0', DIM, (ax(cy - screw_y), az(bar_z1 - 0.5))),
    ('2×M2×10（头≤Ø4.0）由底板底部沉孔深5.0拧入', DIM, (ax(cy + screw_y), az(1.5))),
    ('板下净空 3.0，给元件/焊点；支撑条只托左右板边', TAN_D, (ax(cy + 5), az(9.0))),
]
lab_y = 448
for s, col, pt in labels:
    text(d, 56, lab_y, s, 13, col)
    line(d, (56 + d.textlength(s, font=font(13)) + 6, lab_y + 9), pt, col, 1)
    lab_y += 24
# 底部尺寸
dim_h(d, ax(-30), ax(8), 835, '底板深 38', 14, DIM, 4, True)
dim_h(d, ax(-30), ax(cy), 868, '12.1（托盘中心 y=-17.9）', 14, DIM, 4, True)
dim_h(d, ax(cy - screw_y), ax(cy + screw_y), 900, '螺钉中心距 18.7（y=±9.35）', 14, DIM, 4, True)

# ================= Panel B: 俯视 =================
text(d, 960, 106, 'B IMU 托盘 + 小压板俯视（空面朝上；尺寸 mm）', 20, INK, True)
SB = 10.5
cxB, cyB = 1325.0, 440.0

def bx(X):
    return cxB + X * SB

def by(Y):
    return cyB - Y * SB

text(d, 960, 146, '小压板（蓝色半透明）放在两排排针之间，压住板中央空面；两端 M2 螺母槽对准前后凸台螺钉孔', 13, DIM)
# 托盘立壁外框、凸台
rect(d, bx(-8.87), by(8.97), bx(8.87), by(-8.97), TAN, TAN_D, 2)
for sy in (-1, 1):
    rect(d, bx(-2.5), by(sy * 10.95), bx(2.5), by(sy * 7.77), TAN, TAN_D, 2)
# 内腔
rect(d, bx(-7.67), by(7.77), bx(7.67), by(-7.77), PAPER, TAN_D, 1)
# 支撑条与板边
rect(d, bx(-7.57), by(7.67), bx(7.57), by(-7.67), GREEN, GREEN_D, 2)
for sx in (-1, 1):
    x0, x1 = (sx * 6.57, sx * 8.87) if sx == 1 else (sx * 8.87, sx * 6.57)
    # 支撑条在板下，画虚线
    rect(d, bx(min(x0, x1)), by(7.67), bx(max(x0, x1)), by(-7.67), None, TAN_D, 1)
# 排针焊盘/塑胶（朝上）
for sx in (-1, 1):
    x = bx(sx * 5)
    rect(d, x - 1.27 * SB, by(7.62), x + 1.27 * SB, by(-7.62), PLASTIC, GREY, 1)
    for i in range(6):
        yy = -6.35 + i * 2.54
        px, py = x, by(yy)
        if sx == -1 and i == 0:
            rect(d, px - 8, py - 8, px + 8, py + 8, INK)
            line(d, (px, py), (px - 36, py + 30), RED, 1)
            text(d, px - 40, py + 42, 'Pin1', 12, RED, True, 'mb')
        else:
            d.ellipse([px - 7, py - 7, px + 7, py + 7], fill=INK)
        d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=PAPER)
# 小压板半透明覆盖 + 轮廓 + 螺母槽
ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
od = ImageDraw.Draw(ov)
od.rectangle([bx(-bar_w / 2), by(bar_half), bx(bar_w / 2), by(-bar_half)], fill=(70, 120, 200, 72))
im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
d = ImageDraw.Draw(im)
rect(d, bx(-bar_w / 2), by(bar_half), bx(bar_w / 2), by(-bar_half), None, BLUE_EDGE, 2)
for sy in (-1, 1):
    px, py = bx(0), by(sy * screw_y)
    # 六角螺母槽（示意）
    hexpts = [(px + 2.483 * SB * math.cos(math.radians(60 * k)),
               py - 2.483 * SB * math.sin(math.radians(60 * k))) for k in range(6)]
    d.polygon(hexpts, fill=PAPER, outline=BLUE_EDGE)
    d.ellipse([px - 1.1 * SB, py - 1.1 * SB, px + 1.1 * SB, py + 1.1 * SB], fill=None, outline=BLUE_EDGE, width=2)
    d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=BLUE_EDGE)
# 俯视尺寸
dim_h(d, bx(-7.57), bx(7.57), 300, '模块宽 15.14', 14, GREEN_D, 4, True)
dim_h(d, bx(-8.87), bx(8.87), 272, '托盘外宽 17.74', 14, TAN_D, 4, True)
dim_h(d, bx(-bar_w / 2), bx(bar_w / 2), 244, '压板宽 6.4', 14, BLUE_EDGE, 4, True)
dim_h(d, bx(-5), bx(5), by(-bar_half) + 30, '排针排距 10.0', 14, RED, 4, False)
dim_v(d, by(7.67), by(-7.67), bx(-8.87) - 40, '模块高 15.34', 14, GREEN_D, 4, 'left')
dim_v(d, by(bar_half), by(-bar_half), bx(8.87) + 38, '小压板长 25.0', 14, BLUE_EDGE, 4, 'right')
dim_v(d, by(10.95), by(-10.95), bx(8.87) + 152, '托盘含凸台 21.9', 14, TAN_D, 4, 'right')
dim_v(d, by(cy + screw_y) - by(cy), 0, 0, '', 1) if False else None
# 底部说明 + 坐标轴
text(d, 960, 650, '小压板两端 M2 六角螺母槽（对边 4.3 / 对角 4.97，深 2.0；按实测螺母对边≈4.0）', 13, BLUE_EDGE)
ny = wrapped(d, 960, 676, '2×M2×10 螺钉从底板底部沉孔（Ø4.0 深5.0）向上拧入；压板只压板中央，不碰两侧排针（左右各留 0.53）', 13, DIM, 700, 21)
ny = wrapped(d, 960, ny + 2, 'Pin1 方形焊盘朝底板后方 -Y；模块空面朝上，元件面朝下；三轴方向按实物记录后标定。', 12, GREY, 700, 20)
ny = wrapped(d, 960, ny + 2, '排针短针穿板后伸出板底约 2.0mm，落入底板定位盲孔（见 C/表），兼作 PCB 定位。', 12, TAN_D, 700, 20)
ox, oy = 1695, 660
arrow(d, (ox, oy), (ox + 44, oy), INK, 2, 7)
arrow(d, (ox, oy), (ox, oy - 44), INK, 2, 7)
text(d, ox + 50, oy - 8, '+X', 13, INK)
text(d, ox - 24, oy - 68, '+Y（朝镜头）', 13, INK)

# ================= Panel C: 横剖放大（y=cy 穿过板中央） =================
text(d, 44, 940, 'C 横剖放大（沿 Y 看，x 向；y=cy 穿过板中央/两排排针之间）', 20, INK, True)
SC = 17.0
cxC, baseC = 470.0, 1520.0

def cx(X):
    return cxC + X * SC

def cz(z):
    return baseC - z * SC

# 底板实心
rect(d, cx(-16), cz(8), cx(16), cz(0), TAN, TAN_D, 2)
# 托盘立壁
for sx in (-1, 1):
    x0, x1 = (sx * 7.67, sx * 8.87) if sx == 1 else (sx * 8.87, sx * 7.67)
    rect(d, cx(x0), cz(z1), cx(x1), cz(8), TAN, TAN_D, 2)
# 支撑条（只托板边）
for sx in (-1, 1):
    x0, x1 = (sx * 6.57, sx * 8.87) if sx == 1 else (sx * 8.87, sx * 6.57)
    rect(d, cx(x0), cz(z0), cx(x1), cz(8), TAN, TAN_D, 2)
# 排针短针定位/让位台（x=3.3..6.77，顶 z=9.9）与 Ø1.8 盲孔（z=6.7..9.9）
for sx in (-1, 1):
    x0, x1 = (sx * 3.3, sx * 6.77) if sx == 1 else (sx * 6.77, sx * 3.3)
    rect(d, cx(x0), cz(9.9), cx(x1), cz(8), (226, 196, 120), TAN_D, 1)
    hx = sx * 5.0
    rect(d, cx(hx - 0.9), cz(9.9), cx(hx + 0.9), cz(6.7), PAPER, TAN_D, 1)
    # 短针：板底 z=11 向下伸出 2.0mm 到 z=9.0（3.2 短端 - 1.2 板厚）
    rect(d, cx(hx - 0.32), cz(z0), cx(hx + 0.32), cz(z0 - 2.0), STEEL, INK, 1)
# PCB 平放
rect(d, cx(-7.57), cz(z1), cx(7.57), cz(z0), GREEN, GREEN_D, 2)
# 元件朝下（板下居中）
for (xc, w, h) in [(-3.5, 2.5, 0.65), (-0.4, 2.6, 0.75), (2.8, 2.2, 0.6)]:
    rect(d, cx(xc - w / 2), cz(z0), cx(xc + w / 2), cz(z0 - h), DARK, INK, 1)
# 两侧排针：短端 3.2、塑胶约 2.5、长端 6mm 朝上（尖端 z=12.2+2.5+6=20.7）
for sx in (-1, 1):
    x = sx * 5
    line(d, (cx(x), cz(z1 + 2.5 + 6.0)), (cx(x), cz(z1)), STEEL, 4)
    rect(d, cx(x - 1.27), cz(z1 + 2.5), cx(x + 1.27), cz(z1), PLASTIC, GREY, 1)
# 小压板在中央两排排针之间，压在板顶
rect(d, cx(-bar_w / 2), cz(bar_z1), cx(bar_w / 2), cz(z1), BLUE_FILL, BLUE_EDGE, 2)
# 尺寸
dim_h(d, cx(-7.57), cx(7.57), 1085, '模块宽 15.14', 14, GREEN_D, 4, True)
dim_h(d, cx(-5), cx(5), 1051, '排针排距 10.0', 14, RED, 4, True)
dim_h(d, cx(-bar_w / 2), cx(bar_w / 2), 1240, '压板宽 6.4', 13, BLUE_EDGE, 4, True)
dim_v(d, cz(8), cz(0), cx(-16) - 40, '底板 8', 13, TAN_D, 4, 'left')
dim_v(d, cz(z0), cz(8), cx(-16) - 40, '支撑 3.0', 13, TAN_D, 4, 'left')
dim_v(d, cz(z0), cz(8), 690, '板下净空 3.0\n(元件向下≤0.8)', 12, DARK, 4, 'right')
dim_v(d, cz(z1), cz(z0), 790, '板 1.2', 13, GREEN_D, 4, 'right')
dim_v(d, cz(bar_z1), cz(z1), 850, '压板 3.0', 13, BLUE_EDGE, 4, 'right')
# 编号标记
marker(d, cx(-5) - 24, cz(17.5), 1, GREY)
marker(d, cx(4.8), cz(10.35), 2, DARK)
marker(d, cx(0), cz((z1 + bar_z1) / 2), 3, BLUE_EDGE)
marker(d, cx(-7.0), cz(9.5), 4, TAN_D)
marker(d, cx(6.1), cz(8.8), 5, TAN_D)
# 图例
legend = [
    '① 长排针焊在空面朝上：长端 6mm 朝上，两侧 6+6，Pitch 2.54、排距 10.0、x=±5；',
    '② 元件面朝下：板底 z=11，底板顶 z=8，板下净空 3.0（板1.2+元件≤2.0，向下≤0.8）；',
    '③ 小压板（6.4×25×3.0）单独打印，放在两排排针之间，压住板中央空面；与两侧排针各留 0.53；',
    '④ 左右支撑条只托板边 1.0 mm（x=6.57..7.57），中间让开元件；',
    '⑤ 短针 3.2mm 穿板后伸出板底 2.0mm → 定位台（顶 z=9.9，板底下方1.1）内 Ø1.8 深3.2 盲孔（z6.7–9.9）；12 孔兼作 PCB 定位/防转；',
    '⑥ 前后的 2×M2×10 螺钉（头≤Ø4.0）由底板底部沉孔（Ø4.0 深5.0）向上拧入压板两端 M2 六角螺母槽（对边4.3/深2.0）；',
    'z 层：底板顶 8 / 定位台顶 9.9 / 板底 11 / 板顶 12.2 / 压板顶 15.2；长针尖 z≈20.7（总高 48 含相机立板）；',
]
ly = 1580
for s in legend:
    text(d, 50, ly, s, 12, INK)
    ly += 23
text(d, 50, ly + 4, '参数：imu_pin_tail_len/imu_pin_block_clear/imu_pin_hole_d/depth；螺母槽按实测对边≈4.0（标准M2）做对边4.3/深2.0；板厚 imu_t；净空 imu_flat_rail_h。', 11, GREY)

# ================= Panel D: 表格与说明 =================
X0 = 930
text(d, X0, 912, 'D 关键尺寸、零件与装配', 20, INK, True)
y = 952
rows = [
    ('支架主体 v6', '130×38×48；镜头 z30；槽 14.5–18 / 12–15.5', '1 件 / PETG'),
    ('IMU 托盘', '内腔 15.34×15.54；中心 y=-17.9', '与主体一体'),
    ('支撑条', '高 3.0，只托左右板边 1.0；中间让开元件', '一体打印'),
    ('排针定位', '短3.2穿板伸2.0→Ø1.8盲孔深3.2', '长6朝上；兼定位'),
    ('小压板（单独）', '6.4×25×3.0；M2 螺母槽 对边4.3 深2.0', '1 件 / 平放打印'),
    ('螺钉 / 螺母', '2×M2×10 + M2螺母×2；沉孔Ø4.0深5.0', '过孔 Ø2.2'),
    ('IMU 模块', '15.14×15.34×1.2；含元件≤2.0', '空面上/元件下'),
]
for i, cells in enumerate(rows):
    yy = y + i * 36
    rect(d, X0, yy - 5, 1764, yy + 27, (244, 240, 230) if i % 2 == 0 else PAPER, GREY, 1)
    text(d, X0 + 8, yy, cells[0], 12, INK, True)
    text(d, X0 + 202, yy, cells[1], 11, INK)
    text(d, X0 + 580, yy, cells[2], 11, DIM)
y2 = y + len(rows) * 36 + 14
text(d, X0, y2, '装配顺序', 18, INK, True)
y2 += 30
steps = [
    '1. 模块空面朝上、元件朝下；Pin1 方形焊盘朝底板后侧（-Y）；',
    '2. 两侧 6+6 排针焊在朝上空面：长端 6mm 朝上、塑胶贴板面；短端 3.2mm 穿板后伸出板底约 2.0mm；',
    '3. 放板前让 12 根短针对准定位盲孔（x=±5，Ø1.8）；板边落左右支撑条上；短针兼作 XY 定位/防转；',
    '4. 检查板下元件≤0.8mm，不碰定位台顶 z9.9 / 支撑条；小压板放两排排针之间，两端放 M2 螺母；',
    '5. 从底板底部沉孔向上拧入 2 颗 M2×10 螺钉，与压板两端螺母咬合；轻拧，别压弯板；',
    '6. 拆装反向；模块无螺丝孔，由小压板/底部螺钉夹持、短针定位。',
]
for s in steps:
    y2 = wrapped(d, X0, y2, s, 12, INK, 820, 19)
y2 += 8
text(d, X0, y2, '这一版改了什么', 18, INK, True)
y2 += 30
changes = [
    '• 加 2 条定位台 + 12×Ø1.8 深3.2 盲孔：台顶 z9.9（板底下方1.1），接收伸出板底 2.0mm 的短针，兼作 PCB 定位/防转；',
    '• 排针按实测：长端 6mm 朝上、短端 3.2mm；塑胶在空面上方，长针上方开放无遮挡；',
    '• 压板改为独立小压条 6.4×25×3.0 放两排排针之间；模块空面朝上/元件朝下；',
    '• 底板不再开排针槽，改为前后螺钉凸台+底部沉孔；小压板两端 M2 螺母槽，2×M2×10 底部装入；',
    '• 镜头中心 z=26→30；立板顶 44→48；排线槽前 14.5–18、后 12–15.5。',
]
for s in changes:
    y2 = wrapped(d, X0, y2, s, 12, INK, 820, 19)
y2 += 8
text(d, X0, y2, '打印 / 试装注意', 18, INK, True)
y2 += 30
notes = [
    '• 主体底板贴床、立板朝上；PETG/0.2层高/4圈壁；小压板单独平放；均无需支撑；',
    '• 尚未打印试装：请实测板厚、排针长/短端/塑胶厚、板下元件高度、螺丝头径/头高；',
    '• 参数：imu_t、imu_pin_tail_len、imu_pin_block_clear、imu_pin_hole_d/depth、imu_flat_rail_h、imu_bar_*、imu_nut_*、imu_head_*；',
    '• 螺母槽按实测对边≈4.0（标准M2）：对边4.3/对角4.97、深2.0；螺丝 M2×10 盘头（头≤Ø4.0，沉孔深5.0）；',
    '• 若短针更长/焊点更高：加大 imu_pin_hole_depth；若元件更高需调 imu_flat_rail_h 并重核压板/螺钉长度；',
    '• 模块丝印 X/Y/Z 轴与相机外参装好后按 docs/imu.md 记录/标定。',
]
for s in notes:
    y2 = wrapped(d, X0, y2, s, 12, INK, 820, 19)

text(d, 36, H - 28, '尺寸单位 mm；几何来自 raspberry-pi/hardware/camera_mount.scad（fpc_down=1, imu_mount=1）', 12, GREY)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)