#!/usr/bin/env python3
"""生成 docs/images/pi5_box_80_section.png：Pi 5 盒子 + 相机顶盖（两个剖面，单位 mm）

数值取自 pi_box.scad / camera_mount.scad(lid=1) / pi_tray.scad 的当前常量：
  盒子 132x70x47      地板 7（底面 4 个 M3 螺母槽 1.5..4.0）、四壁 3、圆角 r8
  顶盖 132x70x8       z 47..55（底面 4 个 M3 螺母槽给风扇，顶面装相机）
  相机立板 + 模组       z 53..91（plate_h=38，与顶盖重叠 2）
  M3x55 x4           头 55..56.6，杆 0..55，螺母槽 1.5..3.9
  Pi 5 板 85x56x1.6   z 11..12.6（站在 Ø7x4 支柱上）
  风扇 40x40x20       z 21..41（顶盖底面 4 个 Ø8x6 立柱，6mm 进风缝）
  长边窗 70x9 z 12..21；短边窗 52x20 z 7..27
剖面 A 走 x=+59（穿过 M3x55 与排线槽），剖面 B 走 x=-10（穿过 Pi 板与风扇）。
"""
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 1600, 1050
MM = 4.7
Z0 = 700
CXA, CXB = 430, 1180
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

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONTB = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"


def f(size, bold=False):
    try:
        return ImageFont.truetype(FONTB if bold else FONT, size)
    except Exception:
        return ImageFont.load_default()


img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)


def X(cx, y):
    return cx + y * MM


def Y(z):
    return Z0 - z * MM


def rect(cx, y0, y1, z0, z1, fill, outline=INK, width=2, hatch=None, step=7):
    x0, x1 = X(cx, y0), X(cx, y1)
    za, zb = Y(z1), Y(z0)
    d.rectangle([x0, za, x1, zb], fill=fill, outline=outline, width=width)
    if hatch:
        X0, X1, Y0, Y1b = x0, x1, za, zb
        k = X0 - Y1b
        while k < X1 - Y0:
            xa, ya = max(X0, Y0 + k), max(Y0, X0 - k)
            xb, yb = min(X1, Y1b + k), min(Y1b, X1 - k)
            if xa <= xb and ya <= yb:
                d.line([(xa, ya), (xb, yb)], fill=hatch, width=1)
            k += step


def dashed_rect(cx, y0, y1, z0, z1, color=(140, 138, 132), dash=4):
    x0, x1 = X(cx, y0), X(cx, y1)
    za, zb = Y(z1), Y(z0)
    for (ax, ay, bx, by) in ((x0, za, x1, za), (x0, zb, x1, zb), (x0, za, x0, zb), (x1, za, x1, zb)):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) / (dash * 2)))
        for i in range(n):
            t0 = i / n
            t1 = min(1.0, (i + 0.5) / n)
            d.line([(ax + (bx - ax) * t0, ay + (by - ay) * t0), (ax + (bx - ax) * t1, ay + (by - ay) * t1)], fill=color, width=2)


def bubble(n, cx, y, z, color=INK, r=10):
    px, py = X(cx, y), Y(z)
    d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255), outline=color, width=2)
    tw = d.textlength(n, font=f(14, True))
    d.text((px - tw / 2, py - 8), n, fill=color, font=f(14, True))


def dim_v(cx, y, z0, z1, text, color=BLUE, dx=0, size=14):
    xa = X(cx, y) + dx
    d.line([(xa, Y(z0)), (xa, Y(z1))], fill=color, width=1)
    d.line([(xa - 5, Y(z0)), (xa + 5, Y(z0))], fill=color, width=1)
    d.line([(xa - 5, Y(z1)), (xa + 5, Y(z1))], fill=color, width=1)
    d.text((xa + 7, (Y(z0) + Y(z1)) / 2 - 8), text, fill=color, font=f(size))

def wall_pair(cx):
    """两侧长壁：z 7..47，中间 z 12..21 是长边窗（挖空）。"""
    for (y0, y1) in ((-46, -43), (21, 24)):
        rect(cx, y0, y1, 7, 12, PLA, hatch=PLA_D)
        rect(cx, y0, y1, 21, 47, PLA, hatch=PLA_D)


# ================= 剖面 A：x=+59 =================
rect(CXA, -46, 24, 0, 7, PLA, hatch=PLA_D)                      # 地板
wall_pair(CXA)
rect(CXA, -46, 24, 47, 55, PLA, hatch=PLA_D)                    # 顶盖
# 螺母槽（Ø7.2 入口 0..1.5、六角 1.5..3.9、上方 Ø3.4 通到内腔）
rect(CXA, 0.4, 7.6, 0, 1.5, BG, width=1)
rect(CXA, 1.15, 6.85, 1.5, 3.9, BG, width=1)
rect(CXA, 2.3, 5.7, 3.9, 7.05, BG, width=1)
rect(CXA, 1.15, 6.85, 1.5, 3.9, NUT, outline=(84, 58, 32), width=1)   # 螺母
rect(CXA, 2.3, 5.7, 0, 55, STEEL, outline=STEEL_D, width=1)          # 螺杆
rect(CXA, 1.25, 6.75, 55, 56.6, STEEL, outline=STEEL_D, width=1)     # 螺钉头
rect(CXA, 2.3, 5.7, 47, 55, BG, width=1)                             # 顶盖上的 M3 过孔
rect(CXA, 8, 18, 46.9, 55.1, BG, width=1)                            # 排线槽（通孔）

