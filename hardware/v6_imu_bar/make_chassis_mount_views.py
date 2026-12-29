# -*- coding: utf-8 -*-
"""v6.3.2 车架安装示意图：128×195 小车底板（24×30 孔组）+ 支架 8×M3 双面垫片槽 / 加强耳 / 22mm 螺柱抬高方案。"""
import os, math, re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_chassis_mount.png')
W, H = 1800, 1370
PAPER = (250, 248, 242); INK = (34, 34, 38); DIM = (38, 78, 160); RED = (188, 40, 40)
GREEN = (56, 130, 88); GREEN_D = (30, 86, 56); TAN = (226, 205, 160); TAN_D = (112, 84, 36)
BLUE = (52, 112, 186); GREY = (125, 125, 130); LTGREY = (232, 232, 235); STEEL = (175, 180, 188)
BOARD = (252, 251, 247)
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

def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1):
    d.rectangle([min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1)], fill=fill, outline=outline, width=width)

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

def dim_h(d, x1, x2, y, label, size=11, color=DIM, above=True):
    d.line([x1,y-5,x1,y+5], fill=color, width=1); d.line([x2,y-5,x2,y+5], fill=color, width=1)
    arrow(d,(x1,y),(x2,y),color,2,6); arrow(d,(x2,y),(x1,y),color,2,6)
    text(d,(x1+x2)/2, y-7 if above else y+7, label, size, color, False, 'mb' if above else 'mt')

def dim_v(d, y1, y2, x, label, size=11, color=DIM, side='left'):
    d.line([x-5,y1,x+5,y1], fill=color, width=1); d.line([x-5,y2,x+5,y2], fill=color, width=1)
    arrow(d,(x,y1),(x,y2),color,2,6); arrow(d,(x,y2),(x,y1),color,2,6)
    text(d, x-8 if side=='left' else x+8, (y1+y2)/2, label, size, color, False, 'rm' if side=='left' else 'lm')

def marker(d, x, y, n, color=RED, r=10):
    d.ellipse([x-r,y-r,x+r,y+r], fill=color)
    text(d, x, y, str(n), 11, PAPER, True, 'mm')

def circle(d, x, y, r, fill=None, outline=None, width=2):
    d.ellipse([x-r,y-r,x+r,y+r], fill=fill, outline=outline, width=width)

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

im = Image.new('RGB', (W, H), PAPER); d = ImageDraw.Draw(im)
text(d, 36, 18, 'v6.3.2 车架安装图：128×195 小车底板上的 24×30 孔组 → 支架 8×M3 双面垫片槽 + 加强耳', 28, INK, True)
text(d, 36, 62, '底板标称 128×38×8（+8×Ø11.2 加强耳，最大 128×41.2×8）：Ø3.6 通孔 + 顶面 Ø7.4×1.6 / 底面 Ø7.4×0.4 垫片槽（中间余 6.0）；适配 M3 六角母-母 22mm 螺柱 + M3×14 上 / M3×8 或 M3×5 下；单位 mm', 14, DIM)
d.line([36, 94, W-36, 94], fill=GREY)

# ================= Panel A: chassis top view =================
AX, AY, S = 64.0, 225.0, 4.4
def CX(x): return AX + x * S
def CY(y): return AY + y * S
text(d, AX, 118, 'A  小车底板俯视：推荐前组安装（车头朝上；底板 y=16.4–54.4）', 17, INK, True)
# front arrow
arrow(d, (CX(64), AY-26), (CX(64), AY-62), RED, 2, 7)
text(d, CX(64)+14, AY-64, '车头 / 前方（镜头朝前）', 12, RED, True, 'la')
# board outline (schematic)
board = [(14.7,0),(113.3,0),(128,20.5),(128,182),(119,195),(9,195),(0,182),(0,20.5)]
d.polygon([(CX(x),CY(y)) for x,y in board], fill=BOARD, outline=INK)
# slots / features on chassis
# line tracker slot 54 at y~4..8
rect(d, CX(37), CY(4.4), CX(91), CY(8.2), fill=(238,238,240), outline=GREY, width=2)
text(d, CX(64), CY(6.3), '巡线槽 54（露出）', 10, GREY, False, 'mm')
# caster holes 23x29: x=52.5/75.5, y=11.1/40.1
for hx in (52.5,75.5):
    for hy in (11.1,40.1):
        circle(d, CX(hx), CY(hy), 2.0*S, fill=(255,255,255), outline=BLUE, width=2)
