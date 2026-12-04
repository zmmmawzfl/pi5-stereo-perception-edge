#!/usr/bin/env python3
"""生成 docs/images/camera_mount_80_fpc_down.png（fpc_down=1 变体：排线朝下 + 立板过线槽）。

数值是 camera_mount.scad（2026-11-26，fpc_down=1）的手写常量：
板转 90°（25 宽 x 24 高、孔距 21 横 x 13.25 竖）、板下沿 z=14、板面 y=1.0..2.5、
排线座 21.86 宽 x 2.85 高（从板正面 y=2.5 往外 2.5）、立板 y=-6..0 / z=6..44、
过线斜槽 16 宽、前口 z=10.5..14、后口 z=8..11.5、底板 z=0..8。
改设计时这里要跟着改。只依赖 Pillow + Noto Sans CJK。
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SS = 2
W, H = 1600, 1120
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONTB = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

def f(sz, bold=False):
    return ImageFont.truetype(FONTB if bold else FONT, int(sz * SS))

img = Image.new("RGB", (W * SS, H * SS), (250, 248, 240))
d = ImageDraw.Draw(img)

PLA = (208, 168, 52); PLA_H = (176, 140, 40)
PCB = (46, 125, 50); PCB_H = (26, 90, 30)
STEEL = (154, 163, 173); STEEL_H = (112, 122, 134)
AIR = (250, 248, 240); NUT = (168, 116, 62); CONN = (64, 66, 76)
FPC = (44, 50, 62)
RED = (176, 52, 38); BLUE = (40, 92, 150)
INK = (52, 46, 34); INK2 = (100, 90, 68)

def hatch(rect, color, step=8, angle=45, w=1):
    x0, y0, x1, y1 = [int(v) for v in rect]
    ww, hh = x1 - x0, y1 - y0
    if ww <= 0 or hh <= 0: return
    lay = Image.new("RGBA", (ww, hh), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
    st = max(2, int(step * SS))
    for c in range(-hh, ww, st):
        if angle == 45: dl.line([(c, hh), (c + hh, 0)], fill=color, width=w * SS)
        else:           dl.line([(c, 0), (c + hh, hh)], fill=color, width=w * SS)
    img.paste(lay, (x0, y0), lay)

def tag(x, y, n, r=10):
    cx, cy = x, y
    d.ellipse([cx - r * SS, cy - r * SS, cx + r * SS, cy + r * SS],
              fill=(252, 252, 252), outline=(40, 40, 40), width=int(1.4 * SS))
    tw = d.textlength(str(n), font=f(13, True))
    d.text((cx - tw / 2, cy - 8 * SS), str(n), font=f(13, True), fill=(20, 20, 20))

# ================= 左：侧视剖面（Y-Z），比例同 =================
S = 12.0
X0, Z0 = 84, 780          # y = -33 -> X0 ; z = 0 -> Z0
def LX(y): return (X0 + (y + 33) * S) * SS
def LY(z): return (Z0 - z * S) * SS
def lr(y0, y1, z0, z1): return [LX(y0), LY(z1), LX(y1), LY(z0)]
def lpart(y0, y1, z0, z1, fill, hc, step=8, cross=False, outline=(60, 50, 30), w=1.1):
    r = lr(y0, y1, z0, z1); d.rectangle(r, fill=fill)
    if cross:
        hatch(r, hc, step, 45); hatch(r, hc, step, -45)
    elif hc: hatch(r, hc, step, 45)
    d.rectangle(r, outline=outline, width=max(1, int(w * SS)))

d.text((X0 * SS, 150 * SS), "剖面 A：一台相机的侧视（单位 mm，同比例）", font=f(22, True), fill=INK)
d.text((X0 * SS, 188 * SS), "右 = 镜头那一面（正面）；左 = 背面，Pi 放这一边。灰 = 钢 / 绿 = PCB / 土黄 = PLA / 深色 = 排线。",
       font=f(14), fill=INK2)

# 工作台
d.line([LX(-33), LY(0), LX(8.6), LY(0)], fill=(150, 140, 118), width=int(2.0 * SS))
# 底板 0..8（背面到 y=-30）
lpart(-30, 8, 0, 8, PLA, PLA_H, step=10)
# 立板 -6..0 / 6..44
lpart(-6, 0, 6, 44, PLA, PLA_H, step=9)
# 过线斜槽：前口 10.5..14 -> 后口 8..11.5
d.polygon([LX(0.0), LY(14.0), LX(0.0), LY(10.5), LX(-6.0), LY(8.0), LX(-6.0), LY(11.5)], fill=AIR)
d.line([LX(0.0), LY(14.0), LX(-6.0), LY(11.5)], fill=RED, width=int(1.3 * SS))
d.line([LX(0.0), LY(10.5), LX(-6.0), LY(8.0)], fill=RED, width=int(1.3 * SS))

# 口沿倒圆 R1.4（前口上/下沿、后口上沿）——画成被切掉的四分之一圆
def lip(cy, cz, a0, a1):
    r = 1.4 * S * SS
    cx, cz_px = LX(cy), LY(cz)
    box = [cx - r, cz_px - r, cx + r, cz_px + r]
    d.pieslice(box, a0, a1, fill=AIR)
    d.arc(box, a0, a1, fill=RED, width=int(1.2 * SS))

lip(0.0, 14.0, 180, 270)     # 前口上沿：往 -y（左）与 +z（上）切
lip(0.0, 10.5, 90, 180)      # 前口下沿：往左与下切
lip(-6.0, 11.5, 270, 360)    # 后口上沿：往右与上切
# 螺母槽 + 螺母（下孔 z=19.375）
d.rectangle(lr(-6, -4.05, 16.9, 21.85), fill=AIR, outline=(60, 50, 30), width=int(1.0 * SS))
lpart(-6.0, -4.05, 17.55, 21.2, NUT, (118, 76, 38), step=6)
# 立柱 + 螺钉（两个高度的孔在侧视里重合成一列）
lpart(0.0, 1.0, 16.9, 21.85, PLA, PLA_H, step=6)
lpart(0.0, 1.0, 32.175, 37.075, PLA, PLA_H, step=6)
lpart(-5.6, 4.0, 19.0, 21.3, STEEL, STEEL_H, step=7)
lpart(2.5, 4.0, 17.5, 21.4, STEEL, STEEL_H, step=7)
# PCB 1.0..2.5 / z 14..38
lpart(1.0, 2.5, 14, 38, PCB, PCB_H, step=7, cross=True)
# 排线座：板正面 y2.5 往外 2.5，z 14..16.85
lpart(2.5, 5.0, 14, 16.85, CONN, None, step=6, outline=(36, 38, 44), w=1.2)
# 排线：座底 -> 往下 -> 后折进斜槽 -> 贴底板往后
rib = [(3.75, 13.9), (3.75, 12.4), (3.0, 11.2), (1.0, 11.55), (-2.6, 10.35), (-6.1, 9.7),
       (-11.0, 9.05), (-18.0, 8.95), (-25.0, 8.95), (-32.0, 9.4)]
pts = [(LX(y), LY(z)) for y, z in rib]
d.line(pts, fill=FPC, width=int(2.4 * SS), joint="curve")
for p in (pts[0], pts[-1]):
    d.ellipse([p[0] - 2.4 * SS, p[1] - 2.4 * SS, p[0] + 2.4 * SS, p[1] + 2.4 * SS], fill=FPC)
d.polygon([(LX(-32.9), LY(9.45)), (LX(-33.0), LY(8.6)), (LX(-33.0), LY(10.3))], fill=FPC)

# 镜头
d.ellipse([LX(-3.6), LY(30.4), LX(-0.6), LY(27.4)], outline=(70, 60, 40), width=int(1.6 * SS))
d.text((LX(-8.6), LY(31.9)), "镜头朝外", font=f(13), fill=(70, 60, 40))

# 箭头与标注
d.line([LX(6.4), LY(15.6), LX(6.4), LY(11.8)], fill=RED, width=int(1.3 * SS))
d.polygon([(LX(6.4), LY(11.4)), (LX(6.4) - 4.5 * SS, LY(12.5)), (LX(6.4) + 4.5 * SS, LY(12.5))], fill=RED)
d.text((LX(5.9), LY(14.6)), "排线朝下", font=f(13), fill=RED)
d.text((LX(-32.5), LY(11.6)), "→ 到后面 Pi 的 CSI 口", font=f(13), fill=FPC)

# 尺寸链（立板右侧）
def diml(y, z0, z1, txt, dx=0):
    x = LX(y) + dx * SS
    d.line([x, LY(z0), x, LY(z1)], fill=BLUE, width=int(1.0 * SS))
    for zz in (z0, z1):
        d.line([x - 4 * SS, LY(zz), x + 4 * SS, LY(zz)], fill=BLUE, width=int(1.0 * SS))
    d.text((x + 5 * SS, (LY(z0) + LY(z1)) / 2 - 7 * SS), txt, font=f(12), fill=BLUE)
diml(12.0, 0, 8, "8")
diml(12.0, 8, 14, "6")
diml(12.0, 14, 38, "24")

# 编号
tag(LX(-3.0), LY(41.4), 1)
tag(LX(1.75), LY(34.6), 2)
tag(LX(3.75), LY(17.9), 3)
tag(LX(-3.0), LY(9.2), 4)
tag(LX(-15.0), LY(4.0), 5)
tag(LX(-5.0), LY(19.35), 6)

# ================= 右上：正视（X-Z） =================
P = 9.6
CX, ZB = 1128, 720
def BX(x): return (CX + x * P) * SS
def BY(z): return (ZB - z * P) * SS
def br(x0, x1, z0, z1): return [BX(x0), BY(z1), BX(x1), BY(z0)]
def bpart(x0, x1, z0, z1, fill, hc, step=7, cross=False, outline=(60, 50, 30), w=1.1):
    r = br(x0, x1, z0, z1); d.rectangle(r, fill=fill)
    if cross:
        hatch(r, hc, step, 45); hatch(r, hc, step, -45)
    elif hc: hatch(r, hc, step, 45)
    d.rectangle(r, outline=outline, width=max(1, int(w * SS)))

d.text((BX(-19.0), 150 * SS), "正视：板转 90°（21 孔距横放、13.25 竖放）", font=f(21, True), fill=INK)
d.text((BX(-19.0), 186 * SS), "排线座从「左右两侧」转到「朝底板」；红色 16 = 立板上的过线斜槽（在板后面，虚线）。",
       font=f(13.5), fill=INK2)

bpart(-20, 20, 0, 8, PLA, PLA_H, step=10)                 # 底板端面（截一小段示意）
bpart(-17, 17, 6, 44, PLA, PLA_H, step=9)                 # 立板正面
bpart(-12.5, 12.5, 14, 38, PCB, PCB_H, step=7, cross=True)  # PCB 25 x 24
bpart(-10.93, 10.93, 14, 16.85, CONN, None, outline=(36, 38, 44), w=1.2)  # 排线座
# 背面斜槽（虚线，画在板上层）
r = br(-8, 8, 8, 14)
d.rectangle(r, outline=RED, width=int(1.2 * SS))
for k in range(int(r[0]) + 3, int(r[2]) - 3, int(7 * SS)):
    d.line([k, r[1], k + 3.5 * SS, r[1]], fill=RED, width=int(1.2 * SS))
    d.line([k, r[3], k + 3.5 * SS, r[3]], fill=RED, width=int(1.2 * SS))
d.line([r[0], r[1], r[0], r[3]], fill=RED, width=int(1.2 * SS))
d.line([r[2], r[1], r[2], r[3]], fill=RED, width=int(1.2 * SS))
# 四颗螺钉头
for sx in (-1, 1):
    for zz in (19.375, 32.625):
        cx, cy = BX(sx * 10.5), BY(zz)
        d.ellipse([cx - 1.9 * P * SS, cy - 1.9 * P * SS, cx + 1.9 * P * SS, cy + 1.9 * P * SS],
                  fill=STEEL, outline=(86, 94, 104), width=int(1.0 * SS))
        d.ellipse([cx - 0.55 * P * SS, cy - 0.55 * P * SS, cx + 0.55 * P * SS, cy + 0.55 * P * SS],
                  fill=(96, 104, 116))

d.text((BX(-8.0), BY(-3.4)), "底板 130 长（这里只截 40 画）", font=f(12.5), fill=INK2)

def hdim(x0, x1, z, txt, col=BLUE):
    d.line([BX(x0), BY(z), BX(x1), BY(z)], fill=col, width=int(1.0 * SS))
    for x in (x0, x1):
        d.line([BX(x), BY(z) - 4 * SS, BX(x), BY(z) + 4 * SS], fill=col, width=int(1.0 * SS))
    tw = d.textlength(txt, font=f(12))
    d.text(((BX(x0) + BX(x1)) / 2 - tw / 2, BY(z) + 5 * SS), txt, font=f(12), fill=col)

def vdim(x, z0, z1, txt, col=BLUE):
    d.line([BX(x), BY(z0), BX(x), BY(z1)], fill=col, width=int(1.0 * SS))
    for z in (z0, z1):
        d.line([BX(x) - 4 * SS, BY(z), BX(x) + 4 * SS, BY(z)], fill=col, width=int(1.0 * SS))
    d.text((BX(x) + 5 * SS, (BY(z0) + BY(z1)) / 2 - 7 * SS), txt, font=f(12), fill=col)

hdim(-12.5, 12.5, 40.2, "25")
hdim(-10.5, 10.5, 35.6, "21")
vdim(14.3, 19.375, 32.625, "13.25")
hdim(-8, 8, 5.0, "16", col=RED)

# ================= 右下：说明 =================
bx, by = 900, 772
d.rectangle([bx * SS, by * SS, (bx + 476) * SS, (by + 268) * SS], outline=(206, 196, 172),
            width=int(1.3 * SS), fill=(245, 242, 232))
lines = [("b", "这一版改了什么"),
         ("n", "1. 板转 90°：21 的孔距横放，排线座从两侧转到朝底板（③）。"),
         ("n", "2. 立板下方加一条 16 x 3.5 的斜槽（④）：排线从正面折进去，"),
         ("n", "    从背面 z 8–11.5 出来，贴着底板往后走，正好到 Pi。"),
         ("b", "为什么值得改"),
         ("n", "原来排线朝左右外侧，线到不了背面；Pi 放后面只能挡在线的外面。"),
         ("b", "没变的"),
         ("n", "4 颗 M2×8 + 背面六角螺母（⑥）、立柱 Ø6.5、架空 1.0、80 基线、"),
         ("n", "底板和 1/4-20 三脚架孔，全部照旧。"),
         ("b", "代价 / 要留意的"),
         ("n", "画面会转 90°（两只同向转，标定能补）；加强筋从 z≤26 压到 z≤15，"),
         ("n", "给螺母槽和斜槽让位；斜槽宽 16，排线实测 13 宽。")]
yy = by + 12
for k, t in lines:
    d.text(((bx + 14) * SS, yy * SS), t, font=f(14.5 if k == "n" else 15.5, k == "b"),
           fill=INK if k == "n" else BLUE)
    yy += 18 if k == "n" else 21

d.text((bx * SS, (by + 286) * SS), "打印：斜槽顶面约 23° 斜坡，不用支撑；其余与老版本相同（底板贴床、立板朝上）。",
       font=f(13.5), fill=INK2)
d.text((bx * SS, (by + 308) * SS), "装前比一下：螺钉头下缘距板下沿 3.48，排线座本体约 2.7–3.7 → 蹭到就换 Ø3.5 薄头。",
       font=f(13.5), fill=RED)

# ================= 左下图例 =================
leg = [("1", "立板 6.0：过孔改成 Z 向长圆孔（±0.6），吃 13.0–13.6 的孔距公差。"),
       ("2", "PCB 转 90°：25 宽 x 24 高，21 那组孔距横放。"),
       ("3", "排线座 21.86 宽，现在朝底板；排线向下出，不进两台相机之间。"),
       ("4", "过线斜槽：前口 10.5–14、后口 8–11.5，口沿倒 R1.4 圆角，排线穿过去到背面。"),
       ("5", "底板 0–8；背面这 24 mm 是空的，排线贴在这里往后走。"),
       ("6", "M2 六角螺母槽：对边 4.3、深 1.9，跟着孔位转了 90°。")]
ly = 846
for n, t in leg:
    d.ellipse([X0 * SS, ly * SS, (X0 + 17) * SS, ly * SS + 17 * SS], fill=(252, 252, 252),
              outline=(40, 40, 40), width=int(1.2 * SS))
    tw = d.textlength(n, font=f(12, True))
    d.text((X0 * SS + 8.5 * SS - tw / 2, ly * SS + 3 * SS), n, font=f(12, True), fill=(20, 20, 20))
    d.text(((X0 + 26) * SS, ly * SS + 1 * SS), t, font=f(14.5), fill=(50, 45, 35))
    ly += 32

img = img.resize((W, H), Image.LANCZOS)
out = Path(__file__).resolve().parents[1] / "docs" / "images" / "camera_mount_80_fpc_down.png"
out.parent.mkdir(parents=True, exist_ok=True)
img.save(out)
print("wrote", out)