# ================= 剖面 B：x=-10 =================
rect(CXB, -46, 24, 0, 7, PLA, hatch=PLA_D)
wall_pair(CXB)
rect(CXB, -46, 24, 47, 55, PLA, hatch=PLA_D)
rect(CXB, -39, 17, 11, 12.6, PCB, outline=PCB_D, width=2)            # Pi 板
rect(CXB, -31, 9, 21, 41, FAN, outline=(28, 31, 36), width=2)        # 风扇

# 立板与模组在 z 55 以上的投影（本剖面不切，虚线示意）
for cx in (CXA, CXB):
    dashed_rect(cx, -6, 0, 53, 91)
    dashed_rect(cx, 1, 2.5, 59.5, 84.5, color=(120, 150, 120))
d.text((X(CXA, -20), Y(91) - 20), "虚线 = 相机立板（y -6..0，x 23..57）与 IMX219 板（y 1..2.5）：这一刀没切到", fill=GREY, font=f(13))
d.text((X(CXB, -20), Y(91) - 20), "虚线 = 相机立板与 IMX219 板：这一刀没切到，只画投影", fill=GREY, font=f(13))

# ================= 尺寸链 =================
for (a, b, t) in ((0, 7, "7"), (7, 47, "40"), (47, 55, "8"), (55, 91, "36")):
    dim_v(CXA, -58, a, b, t)
dim_v(CXA, -70, 0, 91, "总 91")
for (a, b, t) in ((7, 12.6, "5.6"), (12.6, 21, "8.4"), (21, 41, "20"), (41, 47, "6"), (47, 55, "8")):
    dim_v(CXB, 34, a, b, t)

# ================= 编号 =================
bubble("1", CXA, -2, 2.7)
bubble("2", CXA, 4, 30)
bubble("3", CXA, -20, 51)
bubble("4", CXA, 13, 51)
bubble("5", CXA, -44.5, 16.5)
bubble("6", CXB, -11, 12.3)
bubble("7", CXB, 0, 31)
bubble("8", CXB, 0, 44)

# ================= 文字 =================
d.text((44, 20), "Pi 5 盒子 + 相机顶盖（两个剖面，单位 mm，按比例）", fill=INK, font=f(30, True))
d.text((44, 62), "剖面 A 过 x=+59：切到 M3x55 与排线槽；剖面 B 过 x=-10：切到 Pi 板与风扇。", fill=GREY, font=f(15))
d.text((44, 86), "灰 = 钢  绿 = PCB  土黄 = 打印件 PLA（斜线 = 实体）  白 = 空气    横轴 = Y（-46 在左、+24 在右）", fill=GREY, font=f(15))
d.text((44, 110), "顶盖就是相机条底板：装上去的 8mm 板就是盒子顶面，下面 4 颗 M3x55 一路穿到地板里的螺母。", fill=GREY, font=f(15))

d.text((X(CXA, -40), 200), "剖面 A（x=+59）：M3x55 的路", fill=INK, font=f(17, True))
d.text((X(CXA, -40), 224), "这一刀切到 M3x55 与排线槽（x=+59 在槽的 50..62 里）", fill=GREY, font=f(13))
d.text((X(CXB, -40), 200), "剖面 B（x=-10）：Pi 与风扇", fill=INK, font=f(17, True))
d.text((X(CXB, -40), 224), "这一刀切 Pi 板与风扇；Pi 支柱在 x=-39/+19，本剖面不切到", fill=GREY, font=f(13))

# ================= 图例 =================
items = [
    ("1", "地板里的 M3 螺母槽：Ø7.2 入口（0..1.5）+ 六角槽（1.5..3.9）；螺母从底面顶进去，靠槽顶承力"),
    ("2", "M3x55 x4：头坐顶盖顶面（55），杆穿顶盖 8 + 内腔 40，拧进地板的螺母，尖端到 0 齐平底面"),
    ("3", "顶盖（相机条 lid=1）：132x70x8；底面 4 个 M3 螺母槽给风扇，顶面照旧装 IMX219 与立板"),
    ("4", "排线槽 2 条：|x| 50..62、y 8..18 通孔；FPC 从模组外侧垂下来直接落进盒子，离 M3 螺钉头留 1.25"),
    ("5", "长边窗 70x9（z 12..21）：USB-C + 2×microHDMI；短边窗 52x20（z 7..27）：USB/网口 + microSD"),
    ("6", "Pi 5：85x56x1.6，站 4 个 Ø7x4 支柱上（板面 12.6），M2.5x12 从板面拧进地板螺母"),
    ("7", "风扇 40x40x20：吊在顶盖底面的 4 个 Ø8x6 立柱上；底面离 Pi 板 8.4"),
    ("8", "进风缝 6：风扇顶面到顶盖底面，四周全开进风"),
]
y = 762
for n, t in items:
    d.ellipse([44, y - 2, 70, y + 22], fill=(255, 255, 255), outline=INK, width=2)
    tw = d.textlength(n, font=f(14, True))
    d.text((57 - tw / 2, y + 2), n, fill=INK, font=f(14, True))
    d.text((82, y + 2), t, fill=INK, font=f(16))
    y += 27

d.text((44, 1000), "拆装：松掉 4 颗 M3x55，顶盖连同相机和风扇整拿走，盒子和 Pi 5 留原地；螺母在盒底，不会跟着掉。", fill=RED, font=f(16, True))

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "images", "pi5_box_80_section.png")
img.save(os.path.normpath(out))
print("wrote", os.path.normpath(out), img.size)