# TT motor holes 14x16: x=24,104 and 10,118? actually 64±40=24,104; 64±54=10,118; y=27.4,43.3
for hx in (24,104,10,118):
    for hy in (27.4,43.3):
        dashed(d, (CX(hx)-7,CY(hy)-7), (CX(hx)+7,CY(hy)+7), GREY, 1, 3, 2)
        dashed(d, (CX(hx)-7,CY(hy)+7), (CX(hx)+7,CY(hy)-7), GREY, 1, 3, 2)
# 370 motor holes at rear x=24,104,10,118 y=149.2,165.2
for hx in (24,104,10,118):
    for hy in (149.2,165.2):
        dashed(d, (CX(hx)-6,CY(hy)-6), (CX(hx)+6,CY(hy)+6), (160,160,165), 1, 3, 2)
        dashed(d, (CX(hx)-6,CY(hy)+6), (CX(hx)+6,CY(hy)-6), (160,160,165), 1, 3, 2)
# rear 24x30 group (backup) x=12,36,92,116 y=142.3,172.3
for hx in (12,36,92,116):
    for hy in (142.3,172.3):
        circle(d, CX(hx), CY(hy), 2.0*S, fill=(255,255,255), outline=BLUE, width=2)
text(d, CX(64), CY(157.0), '后组 24×30（备选，同孔距）', 11, BLUE, True, 'mm')
# 加强耳（8×Ø11.2）先画在底板下面，使耳/前后各凸 1.6mm 可见
front_holes = [(64 + lx, 24.4 - ly) for lx in (-52, -28, 28, 52) for ly in (4, -26)]
for hx, hy in front_holes:
    circle(d, CX(hx), CY(hy), 5.6*S, fill=TAN, outline=TAN_D, width=2)
# base footprint at front: x=0..128, y=16.4..54.4, 3mm front corner chamfer
base_poly = [(3,16.4),(125,16.4),(128,19.4),(128,54.4),(0,54.4),(0,19.4)]
d.polygon([(CX(x),CY(y)) for x,y in base_poly], fill=(239,224,190), outline=TAN_D)
# fix outline width
d.line([(CX(3),CY(16.4)),(CX(125),CY(16.4)),(CX(128),CY(19.4)),(CX(128),CY(54.4)),(CX(0),CY(54.4)),(CX(0),CY(19.4)),(CX(3),CY(16.4))], fill=TAN_D, width=2)
# camera plates x=7..41 / 87..121, y~24.4..30.4; lens at x=24/104, y~20
for px in (7,87):
    rect(d, CX(px), CY(24.4), CX(px+34), CY(30.4), fill=(214,186,126), outline=TAN_D, width=1)
for lx in (24,104):
    circle(d, CX(lx), CY(20.2), 4.6, fill=(246,246,248), outline=GREEN_D, width=2)
    circle(d, CX(lx), CY(20.2), 2.2, fill=(190,215,245), outline=GREEN_D, width=1)
