# -*- coding: utf-8 -*-
"""v6.3.3 底板固定解释图：单面顶沉台、加强耳、M3 六角母-母 22mm 螺柱 + 垫片(<1mm)、底面全平。

v6.3.2 曾试加底面 Ø7.4×0.4 浅槽，因悬空打印已取消；v6.3.3 恢复单面顶沉台方案。
最新核对图见 make_washer_pocket_views.py 生成的 camera_mount_80_v633_washer_pockets.png。
"""
import math
import os
import re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_base_mount_explainer.png')
W, H = 1800, 1346

PAPER = (250, 248, 242)
INK = (34, 34, 38)
DIM = (38, 78, 160)
RED = (188, 40, 40)
GREEN = (38, 112, 70)
TAN = (239, 224, 190)
TAN_D = (125, 92, 42)
CREAM = (255, 246, 232)
BOARD = (232, 224, 205)
STEEL = (180, 186, 194)
STEEL_D = (92, 100, 110)
GREY = (110, 110, 116)
LTGREY = (225, 225, 228)

FR = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FB = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

BOXES = []


def font(size, bold=False):
    p = FB if bold else FR
    if os.path.exists(p):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def text(d, x, y, s, size=14, fill=INK, bold=False, anchor='la', tag=None):
    f = font(size, bold)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)
    bb = d.multiline_textbbox((x, y), s, font=f, anchor=anchor, spacing=4)
    BOXES.append((tag or s[:16], bb))
    return bb


def wrap(d, s, f, max_w):
    lines = []
    for raw in s.split('\n'):
        # keep ASCII/number tokens together; Chinese chars are individual tokens
        toks = re.findall(r'[A-Za-z0-9Øø×≈\-–—+./%()（）<>=_:]+|.', raw)
        cur = ''
        for t in toks:
            if cur and d.textlength(cur + t, font=f) > max_w:
                lines.append(cur.rstrip())
                cur = t.lstrip()
            else:
                cur += t
        lines.append(cur.rstrip())
    return lines


def para(d, x, y, s, size=15, max_w=760, fill=INK, bold=False, gap=5, tag='p'):
    f = font(size, bold)
    for ln in wrap(d, s, f, max_w):
        bb = d.textbbox((x, y), ln, font=f)
        d.text((x, y), ln, font=f, fill=fill)
        BOXES.append((tag, bb))
        y += size + gap
    return y


def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1):
    d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=fill, outline=outline, width=width)


def dashed(d, p1, p2, fill=GREY, width=2, dash=8, gap=6):
    x1, y1 = p1
    x2, y2 = p2
    L = math.hypot(x2 - x1, y2 - y1)
    if L <= 0:
        return
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    t = 0.0
    while t < L:
        e = min(t + dash, L)
        d.line([x1 + ux * t, y1 + uy * t, x1 + ux * e, y1 + uy * e], fill=fill, width=width)
        t += dash + gap


def arrow(d, p1, p2, fill=DIM, width=2, head=8):
    d.line([p1[0], p1[1], p2[0], p2[1]], fill=fill, width=width)
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    for a in (ang + math.radians(150), ang - math.radians(150)):
        d.line([p2[0], p2[1], p2[0] + head * math.cos(a), p2[1] + head * math.sin(a)], fill=fill, width=width)


def leader(d, p1, p2, fill=GREY, width=2):
    arrow(d, p1, p2, fill, width, 7)


def dim_v(d, y1, y2, x, label, side='left', color=DIM, size=13):
    d.line([x - 6, y1, x + 6, y1], fill=color, width=2)
    d.line([x - 6, y2, x + 6, y2], fill=color, width=2)
    arrow(d, (x, y1), (x, y2), color, 2, 7)
    arrow(d, (x, y2), (x, y1), color, 2, 7)
    text(d, x - 9 if side == 'left' else x + 9, (y1 + y2) / 2, label, size, color, True,
         'rm' if side == 'left' else 'lm', 'dim_v:' + label)


