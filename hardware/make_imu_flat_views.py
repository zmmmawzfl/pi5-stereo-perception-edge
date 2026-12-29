# -*- coding: utf-8 -*-
"""【历史脚本】生成旧 v6.2 平放 IMU 托盘版相机支架的带尺寸示意图（平放 + 镜头/排线槽上移 4mm）。

当前 v6.3.3 车架版的图由 v6_imu_bar/make_imu_flat_views.py 生成（输出 hardware/v6_imu_bar/camera_mount_80_imu_flat_dims.png）；
本脚本仅保留复现旧 docs/images 图，尺寸取自旧 camera_mount.scad / stl/legacy_camera_mount_b80_fpc_down_imu.stl + stl/legacy_imu_clamp_plate.stl。
输出 ../docs/images/camera_mount_80_imu_flat_dims.png
"""
import os, math
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'docs', 'images', 'camera_mount_80_imu_flat_dims.png')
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
BLUE_FILL = (120, 168, 224)
BLUE_L = (205, 224, 246)
PLASTIC = (176, 176, 180)
STEEL = (92, 96, 104)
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


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- 标题 ----------------
text(d, 36, 22, 'v6 平放 IMU 托盘 + 镜头/排线槽上移 4 mm：尺寸与装配示意图', 30, INK, True)
text(d, 36, 66, 'ICM-45686 模块 15.14×15.34 mm 平放；两侧 6+6 长排针；底板两条贯穿排针槽；上压板只压板边，不占 PCB 螺丝孔', 17, DIM)
line(d, (36, 96), (W - 36, 96), GREY, 1)

# ================= Panel A: 侧剖 =================
text(d, 44, 106, 'A 侧剖示意（沿 X 看，单位 mm；取 x=+5 穿过一排排针）', 20, INK, True)
SA = 10.6
OXA, OYA = 150.0, 780.0

def ax(y):
    return OXA + (y + 30) * SA

def az(z):
    return OYA - z * SA

rect(d, ax(-30), az(8), ax(8), az(0), TAN, TAN_D, 2)
text(d, ax(-8), az(4) + 12, '底板 130×38×8', 14, TAN_D)
# 相机立板 + PCB + 镜头
rect(d, ax(-6), az(48), ax(0), az(6), TAN, TAN_D, 2)
rect(d, ax(0), az(42), ax(1.4), az(18), GREEN, GREEN_D, 2)
cxL, cyL = ax(-2.8), az(30)
d.ellipse([cxL - 22, cyL - 22, cxL + 22, cyL + 22], fill=PAPER, outline=TAN_D, width=2)
d.ellipse([cxL - 9, cyL - 9, cxL + 9, cyL + 9], fill=GREEN, outline=GREEN_D, width=1)
line(d, (ax(-6), az(30)), (ax(22), az(30)), RED, 1)
dashed(d, (ax(-6), az(26)), (ax(16), az(26)), GREY, 1, 6, 4)
# 排线斜槽（前口 y=0 z=14.5..18，后口 y=-6 z=12..15.5）
slot = [(ax(-6), az(12)), (ax(0), az(14.5)), (ax(0), az(18)), (ax(-6), az(15.5))]
d.polygon(slot, fill=PAPER, outline=DIM, width=2)
cable = [(ax(1.4), az(19)), (ax(0), az(17.2)), (ax(-3), az(15.0)), (ax(-6), az(13.8)),
         (ax(-10), az(10.6)), (ax(-28.5), az(9.4))]
d.line(cable, fill=INK, width=3, joint='curve')
# IMU 托盘在 x=+5 的剖面：底板槽、水平模块、排针
cy = -19.5
rect(d, ax(cy - 7.75), az(8), ax(cy + 7.75), az(0), PAPER, DIM, 2)
dashed(d, (ax(cy - 7.75), az(8)), (ax(cy + 7.75), az(0)), BLUE_L, 1, 5, 5)
rect(d, ax(cy - 7.67), az(12.6), ax(cy + 7.67), az(11), GREEN, GREEN_D, 2)
rect(d, ax(cy - 7.62), az(15.0), ax(cy + 7.62), az(12.6), PLASTIC, GREY, 1)
for i in range(6):
    yy = cy + (i - 2.5) * 2.54
    line(d, (ax(yy), az(17.5)), (ax(yy), az(1.5)), STEEL, 3)