text(d, CX(64), CY(12.1), '前组 24×30 孔（用）；镜头 x=24/104，基线 80', 10, RED, True, 'mm')
# IMU tray x=54.7..73.3 y=33.2..51.5
rect(d, CX(54.7), CY(33.2), CX(73.3), CY(51.5), fill=(245,236,208), outline=TAN_D, width=1)
text(d, CX(64), CY(42.0), 'IMU 托盘', 10, TAN_D, True, 'mm')
# under-base occupied features note / rear area note
text(d, CX(64), CY(59.5), '支架下方：前部 TT 电机孔 + 万向轮下排孔（装这些件时用 M3 柱抬高让开）', 10, GREY, False, 'mm')
text(d, CX(64), CY(120.0), '后部：370/520/310 电机与 6612 驱动区（前组安装时不占用）', 11, GREY, False, 'mm')
# hidden caster lower holes under base
for hx in (52.5,75.5):
    circle(d, CX(hx), CY(40.1), 2.0*S, fill=(255,255,255), outline=BLUE, width=1)
    dashed(d, (CX(hx)-2.4*S,CY(40.1)-2.4*S), (CX(hx)+2.4*S,CY(40.1)+2.4*S), BLUE, 1, 3, 2)
    dashed(d, (CX(hx)-2.4*S,CY(40.1)+2.4*S), (CX(hx)+2.4*S,CY(40.1)-2.4*S), BLUE, 1, 3, 2)
# front 24x30 mounting holes (red): Ø7.4 沉台 + Ø3.6 通孔
for hx, hy in front_holes:
    circle(d, CX(hx), CY(hy), 3.7*S, fill=(255,246,232), outline=RED, width=2)
    circle(d, CX(hx), CY(hy), 1.8*S, fill=(255,255,255), outline=RED, width=2)
    circle(d, CX(hx), CY(hy), 0.55*S, fill=RED)
# markers
marker(d, CX(48), CY(20.4), 1, RED, 9)
marker(d, CX(24)+0, CY(20.2)-14, 2, GREEN_D, 9)
marker(d, CX(75.5)+16, CY(40.1), 3, BLUE, 9)
marker(d, CX(96), CY(6.3), 4, GREY, 9)
marker(d, CX(64)+0, CY(42.0)+18, 5, TAN_D, 9)
marker(d, CX(116)+16, CY(172.3), 6, BLUE, 9)
# panel A footnote
text(d, AX, 1090, '①前组 24×30 孔（本次使用） ②镜头基线 80 ③万向轮下排孔被支架盖住 ④巡线槽露出 ⑤IMU 托盘 ⑥后组备选孔', 11, GREY)

# ================= Panel B: base local hole pattern =================
BX, BY, Sb = 760.0, 205.0, 4.6
def BXp(lx): return BX + (lx + 64.0) * Sb
def BYp(ly): return BY + (8.0 - ly) * Sb
text(d, 690, 120, 'B  支架底面本地坐标（前缘 Y=+8，后缘 Y=-30；加强耳到 +9.6 / -31.6）', 17, INK, True)
# 加强耳先画（在底板下面），底板多边形再覆盖内侧
for lx in (-52, -28, 28, 52):
    for ly in (4, -26):
        circle(d, BXp(lx), BYp(ly), 5.6*Sb, fill=(239,224,190), outline=TAN_D, width=2)
bp = [(-61,8),(61,8),(64,5),(64,-30),(-64,-30),(-64,5)]
d.polygon([(BXp(x),BYp(y)) for x,y in bp], fill=(239,224,190), outline=TAN_D)
d.line([(BXp(-61),BYp(8)),(BXp(61),BYp(8)),(BXp(64),BYp(5)),(BXp(64),BYp(-30)),(BXp(-64),BYp(-30)),(BXp(-64),BYp(5)),(BXp(-61),BYp(8))], fill=TAN_D, width=2)
for lx in (-52,-28,28,52):
    for ly in (4,-26):
        circle(d, BXp(lx), BYp(ly), 3.7*Sb, fill=(255,246,232), outline=RED, width=2)
        circle(d, BXp(lx), BYp(ly), 1.8*Sb, fill=(255,255,255), outline=RED, width=2)
        circle(d, BXp(lx), BYp(ly), 0.55*Sb, fill=RED)