def circle(d, x, y, r, fill=None, outline=None, width=2):
    d.ellipse([x - r, y - r, x + r, y + r], fill=fill, outline=outline, width=width)


im = Image.new('RGB', (W, H), PAPER)
d = ImageDraw.Draw(im)

# ---------------- header ----------------
text(d, 40, 20, 'v6.3.3 底板固定到底怎么装？一张图看懂沉台、加强耳和 22 mm 螺柱', 28, INK, True, 'la', 'H1')
text(d, 40, 62, '你的硬件：M3 六角母-母 22 mm 螺柱 + M3 螺丝/垫片（外径≈7、内径≈4、厚<1 mm）。标称 128×38×48；含 8 个加强耳最大 128×41.2×48。单位 mm。', 15, DIM, False, 'la', 'H2')
d.line([36, 96, W - 36, 96], fill=GREY, width=2)

# panel frames
rect(d, 32, 110, 842, 880, fill=(253, 252, 248), outline=(205, 205, 210), width=2)
rect(d, 862, 110, 1768, 880, fill=(253, 252, 248), outline=(205, 205, 210), width=2)
rect(d, 32, 896, 1768, 1328, fill=(253, 252, 248), outline=(205, 205, 210), width=2)

# ================= Panel A =================
text(d, 54, 122, 'A 俯视放大：一个安装孔改了什么', 20, INK, True, 'la', 'A-title')
text(d, 54, 152, '左边是改前 v6.3，右边是改后 v6.3.3（沿用 v6.3.1 单面沉台；局部放大，不是整块板）', 14, GREY, False, 'la', 'A-sub')

# left: before
text(d, 72, 186, '改前（v6.3）：只有 Ø4.0 通孔', 16, INK, True, 'la', 'A-left-title')
rect(d, 72, 212, 380, 376, fill=TAN, outline=TAN_D, width=2)
circle(d, 220, 320, 28, fill=(255, 255, 255), outline=RED, width=3)
circle(d, 220, 320, 3, fill=RED)
# 4 mm dim
x = 300
d.line([x - 5, 320, x + 5, 320], fill=DIM, width=2)
d.line([x - 5, 376, x + 5, 376], fill=DIM, width=2)
arrow(d, (x, 320), (x, 376), DIM, 2, 7)
arrow(d, (x, 376), (x, 320), DIM, 2, 7)
text(d, x + 10, 340, '4.0', 14, DIM, True, 'lm', 'A-4mm')
text(d, 72, 412, '• 原设计：孔心距前/后板边只有 4.0 mm；', 14, INK, False, 'la', 'A-l1')
text(d, 72, 438, '  螺丝+垫片直接压在板面上，没有沉台。', 14, INK, False, 'la', 'A-l2')

# right: after
text(d, 470, 186, '改后（v6.3.3）：沉台 + 加强耳', 16, INK, True, 'la', 'A-right-title')
cx, cy, s = 630, 320, 14.0
circle(d, cx, cy, 5.6 * s, fill=TAN, outline=TAN_D, width=2)   # ear Ø11.2
rect(d, 470, 212, 810, 376, fill=TAN)                         # erase ear top outline
for p1, p2 in [((470, 212), (810, 212)), ((470, 212), (470, 376)), ((810, 212), (810, 376))]:
    d.line([p1, p2], fill=TAN_D, width=2)
