# -*- coding: utf-8 -*-
"""v6.3.2 三轮底盘 + Ø25 万向轮：站位、抬高与避让核对图（俯视 + 侧面示意 + 结论）。"""
import os, math
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_chassis_3wheel.png')
W, H = 1800, 1400
PAPER = (250, 248, 242); INK = (34, 34, 38); DIM = (38, 78, 160); RED = (188, 40, 40)
GREEN = (56, 130, 88); GREEN_D = (30, 86, 56); TAN = (226, 205, 160); TAN_D = (112, 84, 36)
BLUE = (52, 112, 186); BLUE_D = (26, 70, 135); GREY = (125, 125, 130); LTGREY = (232, 232, 235); STEEL = (175, 180, 188)
BOARD = (252, 251, 247); DARK = (62, 66, 74)
FR = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FB = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

def font(size, bold=False):
    p = FB if bold else FR
    if os.path.exists(p):
        try: return ImageFont.truetype(p, size)
        except Exception: pass
    return ImageFont.load_default()

def text(d, x, y, s, size=13, fill=INK, bold=False, anchor='la'):
    d.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)

def dashed(d, p1, p2, fill=GREY, width=1, dash=7, gap=5):
    x1,y1=p1; x2,y2=p2; L=math.hypot(x2-x1,y2-y1)
    if L<=0: return
    ux,uy=(x2-x1)/L,(y2-y1)/L; t=0.0
    while t<L:
        e=min(t+dash,L); d.line([x1+ux*t,y1+uy*t,x1+ux*e,y1+uy*e], fill=fill, width=width); t+=dash+gap

def arrow(d, p1, p2, fill=DIM, width=2, head=8):
    d.line([p1[0],p1[1],p2[0],p2[1]], fill=fill, width=width)
    ang=math.atan2(p2[1]-p1[1], p2[0]-p1[0])
    for a in (ang+math.radians(150), ang-math.radians(150)):
        d.line([p2[0],p2[1],p2[0]+head*math.cos(a),p2[1]+head*math.sin(a)], fill=fill, width=width)

def dim_v(d, y1, y2, x, label, size=11, color=DIM, side='left'):
    d.line([x-5,y1,x+5,y1], fill=color, width=1); d.line([x-5,y2,x+5,y2], fill=color, width=1)
    arrow(d,(x,y1),(x,y2),color,2,6); arrow(d,(x,y2),(x,y1),color,2,6)
    text(d, x-8 if side=='left' else x+8, (y1+y2)/2, label, size, color, False, 'rm' if side=='left' else 'lm')

def circle(d, x, y, r, fill=None, outline=None, width=2):
    d.ellipse([x-r,y-r,x+r,y+r], fill=fill, outline=outline, width=width)

im = Image.new('RGB', (W, H), PAPER); d = ImageDraw.Draw(im, 'RGBA')
text(d, 36, 16, 'v6.3.2 相机支架 + 三轮底盘 + Ø25 万向轮：站位、抬高与避让核对', 28, INK, True)
text(d, 36, 58, '车底板 128×195；万向轮 Ø25/宽13/安装高33、底板38×32、孔距30×24、孔Ø4；后部 2×Ø65 驱动轮；前装支架 + M3 六角母-母 22mm 螺柱；单位 mm；本图不修改 STL', 14, DIM)
d.line([36, 88, W-36, 88], fill=GREY)

