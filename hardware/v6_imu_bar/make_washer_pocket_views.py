# -*- coding: utf-8 -*-
"""v6.3.3 打印前核对图：底面全平 + 仅顶面垫片沉台 Ø7.4×1.6、M3×14/M3×12/M3×8/M3×5 用法与检查清单。"""
import math, os, re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_v633_washer_pockets.png')
W, H = 1800, 1400
PAPER=(250,248,242); INK=(34,34,38); DIM=(38,78,160); RED=(188,40,40); GREEN=(38,112,70)
TAN=(239,224,190); TAN_D=(125,92,42); CREAM=(255,246,232); BOARD=(232,224,205)
STEEL=(180,186,194); STEEL_D=(92,100,110); GREY=(110,110,116); LTGREY=(225,225,228)
DARK=(70,74,82); WHITE=(255,255,255)
FR='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FB='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
BOXES=[]
def font(size,bold=False):
    p=FB if bold else FR
    if os.path.exists(p):
        try: return ImageFont.truetype(p,size)
        except Exception: pass
    return ImageFont.load_default()
def text(d,x,y,s,size=12,fill=INK,bold=False,anchor='la',tag=None):
    f=font(size,bold); d.text((x,y),s,font=f,fill=fill,anchor=anchor)
    bb=d.multiline_textbbox((x,y),s,font=f,anchor=anchor,spacing=4)
    BOXES.append((tag or s[:20],bb)); return bb
def wrap(d,s,f,max_w):
    lines=[]
    for raw in s.split('\n'):
        toks=re.findall(r'[A-Za-z0-9Øø×≈\-–—+./%()（）<>=_:;]+|.',raw)
        cur=''
        for t in toks:
            if cur and d.textlength(cur+t,font=f)>max_w:
                lines.append(cur.rstrip()); cur=t.lstrip()
            else: cur+=t
        lines.append(cur.rstrip())
    return lines
def para(d,x,y,s,size=11.5,max_w=820,fill=INK,bold=False,gap=5,tag='p'):
    f=font(size,bold); lines=wrap(d,s,f,max_w)
    for ln in lines:
        bb=d.textbbox((x,y),ln,font=f); d.text((x,y),ln,font=f,fill=fill); BOXES.append((tag,bb)); y+=size+gap
    return y
def rect(d,x0,y0,x1,y1,fill=None,outline=None,width=1):
    d.rectangle([min(x0,x1),min(y0,y1),max(x0,x1),max(y0,y1)],fill=fill,outline=outline,width=width)
def arrow(d,p1,p2,fill=DIM,width=2,head=7):
    d.line([p1[0],p1[1],p2[0],p2[1]],fill=fill,width=width)
    ang=math.atan2(p2[1]-p1[1],p2[0]-p1[0])
    for a in (ang+math.radians(150),ang-math.radians(150)):
        d.line([p2[0],p2[1],p2[0]+head*math.cos(a),p2[1]+head*math.sin(a)],fill=fill,width=width)
def circle(d,x,y,r,fill=None,outline=None,width=2):
    d.ellipse([x-r,y-r,x+r,y+r],fill=fill,outline=outline,width=width)
def marker(d,x,y,n,color=RED,r=10):
    circle(d,x,y,r,fill=color,outline=None); text(d,x,y,str(n),10,PAPER,True,'mm','mk%d'%n)
def leader(d,p1,p2,color=GREY,width=1):
    d.line([p1[0],p1[1],p2[0],p2[1]],fill=color,width=width)

im=Image.new('RGB',(W,H),PAPER); d=ImageDraw.Draw(im)
# ---------- Header ----------
text(d,36,16,'v6.3.3 打印前核对：底面全平 + 仅顶面垫片沉台 Ø7.4×1.6（取消 v6.3.2 底槽）',28,INK,True,'la','H1')
text(d,36,60,'适用：stl/camera_mount_b80_fpc_down_imu.stl（8,804 面，128×41.2×48）；几何回到 v6.3.1：顶槽+加强耳不变、底面整平。单位 mm。',13,DIM,False,'la','H2')
d.line([36,96,W-36,96],fill=GREY)