# bottom edges outside ear, then ear bottom arc
xarc = math.sqrt((5.6 * s) ** 2 - (4.0 * s) ** 2)
d.line([(470, 376), (cx - xarc, 376)], fill=TAN_D, width=2)
d.line([(cx + xarc, 376), (810, 376)], fill=TAN_D, width=2)
d.arc([cx - 5.6 * s, cy - 5.6 * s, cx + 5.6 * s, cy + 5.6 * s], 0, 180, fill=TAN_D, width=2)
dashed(d, (cx - xarc, 376), (cx + xarc, 376), GREY, 2, 6, 5)  # original edge
circle(d, cx, cy, 3.7 * s, fill=CREAM, outline=TAN_D, width=2)  # Ø7.4 counterbore
circle(d, cx, cy, 1.8 * s, fill=(255, 255, 255), outline=RED, width=3)  # Ø3.6 through
circle(d, cx, cy, 2.5, fill=RED)
text(d, 470, 412, '• 顶面挖 Ø7.4、深 1.6 沉台放垫片；中间 Ø3.6 通孔。', 14, INK, False, 'la', 'A-r1')
text(d, 470, 438, '• 孔周围加 Ø11.2 圆耳，最多向外凸 1.6 mm；', 14, INK, False, 'la', 'A-r2')
text(d, 470, 464, '  沉台外壁变成约 1.9 mm，原板边见虚线。', 14, INK, False, 'la', 'A-r3')

# why / summary
d.line([54, 492, 820, 492], fill=(205, 205, 210), width=1)
text(d, 54, 502, '为什么不能直接开沉台？加强耳是干嘛的？', 16, RED, True, 'la', 'A-why-title')
y = 536
y = para(d, 54, y, '• 孔心离前/后板边只有 4.0 mm；若直接在原地开 Ø7.4 沉台（半径 3.7 mm），边缘只剩 0.3 mm，打印和拧螺丝都会破边。', 15, 760, INK, False, 5, 'A-b1')
y += 5
y = para(d, 54, y, '• 所以在 8 个孔周围各加一个 Ø11.2 的圆耳：圆耳最多向板外凸 1.6 mm，沉台外壁就有约 1.9 mm。', 15, 760, INK, False, 5, 'A-b2')
y += 5
y = para(d, 54, y, '• 只是 8 个小凸台，不是整块板加宽：标称外形仍 128×38，含耳最大 128×41.2；圆耳都落在车底板轮廓内。', 15, 760, INK, False, 5, 'A-b3')
y += 5
y = para(d, 54, y, '• 旧 130 mm 独立版（-D chassis_mount=0）和小压板完全没改。', 15, 760, INK, False, 5, 'A-b4')
text(d, 54, 846, '更完整的三视图/对孔图：camera_mount_80_chassis_mount.png；本图只解释“沉台、加强耳、螺柱”三件事。', 13, GREY, False, 'la', 'A-foot')

# ================= Panel B =================
text(d, 884, 122, 'B 剖面示意：一个孔从上到下怎么叠（不按比例）', 20, INK, True, 'la', 'B-title')
text(d, 884, 152, '剖面穿过车架边上的一个孔：左边朝板内，右边朝板外（原板边 + 加强耳）。', 14, GREY, False, 'la', 'B-sub')

cx = 1280.0
Sb = 13.5
y_ch_top = 760.0
y_ch_bot = y_ch_top + 2.2 * Sb          # 789.7
y_base_bot = y_ch_top - 22.0 * Sb        # 463.0
y_base_top = y_base_bot - 8.0 * Sb       # 355.0
y_cb_floor = y_base_top + 1.6 * Sb       # 376.6
y_washer_top = y_cb_floor - 0.8 * Sb     # 365.8
y_head_top = y_washer_top - 2.2 * Sb     # 336.1
r_thru = 1.8 * Sb
r_cb = 3.7 * Sb
r_washer = 3.5 * Sb
r_head = 2.75 * Sb
half_standoff = 2.75 * Sb
ear_x = cx + 5.6 * Sb
orig_edge = cx + 4.0 * Sb