# ================= Panel A: top view ==================
AX, AY, S = 72.0, 205.0, 8.5
def CX(x): return AX + x * S
def CY(y): return AY + y * S
text(d, AX, 108, 'A  俯视：前装支架 + 万向轮（车头朝上；支架 y=16.4–54.4，万向轮底板 y=6.6–44.6）', 17, INK, True)
arrow(d, (CX(64), AY-16), (CX(64), AY-52), RED, 2, 7)
text(d, CX(64)+14, AY-54, '车头 / 前方（镜头朝前）', 12, RED, True, 'la')
board = [(14.7,0),(113.3,0),(128,20.5),(128,60),(0,60),(0,20.5)]
d.polygon([(CX(x),CY(y)) for x,y in board], fill=BOARD, outline=INK)
d.line([CX(0),CY(60),CX(128),CY(60)], fill=GREY, width=1)
text(d, CX(64), CY(60)+10, '↓ 后部：2×Ø65 驱动轮 / 370·520·310 电机区（y≈149/165，本图省略）', 12, GREY, False, 'ma')
# caster plate under chassis (blue, semi-transparent)
d.rounded_rectangle([CX(48), CY(6.6), CX(80), CY(44.6)], radius=10, fill=(52,112,186,55), outline=BLUE_D, width=3)
text(d, CX(80)+12, CY(7.5), '万向轮底板 32×38', 13, BLUE_D, True, 'la')
text(d, CX(80)+12, CY(7.5)+20, '（贴在车底板下方）', 11, BLUE_D, False, 'la')
# line tracker slot (on top, after under-chassis caster plate)
d.rounded_rectangle([CX(37), CY(4.4), CX(91), CY(8.2)], radius=7, fill=(244,244,246), outline=GREY, width=2)
text(d, CX(64), CY(6.3), '巡线槽 54（露出）', 10, GREY, False, 'mm')
# camera base footprint (tan, semi-transparent)
d.rounded_rectangle([CX(0), CY(16.4), CX(128), CY(54.4)], radius=8, fill=(226,205,160,90), outline=TAN_D, width=3)
text(d, CX(2), CY(54.4)+8, '支架底板 128×38（+8×Ø11.2 加强耳；前缘名义 y=16.4；h=22 抬高）', 12, TAN_D, True, 'la')
# lens rings
for lx in (24, 104):
    circle(d, CX(lx), CY(20), 6.8*S, fill=(255,255,255,120), outline=INK, width=2)
    circle(d, CX(lx), CY(20), 3.2*S, fill=(190,196,204,200), outline=INK, width=1)
text(d, CX(64), CY(20), '基线 80（镜头 y≈20）', 11, INK, False, 'mm')
# caster holes (new 30x24 -> 24 along X, 30 along Y)
for hx, hy in [(52,10.6),(76,10.6),(52,40.6),(76,40.6)]:
    circle(d, CX(hx), CY(hy), 2.0*S, fill=(255,255,255), outline=BLUE_D, width=2)
    d.line([CX(hx)-5, CY(hy), CX(hx)+5, CY(hy)], fill=BLUE_D, width=1)
    d.line([CX(hx), CY(hy)-5, CX(hx), CY(hy)+5], fill=BLUE_D, width=1)
# 8 M3 holes: outer green, inner grey dashed
for hx in (12, 36, 92, 116):
    for hy in (20.4, 50.4):
        if hx in (12, 116):
            circle(d, CX(hx), CY(hy), 2.0*S+3, fill=(56,130,88,40), outline=GREEN_D, width=2)
            circle(d, CX(hx), CY(hy), 2.0*S, fill=(255,255,255), outline=GREEN_D, width=2)
        else:
            circle(d, CX(hx), CY(hy), 2.0*S, fill=(255,255,255), outline=GREY, width=2)
            dashed(d, (CX(hx)-2.0*S-5, CY(hy)), (CX(hx)+2.0*S+5, CY(hy)), GREY, 1, 4, 3)
# callouts
text(d, CX(52)+32, CY(10.6), '前 2 孔 y=10.6（支架外）', 10, BLUE_D, True, 'lm')
text(d, CX(64), CY(40.6)+36, '后 2 孔 y=40.6（支架下）', 10, BLUE_D, True, 'ma')
# gap arrow 12mm: caster plate right edge x=80 to inner hole x=92 at y=20.4
arrow(d, (CX(80), CY(20.4)), (CX(92), CY(20.4)), GREEN_D, 1, 5)
text(d, CX(86), CY(20.4)-7, '12', 10, GREEN_D, True, 'mb')
# legend / notes under A
text(d, 72, 748, '绿圈 = 外侧 4 孔（车底板 x=12/116，建议 22mm 母-母螺柱）；灰圈 = 内侧 4 孔（x=36/92，可空/补螺丝）', 12, GREEN_D)
text(d, 72, 772, '蓝圈 = 万向轮 4 孔（X=52/76、Y=10.6/40.6；旋转后 24 沿 X、30 沿 Y，借用底板 23×29 孔每孔偏 0.5）', 12, BLUE_D)
text(d, 72, 796, '支架前缘 y=16.4 盖住万向轮底板后半；前 2 孔在 y=10.6（支架前缘外），后 2 孔在 y=40.6（支架下方）', 12, TAN_D)