# ---------- Panel A: cross-section ----------
text(d,46,120,'A  单孔剖面：仅顶面垫片沉台，底面全平（沿孔轴剖开，示意；z=0 贴床）',17,INK,True,'la','A-title')
cx=455; S=30.0; zb=500.0
zx=lambda z: zb - z*S
# slab / ear
rect(d,cx-5.6*S,zx(8),cx+5.6*S,zx(0),fill=TAN,outline=TAN_D,width=2)
# top pocket
rect(d,cx-3.7*S,zx(8),cx+3.7*S,zx(6.4),fill=PAPER,outline=None)
# pocket floor line
d.line([cx-3.7*S,zx(6.4),cx+3.7*S,zx(6.4)],fill=TAN_D,width=2)
# through hole
rect(d,cx-1.8*S,zx(6.4),cx+1.8*S,zx(0),fill=PAPER,outline=None)
# flat bottom line emphasized
d.line([cx-5.9*S,zx(0),cx+5.9*S,zx(0)],fill=GREY,width=2)
# shaft (M3) from head down through web and below bottom into standoff (dashed below)
rect(d,cx-0.75*S,zx(9.6),cx+0.75*S,zx(7.2),fill=DARK,outline=None)
rect(d,cx-0.75*S,zx(7.2),cx+0.75*S,zx(0.0),fill=DARK,outline=None)
for zz in (-0.3,-0.9,-1.5):
    d.line([cx-0.75*S,zx(zz),cx+0.75*S,zx(zz)],fill=DARK,width=1)
# top washer (t=0.8) sits on floor z=6.4; head above
rect(d,cx-3.5*S,zx(6.4)-0.8*S,cx+3.5*S,zx(6.4),fill=(246,246,248),outline=GREY,width=1)
rect(d,cx-2.75*S,zx(6.4)-0.8*S-2.4*S,cx+2.75*S,zx(6.4)-0.8*S,fill=DARK,outline=None)
# markers + leaders
leader(d,(cx-3.7*S,zx(7.2)),(240,300),TAN_D)
marker(d,228,296,1)
leader(d,(cx-2.8*S,zx(7.1)),(240,245),GREY)
marker(d,228,240,2)
leader(d,(cx-0.75*S,zx(4.0)),(240,395),DARK)
marker(d,228,390,3)
leader(d,(cx+3.7*S,zx(4.0)),(806,390),TAN_D)
marker(d,820,390,4)
leader(d,(cx-3.7*S,zx(0.0)),(240,525),GREEN)
marker(d,228,525,5)
leader(d,(cx+5.6*S,zx(7.5)),(806,240),TAN_D)
marker(d,820,240,6)
# small z labels on right of slab
text(d,cx+5.7*S+6,zx(8)-6,'z=8 顶面',10,DIM)
text(d,cx+5.7*S+6,zx(6.4)-6,'z=6.4 槽底',10,DIM)
text(d,cx+5.7*S+6,zx(0)-10,'z=0 底面全平',10,GREEN)
# legend lines under drawing
ly=548
for s in [
 '1 顶槽 Ø7.4×1.6（螺丝头侧，放顶垫片）   2 顶垫片 OD7.0/ID4.0、t=0.5–0.9 + M3 螺丝头；垫片顶低于板面 1.6−t=0.7–1.1',
 '3 Ø3.6 通孔 / M3 螺杆（虚线示伸入下方 22mm 螺柱）   4 中间余厚 6.4 = 8−1.6（底面全平，无底槽）   6 Ø11.2 加强耳；槽壁厚 (11.2−7.4)/2=1.9',
 '5 底面 z=0 全平（v6.3.3 已取消 v6.3.2 的 Ø7.4×0.4 浅槽）：首层整面贴床、无需支撑；底垫片改放车底板底面/螺丝头侧，不再在支架底面开槽。',
 '为什么取消底槽：0.4mm 浅槽开在贴床面、既不能加支撑又形成短桥/悬空，打印风险大；顶槽朝上开放、自支撑。'
]:
    ly=para(d,46,ly,s,11.5,820,INK,gap=6,tag='A-legend')+2

