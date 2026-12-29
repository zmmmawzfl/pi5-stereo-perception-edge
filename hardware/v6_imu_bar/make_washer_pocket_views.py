# -*- coding: utf-8 -*-
"""v6.3.2 打印前核对图：双面垫片槽（顶 Ø7.4×1.6 + 底 Ø7.4×0.4）、M3×14/M3×5 用法、打印方向与检查清单。"""
import math, os, re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'camera_mount_80_v632_washer_pockets.png')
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
text(d,36,16,'v6.3.2 打印前核对：双面垫片槽（顶 Ø7.4×1.6 + 底 Ø7.4×0.4）与 M3×14 / M3×5 用法',28,INK,True,'la','H1')
text(d,36,60,'适用：stl/camera_mount_b80_fpc_down_imu.stl（10,340 面，128×41.2×48）。相对 v6.3.1 只新增底面 Ø7.4×0.4 浅槽；其余外形/孔位/加强耳/相机/IMU 不变。单位 mm。',13,DIM,False,'la','H2')
d.line([36,96,W-36,96],fill=GREY)

# ---------- Panel A: cross-section ----------
text(d,46,120,'A  单孔剖面：双面垫片槽（沿孔轴剖开，示意；z=0 在贴床底面）',17,INK,True,'la','A-title')
cx=455; S=30.0; zb=500.0; zt=260.0
zx=lambda z: zb - z*S
# slab / ear
rect(d,cx-5.6*S,zx(8),cx+5.6*S,zx(0),fill=TAN,outline=TAN_D,width=2)
# top pocket
rect(d,cx-3.7*S,zx(8),cx+3.7*S,zx(6.4),fill=PAPER,outline=None)
# bottom pocket
rect(d,cx-3.7*S,zx(0.4),cx+3.7*S,zx(0),fill=PAPER,outline=None)
# pocket floor/ceiling lines
d.line([cx-3.7*S,zx(6.4),cx+3.7*S,zx(6.4)],fill=TAN_D,width=2)
d.line([cx-3.7*S,zx(0.4),cx+3.7*S,zx(0.4)],fill=TAN_D,width=2)
# through hole
rect(d,cx-1.8*S,zx(8),cx+1.8*S,zx(0),fill=PAPER,outline=None)
# shaft (M3)
rect(d,cx-0.75*S,zx(9.4),cx+0.75*S,zx(0.4)-0.8*S,fill=DARK,outline=None)
# top washer (t=0.8) sits on floor z=6.4
rect(d,cx-3.5*S,zx(6.4)-0.8*S,cx+3.5*S,zx(6.4),fill=(246,246,248),outline=GREY,width=1)
# screw head above washer
rect(d,cx-2.75*S,zx(6.4)-0.8*S-2.4*S,cx+2.75*S,zx(6.4)-0.8*S,fill=DARK,outline=None)
# bottom washer (t=0.8) against ceiling z=0.4, protrudes 0.4 below z=0
rect(d,cx-3.5*S,zx(0.4),cx+3.5*S,zx(0.4)+0.8*S,fill=(246,246,248),outline=GREY,width=1)
d.line([cx-5.9*S,zx(0),cx+5.9*S,zx(0)],fill=GREY,width=1)
# markers + leaders
leader(d,(cx-3.7*S,zx(7.2)),(240,300),TAN_D)
marker(d,228,296,1)
leader(d,(cx-2.8*S,zx(7.1)),(240,245),GREY)
marker(d,228,240,2)
leader(d,(cx-0.75*S,zx(4.0)),(240,395),DARK)
marker(d,228,390,3)
leader(d,(cx+3.7*S,zx(4.9)),(806,390),TAN_D)
marker(d,820,390,4)
leader(d,(cx+3.7*S,zx(0.2)),(806,495),RED)
marker(d,820,495,5)
leader(d,(cx-3.3*S,zx(-0.2)),(240,525),GREY)
marker(d,228,525,6)
leader(d,(cx+5.6*S,zx(7.5)),(806,240),TAN_D)
marker(d,820,240,7)
# small z labels on right of slab
text(d,cx+5.7*S+6,zx(8)-6,'z=8 顶面',10,DIM)
text(d,cx+5.7*S+6,zx(6.4)-6,'z=6.4 顶槽底',10,DIM)
text(d,cx+5.7*S+6,zx(0.4)-24,'z=0.4 底槽顶',10,DIM)
text(d,cx+5.7*S+6,zx(0)-10,'z=0 贴床面',10,DIM)
# legend lines under drawing
ly=548
for s in [
 '1 顶槽 Ø7.4×1.6（螺丝头侧，放垫片）   2 顶垫片 OD7.0/ID4.0、t<1 + M3 螺丝头（t=0.8 示例）；垫片顶低于板面 1.6−t=0.6–1.1',
 '3 Ø3.6 通孔 / M3 螺杆   4 中间余厚 6.0 = 8−1.6−0.4（比 v6.3.1 的 6.4 少 0.4）   7 Ø11.2 加强耳；槽壁厚 (11.2−7.4)/2=1.9',
 '5 底槽 Ø7.4×0.4（螺柱/车底板侧，放垫片）   6 底垫片落在 z=0.4 槽顶；厚 t<1 时凸出板底 p=t−0.4=0.1–0.5，先压紧 22mm 柱/车底板',
 '底槽刻意做得比垫片浅：若底槽也做 1.6 深，底垫片会被埋在槽里，支架直接压在柱上，垫片不能均匀受力。'
]:
    ly=para(d,46,ly,s,11.5,820,INK,gap=6,tag='A-legend')+2

