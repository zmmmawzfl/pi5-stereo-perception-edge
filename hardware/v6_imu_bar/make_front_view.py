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

text(d,36,22,'v6 相机立板 + IMU 托盘 正视图（沿 -Y 看镜头面；固定部分旋转90°；单位 mm）',28,INK,True)
text(d,36,64,'主体外廓 130×38×48；相机立板/孔位沿用旧版，镜头中心/排线槽上移 4；IMU固定部分旋转90°；底部实心无孔',15,DIM)
d.line([36,94,W-36,94], fill=GREY)

# 底板
rect(d, sx(-65), sy(8), sx(65), sy(0), TAN, TAN_D, 2)
text(d, sx(-62), sy(3.5), '底板 130×38×8（底部实心，无孔）', 13, TAN_D)

# 两片立板 + 相机 PCB 占位
for cx in (-40,40):
    # 立板 z=6..48（y=6..48? 顶部48；底部6与底板重叠）
    rect(d, sx(cx-17), sy(48), sx(cx+17), sy(6), TAN, TAN_D, 2)
    # 相机 PCB 占位 25宽 x 24高，中心 z=30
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
    # 排线斜槽：前口 z14.5..18，宽16；后口虚线 z12..15.5
    rect(d, sx(cx-8), sy(18), sx(cx+8), sy(14.5), (60,60,68), INK, 1)
    dashed(d, (sx(cx-8), sy(15.5)), (sx(cx+8), sy(12)), DIM, 1, 6, 4)
    text(d, sx(cx), sy(16.2), '前口 14.5–18', 10, PAPER, False, 'ma')

# IMU 托盘（旋转90°：托盘X±8.97/Y±8.87；板X±7.67/Y±7.57；凸台x±10.95；小压板x±12.5；排针两排y=cy±5沿X）
rect(d, sx(-10.95), sy(12.2), sx(10.95), sy(8), None, TAN_D, 1)
rect(d, sx(-8.97), sy(12.2), sx(8.97), sy(8), None, TAN_D, 2)
rect(d, sx(-7.67), sy(12.2), sx(7.67), sy(11), (225,240,228), GREEN_D, 1)
rect(d, sx(-12.5), sy(15.2), sx(12.5), sy(12.2), None, BLUE, 2)
for px in (-6.35, -3.81, -1.27, 1.27, 3.81, 6.35):
    dashed(d, (sx(px), sy(12.2)), (sx(px), sy(20.7)), GREY, 1, 4, 4)
for px in (-9.35, 9.35):
    dashed(d, (sx(px), sy(15.2)), (sx(px), sy(0)), BLUE, 1, 3, 5)
text(d, sx(0), sy(22.0), 'IMU 托盘/小压板（旋转90°；虚线=长针/螺钉）', 11, GREEN_D, False, 'ma')

# 尺寸
dim_h(d, sx(-40), sx(40), 360, '基线 80（两镜头中心距）', 15, RED, True)
dim_h(d, sx(-65), sx(65), 980, '底板 130', 14, DIM, True)
dim_v(d, sy(48), sy(0), sx(-65)-60, '总高 48', 14, DIM, 'left')
dim_v(d, sy(30), sy(0), sx(-65)-130, '镜头中心 z=30', 14, RED, 'left')
dim_v(d, sy(42), sy(18), sx(0)+120, 'PCB 高 24', 13, GREEN_D, 'right')
dim_h(d, sx(-50.5), sx(-29.5), 450, '孔距 X 21', 13, DIM, True)
dim_v(d, sy(36.625), sy(23.375), sx(-23)-10, '13.25', 12, DIM, 'right')
text(d, sx(-17)-5, sy(61), '立板 34×42（z=6..48）', 13, TAN_D, False, 'ma')
d.line([sx(-40), sy(48), sx(-40), sy(53)], fill=TAN_D, width=1)
text(d, sx(40), 450, '每个立板 4×M2 长圆孔', 13, DIM, False, 'ma')

# 注释
notes=[
 '绿色：相机 PCB 占位（25 宽 × 24 高，中心 z=30）；灰色圆：镜头中心（x=±40，基线 80）；实际 STL 只含支架本体，不含相机板。',
 '相机板四个孔：x=±40±10.5，z=30±6.625（21×13.25）；M2 长圆孔在 Z 向 ±0.6 容忍 13.0–13.6。',
 '排线斜槽：宽 16；前口 z=14.5–18.0，后口 z=12.0–15.5（整体比旧版上移 4）；口沿 R1.4。',
 '中下：IMU 托盘旋转90°（X±8.97/Y±8.87，板X15.34×Y15.14，板底z11/板顶z12.2）；排针两排 y=托盘中心±5、沿X（x=±1.27/±3.81/±6.35），短端3.2穿板后伸出2.0→Ø1.8深4.0定位盲孔（孔底z5.9；伸入0.9、孔底余3.1）；长端6mm朝上；小压板沿X长25/沿Y宽6.4、z12.2–15.2；两螺钉x=±9.35连线沿X∥相机基线80；详见尺寸图。',
 '底部：已删除 1/4-20 三脚架孔/六角槽/倒角和旧前侧安装孔；等小车车架到后再定安装孔/四角挖空位置。模块旋转90°后IMU X/Y轴相对相机也转90°，装好后需重标外参。',
]
yy=1015
for s in notes:
    text(d,50,yy,s,13,INK); yy+=24
im.save(OUT, optimize=True)
print('wrote', OUT, im.size)