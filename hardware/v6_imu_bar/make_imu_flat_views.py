# -*- coding: utf-8 -*-
"""v6 平放 IMU 托盘（固定部分旋转90°：两螺钉连线 ∥ 相机基线）尺寸示意图。

几何对应 camera_mount.scad（fpc_down=1, imu_mount=1）与
stl/camera_mount_b80_fpc_down_imu.stl + stl/imu_bar_plate.stl。
输出 camera_mount_80_imu_flat_dims.png（同目录）。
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


def text(d, x, y, s, size=14, fill=INK, bold=False, anchor='la'):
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


def dim_h(d, x1, x2, y, label, size=13, color=DIM, tick=5, above=True):
    line(d, (x1, y - tick), (x1, y + tick), color, 1)
    line(d, (x2, y - tick), (x2, y + tick), color, 1)
    arrow(d, (x1, y), (x2, y), color, 2, 6)
    arrow(d, (x2, y), (x1, y), color, 2, 6)
    if label:
        text(d, (x1 + x2) / 2, y - 5 if above else y + 5, label, size, color, False, 'mb' if above else 'mt')


def dim_v(d, y1, y2, x, label, size=13, color=DIM, tick=5, side='right'):
    line(d, (x - tick, y1), (x + tick, y1), color, 1)
    line(d, (x - tick, y2), (x + tick, y2), color, 1)
    arrow(d, (x, y1), (x, y2), color, 2, 6)
    arrow(d, (x, y2), (x, y1), color, 2, 6)
    if label:
        if side == 'right':
            text(d, x + 7, (y1 + y2) / 2, label, size, color, False, 'lm')
        else:
            text(d, x - 7, (y1 + y2) / 2, label, size, color, False, 'rm')


def vtext(x, y, s, size=13, fill=DIM, bold=False, angle=90):
    """Rotated text centered at (x,y), pasted directly onto im."""
    global im, d
    f = font(size, bold)
    tmp = Image.new('RGBA', (10, 10), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    bbox = td.textbbox((0, 0), s, font=f)
    w, h = bbox[2] - bbox[0] + 6, bbox[3] - bbox[1] + 6
    tmp = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    td.text((3 - bbox[0], 3 - bbox[1]), s, font=f, fill=fill)
    tmp = tmp.rotate(angle, expand=True)
    im.paste(tmp, (int(x - tmp.width / 2), int(y - tmp.height / 2)), tmp)
    d = ImageDraw.Draw(im)


def dim_v_rot(d, y1, y2, x, label, size=12, color=DIM, tick=5, side='left'):
    line(d, (x - tick, y1), (x + tick, y1), color, 1)
    line(d, (x - tick, y2), (x + tick, y2), color, 1)
    arrow(d, (x, y1), (x, y2), color, 2, 6)
    arrow(d, (x, y2), (x, y1), color, 2, 6)
    if label:
        if side == 'left':
            vtext(x - 12, (y1 + y2) / 2, label, size, color, False, 90)
        else:
            vtext(x + 12, (y1 + y2) / 2, label, size, color, False, 270)


def marker(d, x, y, n, color=RED):
    d.ellipse([x - 11, y - 11, x + 11, y + 11], fill=color, outline=PAPER, width=2)
    text(d, x, y, str(n), 13, (255, 255, 255), True, 'mm')


def wrapped(d, x, y, s, size=13, fill=INK, max_w=820, line_h=20, bold=False):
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

# 公共参数（旋转后）
cy = -17.9
screw_x = 9.75
bar_x_half = 13.25
bar_y_half = 3.0
bar_t = 3.0
board_x_half = 7.67
board_y_half = 7.57
z0, z1 = 11.0, 12.2
bar_z1 = 15.2
pin_row_y = 5.0
pin_xs = [-6.35, -3.81, -1.27, 1.27, 3.81, 6.35]
hole_depth = 4.0
pad_top = 9.9
hole_bot = pad_top - hole_depth
tail_tip = z0 - 2.0
lug_x_in, lug_x_out = 8.07, 11.35
wall_x_in, wall_x_out = 8.07, 9.27
wall_y_in, wall_y_out = 7.97, 9.17
sup_y0, sup_y1 = 6.37, 9.17
blk_y_in, blk_y_out = 3.3, 6.57
blk_x_half = 8.17

# ---------------- 标题 ----------------
text(d, 36, 18, 'v6.3.3 平放 IMU 托盘（旋转90°；间隙0.4/边；车架版底板128；8×M3顶面沉台+底面全平+加强耳；镜头/立板/排线槽整组 +4）', 28, INK, True)
text(d, 36, 60, 'ICM-45686：空面朝上/元件朝下；排针两排 y=托盘中心±5、长6mm朝上/短3.2mm；小压板 6.0×26.5×3.0 放两排之间；2×M2×10 底部装入', 14, DIM)
line(d, (36, 92), (W - 36, 92), GREY, 1)

# ================= Panel A: 侧剖 y=cy（穿过两螺钉、小压板长度方向） =================
text(d, 40, 106, 'A 后视剖面（沿 +Y 从后往前看；取 y=托盘中心，穿过两螺钉和小压板长度方向；X-Z 面，单位 mm）', 19, INK, True)
text(d, 40, 136, '相机中心 x=±40（虚线，基线80）；两螺钉 x=±9.75 → 连线沿 X，与相机基线平行（示意，不按比例）；侧视 Y-Z 见 camera_mount_side_dims.png', 12, GREY)
SA = 6.2
OXA, OYA = 80.0, 730.0
cxA = OXA + 64 * SA

def ax(x):
    return cxA + x * SA

def az(z):
    return OYA - z * SA

# 相机中心虚线/虚圆（示意）
for cx in (-40, 40):
    dashed(d, (ax(cx), az(48)), (ax(cx), az(0)), GREY, 1, 6, 4)
    d.ellipse([ax(cx) - 19, az(30) - 19, ax(cx) + 19, az(30) + 19], fill=None, outline=GREY, width=2)
    line(d, (ax(cx) - 8, az(30)), (ax(cx) + 8, az(30)), GREY, 1)
    line(d, (ax(cx), az(30) - 8), (ax(cx), az(30) + 8), GREY, 1)
    text(d, ax(cx), az(30) + 30, '相机中心', 11, GREY, False, 'ma')
dim_h(d, ax(-40), ax(40), 400, '相机基线 80（x=±40，沿 X）', 13, GREY, 5, True)

# 底板
rect(d, ax(-64), az(8), ax(64), az(0), TAN, TAN_D, 2)
text(d, ax(-62), az(1.0), '底板 128×38×8（车架版；实心；8×M3 顶面沉台+底面全平+加强耳见车架图）', 12, TAN_D)
# 左右凸台/立壁（y=cy 剖到凸台）
for sx in (-1, 1):
    x0 = sx * lug_x_in if sx == 1 else -lug_x_out
    x1 = lug_x_out if sx == 1 else -lug_x_in
    rect(d, ax(x0), az(z1), ax(x1), az(8), TAN, TAN_D, 2)
# 板（绿色）
rect(d, ax(-board_x_half), az(z1), ax(board_x_half), az(z0), GREEN, GREEN_D, 2)
# 小压板（蓝色，沿 X）
rect(d, ax(-bar_x_half), az(bar_z1), ax(bar_x_half), az(z1), BLUE_FILL, BLUE_EDGE, 2)
# 螺钉/沉孔/螺母
for sx in (-1, 1):
    xc = sx * screw_x
    # 沉孔 z0..5.0
    rect(d, ax(xc - 2.0), az(5.0), ax(xc + 2.0), az(0), PAPER, TAN_D, 1)
    # 螺钉头 z3..5（头顶贴沉孔肩 z5）
    rect(d, ax(xc - 1.9), az(5.0), ax(xc + 1.9), az(3.0), STEEL, INK, 1)
    # 螺杆 z5..15
    rect(d, ax(xc - 0.45), az(15.0), ax(xc + 0.45), az(5.0), STEEL, INK, 1)
    # 压板螺母槽 z13.2..15.2，螺母 z13.2..14.8
    rect(d, ax(xc - 2.5), az(bar_z1), ax(xc + 2.5), az(bar_z1 - 2.0), PAPER, BLUE_EDGE, 1)
    rect(d, ax(xc - 2.15), az(bar_z1), ax(xc + 2.15), az(bar_z1 - 1.6), STEEL, INK, 1)
# 标号
marker(d, ax(0), az(16.2), 1, BLUE_EDGE)
marker(d, ax(9.75), az(14.2), 2, DIM)
marker(d, ax(-9.75), az(2.0), 3, TAN_D)
marker(d, ax(-9.3), az(10.2), 4, TAN_D)
marker(d, ax(-40), az(30), 5, GREY)
# 左侧标号说明
leg = [
    ('1', BLUE_EDGE, '小压板沿 X 长 26.5 / 宽(沿Y) 6.0 / 厚 3.0，压板中央'),
    ('2', DIM, '压板两端 M2 螺母槽（对边4.3 深2.0）+ 螺母'),
    ('3', TAN_D, '2×M2×10 由底部沉孔 Ø4.0 深5.0 装入（头顶 z5）'),
    ('4', TAN_D, '左右凸台 x=±(8.07–11.35)；螺钉中心 x=±9.75'),
    ('5', GREY, '相机中心 x=±40（虚线）；两螺钉连线沿 X ∥ 基线'),
]
ly = 168
for n, col, s in leg:
    d.ellipse([50, ly - 9, 68, ly + 9], fill=col)
    text(d, 59, ly, n, 11, PAPER, True, 'mm')
    text(d, 76, ly, s, 11, INK, False, 'lm')
    ly += 25
# 尺寸
dim_h(d, ax(-9.75), ax(9.75), 762, '螺钉中心距 19.5（x=±9.75，沿 X）', 13, DIM, 4, True)
dim_h(d, ax(-64), ax(64), 798, '底板 128', 13, DIM, 4, True)
text(d, 50, 818, '注：排针/定位台在 y=cy±5，本剖未切到（见 C）；立板/排线槽见 camera_mount_side_dims.png 与正视图。', 11, GREY)

# ================= Panel B: 俯视（旋转后；两螺钉连线沿 X ∥ 相机基线） =================
text(d, 930, 106, 'B 俯视（固定部分旋转 90°；空面朝上；两螺钉连线沿 X ∥ 相机基线）', 19, INK, True)
text(d, 930, 136, '相机中心 x=±40（基线80）；两螺钉 x=±9.75、y=托盘中心 → 连线沿 X；排针两排 y=托盘中心±5、沿 X', 12, GREY)
SB = 10.6
cxB, cyB = 1325.0, 455.0

def bx(X):
    return cxB + X * SB

def by(Y):
    return cyB - Y * SB

text(d, 930, 168, '← 相机 x=-40（方向示意，非按比例）      相机 x=+40 →', 12, RED, True)
# 方向线 + 箭头
dashed(d, (1030, by(0)), (1205, by(0)), RED, 1, 6, 4)
dashed(d, (1445, by(0)), (1620, by(0)), RED, 1, 6, 4)
arrow(d, (1205, by(0)), (1180, by(0)), RED, 2, 7)
arrow(d, (1445, by(0)), (1470, by(0)), RED, 2, 7)
text(d, cxB, 198, '两螺钉连线（x=±9.75，沿 X）∥ 相机基线', 12, RED, True, 'mb')
# 托盘外框（X±9.27,Y±9.17）
rect(d, bx(-wall_x_out), by(wall_y_out), bx(wall_x_out), by(-wall_y_out), TAN, TAN_D, 2)
# 内腔
rect(d, bx(-wall_x_in), by(wall_y_in), bx(wall_x_in), by(-wall_y_in), PAPER, TAN_D, 1)
# 左右凸台 x±(8.07..11.35), y±2.5
for sx in (-1, 1):
    x0, x1 = (lug_x_in, lug_x_out) if sx == 1 else (-lug_x_out, -lug_x_in)
    rect(d, bx(x0), by(2.5), bx(x1), by(-2.5), TAN, TAN_D, 2)
# 前后支撑条 y±(6.37..9.17), x±7.67
for sy in (-1, 1):
    y0, y1 = (sup_y0, sup_y1) if sy == 1 else (-sup_y1, -sup_y0)
    rect(d, bx(-board_x_half), by(y0), bx(board_x_half), by(y1), TAN, TAN_D, 1)
# 定位台/盲孔（板下虚线） y±(3.3..6.57), x±8.17
for sy in (-1, 1):
    y0, y1 = (blk_y_in, blk_y_out) if sy == 1 else (-blk_y_out, -blk_y_in)
    d.rectangle([bx(-blk_x_half), by(y1), bx(blk_x_half), by(y0)], outline=TAN_D, width=1)
for sy in (-1, 1):
    for xp in pin_xs:
        px, py = bx(xp), by(sy * pin_row_y)
        d.ellipse([px - 1.0 * SB, py - 1.0 * SB, px + 1.0 * SB, py + 1.0 * SB], outline=GREY, width=1)
# 板（绿色）
rect(d, bx(-board_x_half), by(board_y_half), bx(board_x_half), by(-board_y_half), GREEN, GREEN_D, 2)
# 排针塑胶/脚（两排 y±5，沿 X）
for sy in (-1, 1):
    yc = sy * pin_row_y
    rect(d, bx(-7.62), by(yc + 1.27), bx(7.62), by(yc - 1.27), PLASTIC, GREY, 1)
    for i, xp in enumerate(pin_xs):
        px, py = bx(xp), by(yc)
        d.ellipse([px - 7, py - 7, px + 7, py + 7], fill=INK)
        d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=PAPER)
        if i == 0 and sy == 1:
            text(d, px, py - 14, 'Pin1?', 9, RED, True, 'mb')
# 小压板半透明（x±13.25, y±3.0）
ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
od = ImageDraw.Draw(ov)
od.rectangle([bx(-bar_x_half), by(bar_y_half), bx(bar_x_half), by(-bar_y_half)], fill=(70, 120, 200, 78))
im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
d = ImageDraw.Draw(im)
rect(d, bx(-bar_x_half), by(bar_y_half), bx(bar_x_half), by(-bar_y_half), None, BLUE_EDGE, 2)
for sx in (-1, 1):
    px, py = bx(sx * screw_x), by(0)
    hexpts = [(px + 2.3 * SB * math.cos(math.radians(60 * k)),
               py - 2.3 * SB * math.sin(math.radians(60 * k))) for k in range(6)]
    d.polygon(hexpts, fill=PAPER, outline=BLUE_EDGE)
    d.ellipse([px - 1.1 * SB, py - 1.1 * SB, px + 1.1 * SB, py + 1.1 * SB], outline=BLUE_EDGE, width=2)
    d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=BLUE_EDGE)
# 尺寸（顶部）
dim_h(d, bx(-bar_x_half), bx(bar_x_half), 258, '小压板长 26.5（沿 X）', 13, BLUE_EDGE, 4, True)
dim_h(d, bx(-wall_x_out), bx(wall_x_out), 288, '托盘外宽 18.54', 13, TAN_D, 4, True)
dim_h(d, bx(-board_x_half), bx(board_x_half), 318, '模块长 15.34（沿 X）', 13, GREEN_D, 4, True)
# 尺寸（左侧，旋转文字）
dim_v_rot(d, by(bar_y_half), by(-bar_y_half), 1100, '压板宽 6.0', 12, BLUE_EDGE, 4, 'left')
dim_v_rot(d, by(pin_row_y), by(-pin_row_y), 1142, '排针排距 10.0', 12, RED, 4, 'left')
dim_v_rot(d, by(board_y_half), by(-board_y_half), 1184, '模块宽 15.14', 12, GREEN_D, 4, 'left')
dim_v_rot(d, by(wall_y_out), by(-wall_y_out), 1596, '托盘高 18.34', 12, TAN_D, 4, 'right')
# 尺寸（底部）
dim_h(d, bx(-screw_x), bx(screw_x), 600, '螺钉中心距 19.5（x=±9.75，沿 X）', 13, DIM, 4, False)
dim_h(d, bx(-wall_x_out), bx(wall_x_out), 636, '托盘外宽 18.54（y 向见右）', 13, TAN_D, 4, False)
# 俯视说明
ny = 676
for s in [
    '• 排针两排位于 y=托盘中心±5，每排 6 个沿 X：x=±1.27 / ±3.81 / ±6.35；Pin1/丝印朝向按实物。',
    '• 盲孔 12×Ø2.0 深 4.0（z=5.9–9.9）在板下虚线处；小压板两端螺母槽在 x=±9.75，与凸台/沉孔同轴。',
    '• 模块整体旋转 90°：长边 15.34 沿 X、短边 15.14 沿 Y；装好后 IMU 的 X/Y 轴也相对相机转 90°，外参需重标。',
]:
    ny = wrapped(d, 936, ny, s, 11, INK, 770, 19)

# ================= Panel C: 横剖 x=1.27（穿过两排排针与定位盲孔） =================
text(d, 40, 890, 'C 横剖放大（沿 X 看 Y 向；取 x=1.27 穿过两排排针/盲孔；y=托盘中心±5）', 19, INK, True)
SC = 19.5
cxC, baseC = 450.0, 1495.0

def cyx(Y):
    return cxC + Y * SC

def cz(z):
    return baseC - z * SC

# 底板实心（截取托盘附近）
rect(d, cyx(-13.5), cz(8), cyx(13.5), cz(0), TAN, TAN_D, 2)
# 前后立壁 y±(7.97..9.17)
for sy in (-1, 1):
    y0, y1 = (wall_y_in, wall_y_out) if sy == 1 else (-wall_y_out, -wall_y_in)
    rect(d, cyx(y0), cz(z1), cyx(y1), cz(8), TAN, TAN_D, 2)
# 支撑条 y±(6.37..9.17) 高3.0（顶 z11）
for sy in (-1, 1):
    y0, y1 = (sup_y0, sup_y1) if sy == 1 else (-sup_y1, -sup_y0)
    rect(d, cyx(y0), cz(z0), cyx(y1), cz(8), TAN, TAN_D, 2)
# 定位台 y±(3.3..6.57) 顶 z9.9
for sy in (-1, 1):
    y0, y1 = (blk_y_in, blk_y_out) if sy == 1 else (-blk_y_out, -blk_y_in)
    rect(d, cyx(y0), cz(pad_top), cyx(y1), cz(8), TAN, TAN_D, 2)
# 板
rect(d, cyx(-board_y_half), cz(z1), cyx(board_y_half), cz(z0), GREEN, GREEN_D, 2)
# 元件朝下（中央示意）
for (yc0, w, h) in [(-2.8, 2.4, 0.9), (-0.2, 2.6, 1.1), (2.4, 2.2, 0.8)]:
    rect(d, cyx(yc0 - w / 2), cz(z0), cyx(yc0 + w / 2), cz(z0 - h), DARK, INK, 1)
# 排针：两排 y±5；塑胶 z12.2..14.7，长针到 z20.7，短针穿板到 z9.0 进入盲孔（孔 z5.9..9.9）
for sy in (-1, 1):
    yc = sy * pin_row_y
    # 盲孔（白）
    rect(d, cyx(yc - 1.0), cz(pad_top), cyx(yc + 1.0), cz(hole_bot), PAPER, TAN_D, 1)
    # 塑胶
    rect(d, cyx(yc - 1.27), cz(14.7), cyx(yc + 1.27), cz(z1), PLASTIC, GREY, 1)
    # 长针
    rect(d, cyx(yc - 0.32), cz(20.7), cyx(yc + 0.32), cz(14.7), STEEL, INK, 1)
    # 短针（穿板到孔内）
    rect(d, cyx(yc - 0.32), cz(z0), cyx(yc + 0.32), cz(tail_tip), STEEL, INK, 1)
    d.ellipse([cyx(yc) - 4, cz(tail_tip) - 4, cyx(yc) + 4, cz(tail_tip) + 4], fill=INK)
# 小压板（y±3.0）
rect(d, cyx(-bar_y_half), cz(bar_z1), cyx(bar_y_half), cz(z1), BLUE_FILL, BLUE_EDGE, 2)
# 标记
marker(d, cyx(-5.0) + 30, cz(18.0), 1, GREY)
marker(d, cyx(4.2), cz(9.6), 2, DARK)
marker(d, cyx(0), cz(13.6), 3, BLUE_EDGE)
marker(d, cyx(-6.9), cz(9.5), 4, TAN_D)
marker(d, cyx(5.0) - 30, cz(7.2), 5, TAN_D)
# 尺寸
dim_h(d, cyx(-board_y_half), cyx(board_y_half), 1028, '模块宽 15.14（沿 Y）', 13, GREEN_D, 4, True)
dim_h(d, cyx(-pin_row_y), cyx(pin_row_y), 1058, '排针排距 10.0（y=cy±5）', 13, RED, 4, True)
dim_h(d, cyx(-bar_y_half), cyx(bar_y_half), 1088, '压板宽 6.0', 12, BLUE_EDGE, 4, True)
dim_v(d, cz(8), cz(0), cyx(-13.5) - 40, '底板 8', 12, TAN_D, 4, 'left')
dim_v(d, cz(z0), cz(8), cyx(-13.5) - 40, '支撑 3.0', 12, TAN_D, 4, 'left')
dim_v(d, cz(z0), cz(8), 720, '净空 3.0\n(元件向下≤0.8)', 11, DARK, 4, 'right')
dim_v(d, cz(z1), cz(z0), 760, '板 1.2', 12, GREEN_D, 4, 'right')
dim_v(d, cz(bar_z1), cz(z1), 800, '压板 3.0', 12, BLUE_EDGE, 4, 'right')
dim_v(d, cz(pad_top), cz(hole_bot), 835, '盲孔深 4.0', 11, TAN_D, 4, 'right')
# 图例
legend = [
    '① 长排针长 6mm 朝上（塑胶在空面上方）；短针总长 3.2mm，穿 1.2mm 板后伸出约 2.0mm；',
    '② 元件朝下：板底 z=11，底板顶 z=8，净空 3.0mm（板1.2+元件≤2.0，余量约2.2；板下元件向下≤0.8）；',
    '③ 小压板（6.0×26.5×3.0）单独打印，放在两排排针之间 y=cy±3.0，压住板中央空面；',
    '④ 前后支撑条只托板边 1.2mm（y=6.37..7.57），板可平移±0.4后仍托≥0.8；中间让开元件；',
    '⑤ 定位台顶 z=9.9（板底下方1.1）：短针尖 z=9.0 伸入 Ø2.0 盲孔约 0.9mm；孔底 z=5.9，孔底余量 3.1mm；',
    '   12 孔位于 (x=±1.27/±3.81/±6.35, y=cy±5)，兼作 PCB 定位/防转；若短针是插板后伸出3.2，针尖z=7.8，伸入2.1mm、孔底余1.9；',
    'z 层：底板顶 8 / 定位台顶 9.9 / 板底 11 / 板顶 12.2 / 压板顶 15.2（总高 48 由相机立板决定；镜头/立板/槽整组 +4，相对距离同旧版）。',
]
ly = 1550
for s in legend:
    text(d, 44, ly, s, 11, INK)
    ly += 21

# ================= Panel D: 表格与说明 =================
X0 = 930
text(d, X0, 900, 'D 关键尺寸、零件与装配（v6.3.3 车架版 + 整组+4；相对距离同旧版）', 19, INK, True)
y = 938
rows = [
    ('支架主体 v6.3.3', '128×38×48 标称（+8×Ø11.2 耳，最大128×41.2）；8×M3 顶面沉台（底面全平）；镜头 z=30；槽 14.5–18.0 / 12.0–15.5', '1 件 / PETG'),
    ('IMU 托盘（旋转90°）', '内腔 X16.14×Y15.94；中心 y=-17.9', '与主体一体'),
    ('支撑条', '高 3.0，y=±6.37–9.17；只托板边 1.2', '一体打印'),
    ('排针定位', '两排 y=cy±5；Ø2.0 盲孔深 4.0（z5.9–9.9）', '短3.2入孔/长6朝上'),
    ('小压板（单独）', '长26.5(X)×宽6.0(Y)×3.0；M2槽 4.3×2.0', '1 件 / 平放打印'),
    ('螺钉 / 螺母', '2×M2×10+M2螺母×2；x=±9.75,y=-17.9', '沉孔Ø4.0深5.0'),
    ('IMU 模块', 'X15.34×Y15.14×1.2；含元件≤2.0', '空面上/元件下'),
]
for i, cells in enumerate(rows):
    yy = y + i * 36
    rect(d, X0, yy - 5, 1764, yy + 27, (244, 240, 230) if i % 2 == 0 else PAPER, GREY, 1)
    text(d, X0 + 8, yy, cells[0], 11, INK, True)
    text(d, X0 + 220, yy, cells[1], 10, INK)
    text(d, X0 + 590, yy, cells[2], 10, DIM)
y2 = y + len(rows) * 36 + 14
text(d, X0, y2, '装配顺序', 18, INK, True)
y2 += 29
steps = [
    '1. 模块空面朝上、元件朝下；Pin1/轴方向按实物丝印记录（模块已随固定部分旋转90°）；',
    '2. 两侧 6+6 排针焊在朝上空面：长端 6mm 朝上、塑胶贴板面；短端 3.2mm 穿板后伸出板底约2.0mm；',
    '3. 让 12 根短针对准定位盲孔（y=cy±5；x=±1.27/±3.81/±6.35）；板边落前后支撑条；短针兼作定位/防转；',
    '4. 小压板（长26.5沿X）放到两排排针之间压住板中央（与排针各留0.73）；两端螺母槽对准 x=±9.75；从顶面放入 M2 螺母；',
    '5. 从底板底部沉孔向上拧入 2 颗 M2×10 螺钉（x=±9.75），与压板两端螺母咬合；轻拧，别压弯板；',
    '6. 拆装反向；模块无螺丝孔，由小压板/底部螺钉夹持、短针定位。',
]
for s in steps:
    y2 = wrapped(d, X0, y2, s, 12, INK, 820, 19)
y2 += 7
text(d, X0, y2, '这一版改了什么', 18, INK, True)
y2 += 29
changes = [
    '• v6.3.3 车架版：底板 130→128 宽（与车底板齐平），前角3×3倒角；8×M3 顶面垫片沉台（Ø3.6 通孔+顶Ø7.4×1.6，底面全平+Ø11.2 加强耳；X=±52/±28，Y=+4/-26）对准 128×195 车底板 24×30 孔组，适配 M3 六角母-母 22mm 螺柱（上 M3×14 / 下 M3×8）；默认 chassis_mount=1；旧 130 版用 -D chassis_mount=0；装法见 camera_mount_80_chassis_mount.png；',
    '• 修复“塞不下”：托盘单边间隙 0.10→0.40（总0.8）；定位盲孔 Ø1.8→Ø2.0；小压板 6.4×25→6.0×26.5；螺钉/凸台外移 9.35/10.95→9.75/11.35；支撑条托边1.0→1.2；',
    '• 保留整组 +4 上移：镜头中心 z=30（立板顶48），排线槽前口14.5–18.0、后口12.0–15.5（宽16×高3.5，局部R1.4）；槽相对镜头中心距离同旧版（12.0/13.75）；IMU托盘不随之上移；',
    '• 保留旋转90°：两螺钉 x=±9.75、y=-17.9 连线沿 X∥相机基线80；排针两排 y=cy±5、沿X；模块轴随之转90°；',
    '• 盲孔深4.0（孔底z5.9）不变；板1.2、净空3.0、压板3.0、M2×10不变。',
]
for s in changes:
    y2 = wrapped(d, X0, y2, s, 12, INK, 820, 19)
y2 += 7
text(d, X0, y2, '打印 / 试装注意', 18, INK, True)
y2 += 29
notes = [
    '• 主体底板贴床、立板朝上；PETG/0.2层高/4圈壁；小压板单独平放；均无需支撑；',
    '• 尚未打印试装：先干装短针/小压板/螺钉；检查短针是否落孔（伸入约0.9mm，孔深4.0，孔底余3.1mm）；',
    '• 模块旋转90°后 IMU X/Y 轴相对相机也转90°（Z不变），装好后按实物丝印记录并重标外参/轴映射（docs/imu.md）；',
    '• 参数：imu_side_clear(0.40)、imu_pin_hole_d(2.0)、imu_pin_hole_depth(4.0)、imu_pin_row_x(5.0)、imu_bar_screw_y(9.75→x)、imu_bar_len/w/t、imu_flat_rail_h、imu_t、imu_lug_x_out(11.35)、imu_nut_*、imu_head_*；',
    '• 若短针实际更长/焊点更高：可继续加深盲孔或调 imu_pin_block_clear（会改变净空、压板高度/螺钉长度，需重核）；',
    '• 螺母槽按实测对边≈4.0（标准M2）做：对边4.3/对角4.97、深2.0；M2×10 盘头（头≤Ø4.0，沉孔深5.0）。',
]
for s in notes:
    y2 = wrapped(d, X0, y2, s, 11, INK, 820, 18)

text(d, 36, H - 26, '尺寸单位 mm；几何来自 raspberry-pi/hardware/v6_imu_bar/camera_mount.scad（fpc_down=1, imu_mount=1, chassis_mount=1, imu_raise_z=4）', 11, GREY)
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