# ---------- Panel B: two mounting modes ----------
text(d,926,120,'B  两种装法（孔上下垫片都参与受力；示意图不按比例）',17,INK,True,'la','B-title')
# B1 standoff mini
bx=1000
rect(d,bx-75,196,bx+75,222,fill=TAN,outline=TAN_D,width=1) # bracket base
rect(d,bx-40,196,bx+40,209,fill=PAPER,outline=None) # top pocket
rect(d,bx-40,218,bx+40,222,fill=PAPER,outline=None) # bottom pocket
rect(d,bx-5,182,bx+5,230,fill=DARK,outline=None) # shaft/head
rect(d,bx-34,190,bx+34,196,fill=(246,246,248),outline=GREY) # top washer/head base
rect(d,bx-34,222,bx+34,227,fill=(246,246,248),outline=GREY) # bottom washer protrude
rect(d,bx-22,230,bx+22,300,fill=STEEL,outline=STEEL_D,width=1) # standoff
rect(d,bx-70,300,bx+70,310,fill=BOARD,outline=GREY,width=1) # chassis
rect(d,bx-8,310,bx+8,320,fill=DARK,outline=None) # bottom screw head
text(d,926,206,'① 22mm 母-母螺柱',12,INK,True,'la','B1t')
# B2 direct mini
rect(d,bx-75,438,bx+75,464,fill=TAN,outline=TAN_D,width=1)
rect(d,bx-40,438,bx+40,451,fill=PAPER,outline=None)
rect(d,bx-40,460,bx+40,464,fill=PAPER,outline=None)
d.line([(bx,424),(bx,504)],fill=DARK,width=4)
rect(d,bx-34,432,bx+34,438,fill=(246,246,248),outline=GREY)
rect(d,bx-34,464,bx+34,469,fill=(246,246,248),outline=GREY)
rect(d,bx-70,474,bx+70,486,fill=BOARD,outline=GREY,width=1)
rect(d,bx-14,486,bx+14,499,fill=(90,94,102),outline=None) # nut
text(d,926,448,'② 直接穿车底板+M3 螺母',12,INK,True,'la','B2t')
# B texts
tx=1150; tw=600
y=164
y=para(d,tx,y,'① 22mm 螺柱：上 M3×14 + 顶/底垫片，入柱 6.2–7.0；柱内螺纹须≥7.5 或通孔，否则换 M3×12（入柱 4.2–5.0，须≥5.5）。',11.5,tw,INK,False,5,'B1')+8
y=para(d,tx,y,'下 M3×8：3mm 车底板入柱≈5.0（可用）；M3×5 只有 2.0（偏短）。若车底板≤2mm，M3×5 入柱 3.0 可用。',11.5,tw,INK,False,5,'B1b')+8
y=para(d,tx,y,'底垫片凸出 p=0.1–0.5：支架先压垫片、垫片再压柱顶；镜头/总高比名义值 +p。',11.5,tw,GREEN,False,5,'B1c')+14
y=para(d,tx,y,'② 直接穿车底板 + M3 螺母（不用螺柱，h=0）：M3×14 需 L≥6.0+t顶+t底+T车+螺母2.4。t=0.5–0.9、T=3 → 12.4–13.2；余 0.8–1.6。T>3.5 或螺母下加垫片 → M3×16。',11.5,tw,INK,False,5,'B2')+8
y=para(d,tx,y,'M3×5 不能用于上装或直接穿：上装要穿 web 6.0 + 垫片（≥12），直接穿需≥12；只适合薄底板下入柱或非承力处。',11.5,tw,RED,False,5,'B2b')

# ---------- Panel C: bottom layout + print orientation ----------
text(d,46,690,'C  底面布局（从底面看）与打印方向：底板贴床、立板朝上',17,INK,True,'la','C-title')
ox,oy,S2=132.0,770.0,4.2
def PX(x): return ox+(x+64)*S2
def PY(y): return oy+(9.6-y)*S2
# base plate + ears outline: draw ears then plate
for hx in (-52,52,-28,28):
    for hy in (4,-26):
        circle(d,PX(hx),PY(hy),5.6*S2,fill=TAN,outline=TAN_D,width=2)
# base outline y=-30..8
rect(d,PX(-64),PY(8),PX(64),PY(-30),fill=TAN,outline=TAN_D,width=2)
# redraw ear circles over edges? plate covers inner half of ear; draw ears after plate only outer arcs -> simpler redraw ear circles with no fill outline
for hx in (-52,52,-28,28):
    for hy in (4,-26):
        circle(d,PX(hx),PY(hy),5.6*S2,fill=None,outline=TAN_D,width=2)
