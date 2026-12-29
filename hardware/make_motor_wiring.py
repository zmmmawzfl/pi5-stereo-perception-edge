# -*- coding: utf-8 -*-
"""MD-AT8236 V1.0 → Raspberry Pi 5 接线图（Pi 5 40-pin + 模块 2×7 排针 + 真值表/软件/安全）。"""
import math, os, re
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'docs', 'images', 'motor_at8236_wiring.png')
W, H = 1800, 1240
PAPER=(250,248,242); INK=(34,34,38); DIM=(38,78,160); RED=(188,40,40); GREEN=(38,112,70); ORANGE=(190,96,24)
BLUE=(34,104,176); GREY=(110,110,116); LTGREY=(232,232,236); WHITE=(255,255,255); BOARD=(40,96,66); GOLD=(214,168,54)
PINK=(252,232,232); LBLUE=(228,240,252); LGREEN=(232,246,236); LORANGE=(254,236,220); LBLACK=(224,224,228)
FR='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'; FB='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
BOXES=[]
def font(size,bold=False):
    p=FB if bold else FR
    if os.path.exists(p):
        try: return ImageFont.truetype(p,size)
        except Exception: pass
    return ImageFont.load_default()
def text(d,x,y,s,size=12,fill=INK,bold=False,anchor='la',tag=None):
    f=font(size,bold); d.text((x,y),s,font=f,fill=fill,anchor=anchor)
    bb=d.multiline_textbbox((x,y),s,font=f,anchor=anchor,spacing=4); BOXES.append((tag or s[:20],bb)); return bb
def wrap(d,s,f,max_w):
    lines=[]
    for raw in s.split('\n'):
        toks=re.findall(r'[A-Za-z0-9Øø×≈\-–—+./%()（）<>=_:;：、]+|.',raw)
        cur=''
        for t in toks:
            if cur and d.textlength(cur+t,font=f)>max_w:
                lines.append(cur.rstrip()); cur=t.lstrip()
            else: cur+=t
        lines.append(cur.rstrip())
    return lines
def para(d,x,y,s,size=11.5,max_w=800,fill=INK,bold=False,gap=5,tag='p'):
    f=font(size,bold); lines=wrap(d,s,f,max_w)
    for ln in lines:
        bb=d.textbbox((x,y),ln,font=f); d.text((x,y),ln,font=f,fill=fill); BOXES.append((tag,bb)); y+=size+gap
    return y
def rect(d,x0,y0,x1,y1,fill=None,outline=None,width=1):
    d.rectangle([min(x0,x1),min(y0,y1),max(x0,x1),max(y0,y1)],fill=fill,outline=outline,width=width)
def circle(d,x,y,r,fill=None,outline=None,width=2):
    d.ellipse([x-r,y-r,x+r,y+r],fill=fill,outline=outline,width=width)

im=Image.new('RGB',(W,H),PAPER); d=ImageDraw.Draw(im)
# Header
text(d,36,16,'MD-AT8236 V1.0 双路电机驱动 → Raspberry Pi 5 接线图（AT8236 ×2；2×7 排针；不改硬件）',28,INK,True,'la','H1')
text(d,36,60,'2026-12-29 依据实物照片 OCR + 丝印：无编码器/ENA/STBY；VM 5–17V；逻辑输入 0–5.25V；逻辑参考 VCC 0–4V；PWM 0–100kHz；单路 3A/峰值 6A。接线以模块丝印为准。',13,DIM,False,'la','H2')
d.line([36,96,W-36,96],fill=GREY)

# ================= Panel A: module pinout =================
text(d,46,116,'A  模块 2×7 排针（面对丝印，上→下；左/右两列）',17,INK,True,'la','A-title')
bx0,by0,bx1,by1=210,160,680,610
rect(d,bx0,by0,bx1,by1,fill=BOARD,outline=(24,60,42),width=3)
text(d,(bx0+bx1)/2,300,'MD-AT8236',26,WHITE,True,'mm','A-board')
text(d,(bx0+bx1)/2,338,'V1.0',22,WHITE,True,'mm','A-board2')
text(d,(bx0+bx1)/2,390,'双路有刷电机驱动',13,(215,232,220),False,'mm','A-board3')
text(d,(bx0+bx1)/2,420,'2×7 排针 · 无编码器脚',11,(215,232,220),False,'mm','A-board4')
left=[('AOUT2',ORANGE),('AOUT1',ORANGE),('BIN1',BLUE),('BIN2',BLUE),('VCC',RED),('VM',(150,30,30)),('GND',INK)]
right=[('GND',INK),('VM',(150,30,30)),('VCC',RED),('AIN2',BLUE),('AIN1',BLUE),('BOUT1',ORANGE),('BOUT2',ORANGE)]
ys=[205,262,319,376,433,490,547]
for (lab,col),y in zip(left,ys):
    rect(d,250,y-10,280,y+10,fill=GOLD,outline=(120,90,20),width=1)
    text(d,232,y,lab,14,col,True,'rm','A-L'+lab)