# ---------- Panel B: two mounting modes ----------
text(d,926,120,'B  两种装法（底面全平；底垫片放在车底板底面/螺母侧）',17,INK,True,'la','B-title')
# B1 standoff mini
bx=1000
rect(d,bx-75,196,bx+75,222,fill=TAN,outline=TAN_D,width=1) # bracket base, flat bottom
rect(d,bx-40,196,bx+40,209,fill=PAPER,outline=None) # top pocket only
rect(d,bx-5,182,bx+5,230,fill=DARK,outline=None) # shaft/head
rect(d,bx-34,190,bx+34,196,fill=(246,246,248),outline=GREY) # top washer/head base
rect(d,bx-22,222,bx+22,300,fill=STEEL,outline=STEEL_D,width=1) # standoff top touches flat bottom
rect(d,bx-70,300,bx+70,310,fill=BOARD,outline=GREY,width=1) # chassis
rect(d,bx-34,310,bx+34,315,fill=(246,246,248),outline=GREY) # bottom washer under chassis
rect(d,bx-8,315,bx+8,323,fill=DARK,outline=None) # bottom screw head
text(d,926,206,'① 22mm 母-母螺柱',12,INK,True,'la','B1t')
# B2 direct mini
rect(d,bx-75,438,bx+75,464,fill=TAN,outline=TAN_D,width=1)
rect(d,bx-40,438,bx+40,451,fill=PAPER,outline=None)
d.line([(bx,424),(bx,506)],fill=DARK,width=4)
rect(d,bx-34,432,bx+34,438,fill=(246,246,248),outline=GREY)
rect(d,bx-70,474,bx+70,486,fill=BOARD,outline=GREY,width=1)
rect(d,bx-34,486,bx+34,490,fill=(246,246,248),outline=GREY) # bottom washer
rect(d,bx-14,490,bx+14,503,fill=(90,94,102),outline=None) # nut
text(d,926,448,'② 直接穿车底板+M3 螺母',12,INK,True,'la','B2t')
# B texts
tx=1150; tw=600
y=164
y=para(d,tx,y,'① 22mm 螺柱：上 M3×14 + 顶垫片，入柱 = 14−(6.4+t顶) = 6.7–7.1（t=0.5–0.9）；柱内螺纹须≥7.5 或通孔，否则换 M3×12（入柱 4.7–5.1，须≥5.5）。',11.5,tw,INK,False,5,'B1')+8
y=para(d,tx,y,'下 M3×8：无底垫片时入柱 = 8−T车 = 5.0（T=3）；若螺丝头下加底垫片 t底，入柱 = 8−3−t底 = 4.1–4.5（仍≥4，可用；要更长可换 M3×10 → 6.1–6.5）。M3×5 仅 T≤2 时入柱 3.0（无底垫片）；T=3 仅 2.0（偏短）。底面全平，支架直接坐在 22mm 柱顶；底垫片放在车底板底面/螺丝头侧（不放支架底面）。',11.5,tw,INK,False,5,'B1b')+14
y=para(d,tx,y,'② 直接穿车底板 + M3 螺母（不用螺柱，h=0）：无底垫片时 M3×14 需 L≥6.4+t顶+T车+螺母2.4 = 12.3–12.7（t=0.5–0.9、T=3），余 1.3–1.7；若螺母侧加底垫片 t底，需 L≥6.4+t顶+T车+t底+螺母2.4 = 12.8–13.6，M3×14 余 0.4–1.2（偏紧，建议换 M3×16）。T>3.5 时也用 M3×16。',11.5,tw,INK,False,5,'B2')+8
y=para(d,tx,y,'M3×5 不能用于上装或直接穿：上装要穿 web 6.4 + 垫片（≥12）；直接穿无底垫片需≥12.3、有底垫片需≥12.8；只适合薄底板下入柱或非承力处。',11.5,tw,RED,False,5,'B2b')

# ---------- Panel C: bottom layout + print orientation ----------
text(d,46,690,'C  底面布局（从底面看，全平）与打印方向：底板贴床、立板朝上',17,INK,True,'la','C-title')
ox,oy,S2=132.0,770.0,4.2
def PX(x): return ox+(x+64)*S2
def PY(y): return oy+(9.6-y)*S2
for hx in (-52,52,-28,28):
    for hy in (4,-26):
        circle(d,PX(hx),PY(hy),5.6*S2,fill=TAN,outline=TAN_D,width=2)