# labels of x coords (chassis) below
for lx, chx in ((-52,12),(-28,36),(28,92),(52,116)):
    text(d, BXp(lx), BYp(-30)+10, f'x={chx}', 10, DIM, True, 'ma')
text(d, 744, BYp(9.6)-4, '前缘 Y=+8（耳到 +9.6）', 11, TAN_D, True, 'ra')
text(d, 744, BYp(-31.6)+4, '后缘 Y=-30（耳到 -31.6）', 11, TAN_D, True, 'ra')
# dims
dim_h(d, BXp(-52), BXp(-28), BYp(4)-22, '24', 10, RED, True)
dim_h(d, BXp(-64), BXp(-52), BYp(-30)+34, '12', 10, TAN_D, False)
dim_v(d, BYp(8), BYp(4), BXp(64)+20, '4', 10, TAN_D, 'right')
dim_v(d, BYp(4), BYp(-26), BXp(64)+20, '30', 10, RED, 'right')
dim_v(d, BYp(-26), BYp(-30), BXp(64)+20, '4', 10, TAN_D, 'right')
text(d, 690, 420, '孔：X=±52 / ±28（即车底板 x=12/36/92/116）；Y=+4 / -26；8×M3 双面垫片槽 = Ø3.6 通孔 + 顶 Ø7.4×1.6 + 底 Ø7.4×0.4 + Ø11.2 加强耳', 11, INK, True)
text(d, 690, 444, '槽外壁 1.9，中间余板厚 6.0；外侧 4 孔（X=±52，x=12/116）建议装 22mm 六角母-母螺柱（或 10–15mm 柱）；内侧 4 孔可空或补螺丝；前角 3×3 倒角。', 10, DIM)
text(d, 690, 480, '前组安装：把支架前缘放到车底板 y≈16.4 → 孔落 y≈20.4 / 50.4（x=12/36/92/116）', 12, INK)
text(d, 690, 504, '后组安装：把支架前缘放到 y≈138.3 → 孔落 y≈142.3 / 172.3（同 8 孔；相机仍朝前）', 12, INK)
text(d, 690, 528, '孔距 24（内/外）× 30（前后排）；前/后缘各留 4mm，加强耳再凸 1.6；车底板孔 Ø3.5；M3 通孔 Ø3.6 留 0.6 余量', 10, DIM)

# ================= Panel C: side elevation =================
text(d, 690, 566, 'C  侧面安装高度（沿 +X 看；左=车头；图示 h=22：M3 六角母-母 22mm 螺柱）', 18, INK, True)
text(d, 690, 590, '底板 128×38×8（加强耳前后各凸1.6）；双面垫片槽 顶1.6/底0.4（中间余6.0）；h=22 时镜头 z≈52、总高≈70（底垫片凸出另加0.1–0.5）；直接锁 h=0：≈30 / 48', 11, DIM)
SY0, Ss = 1040.0, 5.4
def CXY(y): return 735.0 + y * Ss
def CZ(z): return SY0 - z * Ss
# chassis plate y=0..80, z=-3..0
rect(d, CXY(0), CZ(0), CXY(80), CZ(-3), fill=(214,214,218), outline=GREY, width=2)
text(d, CXY(66), CZ(-3)+8, '车底板（厚以实物为准，图示 3mm）', 10, GREY, True, 'la')
# caster below at y~25
circle(d, CXY(25), CZ(-14), 8, fill=(240,240,242), outline=GREY, width=2)
text(d, CXY(25)+12, CZ(-13), '万向轮（底板下方）', 9, GREY, False, 'lm')
# raised base: h=22, z=22..30, y=16.4..54.4; ears 14.8..16.4 and 54.4..56.0
h = 22.0
rect(d, CXY(14.8), CZ(30), CXY(16.4), CZ(22), fill=(226,205,160), outline=TAN_D, width=1)
rect(d, CXY(54.4), CZ(30), CXY(56.0), CZ(22), fill=(226,205,160), outline=TAN_D, width=1)
rect(d, CXY(16.4), CZ(30), CXY(54.4), CZ(22), fill=(226,205,160), outline=TAN_D, width=2)
text(d, CXY(35.0), CZ(26.0), '底板 128×38×8', 9, TAN_D, True, 'mm')
# 双面垫片槽（示意）：顶 1.6 / 底 0.4
for sy in (20.4, 50.4):
    rect(d, CXY(sy)-20, CZ(30), CXY(sy)+20, CZ(28.4), fill=PAPER, outline=None)
    rect(d, CXY(sy)-20, CZ(22.4), CXY(sy)+20, CZ(22), fill=PAPER, outline=None)
    d.line([CXY(sy)-20, CZ(28.4), CXY(sy)+20, CZ(28.4)], fill=TAN_D, width=1)
    d.line([CXY(sy)-20, CZ(22.4), CXY(sy)+20, CZ(22.4)], fill=TAN_D, width=1)