# chassis board segments (hole gap)
rect(d, 950, y_ch_top, cx - 1.75 * Sb, y_ch_bot, fill=BOARD, outline=TAN_D, width=2)
rect(d, cx + 1.75 * Sb, y_ch_top, 1620, y_ch_bot, fill=BOARD, outline=TAN_D, width=2)
d.line([(cx - 1.75 * Sb, y_ch_top), (cx - 1.75 * Sb, y_ch_bot)], fill=TAN_D, width=2)
d.line([(cx + 1.75 * Sb, y_ch_top), (cx + 1.75 * Sb, y_ch_bot)], fill=TAN_D, width=2)

# standoff
rect(d, cx - half_standoff, y_base_bot, cx + half_standoff, y_ch_top, fill=STEEL, outline=STEEL_D, width=3)
d.line([(cx - half_standoff + 12, y_base_bot + 20), (cx - half_standoff + 12, y_ch_top - 20)], fill=(205, 210, 216), width=2)
d.line([(cx + half_standoff - 12, y_base_bot + 20), (cx + half_standoff - 12, y_ch_top - 20)], fill=(205, 210, 216), width=2)

# base plate (with ear extending to ear_x)
rect(d, 1170, y_base_top, ear_x, y_base_bot, fill=TAN, outline=TAN_D, width=3)
dashed(d, (orig_edge, y_base_top - 14), (orig_edge, y_base_bot + 8), GREY, 2, 7, 5)

# counterbore cavity
rect(d, cx - r_cb, y_base_top, cx + r_cb, y_cb_floor, fill=CREAM, outline=TAN_D, width=2)
# through hole
rect(d, cx - r_thru, y_cb_floor, cx + r_thru, y_base_bot, fill=(255, 255, 255), outline=RED, width=2)

# washer
rect(d, cx - r_washer, y_washer_top, cx + r_washer, y_cb_floor, fill=(205, 210, 218), outline=(90, 96, 104), width=2)

# top screw: head + shank through washer/base into standoff
rect(d, cx - r_head, y_head_top, cx + r_head, y_washer_top, fill=(150, 158, 168), outline=(70, 76, 86), width=2)
rect(d, cx - r_thru, y_washer_top, cx + r_thru, y_base_bot, fill=(164, 172, 182), outline=(70, 76, 86), width=2)
eng_top = 4.8 * Sb  # ~M3x12 engagement: 12 - 0.8 - 6.4
dashed(d, (cx - r_thru, y_base_bot), (cx - r_thru, y_base_bot + eng_top), (70, 76, 86), 2, 5, 4)
dashed(d, (cx + r_thru, y_base_bot), (cx + r_thru, y_base_bot + eng_top), (70, 76, 86), 2, 5, 4)
d.line([(cx - r_thru, y_base_bot + eng_top), (cx + r_thru, y_base_bot + eng_top)], fill=(70, 76, 86), width=2)

# bottom screw M3x8: head below chassis, shank through chassis, hidden in standoff
rect(d, cx - r_head, y_ch_bot, cx + r_head, y_ch_bot + 2.3 * Sb, fill=(150, 158, 168), outline=(70, 76, 86), width=2)
rect(d, cx - r_thru, y_ch_top, cx + r_thru, y_ch_bot, fill=(164, 172, 182), outline=(70, 76, 86), width=2)
bottom_eng = 5.0 * Sb
dashed(d, (cx - r_thru, y_ch_top), (cx - r_thru, y_ch_top - bottom_eng), (70, 76, 86), 2, 5, 4)
dashed(d, (cx + r_thru, y_ch_top), (cx + r_thru, y_ch_top - bottom_eng), (70, 76, 86), 2, 5, 4)
d.line([(cx - r_thru, y_ch_top - bottom_eng), (cx + r_thru, y_ch_top - bottom_eng)], fill=(70, 76, 86), width=2)