for hx in (-52,52,-28,28):
    for hy in (4,-26):
        circle(d,PX(hx),PY(hy),3.7*S2,fill=PAPER,outline=RED,width=2)
        circle(d,PX(hx),PY(hy),1.8*S2,fill=INK,outline=None)
text(d,PX(-64),PY(9.6)-16,'前缘 Y=+8（耳到 +9.6）',10,TAN_D,True,'la','C-f')
text(d,PX(-64),PY(-31.6)+4,'后缘 Y=-30（耳到 -31.6）',10,TAN_D,True,'la','C-r')
text(d,PX(0),PY(4)-2,'8×：外圈 Ø7.4 底槽×0.4，中心 Ø3.6 通孔',10,RED,True,'mm','C-8')
text(d,PX(52)+28,PY(4)-2,'前排',10,GREY)
text(d,PX(52)+28,PY(-26)-2,'后排',10,GREY)
# dims on left
d.line([(PX(-64)-22,PY(4)),(PX(-28)-22,PY(4))],fill=DIM,width=1); text(d,(PX(-64)+PX(-28))/2-11,PY(4)-18,'24',10,DIM,False,'ma')
d.line([(PX(-70),PY(4)),(PX(-70),PY(-26))],fill=DIM,width=1); text(d,PX(-70)-6,(PY(4)+PY(-26))/2,'30',10,DIM,False,'rm')
# print notes below
ny=PY(-31.6)+26
for s in [
 '• 打印方向：底板贴床（贴床面=底面），立板朝上；无需支撑。PETG 优于 PLA；切片建议 0.2mm 层高、4 圈壁、25% 填充、brim 3–5mm，不缩放。',
 '• 底面 0.4 槽是贴床面的浅坑：第 1–2 层槽区留空，第 3 层（z=0.4–0.6）以 Ø7.4 短桥封顶。PrusaSlicer 2.9.2 切片已自动识别为桥接（Bridge infill，240 层，无支撑）。',
 '• 首件检查：底槽封顶桥接不可下垂到把槽填平；若桥接明显下坠，先调桥接风扇/流量或打小样，不要用支撑填槽（拆不净会破坏 0.4 深度）。顶槽朝上开放、易检查。',
 '• 打完先试放 8 片垫片：顶垫片落入 Ø7.4 槽且略低于板面；底垫片凹入 0.4 槽且略凸出板底（t>0.4）。若垫片厚≤0.4，用 SCAD -D chassis_washer_depth_bottom=0.2 重导或加一片。'
]:
    ny=para(d,46,ny,s,11.5,820,INK,gap=5,tag='C-note')+3

# ---------- Panel D: screw table ----------
text(d,926,690,'D  螺丝长度速查（按垫片 t=0.5–0.9、车底板 3mm 假设；先实测再定）',17,INK,True,'la','D-title')
rows=[
 ('上 → 22mm 螺柱','M3×14 + 垫片','入柱 = 14−(6.0+t顶+t底) = 6.2–7.0。要求柱内螺纹≥7.5 或通孔；不够深改 M3×12（入柱 4.2–5.0，要求≥5.5）。'),
 ('下 → 22mm 螺柱','M3×8（或 M3×5）','入柱 = L−T车（头下不加垫片）。T=3 → M3×8 入柱 5.0 可用；M3×5 仅 2.0 偏短。T≤2 → M3×5 入柱 3.0 可用；M3×8 入柱 6.0（查柱内深）。'),
 ('直接穿车底板 + 螺母','M3×14','需 L≥6.0+t顶+t底+T车+螺母2.4；t=0.5–0.9、T=3 → 12.4–13.2，M3×14 余 0.8–1.6。T>3.5 或螺母下加垫片 → M3×16。'),
 ('M3×5 不能用于','上装 / 直接穿','上装要穿过 web 6.0 + 垫片；直接穿需≥12。M3×5 只适合薄车底板下入柱或非承力位置。'),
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
 '● STL 几何：10,340 三角面 / 5,132 顶点 / 单连通水密（0 边界边、0 非流形边）；外形 128×41.2×48；体积 55.48 cm³；8 孔逐孔核对：顶槽底 z=6.4、底槽顶 z=0.4、通孔 Ø3.6；旧版 chassis_mount=0（5,788 面）与小压板（260 面）逐三角形一致。',
 '● 切片核对：PrusaSlicer 2.9.2（0.2mm / PETG 示例 / 4圈 / 25% / 无支撑）→ 240 层；底槽第 3 层识别为 Bridge infill；第 1–2 层槽区留空。',
 '● 打印前手量：垫片 OD≈7.0/ID≈4.0/厚 t<1（本图按 0.5–0.9 估算）；22mm 六角母-母螺柱对边与内螺纹深度；车底板厚 T（按 3mm 计）与 24×30 孔距；先纸样对孔、再打印。',
 '● 模型/导出：camera_mount.scad（chassis_mount=1；底面槽参数 chassis_washer_depth_bottom=0.4）；导出命令见 README“导出”。打印后先试装再上电，记录实测再决定是否需要微调。'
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