dashed(d, (ax(cy - 8.97), az(8)), (ax(cy - 8.97), az(12.6)), TAN_D, 1, 5, 4)
dashed(d, (ax(cy + 8.97), az(8)), (ax(cy + 8.97), az(12.6)), TAN_D, 1, 5, 4)
dashed(d, (ax(cy - 8.97), az(12.6)), (ax(cy + 8.97), az(12.6)), TAN_D, 1, 5, 4)
dashed(d, (ax(cy - 8.87), az(14.6)), (ax(cy - 6.57), az(14.6)), DIM, 1, 5, 4)
dashed(d, (ax(cy + 6.57), az(14.6)), (ax(cy + 8.87), az(14.6)), DIM, 1, 5, 4)
# 尺寸
dim_v(d, az(48), az(0), 865, '总高 48\n(原 44, +4)', 13, DIM, 5, 'right')
dim_v(d, az(30), az(0), 745, '镜头中心 z=30\n(原 26)', 13, RED, 5, 'right')
# 相机/槽标注
text(d, 500, 292, '立板高 42，顶 z=48', 14, TAN_D)
line(d, (ax(-3), az(46)), (496, 300), TAN_D, 1)
text(d, 500, 360, '排线斜槽：前口 z=14.5–18.0', 14, DIM)
line(d, (ax(-1), az(16.2)), (496, 368), DIM, 1)
text(d, 500, 388, '后口 z=12.0–15.5（整体 +4）', 14, DIM)
line(d, (ax(-5.5), az(13.8)), (496, 396), DIM, 1)
# IMU 标注块（左上空白处）
lab_y = 470
for s in ['IMU 模块平放 15.14×15.34×1.6', '两侧 6+6 长排针（2.54 pitch，排距 10）',
          '底板排针贯穿槽 2.9×15.5 × 2', '板底 z=11 / 板顶 z=12.6 / 压板顶 z=14.6',
          '支撑条高 3.0（只托左右板边）']:
    text(d, 62, lab_y, s, 14, GREEN_D if 'IMU' in s else (DIM if '槽' in s else INK))
    lab_y += 23
line(d, (355, 476), (ax(cy + 5), az(12.6)), GREEN_D, 1)
line(d, (355, 499), (ax(cy - 2), az(14.0)), GREY, 1)
line(d, (355, 522), (ax(cy + 5), az(4.0)), DIM, 1)
line(d, (355, 545), (ax(cy - 5), az(11.0)), TAN_D, 1)
line(d, (355, 568), (ax(cy + 6), az(9.5)), TAN_D, 1)
d.ellipse([ax(cy + 5) - 3, az(12.6) - 3, ax(cy + 5) + 3, az(12.6) + 3], fill=GREEN_D)
# 底边尺寸
dim_h(d, ax(-30), ax(8), 825, '底板深 38', 14, DIM, 4, True)
dim_h(d, ax(-30), ax(cy), 860, '10.5（托盘中心 y=-19.5）', 14, DIM, 4, True)
dashed(d, (ax(cy), az(8)), (ax(cy), 870), GREY, 1, 4, 4)
dashed(d, (ax(0), az(0)), (ax(0), 870), GREY, 1, 4, 4)
text(d, ax(0), 792, 'y=0（三脚架中心）', 12, GREY, False, 'ma')

# ================= Panel B: 俯视 =================
text(d, 960, 106, 'B IMU 托盘俯视（平放；尺寸 mm）', 20, INK, True)
SB = 12.0
cxB, cyB = 1310.0, 400.0

def bx(X):
    return cxB + X * SB

def by(Y):
    return cyB - Y * SB

text(d, 960, 146, '上压板（蓝色半透明，厚 2.0）：只压左右板边 1.0 mm；中孔 ±6.57 × ±7.77', 14, DIM)
rect(d, bx(-8.87), by(8.97), bx(8.87), by(-8.97), TAN, TAN_D, 2)
rect(d, bx(-7.67), by(7.77), bx(7.67), by(-7.77), PAPER, TAN_D, 1)
for sx in (-1, 1):
    rect(d, bx(sx * 6.45), by(7.75), bx(sx * 3.55), by(-7.75), BLUE_L, None)