# ================= Panel B: side view ==================
BX0, BY0 = 1220.0, 430.0   # z=0 at chassis top
Z = 3.8
def SX(x): return BX0 + x
def SZ(z): return BY0 - z * Z
text(d, BX0-8, 108, 'B  侧面示意（沿 X 看；横向不按比例）', 16, INK, True)
# floor, chassis
d.line([SX(0), SZ(-36), SX(590), SZ(-36)], fill=GREY, width=3)
d.rectangle([SX(10), SZ(0), SX(585), SZ(-3)], fill=(226,230,236), outline=STEEL, width=2)
# caster plate, fork, wheel (front at left)
d.rectangle([SX(22), SZ(-3), SX(92), SZ(-5.2)], fill=(214,220,228), outline=DARK, width=2)
d.line([SX(38), SZ(-5.2), SX(38), SZ(-19)], fill=DARK, width=5)
d.line([SX(80), SZ(-5.2), SX(80), SZ(-19)], fill=DARK, width=5)
circle(d, SX(57), SZ(-23.5), 12.5*Z, fill=(248,246,238), outline=DARK, width=3)
circle(d, SX(57), SZ(-23.5), 6*Z, fill=(190,196,204), outline=DARK, width=2)
dim_v(d, SZ(-3), SZ(-36), SX(-5), '33', 11, BLUE_D, 'left')
# drive wheel
circle(d, SX(452), SZ(-3), 32.5*Z, fill=(238,236,230), outline=DARK, width=3)
circle(d, SX(452), SZ(-3), 6*Z, fill=(190,196,204), outline=DARK, width=2)
text(d, SX(452), SZ(-3)-140, 'Ø65 驱动轮 / 半径 32.5', 11, INK, True, 'mb')
d.line([SX(420), SZ(-35.5), SX(484), SZ(-35.5)], fill=RED, width=2)
text(d, SX(452), SZ(-36)+10, '轮底离地 0.5', 10, RED, True, 'ma')
# nut protruding on chassis top at caster rear screw
d.rectangle([SX(64), SZ(5.6), SX(88), SZ(0)], fill=(150,154,162), outline=RED, width=2)
# camera: standoffs, base, lens (base covers caster rear nut)
for sx in (54, 220):
    d.rectangle([SX(sx)-7, SZ(22), SX(sx)+7, SZ(0)], fill=(72,76,84), outline=DARK, width=1)
d.rectangle([SX(42), SZ(30), SX(235), SZ(22)], fill=(226,205,160,175), outline=TAN_D, width=3)
text(d, SX(138), SZ(26), '支架底板 8（z=22–30）', 11, TAN_D, True, 'mm')
circle(d, SX(76), SZ(52), 6.8*Z, fill=(255,255,255), outline=INK, width=2)
circle(d, SX(76), SZ(52), 3.2*Z, fill=(190,196,204), outline=INK, width=1)
text(d, SX(76)+28, SZ(52)-6, '镜头 z=52', 11, INK, True, 'lm')
# h dim and clearance
dim_v(d, SZ(22), SZ(0), SX(130), 'h=22', 11, GREEN_D, 'left')
text(d, SX(142), SZ(10), '净空 22', 10, GREEN_D, True, 'lm')
# total height
dim_v(d, SZ(70), SZ(0), SX(246), '总高 70', 11, DIM, 'left')
dashed(d, (SX(42), SZ(70)), (SX(246), SZ(70)), GREY, 1, 6, 4)
# labels
text(d, SX(114), SZ(-24)+6, 'Ø25 万向轮', 11, INK, True, 'lm')
arrow(d, (SX(114)-4, SZ(-24)+12), (SX(82), SZ(-24)+6), INK, 1, 5)
text(d, SX(114), SZ(-24)+24, '安装高 33', 11, BLUE_D, False, 'lm')
text(d, BX0-4, 736, 'h=22 → 镜头 z=52、总高 70；h=10–15 → z=40–45、总高 58–63（图中 h=22）', 11, INK)
text(d, BX0-4, 760, '红块 = 后 2 孔螺母/头，高出底板上表面 5–6；h=22 时净空约 16–17', 11, RED)
text(d, BX0-4, 784, '万向轮转动件在车底板下方；上方只有固定螺母，M3 螺柱不会挡转向', 11, INK)

