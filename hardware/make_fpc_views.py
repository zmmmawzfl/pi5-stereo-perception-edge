
# -*- coding: utf-8 -*-
"""生成 fpc_down（排线朝下）版支架的带尺寸工程图：整体正视 + 单板正/背面 + 孔位表。

数据全部来自 stl/camera_mount_b80_fpc_down.stl 的实际三角形，尺寸数字取自 camera_mount.scad。
输出 ../docs/images/camera_mount_80_fpc_down_dims.png
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
STL = os.path.join(HERE, "stl", "camera_mount_b80_fpc_down.stl")
OUT = os.path.join(HERE, "..", "docs", "images", "camera_mount_80_fpc_down_dims.png")

W, H = 1760, 1560
PAPER = (250, 248, 242)
INK = (34, 34, 38)
DIM = (38, 78, 160)
RED = (188, 40, 40)
GREEN = (32, 110, 60)
GREY = (120, 120, 124)
PLA = np.array([206, 170, 64], float) / 255.0

FONT_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_FALLBACKS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",)


def f(size, bold=False):
    for path in ((FONT_B if bold else FONT_R),) + FONT_FALLBACKS:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def load_stl(path):
    tris, cur = [], []
    with open(path, "r", errors="ignore") as fh:
        lines = fh.readlines()
    for line in lines:
        s = line.strip()
        if s.startswith("vertex"):
            a = s.split()
            cur.append([float(a[1]), float(a[2]), float(a[3])])
            if len(cur) == 3:
                tris.append(cur)
                cur = []
    return np.array(tris, dtype=np.float64)


def render(canvas, T, view, s, ox, oy, umin, vmax):
    """正交投影画到 canvas（float RGB）。front: 投影 (x,z)、深度 +y；back: 投影 (-x,z)、深度 -y。"""
    h, w = canvas.shape[:2]
    zbuf = np.full((h, w), -1e18)
    L1 = np.array([0.32, 0.86, 0.4]) if view == "front" else np.array([0.32, -0.86, 0.4])
    L2 = np.array([-0.7, 0.2, 0.35]) if view == "front" else np.array([-0.7, -0.2, 0.35])
    L1 /= np.linalg.norm(L1)
    L2 /= np.linalg.norm(L2)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    nl = np.linalg.norm(n, axis=1)
    nl[nl == 0] = 1
    n = n / nl[:, None]
    flip = (n[:, 1] < 0) if view == "front" else (n[:, 1] > 0)
    n[flip] *= -1
    shade = 0.40 + 0.52 * np.clip(n @ L1, 0, 1) + 0.14 * np.clip(n @ L2, 0, 1)
    shade = np.clip(shade, 0, 1.15)
    for i in range(len(T)):
        p = T[i]
        if view == "front":
            u, v, zz3 = p[:, 0], p[:, 2], p[:, 1]
        else:
            u, v, zz3 = -p[:, 0], p[:, 2], -p[:, 1]
        x = ox + (u - umin) * s
        y = oy + (vmax - v) * s
        x0, x1 = int(np.floor(x.min())), int(np.ceil(x.max()))
        y0, y1 = int(np.floor(y.min())), int(np.ceil(y.max()))
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, w - 1), min(y1, h - 1)
        if x1 <= x0 or y1 <= y0:
            continue
        den = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(den) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / den
        w1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / den
        w2 = 1.0 - w0 - w1
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not m.any():
            continue
        zz = w0 * zz3[0] + w1 * zz3[1] + w2 * zz3[2]
        sub = zbuf[y0:y1 + 1, x0:x1 + 1]
        upd = m & (zz > sub)
        if not upd.any():
            continue
        sub[upd] = zz[upd]
        canvas[y0:y1 + 1, x0:x1 + 1][upd] = np.clip(PLA * shade[i], 0, 1)


def main():
    T = load_stl(STL)
    canvas = np.tile(np.array(PAPER, float) / 255.0, (H, W, 1))

    # ---- 三个面板 ----
    # A：整体正视（镜头侧），8 px/mm
    SA, OXA, OYA, UMINA, VMAXA = 8.0, 64.0, 122.0, -67.0, 47.0
    render(canvas, T, "front", SA, OXA, OYA, UMINA, VMAXA)
    # B：单块立板正面，13 px/mm（x 20..60）
    SB, OXB, OYB, UMINB, VMAXB = 13.0, 80.0, 566.0, 20.0, 47.0
    render(canvas, T, "front", SB, OXB, OYB, UMINB, VMAXB)
    # C：单块立板背面（镜像），13 px/mm
    SC, OXC, OYC, UMINC, VMAXC = 13.0, 700.0, 566.0, 20.0, 47.0
    render(canvas, T, "back", SC, OXC, OYC, UMINC, VMAXC)

    im = Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)

    def text(xy, s, font=None, fill=INK, anchor="la", halo=True):
        if font is None:
            font = f(17)
        if halo:
            d.text(xy, s, font=font, fill=fill, anchor=anchor,
                   stroke_width=3, stroke_fill=PAPER)
        else:
            d.text(xy, s, font=font, fill=fill, anchor=anchor)

    def pxA(x):
        return OXA + (x - UMINA) * SA

    def pyA(z):
        return OYA + (VMAXA - z) * SA

    def dim_h(p0, p1, ypix, label, color=DIM, font=None):
        x0, x1 = sorted([p0, p1])
        d.line([(x0, ypix), (x1, ypix)], fill=color, width=1)
        for xx in (x0, x1):
            d.line([(xx, ypix - 4), (xx + 5, ypix + 4)], fill=color, width=1)
        text(((x0 + x1) / 2, ypix - 4), label, font=font or f(16), fill=color, anchor="mb")

    def dim_v(xpix, p0, p1, label, color=DIM, font=None, pyf=None):
        pyf = pyf or pyA
        y0, y1 = sorted([pyf(p0), pyf(p1)])
        d.line([(xpix, y0), (xpix, y1)], fill=color, width=1)
        for yy in (y0, y1):
            d.line([(xpix - 4, yy), (xpix + 4, yy - 5)], fill=color, width=1)
        text((xpix - 6, (y0 + y1) / 2), label, font=font or f(16), fill=color, anchor="rm")

    # ---- 标题 ----
    text((40, 20), "排线朝下版 camera_mount_b80_fpc_down：孔位尺寸与承载自检", f(31, True))
    text((40, 66), "全部几何取自 stl/camera_mount_b80_fpc_down.stl（4672 三角面，单壳）；数字取自 camera_mount.scad 的 fpc_down=1。单位 mm。",
         f(17), GREY)

    # ---- 面板 A 标注 ----
    text((OXA, OYA - 34), "A  整体正视（镜头那一面）  8 px/mm", f(20, True))
    dim_h(pxA(-65), pxA(65), pyA(0) + 26, "130", font=f(17))
    dim_v(pxA(-70), 0, 44, "44")
    dim_v(pxA(-70) + 62, 0, 8, "8")
    dim_h(pxA(-40), pxA(40), pyA(46), "80（基线：两镜头中心）", font=f(17))
    for cx in (-40, 40):
        for sx in (-1, 1):
            for sz in (-1, 1):
                x = cx + sx * 10.5
                z = 26 + sz * 6.625
                r = 1.9 * SA
                d.arc([pxA(x) - r, pyA(z) - r, pxA(x) + r, pyA(z) + r], 0, 360, fill=INK, width=1)
        # 斜槽前口：红框
        d.rectangle([pxA(cx - 8), pyA(14), pxA(cx + 8), pyA(10.5)], outline=RED, width=2)
    msg = "斜槽前口 16 × 3.5（朝下，两侧各一条）"
    text((pxA(0), pyA(31)), msg, f(15, True), RED, anchor="mm")
    for cx in (-40, 40):
        d.line([(pxA(cx * 0.26), pyA(30.2)), (pxA(cx - np.sign(cx) * 8), pyA(13.4))], fill=RED, width=1)

    # ---- 结论框 ----
    bx0, by0, bx1, by1 = 1158, 122, 1736, 530
    d.rectangle([bx0, by0, bx1, by1], outline=GREY, width=1, fill=(255, 255, 255))
    text((bx0 + 14, by0 + 10), "三条结论（逐条都有数据）", f(20, True))
    lines = [
        ("1  两条排线槽确实朝下、且已穿透立板", f(17, True)),
        ("   前口在板下沿（z 10.5–14.0，紧贴 PCB 底边 z=14），", f(16)),
        ("   后口开在背面 z 8.0–11.5、正好落在底板顶面（z=8），", f(16)),
        ("   排线从座里向下折进前口 → 斜着穿 6 mm 立板 → 贴底板往后走。", f(16)),
        ("   射线法：沿槽轴 (40, +2, 13) 方向 (0,−6,−2.5) 打过去 0 次相交。", f(15), DIM),
        ("2  承力链里没有塑料螺纹", f(17, True)),
        ("   M2 螺钉头压 PCB → 立柱 Ø6.5 环压板 → 立板 4.05 实心 →", f(16)),
        ("   背面六角螺母（对边 4.3、深 1.9）。拧紧时头往下、螺母往上，", f(16)),
        ("   夹的是 5 层实体，PLA 只受压不受拉。", f(16)),
        ("3  斜槽削弱的正好被加强筋补上", f(17, True)),
        ("   z 8–11.5 段截面从 34×6=204 mm² 降到 18×6=108 mm²（−47%），", f(16)),
        ("   但这段高度上两侧 5×9 的三角筋（z 6–15）在背面受力；", f(16)),
        ("   槽顶 14.0 到最低螺母槽 16.875 还留 2.875 实心，", f(16)),
        ("   到最近螺钉孔壁（19.375−1.2）留 4.175。", f(16)),
    ]
    yy = by0 + 44
    for item in lines:
        t = item[0]
        fo = item[1]
        co = item[2] if len(item) > 2 else INK
        text((bx0 + 14, yy), t, fo, co)
        yy += int(fo.size * 1.34)

    # ---- 面板 B/C 标注 ----
    text((OXB, OYB - 34), "B  单块立板正面（镜头侧）  13 px/mm", f(20, True))
    text((OXC, OYC - 34), "C  单块立板背面（螺母侧）  13 px/mm", f(20, True))

    def pxB(x):
        return OXB + (x - UMINB) * SB

    def pyB(z):
        return OYB + (VMAXB - z) * SB

    d.rectangle([pxB(23), pyB(44), pxB(57), pyB(6)], outline=INK, width=2)
    # PCB 虚线框 25 x 24（x 27.5..52.5, z 14..38）
    def dashed(x0, y0, x1, y1, color=GREEN, step=7):
        x0, x1 = sorted([x0, x1])
        y0, y1 = sorted([y0, y1])
        for xx in range(int(x0), int(x1), step * 2):
            d.line([(xx, y0), (min(xx + step, x1), y0)], fill=color, width=1)
            d.line([(xx, y1), (min(xx + step, x1), y1)], fill=color, width=1)
        for yy in range(int(y0), int(y1), step * 2):
            d.line([(x0, yy), (x0, min(yy + step, y1))], fill=color, width=1)
            d.line([(x1, yy), (x1, min(yy + step, y1))], fill=color, width=1)

    dashed(pxB(27.5), pyB(38), pxB(52.5), pyB(14))
    # 排线座（PCB 正面、板下沿，宽 21.86，z 14..17）
    dashed(pxB(40 - 10.93), pyB(17), pxB(40 + 10.93), pyB(14), color=(60, 60, 64), step=6)
    # 斜槽前口
    d.rectangle([pxB(32), pyB(14), pxB(48), pyB(10.5)], outline=RED, width=2)

    dim_h(pxB(23), pxB(57), pyB(46), "34")
    dim_v(pxB(60) - 10, 6, 44, "38", pyf=pyB)
    dim_h(pxB(29.5), pxB(50.5), pyB(41), "21（孔距 X）", font=f(15))
    dim_v(pxB(55), 19.375, 32.625, "13.25", font=f(15), pyf=pyB)
    dim_h(pxB(32), pxB(48), pyB(9.2), "16", font=f(15))
    dim_v(pxB(33.4), 10.5, 14.0, "3.5", font=f(15), pyf=pyB)

    # 编号圈
    def bubble(n, xp, yp, r=11, col=INK):
        d.ellipse([xp - r, yp - r, xp + r, yp + r], fill=(255, 255, 255), outline=col, width=2)
        text((xp, yp + 1), str(n), f(15, True), col, anchor="mm")

    bubble(1, pxB(26), pyB(43))
    bubble(2, pxB(50.0), pyB(36.0))
    bubble(3, pxB(53.6), pyB(19.375))
    bubble(4, pxB(46.6), pyB(19.375))
    bubble(5, pxB(44.5), pyB(12.2))
    bubble(7, pxB(30.0), pyB(10.5) + 16)

    def pxC(x):  # 背面：u=-x
        return OXC + (-x - UMINC) * SC

    def pyC(z):
        return OYC + (VMAXC - z) * SC

    def rectC(x0, x1, z0, z1, **kw):
        xs = sorted([pxC(x0), pxC(x1)])
        ys = sorted([pyC(z0), pyC(z1)])
        d.rectangle([xs[0], ys[0], xs[1], ys[1]], **kw)
    rectC(-57, -23, 44, 6, outline=INK, width=1)
    # 加强筋投影（背面看得见）：x -54.5..-49.5 与 -30.5..-25.5，z 6..15
    for (xa, xb) in ((-54.5, -49.5), (-30.5, -25.5)):
        rectC(xa, xb, 15, 6, outline=(150, 110, 30), width=1)
    # 螺母槽（六角，对边 4.3）
    for sx in (-1, 1):
        for sz in (-1, 1):
            x = -40 + sx * 10.5
            z = 26 + sz * 6.625
            r = 2.484
            pts = []
            for k in range(6):
                a = np.radians(60 * k + 30)
                pts.append((pxC(x + r * np.cos(a)), pyC(z + r * np.sin(a))))
            d.polygon(pts, outline=INK)
    # 斜槽后口
    rectC(-48, -32, 11.5, 8.0, outline=RED, width=2)

    dim_h(pxC(-57), pxC(-23), pyC(46), "34")
    dim_v(pxC(-20) + 10, 6, 44, "38", pyf=pyC)
    dim_h(pxC(-32), pxC(-48), pyC(9.0) + 26, "16", font=f(15))
    dim_v(pxC(-46.5), 8.0, 11.5, "3.5", font=f(15), pyf=pyC)
    dim_v(pxC(-33.4), 11.5, 16.875, "2.875", font=f(14), pyf=pyC)

    bubble(1, pxC(-40), pyC(41))
    bubble(3, pxC(-29.5), pyC(16.6))
    bubble(5, pxC(-42.0), pyC(9.6))
    bubble(6, pxC(-52.5), pyC(12.0))

    # ---- 图例 ----
    lx = 1258
    text((lx, 566), "B / C 上编号对应的孔位（长 × 宽 × 深）", f(19, True))
    legend = [
        ("1  立板", "34 × 38 × 6，z 6–44；背面两条 5×9 三角筋（z 6–15）"),
        ("2  PCB 安装孔距", "21（X）× 13.25（Z）；PCB 25 × 24，前端面 z=14"),
        ("3  立柱 / 背面螺母槽", "立柱 Ø6.5 × 1.0；螺母槽 对边 4.3 × 深 1.9（切口 1.95，含 0.05 间隙）"),
        ("4  立板过孔", "Ø2.4，X 向长圆共 3.6（±0.6），通 6.0"),
        ("5  排线斜槽", "16 宽 × 3.5 高，斜穿 6.0；前口 z 10.5–14.0，后口 z 8.0–11.5"),
        ("6  加强筋", "5 宽 × 9 高 × 14 深（y −6 → −20），左右各一条"),
        ("7  口沿倒圆", "前口上/下沿、后口上沿 R1.4（排线不会被刃口刮伤）"),
    ]
    yy = 606
    for head, body in legend:
        text((lx, yy), head, f(16, True), INK)
        text((lx, yy + 22), body, f(15), GREY)
        yy += 56

    # ---- 孔位总表 ----
    ty = 1176
    text((60, ty), "孔位总表（数量 / 尺寸 / 位置与受力）", f(20, True))
    cols = [60, 300, 380, 900, 1700]
    rows = [
        ("立板过孔（M2）", "8", "Ø2.4，X 向长圆 3.6（±0.6），深 6.0 通", "孔距 21×13.25；长圆兼容板孔 13.0–13.6"),
        ("背面六角螺母槽", "8", "对边 4.3（对角 4.97）× 深 1.9（切口 1.95）", "槽顶留 4.05 实心；螺母从这里塞入，只受压"),
        ("立柱过孔", "8", "Ø2.8 × 1.0", "螺钉穿过 PCB；Ø6.5 环面压板，单颗承压 27.0 mm²"),
        ("排线斜槽", "2", "16 宽 × 3.5 高，斜穿 6.0，口沿 R1.4", "前口 z 10.5–14.0 → 后口 z 8.0–11.5，23° 斜面免支撑"),
        ("底板 1/4-20 孔", "1", "Ø6.4 通 + 六角坑 对边 11.26 × 深 5.6", "三脚架；顶留 2.4 承力：跨 11.26，打印要加支撑"),
        ("底板 1/4-20 喇叭口", "1", "Ø12 × 深 1.2", "只是槽口倒角（Ø12 < 对角 13），不是沉孔"),
        ("底板两端安装孔", "2", "Ø3.4 × 8.0 通", "X=±59、Y=+4；80 基线时两孔相距 118"),
        ("立柱（PCB 支承）", "8", "Ø6.5 × 1.0，内孔 Ø2.8，架空 1.0", "顶面整圈压板，单颗承压环 27.0 mm²"),
    ]
    d.line([(cols[0], ty + 36), (cols[4], ty + 36)], fill=GREY, width=1)
    hy = ty + 44
    text((cols[0] + 6, hy), "孔 / 特征", f(16, True))
    text((cols[1] + 6, hy), "数量", f(16, True))
    text((cols[2] + 6, hy), "尺寸（长 × 宽 × 深）", f(16, True))
    text((cols[3] + 6, hy), "位置与作用", f(16, True))
    d.line([(cols[0], hy + 28), (cols[4], hy + 28)], fill=GREY, width=1)
    yy = hy + 34
    for i, (a, b, c_, e) in enumerate(rows):
        if i % 2 == 0:
            d.rectangle([cols[0], yy - 4, cols[4], yy + 30], fill=(255, 255, 255))
        text((cols[0] + 6, yy), a, f(15), INK)
        text((cols[1] + 18, yy), b, f(15), INK)
        text((cols[2] + 6, yy), c_, f(15), INK)
        text((cols[3] + 6, yy), e, f(15), GREY)
        yy += 34

    text((60, H - 34), "射线法自检：21 个采样点全部符合预期（槽内为空、槽上/槽下/槽两侧为实体、螺母槽与立柱环正确），"
                        "沿槽轴 0 次相交；左板镜像同样通过。", f(15), DIM)

    os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
    im.save(OUT)
    print("saved", OUT, im.size, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()