rect(d, bx(-7.57), by(7.67), bx(7.57), by(-7.67), GREEN, GREEN_D, 2)
# 隐藏槽虚线（画在板面上提示）
for sx in (-1, 1):
    rect(d, bx(sx * 6.45), by(7.75), bx(sx * 3.55), by(-7.75), None, DIM, 1)
    dashed(d, (bx(sx * 3.55), by(7.75)), (bx(sx * 6.45), by(-7.75)), BLUE_L, 1, 4, 5)
# 焊盘/排针
for sx in (-1, 1):
    for i in range(6):
        yy = -6.35 + i * 2.54
        x, y = bx(sx * 5), by(yy)
        if sx == -1 and i == 0:
            rect(d, x - 9, y - 9, x + 9, y + 9, INK)
            line(d, (x, y), (x - 34, y - 28), RED, 1)
            text(d, x - 36, y - 36, 'Pin1', 12, RED, True, 'mb')
        else:
            d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=INK)
        d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=PLASTIC)
# 压板半透明覆盖 + 轮廓
ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
od = ImageDraw.Draw(ov)

def ofill(x0, y0, x1, y1):
    od.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=(70, 120, 200, 64))

for sx in (-1, 1):
    ofill(bx(sx * 6.57), by(8.97), bx(sx * 8.87), by(-8.97))
    ofill(bx(sx * 8.87), by(2.7), bx(sx * 13.87), by(-2.7))
for sy in (-1, 1):
    ofill(bx(-8.87), by(sy * 7.77), bx(8.87), by(sy * 8.97))
im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
d = ImageDraw.Draw(im)
for sx in (-1, 1):
    rect(d, bx(sx * 6.57), by(8.97), bx(sx * 8.87), by(-8.97), None, DIM, 2)
    rect(d, bx(sx * 8.87), by(2.7), bx(sx * 13.87), by(-2.7), None, DIM, 2)
for sy in (-1, 1):
    rect(d, bx(-8.87), by(sy * 7.77), bx(8.87), by(sy * 8.97), None, DIM, 2)
for sx in (-1, 1):
    x, y = bx(sx * 11.37), by(0)
    d.ellipse([x - 15, y - 15, x + 15, y + 15], fill=PAPER, outline=DIM, width=2)
    d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=STEEL)
# 俯视尺寸
dim_h(d, bx(-7.57), bx(7.57), 274, '模块宽 15.14', 14, GREEN_D, 4, True)
dim_h(d, bx(-8.87), bx(8.87), 244, '托盘外宽 17.74', 14, TAN_D, 4, True)
dim_h(d, bx(-11.37), bx(11.37), 214, '螺钉中心距 22.74（x=±11.37）', 14, DIM, 4, True)
dim_h(d, bx(-5), bx(5), by(-8.97) + 28, '排针排距 10.0', 14, RED, 4, False)
dim_v(d, by(7.67), by(-7.67), bx(-13.87) - 38, '模块高 15.34', 14, GREEN_D, 4, 'left')
dim_v(d, by(8.97), by(-8.97), bx(13.87) + 38, '托盘外高 17.94', 14, TAN_D, 4, 'right')
dim_v(d, by(6.35), by(3.81), bx(5) + 24, '2.54', 12, RED, 4, 'right')
# 底部说明与坐标轴
text(d, 960, 590, '底板两条排针槽 2.9×15.5（蓝色，中心 x=±5，贯穿底板）', 14, DIM)
text(d, 960, 616, '压板只压左右板边 1.0 mm，中间大开口让开排针与元件', 14, DIM)
text(d, 960, 650, 'Pin1 方向按模块丝印方形焊盘，朝底板后方 -Y；模块三轴方向按实物记录后标定外参。', 13, GREY)
ox, oy = 1695, 600
arrow(d, (ox, oy), (ox + 44, oy), INK, 2, 7)
arrow(d, (ox, oy), (ox, oy - 44), INK, 2, 7)
text(d, ox + 50, oy - 8, '+X', 13, INK)
text(d, ox - 24, oy - 68, '+Y（朝镜头）', 13, INK)

# ================= Panel C: 横剖放大 =================
text(d, 44, 940, 'C 过排针横剖放大（沿 Y 看，x 向；长排针上下净空与压板夹持）', 20, INK, True)
SC = 19.0
cxC, baseC = 470.0, 1490.0

def cx(X):
    return cxC + X * SC

def cz(z):
    return baseC - z * SC

rect(d, cx(-16), cz(8), cx(16), cz(0), TAN, TAN_D, 2)
for sx in (-1, 1):
    rect(d, cx(sx * 6.45), cz(8), cx(sx * 3.55), cz(0), PAPER, DIM, 2)