for (lab,col),y in zip(right,ys):
    rect(d,610,y-10,640,y+10,fill=GOLD,outline=(120,90,20),width=1)
    text(d,660,y,lab,14,col,True,'lm','A-R'+lab)
text(d,46,640,'左：AOUT2 AOUT1 BIN1 BIN2 VCC VM GND    右：GND VM VCC AIN2 AIN1 BOUT1 BOUT2',13,INK,True,'la','A-note1')
y=668
y=para(d,46,y,'VCC（任一侧）接 Pi 3.3V 逻辑参考，严禁接 5V；VM（任一侧）接电池/电源 5–17V；GND 必须与 Pi GND、电池负极共地。',12,820,INK,False,5,'A-note2')+2
y=para(d,46,y,'AOUT1/AOUT2 → 左电机 A；BOUT1/BOUT2 → 右电机 B。AIN1/AIN2 控制左电机，BIN1/BIN2 控制右电机；输入高电平 3.3V 兼容。',12,820,INK,False,5,'A-note3')+2
y=para(d,46,y,'电机转向反了：优先改软件 left_invert/right_invert，或对调该电机两根线；不要带电插拔。',12,820,RED,False,5,'A-note4')

# ================= Panel B: Pi header + wiring table =================
text(d,926,116,'B  Raspberry Pi 5 40-pin → 模块接线（只用 Pin 1/6/11/12/15/16）',17,INK,True,'la','B-title')
left_pins=['1 3V3','3 GPIO2','5 GPIO3','7 GPIO4','9 GND','11 GPIO17','13 GPIO27','15 GPIO22','17 3V3','19 GPIO10','21 GPIO9','23 GPIO11','25 GND','27 GPIO0','29 GPIO5','31 GPIO6','33 GPIO13','35 GPIO19','37 GPIO26','39 GND']
right_pins=['2 5V','4 5V','6 GND','8 GPIO14','10 GPIO15','12 GPIO18','14 GND','16 GPIO23','18 GPIO24','20 GND','22 GPIO25','24 GPIO8','26 GPIO7','28 GPIO1','30 GND','32 GPIO12','34 GND','36 GPIO16','38 GPIO20','40 GPIO21']
hx0=926; hy0=170; rh=23
used={11:LBLUE,12:LBLUE,15:LBLUE,16:LBLUE,1:PINK,6:LBLACK,17:LBLACK,9:LBLACK,14:LBLACK,20:LBLACK,25:LBLACK,30:LBLACK,34:LBLACK,39:LBLACK}
reserved={19:LTGREY,21:LTGREY,23:LTGREY,24:LTGREY,22:LTGREY}
for i in range(20):
    y=hy0+i*rh
    for colx,pins,base in ((hx0,left_pins,1),(hx0+82,right_pins,2)):
        pin=base+2*i
        fill=used.get(pin, reserved.get(pin, PAPER))
        rect(d,colx,y,colx+78,y+rh-2,fill=fill,outline=(190,190,196),width=1)
        col=RED if pin in (2,4) else (BLUE if pin in (11,12,15,16) else (GREY if pin in reserved else INK))
        text(d,colx+39,y+rh/2-1,pins[i],9 if pin not in (2,4,11,12,15,16,22) else 9.5,col,pin in (11,12,15,16,1,6),'mm','B-pin%d'%pin)
