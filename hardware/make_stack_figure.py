#!/usr/bin/env python3
"""生成 docs/images/stack_80_side.png：Pi 5 托盘 + 相机条叠装（侧视示意）

数值全部取自 pi_tray.scad 与 camera_mount.scad(stack=1) 的当前常量：
  托盘 132x70x7            z 0..7      （底面 4 个 M3 螺母槽：槽 1.5..4.0）
  Ø10x40 立柱（4 根）       z 7..47     （内 Ø3.4 过孔）
  相机条底板 base_t=8       z 47..55    （顶面 4 个 M3 螺母槽给风扇）
  相机立板 34 宽，plate_h=38 z 53..91
  IMX219 板 24x25x1.5       z 59.5..84.5（贴在立柱顶面，架空 1.0）
  风扇 40x40x20             z 21..41    （fan_boss_h=6 进风缝）
  Pi 5 板 85x56，stand_h=4  z 11..12.6
  M3x55：头坐底板顶面 z=55，尖到 z=0（齐平托盘底面）
"""
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 1600, 1090
MM = 7.0
Z0 = 792
CX = 780
BG = (247, 245, 239)
INK = (38, 38, 42)
GREY = (92, 90, 86)
PLA = (203, 165, 78)
PLA_D = (156, 124, 54)
PCB = (30, 100, 38)
PCB_D = (18, 64, 24)
STEEL = (158, 167, 177)
STEEL_D = (108, 116, 126)
NUT = (122, 86, 50)
FAN = (58, 63, 71)
RED = (192, 57, 43)
BLUE = (28, 92, 165)

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONTB = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'


def f(size, bold=False):
    try:
        return ImageFont.truetype(FONTB if bold else FONT, size)
    except Exception:
        return ImageFont.load_default()


img = Image.new('RGB', (W, H), BG)
d = ImageDraw.Draw(img)


def px(x):
    return CX + x * MM


def py(z):
    return Z0 - z * MM


def rect(x0, x1, z0, z1, fill, outline=INK, width=2, hatch=None, step=8):
    d.rectangle([px(x0), py(z1), px(x1), py(z0)], fill=fill, outline=outline, width=width)
    if hatch:
        X0, X1 = px(x0), px(x1)
        Y0, Y1 = py(z1), py(z0)
        k = X0 - Y1
        while k < X1 - Y0:
            xa, ya = max(X0, Y0 + k), max(Y0, X0 - k)
            xb, yb = min(X1, Y1 + k), min(Y1, X1 - k)
            if xa <= xb and ya <= yb:
                d.line([(xa, ya), (xb, yb)], fill=hatch, width=1)
            k += step


def bubble(n, x, z, color=INK, r=11):
    cx, cy = px(x), py(z)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255), outline=color, width=2)
    d.text((cx - 6, cy - 9), n, fill=color, font=f(15, True))


# ---------------- 零件 ----------------
rect(-66, 66, 0, 7, PLA, hatch=PLA_D)                 # 托盘
for sx in (-59, 59):
    rect(sx - 5, sx + 5, 7, 47, PLA, hatch=PLA_D)     # 立柱
rect(-65, 65, 47, 55, PLA, hatch=PLA_D)               # 相机条底板
for sx in (-40, 40):
    rect(sx - 17, sx + 17, 53, 91, PLA, hatch=PLA_D)  # 相机立板
    rect(sx - 12, sx + 12, 59.5, 84.5, PCB, outline=PCB_D, width=2)   # PCB
    d.line([(px(sx - 12), py(84.5)), (px(sx + 12), py(59.5))], fill=PCB_D, width=1)
    d.line([(px(sx - 12), py(59.5)), (px(sx + 12), py(84.5))], fill=PCB_D, width=1)
rect(-20, 20, 21, 41, FAN, outline=(28, 31, 36), width=2)             # 风扇
for sx in (-39, 19):
    rect(sx - 3.5, sx + 3.5, 7, 11, PLA, hatch=PLA_D)                 # Pi 支柱
rect(-42.5, 42.5, 11, 12.6, PCB, outline=PCB_D, width=2)              # Pi 板
for sx in (-59, 59):
    d.rectangle([px(sx - 2.75), py(58), px(sx + 2.75), py(55)], fill=STEEL, outline=STEEL_D, width=1)
    d.rectangle([px(sx - 1.5), py(55), px(sx + 1.5), py(0)], fill=STEEL, outline=STEEL_D, width=1)
    d.rectangle([px(sx - 2.75), py(3.9), px(sx + 2.75), py(1.5)], fill=NUT, outline=(84, 58, 32), width=1)