# standoffs at y=20.4 and 50.4, z=0..22 (hex M3 female-female)
for sy in (20.4, 50.4):
    rect(d, CXY(sy)-15, CZ(22), CXY(sy)+15, CZ(0), fill=STEEL, outline=(95,100,108), width=1)
    d.line([(CXY(sy), CZ(22)), (CXY(sy), CZ(0))], fill=(70,74,82), width=2)
    # bottom screw from under chassis into standoff (head below chassis z=-3)
    rect(d, CXY(sy)-7, CZ(-3)-7, CXY(sy)+7, CZ(-3), fill=(70,74,82), outline=None)
    d.line([(CXY(sy), CZ(-4)), (CXY(sy), CZ(5))], fill=(70,74,82), width=2)
    # top screw M3x14 + washer seated on top counterbore floor (z=28.4) into standoff
    rect(d, CXY(sy)-19, CZ(29.2), CXY(sy)+19, CZ(28.4), fill=(246,246,248), outline=GREY, width=1)
    rect(d, CXY(sy)-7, CZ(31.5), CXY(sy)+7, CZ(29.2), fill=(70,74,82), outline=None)
    d.line([(CXY(sy), CZ(29.2)), (CXY(sy), CZ(15.5))], fill=(70,74,82), width=2)
text(d, CXY(50.4)+22, CZ(36.0), '上：M3×14+垫片', 9, DIM, True, 'la')
text(d, CXY(50.4)+19, CZ(14.0), '22mm 螺柱', 9, DIM, True, 'la')
text(d, CXY(50.4)+19, CZ(5.0), '下：M3×8（薄底板 M3×5）', 9, DIM, True, 'la')
text(d, CXY(20.4)-20, CZ(10.0), 'M3 柱', 9, DIM, True, 'ra')
# camera plate & lens at raised height: plate local z=6..48 -> 28..70; lens z=30+22=52
rect(d, CXY(24.4), CZ(70), CXY(30.4), CZ(28), fill=(214,186,126), outline=TAN_D, width=2)
circle(d, CXY(20.2), CZ(52), 11, fill=(246,246,248), outline=GREEN_D, width=2)
circle(d, CXY(20.2), CZ(52), 5, fill=(190,215,245), outline=GREEN_D, width=1)
text(d, CXY(30.4)+8, CZ(64), '相机立板 34×38', 9, TAN_D, True, 'la')
text(d, CXY(20.2)-16, CZ(52)-14, '镜头中心 z=52', 10, RED, True, 'rm')
dashed(d, (CXY(0), CZ(52)), (CXY(64), CZ(52)), RED, 1, 6, 4)
# IMU tray raised: z=30..37.2
rect(d, CXY(33.2), CZ(37.2), CXY(51.5), CZ(30), fill=(245,236,208), outline=TAN_D, width=1)
text(d, CXY(42.3), CZ(33.6), 'IMU', 9, TAN_D, True, 'mm')
# dimensions
dim_v(d, CZ(22), CZ(0), CXY(8), 'h=22', 10, DIM, 'left')
dim_v(d, CZ(70), CZ(0), CXY(70), '总高 70（h=22）', 9, GREY, 'right')
dim_v(d, CZ(48), CZ(0), CXY(74), '直接锁 48', 9, GREY, 'right')
# clearance
arrow(d, (CXY(35), CZ(0)-2), (CXY(35), CZ(22)+2), GREEN_D, 2, 5)
text(d, CXY(35)-8, CZ(16), '净空 22', 9, GREEN_D, True, 'rm')
text(d, CXY(35)-8, CZ(11), '让开万向轮螺母/头 5–6', 9, GREEN_D, False, 'rm')
text(d, CXY(35)-8, CZ(6), '（10–15mm 柱净空 4–9）', 8, GREEN_D, False, 'rm')