rect(d,PX(-64),PY(8),PX(64),PY(-30),fill=TAN,outline=TAN_D,width=2)
for hx in (-52,52,-28,28):
    for hy in (4,-26):
        circle(d,PX(hx),PY(hy),5.6*S2,fill=None,outline=TAN_D,width=2)
for hx in (-52,52,-28,28):
    for hy in (4,-26):
        circle(d,PX(hx),PY(hy),3.7*S2,fill=None,outline=GREY,width=1) # hidden top pocket
        circle(d,PX(hx),PY(hy),1.8*S2,fill=PAPER,outline=INK,width=2) # through hole
        circle(d,PX(hx),PY(hy),0.75*S2,fill=INK,outline=None)
text(d,PX(-64),PY(9.6)-16,'前缘 Y=+8（耳到 +9.6）',10,TAN_D,True,'la','C-f')
text(d,PX(-64),PY(-31.6)+4,'后缘 Y=-30（耳到 -31.6）',10,TAN_D,True,'la','C-r')
text(d,PX(0),PY(4)-2,'底面全平：8×Ø3.6 通孔；灰圈=背面顶槽 Ø7.4×1.6（底面不可见）',10,GREEN,True,'mm','C-8')
text(d,PX(52)+28,PY(4)-2,'前排',10,GREY)
text(d,PX(52)+28,PY(-26)-2,'后排',10,GREY)
d.line([(PX(-64)-22,PY(4)),(PX(-28)-22,PY(4))],fill=DIM,width=1); text(d,(PX(-64)+PX(-28))/2-11,PY(4)-18,'24',10,DIM,False,'ma')
d.line([(PX(-70),PY(4)),(PX(-70),PY(-26))],fill=DIM,width=1); text(d,PX(-70)-6,(PY(4)+PY(-26))/2,'30',10,DIM,False,'rm')
ny=PY(-31.6)+26
for s in [
 '• 打印方向：底板贴床（底面 z=0 全平，首层整面贴床），立板朝上；无需支撑。PETG 优于 PLA；建议 0.2mm 层高、3–4 圈壁、25% 填充、brim 3–5mm，不缩放。',
 '• 切片核对：PrusaSlicer 2.9.2 自写 PETG 示例配置 → 240 层、约 4h09m、无支撑；无底面浅槽/桥接；其余内部小跨距桥接沿用旧版。',
 '• 首件检查：底面应平整、无凹槽/无桥接下垂；8 个顶面 Ø7.4×1.6 沉台用垫片试放（落入且略低于板面）；8×Ø3.6 通孔用纸样对 24×30 孔。',
 '• 打完先试放 8 片垫片：顶垫片落入 Ø7.4 槽且低于板面；底垫片放在车底板底面/螺丝头侧（支架底面全平，不放底垫片）。若垫片厚≤0.4 或更厚，按实际 t 复核螺丝入柱长度。'
]:
    ny=para(d,46,ny,s,11.5,820,INK,gap=5,tag='C-note')+3

# ---------- Panel D: screw table ----------
text(d,926,690,'D  螺丝长度速查（按垫片 t=0.5–0.9、车底板 3mm 假设；先实测再定）',17,INK,True,'la','D-title')
rows=[
 ('上 → 22mm 螺柱','M3×14 + 垫片','入柱 = 14−(6.4+t顶) = 6.7–7.1。要求柱内螺纹≥7.5 或通孔；不够深改 M3×12（入柱 4.7–5.1，要求≥5.5）。'),
 ('下 → 22mm 螺柱','M3×8（或 M3×5）','入柱 = L−T车（无底垫片）或 L−T车−t底（头下加底垫片，t底=0.5–0.9）。T=3：M3×8 无垫片 5.0；加垫片 4.1–4.5 可用（要≥6 换 M3×10 → 6.1–6.5）；M3×5 无垫片 2.0 偏短。T≤2：M3×5 无垫片 3.0 可用；M3×8 无垫片 6.0（加垫片 5.1–5.5，查柱内深）。'),
 ('直接穿车底板 + 螺母','M3×14','无底垫片需 L≥6.4+t顶+T车+2.4 = 12.3–12.7，M3×14 余 1.3–1.7；螺母侧加底垫片 t底 需 L≥6.4+t顶+T车+t底+2.4 = 12.8–13.6，M3×14 余 0.4–1.2（偏紧，建议 M3×16）。T>3.5 → M3×16。'),
 ('M3×5 不能用于','上装 / 直接穿','上装要穿过 web 6.4 + 垫片；直接穿无底垫片≥12.3、有底垫片≥12.8。M3×5 只适合薄车底板下入柱或非承力位置。'),
 ('先量 3 个数','t / 内深 / T','①垫片厚 t 与 OD/ID；②22mm 柱内螺纹深度（或是否通孔）；③车底板厚 T 与 24×30 孔距。不确定时先用 M3×12 上 / M3×8 下试装，勿硬拧顶到柱孔底。'),
]
y=728
for name,use,desc in rows:
    text(d,926,y,name,11.5,INK,True,'la','Dn')
    text(d,1084,y,use,11.5,RED,True,'la','Du')
    yy=para(d,1262,y,desc,11,478,INK,False,5,tag='Dd')
    y=max(yy+8, y+32)
    d.line([926,y-4,1754,y-4],fill=LTGREY,width=1)
    y+=8