d.rectangle([px(-39 - 1.25), py(14.1), px(-39 + 1.25), py(11)], fill=STEEL, outline=STEEL_D, width=1)
d.rectangle([px(-39 - 1.25), py(11), px(-39 + 1.25), py(1.0)], fill=STEEL, outline=STEEL_D, width=1)
d.rectangle([px(16 - 2.75), py(21), px(16 + 2.75), py(19)], fill=STEEL, outline=STEEL_D, width=1)
d.rectangle([px(16 - 1.5), py(56), px(16 + 1.5), py(21)], fill=STEEL, outline=STEEL_D, width=1)


# ---------------- 尺寸链（左：竖向层厚；右：间隙） ----------------
def dim_v(x, z0, z1, text, color=BLUE, dy=0):
    xa = px(x)
    d.line([(xa, py(z0)), (xa, py(z1))], fill=color, width=1)
    d.line([(xa - 6, py(z0)), (xa + 6, py(z0))], fill=color, width=1)
    d.line([(xa - 6, py(z1)), (xa + 6, py(z1))], fill=color, width=1)
    d.text((xa + 9, (py(z0) + py(z1)) / 2 - 9 + dy), text, fill=color, font=f(15))


for (a, b, t) in [(0, 7, '7'), (7, 47, '40'), (47, 55, '8'), (55, 91, '36')]:
    dim_v(-84, a, b, t)
dim_v(-104, 0, 91, '总 91', dy=4)
dim_v(88, 21, 41, '20')
dim_v(88, 41, 47, '6')
dim_v(88, 12.6, 21, '8.4')
dim_v(88, 0, 7, '7')

# ---------------- 编号 ----------------
bubble('1', -58, 3.5)
bubble('2', 59, 30)
bubble('3', -59, 57.0)
bubble('4', -40, 66)
bubble('5', 0, 31)
bubble('6', -30, 11.8)
bubble('7', 16, 44)

# ---------------- 标题 ----------------
d.text((44, 22), 'Pi 5 托盘 + 相机条叠装（侧视示意，单位 mm，按比例）', fill=INK, font=f(31, True))
d.text((44, 66), '下方是托盘（Pi 5 的底座），上方是相机条（镜头朝外）。风扇、Pi 板、相机立板都投影到同一竖直截面里画。', fill=GREY, font=f(16))
d.text((44, 92), '注意：叠装螺钉实际在立板前面（y=+4 与 -25），立板在 y=-7..0，图上重叠只是投影关系，不会干涉。', fill=GREY, font=f(16))
d.text((44, 118), '灰 = 钢  绿 = PCB  土黄 = 打印件 PLA（斜线 = 实体）  白 = 空气', fill=GREY, font=f(16))

# ---------------- 图例条目 ----------------
items = [
    ('1', '托盘 132x70x7：Pi 5 的底座，底面 4 个 M3 螺母槽（1.5..4.0 深），两端 Ø3.4 孔可扎带/M3 固定'),
    ('2', 'Ø10x40 立柱 x4：把相机条撑高 40；中间 Ø3.4 过孔让 M3x55 直通'),
    ('3', 'M3x55 x4：头坐相机条底板顶面（55），杆穿立柱，拧进托盘底面的 M3 螺母，尖端到 0 齐平'),
    ('4', '相机条（叠装版）：底板 130x38x8 + 两块立板，立板正面仍按原样装 IMX219（板 24x25）'),
    ('5', '风扇 40x40x20：挂在底板下 4 个 Ø8x6 立柱上，6mm 缝进风'),
    ('6', 'Pi 5：85x56x1.6，站在 4 个 Ø7x4 支柱上（板面 12.6），M2.5x12 从板面拧进托盘'),
    ('7', '风扇 M3x35 x4：从风扇下方穿进底板里的螺母，尖藏在底板内部，顶面不露头'),
]
y = 826
for n, t in items:
    d.ellipse([44, y - 2, 70, y + 24], fill=(255, 255, 255), outline=INK, width=2)
    d.text((51, y + 1), n, fill=INK, font=f(15, True))
    d.text((82, y + 1), t, fill=INK, font=f(16))
    y += 29

d.text((44, 1046), '拆装：松掉 3 号里的 4 颗 M3x55，整条相机（含风扇）就能端走，托盘和 Pi 5 留在桌面。', fill=RED, font=f(16, True))

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'docs', 'images', 'stack_80_side.png')
img.save(os.path.normpath(out))
print('wrote', os.path.normpath(out), img.size)