for sx in (-1, 1):
    x0, x1 = (sx * 6.57, sx * 8.87) if sx == 1 else (sx * 8.87, sx * 6.57)
    rect(d, cx(x0), cz(11), cx(x1), cz(8), TAN, TAN_D, 2)
    x0, x1 = (sx * 7.67, sx * 8.87) if sx == 1 else (sx * 8.87, sx * 7.67)
    rect(d, cx(x0), cz(12.6), cx(x1), cz(11), TAN, TAN_D, 2)
for sx in (-1, 1):
    x = sx * 11.37
    rect(d, cx(x - 2.3), cz(12.6), cx(x + 2.3), cz(8), TAN, TAN_D, 2)
    rect(d, cx(x - 0.9), cz(12.6), cx(x + 0.9), cz(4.6), PAPER, DIM, 1)
for sx in (-1, 1):
    x0, x1 = (sx * 6.57, sx * 8.87) if sx == 1 else (sx * 8.87, sx * 6.57)
    rect(d, cx(x0), cz(14.6), cx(x1), cz(12.6), BLUE_FILL, DIM, 2)
    x0, x1 = (sx * 8.87, sx * 13.87) if sx == 1 else (sx * 13.87, sx * 8.87)
    rect(d, cx(x0), cz(14.6), cx(x1), cz(12.6), BLUE_FILL, DIM, 2)
    x = sx * 11.37
    rect(d, cx(x - 1.2), cz(14.6), cx(x + 1.2), cz(12.6), PAPER, DIM, 1)
    rect(d, cx(x - 1.8), cz(15.8), cx(x + 1.8), cz(14.6), STEEL, INK, 1)
    rect(d, cx(x - 0.6), cz(14.6), cx(x + 0.6), cz(6.6), STEEL, INK, 1)
rect(d, cx(-7.57), cz(12.6), cx(7.57), cz(11), GREEN, GREEN_D, 2)
rect(d, cx(-2.0), cz(13.7), cx(2.0), cz(12.6), (60, 60, 68), INK, 1)
for sx in (-1, 1):
    x = sx * 5
    rect(d, cx(x - 1.27), cz(15.1), cx(x + 1.27), cz(12.6), PLASTIC, GREY, 1)
    line(d, (cx(x), cz(17.5)), (cx(x), cz(1.5)), STEEL, 4)
# 尺寸（左右两侧）
dim_h(d, cx(-7.57), cx(7.57), 1085, '模块宽 15.14', 14, GREEN_D, 4, True)
dim_h(d, cx(-5), cx(5), 1051, '排针排距 10.0', 14, RED, 4, True)
dim_v(d, cz(8), cz(0), cx(-16) - 40, '底板 8', 13, TAN_D, 4, 'left')
dim_v(d, cz(11), cz(8), cx(-16) - 40, '支撑 3.0', 13, TAN_D, 4, 'left')
dim_v(d, cz(12.6), cz(11), 760, '板 1.6', 13, GREEN_D, 4, 'right')
dim_v(d, cz(14.6), cz(12.6), 820, '压板 2.0', 13, DIM, 4, 'right')
dim_h(d, cx(-6.45), cx(-3.55), 1525, '槽宽 2.9', 13, DIM, 4, True)
# 编号标记
marker(d, cx(5) + 18, cz(16.8), 1, GREY)
marker(d, cx(-5) - 18, cz(2.8), 2, DIM)
marker(d, cx(-7.0), cz(13.6), 3, DIM)
marker(d, cx(-7.0), cz(9.5), 4, TAN_D)
marker(d, cx(11.37) + 30, cz(15.0), 5, DIM)
# 图例
legend = [
    '① 长排针向上：从压板中孔（±6.57×±7.77）伸出，不碰压板；',
    '② 长排针向下：穿过底板贯穿槽（宽 2.9）；板底 z=11 到 z=0 净空 11 mm；',
    '③ 压板只压左右板边 1.0 mm（x=6.57..7.57），板边间隙 0.1 mm；',
    '④ 支撑条高 3.0 mm，只托左右板边，中间让开两排排针；',
    '⑤ 2 颗 M2×8 自攻螺钉，中心 x=±11.37（间距 22.74），拧入底板螺柱，不占 PCB 孔；',
    'z 层：底板顶 8 / 板底 11 / 板顶 12.6 / 压板顶 14.6（总高 48 含相机立板）；',
]
ly = 1580
for s in legend:
    text(d, 50, ly, s, 13, INK)
    ly += 24