text(d,926,648,'蓝=本次电机 GPIO；粉=3.3V 逻辑参考；灰底=IMU/SPI0 已用（19/21/23/24，22 为可选 INT1）；Pin 2/4 的 5V 严禁接 VCC。',10.5,INK,False,'la','B-hdnote')
# table
tx=1140; tw=610
text(d,tx,152,'接线表（Pi 5 / 电源 → 模块 → 电机）',14,INK,True,'la','B-tabtitle')
rows=[('Pin 1 (3.3V)','VCC','逻辑参考 3.3V（两侧 VCC 任选一）；严禁接 5V',PINK),
      ('Pin 6 (GND)','GND','与电池负极共地（两侧 GND 任选一）',LBLACK),
      ('Pin 11 (GPIO17)','AIN1','左电机 A 输入 1（YAML left.in1）',LBLUE),
      ('Pin 12 (GPIO18)','AIN2','左电机 A 输入 2（YAML left.in2）',LBLUE),
      ('Pin 15 (GPIO22)','BIN1','右电机 B 输入 1（YAML right.in1）',LBLUE),
      ('Pin 16 (GPIO23)','BIN2','右电机 B 输入 2（YAML right.in2）',LBLUE),
      ('电池 + (5–17V)','VM','电机电源；串开关/保险（两侧 VM 任选一）',LORANGE),
      ('电池 −','GND','必须与 Pi GND 共地（同一节点）',LBLACK),
      ('AOUT1 / AOUT2','左电机 A','接左电机两根线；转向反可对调',LGREEN),
      ('BOUT1 / BOUT2','右电机 B','接右电机两根线；转向反可对调',LGREEN)]
y=194
for pi,mod,desc,fill in rows:
    hgt=42
    rect(d,tx,y,tx+tw,y+hgt,fill=fill,outline=(205,205,212),width=1)
    text(d,tx+8,y+21,pi,11,INK,True,'lm','B-pi-'+pi)
    text(d,tx+150,y+21,mod,11,BLUE,True,'lm','B-mod-'+mod)
    # wrap desc inside remaining width
    f=font(10.5); lines=wrap(d,desc,f,tw-270)
    for k,ln in enumerate(lines[:2]):
        text(d,tx+258,y+21-(len(lines[:2])-1)*7+k*14,ln,10.5,INK,False,'lm','B-desc-'+mod+str(k))
    y+=hgt+3
text(d,1140,696,'禁止：用 Pi 5V/3.3V 给电机供电；把 5V 接 VCC；电池反接；不共地；带电插拔。',11.5,RED,True,'la','B-warn1')
text(d,1140,720,'VM 5–17V；单路额定 3A/峰值 6A；电源需留余量；首次上电先架空车轮。',11,INK,False,'la','B-warn2')

# ================= Panel C: truth table / PWM =================
d.line([36,748,W-36,748],fill=GREY)
text(d,46,762,'C  真值表与 PWM（代码默认快衰减）',17,INK,True,'la','C-title')
cols=[46,160,274,862]
rowsC=[('IN1','IN2','功能 / 说明'),('0','0','滑行/休眠（coast；代码 stop(brake=False) 两脚 L）'),('1','0','正转（PWM 快衰减：IN1=PWM，IN2=L）'),('0','1','反转（PWM 快衰减：IN1=L，IN2=PWM）'),('1','1','刹车（brake；代码 stop(brake=True) 两脚 H）'),('PWM','0','正转调速（快衰减；IN1=PWM，IN2=L）'),('0','PWM','反转调速（快衰减；IN1=L，IN2=PWM）')]
ry=806; rhc=36
for i,row in enumerate(rowsC):
    fill=(225,238,246) if i==0 else (WHITE if i%2 else (245,245,247))
    rect(d,cols[0],ry,cols[3],ry+rhc,fill=fill,outline=(200,200,206),width=1)
    d.line([cols[1],ry,cols[1],ry+rhc],fill=(200,200,206),width=1); d.line([cols[2],ry,cols[2],ry+rhc],fill=(200,200,206),width=1)
    text(d,(cols[0]+cols[1])/2,ry+rhc/2,row[0],12,INK,i==0,'mm','C-a%d'%i)
    text(d,(cols[1]+cols[2])/2,ry+rhc/2,row[1],12,INK,i==0,'mm','C-b%d'%i)
    text(d,cols[2]+12,ry+rhc/2,row[2],11.5,INK,i==0,'lm','C-c%d'%i)
    ry+=rhc