# ================= Bottom notes =================
d.line([36, 1128, W-36, 1128], fill=GREY)
notes = [
 '孔位来源：2026-12-26 两张 128×195 底板图复核（像素拟合 ±0.2mm）：前组 24×30 孔 x≈12/36/92/116、y≈20.4/50.4；后组同 x、y≈142.3/172.3。',
 'v6.3.2 底板固定：8×M3 双面垫片槽 = Ø3.6 通孔 + 顶面 Ø7.4×1.6 + 底面 Ø7.4×0.4（中间余 6.0；实测垫片 OD≈7/ID≈4/厚<1）；孔心距前后缘仅4mm，故加 Ø11.2 加强耳（前后各凸1.6，最大外形128×41.2；槽外壁1.9）。',
 '前组安装：支架名义前缘对车底板 y≈16.4 → 孔 y≈20.4/50.4；加强耳最前缘约 y≈14.8（仍在车底板轮廓内）；镜头 y≈20、基线80、巡线槽54露出；支架盖住前部 TT 电机孔/万向轮下排孔。',
 '当前方案：M3 六角母-母 22mm 螺柱在底板下方；上方 M3×14+顶/底垫片拧入柱上端（入柱 6.2–7.0mm，需柱内螺纹≥7.5 或通孔；不够则改 M3×12 入柱 4.2–5.0）；下方穿过车底板（按3mm）拧入柱下端：M3×8 入柱约5mm；M3×5 仅车底板≤2mm 时够 3mm（3mm 底板只剩2mm 偏短）。h=22 名义镜头 z≈52、总高≈70、净空22；底垫片凸出 0.1–0.5mm，实际再 +0.1–0.5。',
 '后组备选：支架前缘对 y≈138.3 → 孔 y≈142.3/172.3；相机仍朝前、前部全露出；但盖住后部370电机/6612驱动区，同样需柱抬高。',
 '注意：垫片槽/加强耳按手工测量设计；打印前复核垫片 OD/厚、螺柱对边与内螺纹深度、车底板厚度/孔位，纸样对孔试装；直接穿车底板+螺母也可用 M3×14（底板3mm/垫片0.5–0.9/螺母2.4 需 12.4–13.2mm），h=0 时镜头≈30/总高≈48；模型 camera_mount.scad（chassis_mount=1 默认）。',
]
yy = 1144
for sline in notes:
    for ln in wrap_text(d, sline, font(11), W - 84):
        text(d, 40, yy, ln, 11, INK)
        yy += 22

# legend line
text(d, 40, 1318, '图例：红=本次使用的 8×M3 双面垫片槽孔（顶 Ø7.4×1.6 / 底 Ø7.4×0.4 / Ø3.6 通孔；车底板已有 24×30 孔组）；浅棕耳=Ø11.2 加强耳；蓝=万向轮 23×29 孔；灰虚线=被支架覆盖的 TT/370 电机孔；绿=镜头/基线。', 11, GREY)

im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
