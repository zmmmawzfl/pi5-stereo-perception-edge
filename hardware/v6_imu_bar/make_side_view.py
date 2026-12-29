# -*- coding: utf-8 -*-
"""v6.3.3 侧视尺寸图：沿 +X 看（x=+40 相机中心面，Y-Z 面）。
镜头/立板/排线槽整组 +4 上移；槽截面与到镜头中心的相对距离同旧版。单位 mm。
"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_side_dims.png')
W, H = 1800, 1200
PAPER = (250, 248, 242); INK = (34, 34, 38); DIM = (38, 78, 160); RED = (188, 40, 40)
GREEN = (56, 130, 88); GREEN_D = (30, 86, 56); TAN = (214, 180, 92); TAN_D = (105, 84, 38)
BLUE = (70, 120, 190); GREY = (120, 120, 124); DARK = (55, 55, 62); STEEL = (175, 180, 188)
LTGREEN = (225, 240, 228); LTGREY = (232, 232, 235)
FR = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FB = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

def font(size, bold=False):
    p = FB if bold else FR
    if os.path.exists(p):
        try: return ImageFont.truetype(p, size)
        except Exception: pass
    return ImageFont.load_default()

def text(d, x, y, s, size=14, fill=INK, bold=False, anchor='la'):
    d.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)

def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1):
    d.rectangle([min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1)], fill=fill, outline=outline, width=width)

def dashed(d, p1, p2, fill=GREY, width=1, dash=8, gap=5):
    x1,y1=p1; x2,y2=p2; L=((x2-x1)**2+(y2-y1)**2)**0.5
    if L<=0: return
    ux,uy=(x2-x1)/L,(y2-y1)/L; t=0.0
    while t<L:
        e=min(t+dash,L); d.line([x1+ux*t,y1+uy*t,x1+ux*e,y1+uy*e], fill=fill, width=width); t+=dash+gap

def arrow(d, p1, p2, fill=DIM, width=2, head=8):
    import math
    d.line([p1[0],p1[1],p2[0],p2[1]], fill=fill, width=width)
    ang=math.atan2(p2[1]-p1[1],p2[0]-p1[0])
    for a in (ang+math.radians(150), ang-math.radians(150)):
        d.line([p2[0],p2[1],p2[0]+head*math.cos(a),p2[1]+head*math.sin(a)], fill=fill, width=width)

def dim_h(d, x1, x2, y, label, size=12, color=DIM, above=True):
    d.line([x1,y-5,x1,y+5], fill=color, width=1); d.line([x2,y-5,x2,y+5], fill=color, width=1)
    arrow(d,(x1,y),(x2,y),color,2,6); arrow(d,(x2,y),(x1,y),color,2,6)
    text(d,(x1+x2)/2, y-6 if above else y+6, label, size, color, False, 'mb' if above else 'mt')

def dim_v(d, y1, y2, x, label, size=11, color=DIM, side='left'):
    d.line([x-5,y1,x+5,y1], fill=color, width=1); d.line([x-5,y2,x+5,y2], fill=color, width=1)
    arrow(d,(x,y1),(x,y2),color,2,6); arrow(d,(x,y2),(x,y1),color,2,6)
    text(d, x-8 if side=='left' else x+8, (y1+y2)/2, label, size, color, False, 'rm' if side=='left' else 'lm')

def marker(d, x, y, n, color=RED, r=10):
    d.ellipse([x-r, y-r, x+r, y+r], fill=color)
    text(d, x, y, str(n), 11, PAPER, True, 'mm')

im = Image.new('RGB', (W, H), PAPER); d = ImageDraw.Draw(im)

text(d, 36, 20, 'v6.3.3 侧视图（沿 +X 看；取 x=+40 相机中心面；Y-Z 剖面）', 28, INK, True)
text(d, 36, 62, '整组 +4 上移：镜头 z=30、立板顶 48、槽前口 14.5–18.0 / 后口 12.0–15.5；底板 128×38×8 + 加强耳前后各凸1.6（最大深41.2）；8×M3 沉头孔 y=+4/-26（虚线）；+Y 镜头前方 →', 15, DIM)
d.line([36, 94, W-36, 94], fill=GREY)

S = 16.0
OX, OZ = 330.0, 920.0
def X(y): return OX + (y + 30.0) * S
def Z(z): return OZ - z * S

arrow(d, (OX-70, OZ+0), (OX+20, OZ+0), DIM, 2, 8)
text(d, OX-70, OZ-24, '+Y（镜头前方）→', 12, DIM, True, 'la')
arrow(d, (OX-95, OZ), (OX-95, OZ-60), DIM, 2, 8)
text(d, OX-110, OZ-75, '+Z', 12, DIM, True, 'la')

# 底板（含前后加强耳：-31.6..+9.6）
rect(d, X(-31.6), Z(8), X(9.6), Z(0), TAN, TAN_D, 2)
rect(d, X(-30), Z(8), X(8), Z(0), TAN, TAN_D, 2)
text(d, X(-28), Z(4.0), '底板 128×38×8（+耳→最大深41.2；8×M3 顶沉台+底平 y=+4/-26）', 10, TAN_D, False, 'lm')
text(d, X(9.6)+8, Z(8.0), '加强耳 Ø11.2×8（前/后各凸1.6）', 10, TAN_D, False, 'lm')
for hy in (4.0, -26.0):
    dashed(d, (X(hy), Z(0)), (X(hy), Z(8)), RED, 1, 4, 3)
# IMU 托盘投影（不随 +4）
rect(d, X(-27.07), Z(15.2), X(-8.73), Z(8.0), None, TAN_D, 2)
dashed(d, (X(-27.07), Z(15.2)), (X(-27.07), Z(8.0)), TAN_D, 1, 5, 4)
dashed(d, (X(-8.73), Z(15.2)), (X(-8.73), Z(8.0)), TAN_D, 1, 5, 4)
dashed(d, (X(-27.07), Z(15.2)), (X(-8.73), Z(15.2)), TAN_D, 1, 5, 4)
text(d, X(-26.2), Z(18.2), 'IMU 托盘投影（不随 +4）', 11, TAN_D, True, 'la')
text(d, X(-26.2), Z(16.7), '（中央 x=±9.27；y=-27.07..-8.73，z=8..15.2）', 10, TAN_D, False, 'la')
# 立板（y=-6..0, z=6..48）；排线槽斜穿（前口 14.5–18.0，后口 12.0–15.5）
rect(d, X(-6), Z(48), X(0), Z(6), TAN, TAN_D, 2)
slot = [(X(0), Z(18.0)), (X(0), Z(14.5)), (X(-6), Z(12.0)), (X(-6), Z(15.5))]
d.polygon(slot, fill=DARK)
d.arc([X(0)-28, Z(18.0)-28, X(0)+28, Z(18.0)+28], 90, 270, fill=PAPER, width=2)
d.arc([X(-6)-28, Z(15.5)-28, X(-6)+28, Z(15.5)+28], 270, 90, fill=PAPER, width=2)
# 相机 PCB（y=1.0..2.5，z=18.0..42.0；24 高；绿色）
rect(d, X(1.0), Z(42.0), X(2.5), Z(18.0), LTGREEN, GREEN, 2)
text(d, X(2.5)+8, Z(40.0), '相机 PCB', 11, GREEN_D, True, 'la')
text(d, X(2.5)+8, Z(38.3), 'z=18.0–42.0（高24）', 10, GREEN_D, False, 'la')
# 镜头示意（中心 z=30）
rect(d, X(2.5), Z(34.0), X(6.8), Z(26.0), LTGREY, GREY, 2)
dashed(d, (X(-6), Z(30.0)), (X(8), Z(30.0)), RED, 1, 7, 5)
d.ellipse([X(6.8)-5, Z(30.0)-5, X(6.8)+5, Z(30.0)+5], fill=PAPER, outline=RED, width=2)
text(d, X(7.2), Z(35.2), '镜头示意（中心 z=30）', 11, RED, True, 'la')

# 标号
marker(d, X(0)+18, Z(16.25), 1, RED)
marker(d, X(-6)-18, Z(13.75), 2, DIM)
marker(d, X(7.3), Z(30.0)-18, 3, GREY)
marker(d, X(1.75)-0, Z(45.0), 4, GREEN_D)
marker(d, X(-17.9), Z(16.2), 5, TAN_D)

# z 尺寸（左侧）
for zz in (48, 30, 18.0, 14.5, 12.0, 8.0, 0):
    x0 = X(-6) if zz >= 14.5 else X(-30)
    dashed(d, (x0, Z(zz)), (250, Z(zz)), GREY, 1, 5, 4)
dim_v(d, Z(48), Z(0), 150, '总高 48', 11, DIM, 'left')
dim_v(d, Z(30), Z(0), 195, '镜头中心 z=30', 11, RED, 'left')
dim_v(d, Z(30), Z(18.0), 240, '12.0', 11, RED, 'left')
dim_v(d, Z(18.0), Z(14.5), 285, '3.5', 10, DARK, 'left')

# y 尺寸（下方）
dim_h(d, X(-30), X(8), 955, '底板深 38（y=-30..+8）', 12, DIM, False)
dim_h(d, X(-6), X(0), 988, '立板厚 6（y=-6..0）', 11, TAN_D, False)
dim_h(d, X(-17.9), X(0), 1021, '托盘中心 y=-17.9 → 前口 y=0', 11, TAN_D, False)

# 右侧对比表
TX = 1120
text(d, TX, 120, '旧版 fpc_down vs v6.3（整组 +4；相对距离不变）', 19, INK, True)
rows = [
 ('项目', '旧版', 'v6.3（整组 +4）', '结论'),
 ('镜头中心 z', '26', '30', '+4'),
 ('立板顶 z', '44', '48', '+4'),
 ('排线槽截面（X×Z）', '16 × 3.5', '16 × 3.5', '相同'),
 ('前口 z', '10.5–14.0', '14.5–18.0', '+4'),
 ('后口 z', '8.0–11.5', '12.0–15.5', '+4'),
 ('相机板下沿 z', '14.0', '18.0', '+4'),
 ('槽顶 ↔ 板下沿', '14.0 ↔ 14.0', '18.0 ↔ 18.0', '齐平（相同）'),
 ('镜头中心 → 槽上沿', '12.0', '12.0', '相同'),
 ('镜头中心 → 前口中心', '13.75', '13.75', '相同'),
 ('镜头中心 → 后口上沿', '14.5', '14.5', '相同'),
 ('槽后口下沿 ↔ 底板顶', '8.0 ↔ 8.0', '12.0 ↔ 8.0', '上移4，离底板4'),
 ('主体总高', '44', '48', '+4'),
 ('IMU 托盘', '无', 'y=-27.07..-8.73', '新增，不随 +4'),
]
colx = [TX, TX+190, TX+320, TX+465]
y = 165
for i, r in enumerate(rows):
    if i == 0:
        rect(d, TX-6, y-6, 1764, y+28, (235, 232, 224), None)
    elif i % 2 == 0:
        rect(d, TX-6, y-6, 1764, y+28, (245, 243, 237), None)
    for j, cell in enumerate(r):
        good = ('相同' in cell) or ('齐平' in cell) or ('+4' == cell) or ('不随' in cell)
        col = INK if i == 0 else (GREEN_D if good else (RED if j == 3 else INK))
        text(d, colx[j], y, cell, 11, col, i == 0, 'la')
    y += 34

# 图例/说明
ly = 1090
notes = [
 '① 前口 14.5–18.0（z 向上）；② 后口 12.0–15.5；口沿 R1.4；槽宽 16 沿 X（本剖面外）。槽高 3.5（上下）与旧版相同。',
 '③ 镜头中心 z=30（x=±40，基线 80；镜头筒/相机板实际外形为示意）；④ 相机 PCB 下沿 z=18.0，与槽前口上沿齐平；⑤ 后部 IMU 托盘投影（不随 +4）。',
 '结论：整组 +4（镜头中心→槽上沿 12.0、→前口中心 13.75、→后口上沿 14.5，与旧版相同）；v6.3.3 底板加 8×M3 顶面沉台（Ø3.6 通孔+Ø7.4×1.6 沉台，y=+4/-26；底面全平）与 Ø11.2 加强耳（最大深 41.2）。',
 '视角：本图沿 +X 看（+Y 镜头前方在右）；A 面板（X-Z）为沿 +Y 的后视剖面；正视图画面左右为镜像；Pin1/轴以实物丝印为准。',
]
for s in notes:
    text(d, 40, ly, s, 11, INK if not s.startswith('视角') else DIM)
    ly += 23

im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