# left labels + leaders
text(d, 884, 304, 'M3×14 螺丝（从上往下；浅螺纹改 M3×12）', 14, INK, True, 'la', 'B-screw')
leader(d, (1088, 318), (cx - r_head - 3, y_head_top + 10), GREY, 2)
text(d, 884, 352, '垫片 OD≈7 / ID≈4', 14, INK, True, 'la', 'B-washer1')
text(d, 884, 374, '厚<1 mm，落座后低于板面约 0.7–1.1 mm', 13, GREY, False, 'la', 'B-washer2')
leader(d, (1134, 386), (cx - r_washer - 2, y_washer_top + 5), GREY, 2)
text(d, 884, 438, '沉台 Ø7.4、深 1.6', 14, INK, True, 'la', 'B-cb')
leader(d, (1042, 448), (cx - r_cb + 2, y_base_top + 10), GREY, 2)
text(d, 884, 566, 'M3 六角母-母 22 mm 螺柱', 14, INK, True, 'la', 'B-standoff1')
text(d, 884, 588, '六角外形完全在底板下方', 13, GREY, False, 'la', 'B-standoff2')
leader(d, (1094, 578), (cx - half_standoff - 2, 580), GREY, 2)
text(d, 884, 700, '车底板（24×30 孔）', 14, INK, True, 'la', 'B-chassis')
leader(d, (1024, 714), (1050, y_ch_top + 12), GREY, 2)
text(d, 884, 786, 'M3×8 从车底板下方', 14, INK, True, 'la', 'B-bscrew1')
text(d, 884, 808, '穿过车底板、锁入螺柱下端', 13, GREY, False, 'la', 'B-bscrew2')
leader(d, (1082, 800), (cx - r_head - 2, y_ch_bot + 14), GREY, 2)

# right labels + dims
text(d, 1402, 322, '原板边（孔心到边 4.0）', 13, DIM, True, 'la', 'B-orig')
leader(d, (1396, 336), (orig_edge - 2, y_base_top + 6), DIM, 2)
text(d, 1402, 366, '加强耳外缘：再多 1.6 mm', 13, DIM, True, 'la', 'B-ear')
leader(d, (1396, 380), (ear_x - 2, y_base_top + 42), DIM, 2)
text(d, 1402, 420, '沉台外壁约 1.9 mm', 13, INK, True, 'la', 'B-wall')
leader(d, (1396, 430), (cx + r_cb + 14, y_base_top + 30), GREY, 2)
text(d, 1402, 472, '底板 8.0 mm；沉台底以下余 6.4 mm', 13, INK, False, 'la', 'B-base')
dim_v(d, y_base_top, y_base_bot, 1620, '8.0', 'left', DIM, 13)
dim_v(d, y_base_bot, y_ch_top, 1690, '22', 'left', DIM, 13)
text(d, 1642, 560, 'h=22', 13, DIM, True, 'lm', 'B-h22')
text(d, 884, 846, '提醒：沉台深 1.6 是未知垫片厚度时留的余量；你的垫片 <1 mm（按 0.5–0.9），会低于板面约 0.7–1.1 mm。', 13, RED, True, 'la', 'B-note')

# ================= Panel C =================
text(d, 56, 906, 'C 三句话记住 + 高度标尺', 20, INK, True, 'la', 'C-title')
y = 944
y = para(d, 56, y, '① 沉台：在底板顶面向下挖 Ø7.4、深 1.6 的浅圆坑，把垫片放进坑里；M3×14 螺丝从上面穿过底板、拧进下方螺柱（柱内螺纹浅改 M3×12）。底面全平。', 15, 930, INK, False, 5, 'C-1')
y += 6
y = para(d, 56, y, '② 你的垫片厚 <1 mm（按 0.5–0.9）：放进 1.6 深的沉台后，垫片顶面比板面低约 0.7–1.1 mm；螺丝头仍露出板面，压紧不受影响。若想垫片接近平齐，可把沉台改浅到约 1.0–1.1 mm（不影响装配）。', 15, 930, INK, False, 5, 'C-2')
y += 6
y = para(d, 56, y, '③ 螺柱在底板下方：M3 六角母-母 22 mm 螺柱夹在支架底面和车底板之间（底面全平，直接压柱顶）；上面 M3×14+垫片拧入螺柱上端（柱内螺纹浅改 M3×12），下面 M3×8 穿过车底板拧入螺柱下端。六角外形在板外，所以不用挖六角沉槽；要防转可量对边再加。', 15, 930, INK, False, 5, 'C-3')
y += 6
y = para(d, 56, y, '④ 加强耳：只是 8 个孔周围各一个 Ø11.2 圆耳，向外最多凸 1.6 mm；不是整块板加宽。', 15, 930, INK, False, 5, 'C-4')
y += 8
para(d, 56, y, '一句话：垫片藏进浅坑，孔周围加小耳朵，22 mm 柱把支架整体抬高。', 15, 930, RED, True, 5, 'C-sum')