# ---------- Footer ----------
d.line([36,1156,W-36,1156],fill=GREY)
text(d,46,1170,'已检查与打印前清单',17,INK,True,'la','F-title')
fy=1206
for s in [
 '● STL 几何：8,804 三角面 / 4,364 顶点 / 单连通水密（0 边界边、0 非流形边）；外形 128×41.2×48；体积 55.58 cm³；8 孔逐孔核对：顶槽 z=6.4–8.0、通孔 Ø3.6、底面 z=0 全平（无底槽/无 z=0.4 环）；旧版 chassis_mount=0（5,788 面）与小压板（260 面）逐三角形一致。',
 '● 切片核对：PrusaSlicer 2.9.2（0.2mm / 自写 PETG 示例 / 25% / 无支撑）→ 240 层、约 4h09m；底面全平、无底槽桥接；顶槽开口朝上自支撑。',
 '● 打印前手量：垫片 OD≈7.0/ID≈4.0/厚 t<1（本图按 0.5–0.9 估算）；22mm 六角母-母螺柱对边与内螺纹深度；车底板厚 T（按 3mm 计）与 24×30 孔距；先纸样对孔、再打印。',
 '● 模型/导出：camera_mount.scad（chassis_mount=1；chassis_washer_depth_bottom=0.0 即底平；v6.3.2 的 0.4 底槽已取消）；导出命令见 README。打印后先试装再上电，记录实测再决定是否微调。'
]:
    fy=para(d,46,fy,s,11.5,1712,INK,gap=5,tag='F')+2

im.save(OUT,optimize=True)
print('saved',OUT,im.size)
# ---- layout sanity ----
issues=[]
for tag,bb in BOXES:
    x0,y0,x1,y1=bb
    if x0<0 or y0<0 or x1>W or y1>H: issues.append('OUT-OF-CANVAS %s %s'%(tag,bb))
for i in range(len(BOXES)):
    for j in range(i+1,len(BOXES)):
        t1,b1=BOXES[i]; t2,b2=BOXES[j]
        if b1[0]<b2[2]-2 and b2[0]<b1[2]-2 and b1[1]<b2[3]-2 and b2[1]<b1[3]-2:
            issues.append('OVERLAP %r %r'%(t1,t2))
panels={'A':(28,108,888,650),'B':(908,108,1772,650),'C':(28,668,888,1152),'D':(908,668,1772,1152),'F':(28,1156,1772,1396)}
for tag,bb in BOXES:
    if tag in ('H1','H2'): continue
    x0,y0,x1,y1=bb; cx=(x0+x1)/2; cy=(y0+y1)/2
    pname=None
    for k,(px0,py0,px1,py1) in panels.items():
        if px0<=cx<=px1 and py0<=cy<=py1: pname=k; break
    if pname is None: issues.append('NO-PANEL %s %s'%(tag,bb)); continue
    px0,py0,px1,py1=panels[pname]
    if x0<px0+4 or y0<py0+4 or x1>px1-4 or y1>py1-4:
        issues.append('OUT-OF-PANEL %s %s panel=%s'%(tag,bb,pname))
print('layout issues:',len(issues))
for s in issues: print(' ',s)
if os.environ.get('DIAGRAM_DEBUG'):
    for tag,bb in BOXES: print('BOX',tag,bb)