cy=ry+14
cy=para(d,46,cy,'代码使用快衰减：正转 IN1=PWM/IN2=L，反转 IN1=L/IN2=PWM；停转先 PWM=0 再两脚 L（滑行）。',11.5,816,INK,False,5,'C-n1')+2
cy=para(d,46,cy,'模块也支持慢衰减（IN1=1/IN2=PWM 或 IN1=PWM/IN2=1）；本代码默认不用。PWM 频率模块支持 0–100kHz，lgpio 软件 PWM 默认 500Hz（0.1–10000Hz 可调）。',11.5,816,INK,False,5,'C-n2')+2
cy=para(d,46,cy,'逻辑输入 3.3V 即可（输入耐压 5.25V，但 Pi GPIO 为 3.3V，不要接 5V）。VCC 是逻辑参考，接 Pi 3.3V，不是电机电源。',11.5,816,INK,False,5,'C-n3')

# ================= Panel D: software / first power-on =================
text(d,926,762,'D  软件与首次上电（三重联锁；默认 dry-run）',17,INK,True,'la','D-title')
dy=806
for s in [
 '• 默认 backend=dry、enable_motors=false：只打印/记录，不初始化 lgpio、不碰 GPIO（安全）。',
 '• 真实输出必须同时满足：YAML enable_motors: true + 命令行 --backend lgpio + --enable；缺一报错退出(2)。',
 '• 依赖：Edge venv 已装 lgpio；缺则 sudo apt install python3-lgpio 或 venv 内 pip install lgpio。',
 '• 先验证 dry-run：python3 -m pi.tools.motor_probe --side left --duty 0.12 --seconds 2',
 '• 架空车轮后真实点动（先改 YAML enable_motors: true）：在 --backend lgpio --enable 后由上条加这两个参数；每次只点一侧/低占空比，手边防急停。',
 '• 方向反了改 YAML left_invert/right_invert（或 cmd_vel_drive 的 --left-invert/--right-invert），不要改接线。',
 '• 代码结构：pi/drive/at8236.py（真值表/后端/驱动）、config.py（YAML 严格校验）、controller.py（看门狗/斜坡/限幅）、diff_drive.py（差速混控）、pi/tools/motor_probe.py 与 cmd_vel_drive.py。',
 '• 目前没有编码器/里程计/速度闭环；AT8236 模块也无编码器脚。后续外接编码器时用预留 GPIO 20/21/26/27。'
]:
    dy=para(d,926,dy,s,11.5,816,INK,False,5,'D')+2

# ================= Footer =================
d.line([36,1158,W-36,1158],fill=GREY)
fy=1168
fy=para(d,46,fy,'接线前断电核对：①模块 VCC=3.3V、VM=5–17V、GND 共地；②Pi 引脚 11/12/15/16 对应 AIN1/AIN2/BIN1/BIN2；③电机接 AOUT/BOUT；④电池极性与开关/保险；⑤车轮架空后再上电。',11.5,1708,INK,False,5,'F')

im.save(OUT,optimize=True)
print('saved',OUT,im.size)
# ---- layout checks ----
issues=[]
for tag,bb in BOXES:
    x0,y0,x1,y1=bb
    if x0<0 or y0<0 or x1>W or y1>H: issues.append('OUT-OF-CANVAS %s %s'%(tag,bb))
for i in range(len(BOXES)):
    for j in range(i+1,len(BOXES)):
        t1,b1=BOXES[i]; t2,b2=BOXES[j]
        if b1[0]<b2[2]-2 and b2[0]<b1[2]-2 and b1[1]<b2[3]-2 and b2[1]<b1[3]-2:
            issues.append('OVERLAP %r %r'%(t1,t2))
panels={'A':(28,108,890,738),'B':(908,108,1772,744),'C':(28,752,890,1150),'D':(908,752,1772,1150),'F':(28,1158,1772,1236)}
for tag,bb in BOXES:
    if tag in ('H1','H2'): continue
    x0,y0,x1,y1=bb; cx=(x0+x1)/2; cy=(y0+y1)/2
    pname=None
    for k,(px0,py0,px1,py1) in panels.items():
        if px0<=cx<=px1 and py0<=cy<=py1: pname=k; break
    if pname is None: issues.append('NO-PANEL %s %s'%(tag,bb)); continue
    px0,py0,px1,py1=panels[pname]
    if x0<px0+4 or y0<py0+4 or x1>px1-4 or y1>py1-4: issues.append('OUT-OF-PANEL %s %s panel=%s'%(tag,bb,pname))
print('layout issues:',len(issues))
for s in issues: print(' ',s)