text(d, 50, 1580 + len(legend) * 24 + 6,
     '若排针更长：可把 imu_flat_rail_h 从 3.0 调高；若板厚不同：改 imu_t（默认 1.6）。', 13, GREY)

# ================= Panel D: 表格与说明 =================
X0 = 930
text(d, X0, 912, 'D 关键尺寸、零件与装配', 20, INK, True)
y = 952
rows = [
    ('支架主体 v6', '130×38×48；镜头 z30；槽 14.5–18 / 12–15.5', '1 件 / PETG'),
    ('IMU 托盘', '外 17.74×17.94；中心 y=-19.5；板底 z11', '与主体一体'),
    ('底板排针槽', '2.9×15.5 贯穿 ×2；中心 x=±5', '一体打印'),
    ('上压板', '27.74×17.94×2.0；中孔 13.14×15.54', '1 件 / 单独平放打印'),
    ('M2×8 自攻螺钉', '×2；中心 x=±11.37, y=-19.5', '底孔 Ø1.8 深 8'),
    ('IMU 模块', '15.14×15.34×1.6；6+6 排针 2.54', '平放 / 用户提供'),
]
for i, cells in enumerate(rows):
    yy = y + i * 40
    rect(d, X0, yy - 5, 1764, yy + 30, (244, 240, 230) if i % 2 == 0 else PAPER, GREY, 1)
    text(d, X0 + 8, yy, cells[0], 13, INK, True)
    text(d, X0 + 202, yy, cells[1], 12, INK)
    text(d, X0 + 580, yy, cells[2], 12, DIM)
y2 = y + len(rows) * 40 + 18
text(d, X0, y2, '装配顺序', 18, INK, True)
y2 += 30
steps = [
    '1. 模块正面朝上平放进托盘：Pin1 方形焊盘朝底板后侧（-Y）；',
    '2. 两排长排针朝下时让针落入底板 2 条槽；朝上时从压板中孔伸出；',
    '3. 盖上上压板：只压住左右两条板边，避开两侧排针和中央元件；',
    '4. 拧入 2 颗 M2×8 自攻螺钉到 ±x 螺柱，轻拧对角均匀，别过力；',
    '5. 拆装反向操作；模块无螺丝孔，全部由压板夹持。',
]
for s in steps:
    y2 = wrapped(d, X0, y2, s, 13, INK, 820, 21)
y2 += 8
text(d, X0, y2, '这一版改了什么', 18, INK, True)
y2 += 30
changes = [
    '• 镜头中心 z=26→30（+4）；立板顶 44→48；排线槽前 10.5–14→14.5–18、后 8–11.5→12–15.5；',
    '• IMU 由竖放卡夹改为平放托盘：放在两相机之后的底板后半段，低矮不挡视野；',
    '• 两侧长排针：底板开两条贯穿槽（向下），压板中孔让开（向上/元件）；',
    '• 压板用 2 颗 M2×8 自攻螺钉压紧左右板边 1.0 mm；模块本身不需要螺丝孔。',
]
for s in changes:
    y2 = wrapped(d, X0, y2, s, 13, INK, 820, 21)
y2 += 8
text(d, X0, y2, '打印 / 试装注意', 18, INK, True)
y2 += 30
notes = [
    '• 主体仍底板贴床、立板朝上打印；PETG、0.2mm 层高、4 圈壁；压板单独平放打印，均无需支撑；',
    '• 这是首版设计，尚未打印试装：请实测模块板厚/排针长/元件高度后再定稿；',
    '• 板厚改 imu_t；松紧改 imu_side_clear（0.10）；排针高度/净空改 imu_flat_rail_h（3.0）；',
    '• 托盘槽底 8mm + 板上 3mm 共 11mm 净空；排针过长会顶桌面，必要时加高支撑；',
    '• 模块丝印 X/Y/Z 轴方向与相机外参，装好后需按 docs/imu.md 记录并标定。',
]
for s in notes:
    y2 = wrapped(d, X0, y2, s, 13, INK, 820, 21)
text(d, 36, H - 28, '尺寸单位 mm；几何来自 raspberry-pi/hardware/camera_mount.scad（fpc_down=1, imu_mount=1）', 12, GREY)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