# ================= Panel C: notes ==================
d.line([36, 820, W-36, 820], fill=GREY)
text(d, 42, 834, 'C  三轮布局核对与纠正（按车底板/支架尺寸计算；万向轮规格取自你给的图片）', 17, INK, True)
LF = 14.5; LH = 27
def col(x, y0, items):
    y = y0
    for it in items:
        if it.startswith('#'):
            text(d, x, y, it[1:], 16, INK, True); y += 30
        else:
            text(d, x, y, it, LF, INK if not it.startswith('!') else RED); y += LH
left = [
    '#① 万向轮孔位（推荐 24 沿 X / 30 沿 Y）',
    '• 车底板原万向轮/牛眼轮孔：X=52.5/75.5（23）、Y=11.1/40.1（29）。',
    '• 新万向轮 30×24 旋转后：X=52/76、Y=10.6/40.6，每孔仅偏 0.5；',
    '  M3 + 垫片可装；M4 不能直接穿 Ø3.5 孔，需扩到 ≈4.2 或换 M3。',
    '• 底板 38×32（30 孔距沿 Y）→ X≈48..80、Y≈6.6..44.6，',
    '  中心 X=64 / Y≈25.6；并不是“X=45..83、Y=32..38”。',
    '• 若 30 沿 X：孔 X=49/79、Y=13.6/37.6，与底板 23×29 差',
    '  3.5 / 2.5，需重新钻孔，不推荐。',
    '#② 高度：33 vs 32.5（差 0.5）',
    '• 万向轮安装高 33、Ø65 驱动轮半径 32.5：同贴底盘下表面时，',
    '  驱动轮会离地约 0.5。',
    '!• 调平：0.5 垫片垫在驱动电机支架下（让驱动轮下降 0.5），或把',
    '  万向轮安装面向上让 0.5（磨低/沉台）；不要垫在万向轮底板下。',
    '• 实测轮胎压缩/轮径后再定；先静态检查两驱动轮 + 万向轮同时着地。',
]
right = [
    '#③ 与 v6.3.2 支架的干涉（已按尺寸核对）',
    '• 前装支架名义 y=16.4–54.4（加强耳到 14.8–56.0）覆盖万向轮底板后半；',
    '  前 2 孔 y=10.6 在支架前缘外，可先装/后装。',
    '• 后 2 孔 y=40.6 在支架下：螺母/头高出底板上表面约 5–6；',
    '  M3 螺柱 h=22 → 净空约 16–17（10–15 柱 → 4–9）；不必开 Ø8–10 避让孔。',
    '  （开孔会切到 IMU 托盘支撑条下方；除非坚持 h=0 直锁。）',
    '• 内/外柱 X=36/92、12/116 距万向轮底板边 ≥12；转动件在',
    '  底板下方，上方只有固定螺母 → 不存在“转向扫柱”，柱不用外移。',
    '• 后组安装会盖住 370/6612 驱动区；三轮布局推荐前装 + h=22。',
    '#④ 安装顺序 / 提醒',
    '• 先锁万向轮后 2 孔（支架下）→ 前 2 孔 → 4×M3 螺柱 h=22 → 支架 → 相机。',
    '• 镜头 z=30+h（h=22→52），总高 48+h（70）；量实际板厚/柱高。',
    '• 前螺丝头 y≈10.6 贴近巡线槽（y=4.4–8.2）：确认巡线板不碰；',
    '  必要时薄头/沉头或把巡线板垫高。',
    '• 模型 v6.3.2：8×M3 双面垫片槽（顶 Ø7.4×1.6 + 底 Ø7.4×0.4）+ Ø11.2 加强耳；孔位为图片拟合，',
    '  打印前请用卡尺/纸样复核；h=10–15 时镜头 z=40–45。',
]
col(42, 876, left)
col(918, 876, right)

im.save(OUT)
print('saved', OUT, im.size)
