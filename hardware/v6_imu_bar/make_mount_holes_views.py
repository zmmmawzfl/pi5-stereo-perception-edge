#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v6.3.3 底板 8×M3 孔位尺寸核对图：对照用户实测（约 2.5×3 / 5.5 / 10.5 cm）与 STL 设计值。

输出：camera_mount_80_mount_holes.png（1800×1170）。
设计值来自 camera_mount.scad：chassis_hole_x_out=52、x_in=28、y_front=4、row_dy=30；
即底板本地 X=±52/±28、Y=+4/−26，底板本体 128×38×8（长轴 X 与车轮平行）。
"""
import os, math, re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_mount_holes.png')
W, H = 1800, 1170
PAPER = (250, 248, 242); INK = (34, 34, 38); DIM = (38, 78, 160); RED = (188, 40, 40)
GREEN = (56, 130, 88); GREEN_D = (30, 86, 56); TAN = (226, 205, 160); TAN_D = (112, 84, 36)
BLUE = (52, 112, 186); GREY = (125, 125, 130); LTGREY = (232, 232, 235); LINE = (198, 198, 204)
BOARD = (247, 239, 220); POCKET = (255, 246, 232); ORANGE = (200, 104, 24); L_ORANGE = (254, 238, 222)
FR = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FB = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
BOXES = []


def font(size, bold=False):
    p = FB if bold else FR
    if os.path.exists(p):
        try:
            return ImageFont.truetype(p, int(round(size)))
        except Exception:
            pass
    return ImageFont.load_default()


def text(d, x, y, s, size=13, fill=INK, bold=False, anchor='la', panel=None, tag=None):
    f = font(size, bold)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)
    bb = d.textbbox((x, y), s, font=f, anchor=anchor)
    BOXES.append((tag or s[:26], panel, bb))
    return bb


def wrap_text(d, s, f, max_w):
    lines = []
    for raw in s.split('\n'):
        toks = re.findall(r'[A-Za-z0-9Øø×≈\-–—+./%()（）<>=_:;]+|.', raw)
        cur = ''
        for t in toks:
            if cur and d.textlength(cur + t, font=f) > max_w:
                lines.append(cur.rstrip()); cur = t.lstrip()
            else:
                cur += t
        lines.append(cur.rstrip())
    return lines


def wrapped(d, x, y, s, size=11, fill=INK, max_w=500, line_h=20, bold=False, panel=None, tag='p'):
    f = font(size, bold)
    for i, ln in enumerate(wrap_text(d, s, f, max_w)):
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


def arrow(d, p1, p2, fill=DIM, width=2, head=7):
    d.line([p1[0], p1[1], p2[0], p2[1]], fill=fill, width=width)
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    for a in (ang + math.radians(150), ang - math.radians(150)):
        d.line([p2[0], p2[1], p2[0] + head * math.cos(a), p2[1] + head * math.sin(a)], fill=fill, width=width)


def dim_h(d, x1, x2, y, label, size=10, color=DIM, above=True, tag='dh'):
    d.line([x1, y - 5, x1, y + 5], fill=color, width=1)
    d.line([x2, y - 5, x2, y + 5], fill=color, width=1)
    arrow(d, (x1, y), (x2, y), color, 2, 6)
    arrow(d, (x2, y), (x1, y), color, 2, 6)
    text(d, (x1 + x2) / 2, y - 7 if above else y + 7, label, size, color, False, 'mb' if above else 'mt', None, tag)


def dim_v(d, y1, y2, x, label, size=10, color=DIM, side='right', tag='dv'):
    d.line([x - 5, y1, x + 5, y1], fill=color, width=1)
    d.line([x - 5, y2, x + 5, y2], fill=color, width=1)
    arrow(d, (x, y1), (x, y2), color, 2, 6)
    arrow(d, (x, y2), (x, y1), color, 2, 6)
    text(d, x - 8 if side == 'left' else x + 8, (y1 + y2) / 2, label, size, color, False, 'rm' if side == 'left' else 'lm', None, tag)


def circle(d, x, y, r, fill=None, outline=None, width=2):
    d.ellipse([x - r, y - r, x + r, y + r], fill=fill, outline=outline, width=width)


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- Header ----------------
text(d, 36, 14, 'v6.3.3 底板 8×M3 孔位尺寸核对图（对照实测约 2.5×3 / 5.5 / 10.5 cm）', 26, INK, True, 'la', None, 'H1')
text(d, 36, 58, 'STL：camera_mount_b80_fpc_down_imu.stl（8,804 面，最大 128×41.2×48 mm）｜长轴 128 mm = 与车轮平行方向（X）；另一方向 = 与车轮垂直（Y，前→后）｜单位 mm，均为孔心到孔心。', 12.2, GREY, False, 'la', None, 'H2')
d.line([36, 94, W - 36, 94], fill=GREY, width=1)

# ================= Panel A: top view with dimensions =================
A = (30, 104, 1190, 800)
d.rounded_rectangle([A[0], A[1], A[2], A[3]], radius=10, fill=(253, 252, 249), outline=LINE, width=1)
text(d, 48, 118, 'A  底板俯视：8×M3 孔位与孔距（长轴 X 水平 = 与车轮平行；Y = 与车轮垂直）', 16, INK, True, 'la', A, 'A-title')
text(d, 48, 146, '底板本体 128×38×8；内侧孔 X=±28、外侧 X=±52；两排 Y=+4 / −26；前缘 Y=+8、后缘 Y=−30；加强耳 Ø11.2 仅前后各凸 1.6。', 10.6, GREY, False, 'la', A, 'A-sub')

BX = 128.0; S = 6.8; FRONT_Y = 245.0
BASE_X = lambda x: BX + (x + 64.0) * S
BASE_Y = lambda y: FRONT_Y + (8.0 - y) * S
EARS = [(sx * hx, hy) for sx in (-1, 1) for hx in (52, 28) for hy in (4, -26)]
# ears behind board
for hx, hy in EARS:
    circle(d, BASE_X(hx), BASE_Y(hy), 5.6 * S, fill=TAN, outline=TAN_D, width=2)
# board outline (front corners 3x3 chamfer)
poly_local = [(64, 5), (61, 8), (-61, 8), (-64, 5), (-64, -30), (64, -30)]
poly = [(BASE_X(x), BASE_Y(y)) for x, y in poly_local]
d.polygon(poly, fill=BOARD, outline=TAN_D)
d.line(poly + [poly[0]], fill=TAN_D, width=2)
# front/rear edge labels
text(d, 1036, 238, '前缘 Y=+8', 9.2, TAN_D, True, 'rm', A, 'A-front-edge')
text(d, 1036, 514, '后缘 Y=−30', 9.2, TAN_D, True, 'rm', A, 'A-rear-edge')
# front arrow + group labels
arrow(d, (563, 228), (563, 190), RED, 2, 7)
text(d, 576, 192, '前方 / 车头（镜头朝前）', 10.4, RED, True, 'la', A, 'A-front')
text(d, 291, 192, '左组 4 孔', 11.4, BLUE, True, 'mm', A, 'A-leftgrp')
text(d, 835, 192, '右组 4 孔', 11.4, BLUE, True, 'mm', A, 'A-rightgrp')
# holes
for hx, hy in EARS:
    px, py = BASE_X(hx), BASE_Y(hy)
    circle(d, px, py, 3.7 * S, fill=POCKET, outline=RED, width=2)
    circle(d, px, py, 1.8 * S, fill=(255, 255, 255), outline=RED, width=2)
    circle(d, px, py, 0.55 * S, fill=RED)
# dimension chains
CX = [BASE_X(-52), BASE_X(-28), BASE_X(28), BASE_X(52)]
L_EDGE = BASE_X(-64); R_EDGE = BASE_X(64)
dim_h(d, L_EDGE, CX[0], 548, '12', 9.6, DIM, True, 'A-d12l')
dim_h(d, CX[0], CX[1], 548, '24（你量≈25）', 9.6, RED, True, 'A-d24l')
dim_h(d, CX[1], CX[2], 548, '56（你量≈55）', 9.8, BLUE, True, 'A-d56')
dim_h(d, CX[2], CX[3], 548, '24（你量≈25）', 9.6, RED, True, 'A-d24r')
dim_h(d, CX[3], R_EDGE, 548, '12', 9.6, DIM, True, 'A-d12r')
dim_h(d, CX[0], CX[3], 590, '外跨 104（你量≈10.5 cm = 105）', 10.0, RED, True, 'A-dout')
dim_h(d, CX[1], CX[2], 628, '内距 56（你量≈5.5 cm = 55）', 10.0, BLUE, True, 'A-din')
# vertical dims (right chain)
FY = BASE_Y(4); RY = BASE_Y(-26)
dim_v(d, FRONT_Y, FY, 1048, '4', 9.6, DIM, 'right', 'A-dy4f')
dim_v(d, FY, RY, 1048, '30（你量≈30）', 9.8, DIM, 'right', 'A-dy30')
dim_v(d, RY, BASE_Y(-30), 1048, '4', 9.6, DIM, 'right', 'A-dy4r')
# vertical overall dims (left)
dim_v(d, FRONT_Y, BASE_Y(-30), 94, '38', 9.6, DIM, 'left', 'A-dy38')
dim_v(d, BASE_Y(4) - 5.6 * S, BASE_Y(-26) + 5.6 * S, 72, '41.2', 9.6, TAN_D, 'left', 'A-dy41')

# A notes
yy = 668
for s in (
    '• 左端→4 列孔心：12 / 36 / 92 / 116 mm（即 X=±28、±52）；组内 24、内距 56、外跨 104；两排距 30、距前/后缘各 4。',
    '• 你量约 2.5×3 / 5.5 / 10.5 cm → 对应 24×30 / 56 / 104 mm，差值 ≤1 mm；详见 B 区对比。',
    '• 左尺寸：38 = 底板本体深；41.2 = 含 Ø11.2 加强耳（仅前后各凸 1.6，长边两端无耳）；前角 3×3 倒角。',
    '• 引线/纸样务必量车底板本体：不要算加强耳；两排孔距前/后长边各 4 mm；顶面 8×Ø7.4×1.6 沉台开口朝上，底面全平。',
):
    yy = wrapped(d, 48, yy, s, 10.0, INK, 1090, 19, False, A, 'A-note') + 1

# ================= Panel B: comparison + how to measure =================
B = (1206, 104, 1770, 800)
d.rounded_rectangle([B[0], B[1], B[2], B[3]], radius=10, fill=(253, 252, 249), outline=LINE, width=1)
text(d, 1222, 118, 'B  你的量测 vs STL 设计值', 16, INK, True, 'la', B, 'B-title')
text(d, 1222, 146, '你量的 4 项都是孔心到孔心；单位 cm / mm 已换算', 10.4, GREY, False, 'la', B, 'B-sub')
BX0, BX1 = 1222, 1754
BCOL = [BX0, BX0 + 188, BX0 + 318, BX0 + 424, BX1]
BY0 = 178
rect(d, BX0, BY0, BX1, BY0 + 30, fill=(238, 237, 232), outline=LINE, width=1, radius=4)
for i, h in enumerate(('测量项', '你的量测', 'STL 设计', '偏差')):
    text(d, BCOL[i] + 6, BY0 + 8, h, 10.2, INK, True, 'la', B, 'B-h%d' % i)
BROWS = [
    ('同侧两列（沿长轴 X）', '≈2.5 cm = 25', '24 mm', '+1 mm'),
    ('前后两排（垂直长轴 Y）', '≈3.0 cm = 30', '30 mm', '0'),
    ('左右内侧两列（内距）', '≈5.5 cm = 55', '56 mm', '−1 mm'),
    ('左右外侧两列（外跨）', '≈10.5 cm = 105', '104 mm', '+1 mm'),
]
ry = BY0 + 30
for ri, row in enumerate(BROWS):
    rh = 42
    if ri % 2 == 0:
        rect(d, BX0, ry, BX1, ry + rh, fill=(248, 247, 243), outline=None)
    yy = ry + 7
    for ln in wrap_text(d, row[0], font(9.6), 176):
        text(d, BCOL[0] + 6, yy, ln, 9.6, INK, False, 'la', B, 'B-r%d-c0' % ri); yy += 14
    for ci in (1, 2, 3):
        col = RED if ci == 1 else (INK if ci == 2 else (ORANGE if row[3] not in ('0',) else GREEN_D))
        text(d, BCOL[ci] + 6, ry + 13, row[ci], 9.6, col, ci == 3, 'la', B, 'B-r%d-c%d' % (ri, ci))
    ry += rh
text(d, BX0 + 6, ry + 8, '判断：4 项均在 1 mm 内；Y 向完全一致。', 10.2, GREEN_D, True, 'la', B, 'B-verdict')
yy = ry + 32
for s in (
    '• 原始底板产品图（runs/chassis_mount/overlay_check.png）明标同侧 24、排距 30；STL 与图纸、像素拟合一致。',
    '• X 向 3 个差值同向（同侧/外跨大 1 mm、内距小 1 mm），符合尺量约数；若卡尺确认 25/55/105 再改 SCAD（±52.5/±27.5）重导。',
):
    yy = wrapped(d, BX0 + 2, yy, s, 9.8, INK, 528, 18, False, B, 'B-verdict-note') + 2
# how to measure box
rect(d, BX0, yy + 8, BX1, 786, fill=(248, 246, 239), outline=LINE, width=1, radius=8)
text(d, BX0 + 12, yy + 20, '怎么核对（建议卡尺 / 纸样）', 11.6, INK, True, 'la', B, 'B-how-title')
my = yy + 44
for s in (
    '① 卡尺量车底板或打印纸样：左端→4 列孔心 = 12 / 36 / 92 / 116 mm？',
    '② 同组两列 = 24？内距 = 56？外跨 = 104？两排 = 30？孔心距前/后长边各 4？',
    '③ 长轴 128（与车轮平行）；Y 深 38，含耳 41.2（与车轮垂直）。',
    '④ 任一不符：发我实测值，按实测改 chassis_hole_x_out/x_in/y_front/row_dy 后重导 STL。',
):
    my = wrapped(d, BX0 + 12, my, s, 9.7, INK, 512, 18, False, B, 'B-how') + 2

# ================= Panel C: verification =================
C = (30, 812, 1770, 1120)
d.rounded_rectangle([C[0], C[1], C[2], C[3]], radius=10, fill=(253, 252, 249), outline=LINE, width=1)
text(d, 48, 826, 'C  图 / STL 对照验证与下一步', 16, INK, True, 'la', C, 'C-title')
text(d, 48, 854, '设计依据：原始 128×195 车底板产品图（runs/chassis_mount/overlay_check.png 等）标注同侧 24、排距 30；像素拟合 x≈12/36/92/116、y≈20.4/50.4（后组 y≈142.3/172.3，±0.2 mm）。', 10.4, GREY, False, 'la', C, 'C-sub')
cy = 884
for s in (
    '• 当前 STL 实测：check_stl.py 通过；8 孔中心精确落在 X=±52/±28、Y=+4/−26（左端→12/36/92/116）；与 SCAD 参数、原始底板图 24×30 孔组一致。',
    '• 你的最新量测 2.5×3 / 5.5 / 10.5 cm 与图纸/STL 24×30 / 56 / 104 mm 偏差 ≤1 mm；更可能是尺量四舍五入，当前 STL 可打样/试装。',
    '• 正式锁紧前用卡尺复核；若确为 25/55/105：把 SCAD 改为 chassis_hole_x_out=52.5、chassis_hole_x_in=27.5（Y 不变）重导 STL，并重生成图/文档。',
    '• 提醒：棚拍/纸样不能用加强耳当基准；长边两端无耳，只有前/后缘有耳；底板本体 128×38，含耳 41.2。',
):
    cy = wrapped(d, 48, cy, s, 10.0, INK, 796, 19, False, C, 'C-note') + 2
# right mini table
TX0, TX1 = 876, 1752
rect(d, TX0, 880, TX1, 906, fill=(238, 237, 232), outline=LINE, width=1, radius=4)
for xx, h in ((TX0 + 8, '项目'), (TX0 + 240, 'STL / check_stl 实测（v6.3.3）')):
    text(d, xx, 886, h, 9.8, INK, True, 'la', C, 'C-th')
CROWS = [
    ('底板本体 / 最大外廓', '128×38×8；含 8×Ø11.2 耳最大 128×41.2×8（带相机/IMU 总高 48）'),
    ('孔中心 X', '±52、±28（左端→12/36/92/116）'),
    ('孔中心 Y', '+4 / −26（排距 30；距前/后缘各 4）'),
    ('组内 / 内距 / 外跨', '24 / 56 / 104 mm'),
    ('孔 / 沉台 / 耳', '8×Ø3.6 通孔；顶面 Ø7.4×1.6 沉台；耳 Ø11.2；底面 z=0 全平'),
    ('前角 / 网格检查', '3×3 倒角（前缘 Y=+8）；8,804 面 / 4,364 点 / 1 连通 / 水密 PASS'),
]
ry = 906
for ri, row in enumerate(CROWS):
    rh = 31
    if ri % 2 == 0:
        rect(d, TX0, ry, TX1, ry + rh, fill=(248, 247, 243), outline=None)
    text(d, TX0 + 8, ry + 8, row[0], 9.5, INK, True, 'la', C, 'C-r%d-0' % ri)
    text(d, TX0 + 240, ry + 8, row[1], 9.5, INK, False, 'la', C, 'C-r%d-1' % ri)
    ry += rh

# ---------------- Footer ----------------
text(d, 36, 1134, '2026-12-31｜由 hardware/v6_imu_bar/make_mount_holes_views.py 生成｜数据源：camera_mount.scad（chassis_mount=1）与 stl/camera_mount_b80_fpc_down_imu.stl；STL 实测由 check_stl.py 验证。', 10.0, GREY, False, 'la', None, 'F1')

# ---------------- Layout self-check ----------------
issues = []
for tag, pbox, bb in BOXES:
    if pbox is None:
        if bb[0] < 18 or bb[2] > W - 18 or bb[1] < 6 or bb[3] > H - 6:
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