# height ladder
text(d, 1080, 944, 'h=22 时高度（以车底板上表面为 z=0；不按比例）', 16, INK, True, 'la', 'C-ladder-title')
ax = 1108
y0, y70 = 1252, 1002
d.line([(ax, y70), (ax, y0)], fill=DIM, width=3)
for z, lab in [(0, 'z=0 车底板上表面'), (22, 'z=22 支架底面 / 净空 22（螺柱长）'),
               (30, 'z=30 底板顶面（板厚 8）'), (52, 'z=52 镜头中心'),
               (70, 'z=70 最高点')]:
    yy = y0 - (z / 70.0) * (y0 - y70)
    d.line([(ax - 12, yy), (ax + 12, yy)], fill=DIM, width=3)
    d.line([(ax + 12, yy), (ax + 32, yy)], fill=DIM, width=1)
    text(d, 1152, yy, lab, 14, INK, z in (0, 22, 52, 70), 'lm', 'C-z%d' % z)
text(d, 1080, 1288, '10–15 mm 柱：镜头 z=40–45、总高 58–63；柱高每减 1 mm，整机降低 1 mm。', 13, GREY, False, 'la', 'C-foot')

im.save(OUT)
print('saved', OUT, im.size)

# ---- layout sanity checks: all text inside canvas and no text-text overlap (except allowed dim labels) ----
issues = []
for tag, bb in BOXES:
    x0, y0_, x1, y1_ = bb
    if x0 < 0 or y0_ < 0 or x1 > W or y1_ > H:
        issues.append('OUT-OF-CANVAS %s %s' % (tag, bb))
for i in range(len(BOXES)):
    for j in range(i + 1, len(BOXES)):
        t1, b1 = BOXES[i]
        t2, b2 = BOXES[j]
        if b1[0] < b2[2] - 2 and b2[0] < b1[2] - 2 and b1[1] < b2[3] - 2 and b2[1] < b1[3] - 2:
            issues.append('OVERLAP %r %r' % (t1, t2))
panels = {'A': (32, 110, 842, 880), 'B': (862, 110, 1768, 880), 'C': (32, 896, 1768, 1328)}
for tag, bb in BOXES:
    if str(tag).startswith('H'):
        continue  # 顶部标题/副标题横跨面板上方，不属于 A/B/C 面板
    x0, y0_, x1, y1_ = bb
    cy_ = (y0_ + y1_) / 2
    if cy_ < 890:
        pname = 'A' if (x0 + x1) / 2 < 852 else 'B'
    else:
        pname = 'C'
    px0, py0, px1, py1 = panels[pname]
    if x0 < px0 + 4 or y0_ < py0 + 4 or x1 > px1 - 4 or y1_ > py1 - 4:
        issues.append('OUT-OF-PANEL %s %s panel=%s %s' % (tag, bb, pname, panels[pname]))
print('layout issues:', len(issues))
for s in issues:
    print(' ', s)
if os.environ.get('DIAGRAM_DEBUG'):
    for tag, bb in BOXES:
        if tag not in ('H1', 'H2'):
            print('BOX', tag, bb)
