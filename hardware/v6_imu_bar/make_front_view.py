# -*- coding: utf-8 -*-
"""v6 IMU 小压板版：相机立板 + IMU 托盘正视尺寸示意图（单位 mm）。"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_front_dims.png')
W, H = 1800, 1150
PAPER = (250, 248, 242); INK = (34, 34, 38); DIM = (38, 78, 160); RED = (188, 40, 40)
GREEN = (56, 130, 88); GREEN_D = (30, 86, 56); TAN = (214, 180, 92); TAN_D = (105, 84, 38)
BLUE = (70, 120, 190); GREY = (120, 120, 124)
FR = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FB = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

def font(size, bold=False):
    p = FB if bold else FR
    if os.path.exists(p):
        try: return ImageFont.truetype(p, size)
        except Exception: pass
    return ImageFont.load_default()

def text(d, x, y, s, size=15, fill=INK, bold=False, anchor='la'):
    d.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)

def rect(d, x0, y0, x1, y1, fill=None, outline=None, width=1):
    d.rectangle([min(x0,x1), min(y0,y1), max(x0,x1), max(y0,y1)], fill=fill, outline=outline, width=width)

def dashed(d, p1, p2, fill=GREY, width=1, dash=8, gap=5):
    import math
    x1,y1=p1; x2,y2=p2; L=math.hypot(x2-x1,y2-y1)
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

def dim_h(d, x1, x2, y, label, size=14, color=DIM, above=True):
    d.line([x1,y-5,x1,y+5], fill=color, width=1); d.line([x2,y-5,x2,y+5], fill=color, width=1)
    arrow(d,(x1,y),(x2,y),color,2,6); arrow(d,(x2,y),(x1,y),color,2,6)
    text(d,(x1+x2)/2, y-6 if above else y+6, label, size, color, False, 'mb' if above else 'mt')

def dim_v(d, y1, y2, x, label, size=14, color=DIM, side='right'):
    d.line([x-5,y1,x+5,y1], fill=color, width=1); d.line([x-5,y2,x+5,y2], fill=color, width=1)
    arrow(d,(x,y1),(x,y2),color,2,6); arrow(d,(x,y2),(x,y1),color,2,6)
    text(d, x+8 if side=='right' else x-8, (y1+y2)/2, label, size, color, False, 'lm' if side=='right' else 'rm')

im=Image.new('RGB',(W,H),PAPER); d=ImageDraw.Draw(im)
S=10.0; cx0=900.0; y0=900.0
def sx(x): return cx0 + x*S
def sy(z): return y0 - z*S

text(d,36,22,'v6.3.3 相机立板 + IMU 托盘 正视图（整组+4：镜头 z=30/立板48/槽前14.5–18.0·后12.0–15.5；单位 mm）',28,INK,True)
text(d,36,64,'主体外廓 128×38×48 标称（车架版；加强耳前后各凸1.6 → 最大深度41.2）；8×M3 顶面垫片沉台（底面全平）X=±52/±28、Y=+4/-26',14,DIM)
text(d,36,88,'（Ø3.6通孔+顶Ø7.4×1.6；底面全平）；镜头/立板/排线槽整组 +4；IMU旋转90°（宽间隙）；从镜头正前方看，+X 向右为工程图约定（左右镜像）',14,DIM)
d.line([36,116,W-36,116], fill=GREY)

# 底板
rect(d, sx(-64), sy(8), sx(64), sy(0), TAN, TAN_D, 2)
text(d, sx(-62), sy(3.5), '底板 128×38×8（车架版；8×M3 顶面沉台+底面全平，前/后加强耳凸1.6）', 13, TAN_D)
# 车架孔在正视图的投影（沿 Y 的孔，画在底板内示意）
for hx in (-52,-28,28,52):
    dashed(d, (sx(hx), sy(8)), (sx(hx), sy(0)), DIM, 1, 4, 3)

# 两片立板 + 相机 PCB 占位
for cx in (-40,40):
    # 立板 z=6..44（顶部44；底部6与底板重叠）
    rect(d, sx(cx-17), sy(48), sx(cx+17), sy(6), TAN, TAN_D, 2)
    # 相机 PCB 占位 25宽 x 24高，中心 z=30（整组 +4）
    rect(d, sx(cx-12.5), sy(42), sx(cx+12.5), sy(18), (225,240,228), GREEN, 2)
    # 镜头
    d.ellipse([sx(cx)-24, sy(30)-24, sx(cx)+24, sy(30)+24], fill=PAPER, outline=GREY, width=2)
    d.ellipse([sx(cx)-10, sy(30)-10, sx(cx)+10, sy(30)+10], fill=(120,140,160), outline=INK, width=1)
    # 4 个螺丝孔/长圆孔（21 横 x 13.25 竖）
    for dx in (-10.5,10.5):
        for dz in (-6.625,6.625):
            x=sx(cx+dx); y=sy(30+dz)
            d.ellipse([x-9,y-18,x+9,y+18], fill=PAPER, outline=DIM, width=2)
            d.line([x-14,y,x+14,y], fill=DIM, width=1)
    # 排线斜槽：前口 z10.5..14.0，宽16；后口虚线 z8.0..11.5（与旧版一致）
    rect(d, sx(cx-8), sy(18.0), sx(cx+8), sy(14.5), (60,60,68), INK, 1)
    dashed(d, (sx(cx-8), sy(15.5)), (sx(cx+8), sy(12.0)), DIM, 1, 6, 4)
    text(d, sx(cx), sy(16.2), '前口 14.5–18', 10, PAPER, False, 'ma')

# IMU 托盘（旋转90°；宽间隙版：托盘X±9.27/Y±9.17；板X±7.67/Y±7.57；凸台x±11.35；小压板x±13.25；排针两排y=cy±5沿X）
rect(d, sx(-11.35), sy(12.2), sx(11.35), sy(8), None, TAN_D, 1)
rect(d, sx(-9.27), sy(12.2), sx(9.27), sy(8), None, TAN_D, 2)
rect(d, sx(-7.67), sy(12.2), sx(7.67), sy(11), (225,240,228), GREEN_D, 1)
rect(d, sx(-13.25), sy(15.2), sx(13.25), sy(12.2), None, BLUE, 2)
for px in (-6.35, -3.81, -1.27, 1.27, 3.81, 6.35):
    dashed(d, (sx(px), sy(12.2)), (sx(px), sy(20.7)), GREY, 1, 4, 4)
for px in (-9.75, 9.75):
    dashed(d, (sx(px), sy(15.2)), (sx(px), sy(0)), BLUE, 1, 3, 5)
text(d, sx(0), sy(22.0), 'IMU 托盘/小压板（旋转90°；虚线=长针/螺钉）', 11, GREEN_D, False, 'ma')

# 尺寸
dim_h(d, sx(-40), sx(40), 360, '基线 80（两镜头中心距）', 15, RED, True)
dim_h(d, sx(-64), sx(64), 980, '底板 128', 14, DIM, True)
dim_v(d, sy(48), sy(0), sx(-64)-60, '总高 48', 14, DIM, 'left')
dim_v(d, sy(30), sy(0), sx(-64)-130, '镜头中心 z=30', 14, RED, 'left')
dim_v(d, sy(42), sy(18), sx(0)+120, 'PCB 高 24', 13, GREEN_D, 'right')
dim_h(d, sx(-50.5), sx(-29.5), 420, '孔距 X 21', 13, DIM, True)
dim_v(d, sy(36.625), sy(23.375), sx(-23)-10, '13.25', 12, DIM, 'right')
text(d, sx(-17)-5, sy(56), '立板 34×38（z=6..48）', 13, TAN_D, False, 'ma')
d.line([sx(-40), sy(48), sx(-40), sy(53)], fill=TAN_D, width=1)
text(d, sx(40), 390, '每个立板 4×M2 长圆孔', 13, DIM, False, 'ma')

# 注释
notes=[
 '绿色：相机 PCB 占位（25 宽 × 24 高，中心 z=30，整组 +4）；灰色圆：镜头中心（x=±40，基线 80）；实际 STL 只含支架本体，不含相机板。',
 '相机板四个孔：x=±40±10.5，z=30±6.625（21×13.25）；M2 长圆孔在 Z 向 ±0.6 容忍 13.0–13.6。',
 '排线斜槽：宽 16；前口 z=14.5–18.0，后口 z=12.0–15.5（整组 +4；槽顶对齐板下沿 z=18.0）；口沿 R1.4；相对镜头中心距离同旧版。',
 'IMU 托盘旋转90°、宽间隙版：内腔 X±8.07/Y±7.97（单边间隙0.40）；外廓 X±9.27/Y±9.17；凸台x±11.35；小压板 x±13.25、z12.2–15.2。',
 '板X15.34×Y15.14，板底z11/板顶z12.2；排针两排 y=托盘中心±5、沿X（x=±1.27/±3.81/±6.35）；短针3.2穿板后伸出约2.0→Ø2.0深4.0盲孔（z5.9–9.9；伸入0.9，孔底余3.1）。',
 '长端6mm朝上；小压板沿X长26.5/沿Y宽6.0；两螺钉x=±9.75连线沿X∥相机基线80；支撑条只托板边1.2（y=6.37–7.57）。',
 '车架版：底板 128×38×8（+8×Ø11.2 加强耳，最大 128×41.2×8），前角 3×3 倒角；8×M3 顶面垫片沉台（Ø3.6 通孔+顶Ø7.4×1.6；底面全平）X=±52/±28、Y=+4/-26。',
 '对准 128×195 车底板 24×30 孔组，适配 M3 六角母-母 22mm 螺柱+M3×14/M3×8；装法见 camera_mount_80_v633_washer_pockets.png。IMU 托盘/压板仍从 z=8 起，不随相机/槽 +4。',
]
yy=990
for s in notes:
    text(d,50,yy,s,11,INK); yy+=19
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)
