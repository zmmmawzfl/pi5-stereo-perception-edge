#!/usr/bin/env python3
"""多零件 STL 预览渲染器（正交投影 + z-buffer + 两盏平行光）

这台机器没有 xvfb，openscad 只能导出 STL 不能出 PNG；这个脚本直接光栅化 STL，
用 numpy 做重心坐标插值与深度测试，输出带配色的 PNG，用来给打印件做装配示意图。

用法：
  python3 render_stl.py out.png tray.stl:#c8a24a0 bar.stl:#c8a24a pi.stl:#2e7d32 \
      --yaw 35 --pitch 22 --size 1600x1100 --bg f7f5ef --title "..."
"""
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def load_stl(path):
    tris, cur = [], []
    with open(path, 'r', errors='ignore') as f:
        for line in f:
            s = line.strip()
            if s.startswith('vertex'):
                q = s.split()
                cur.append((float(q[1]), float(q[2]), float(q[3])))
                if len(cur) == 3:
                    tris.append(tuple(cur))
                    cur = []
    return np.array(tris, dtype=np.float64)


def parse_hex(text):
    h = text.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"颜色必须是 3 或 6 位十六进制：{text!r}")
    try:
        return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], float) / 255.0
    except ValueError:
        raise ValueError(f"颜色必须是 3 或 6 位十六进制：{text!r}") from None


def parse_spec(spec):
    if ':' not in spec:
        raise ValueError(f"模型参数必须是 路径:颜色，收到 {spec!r}")
    path, hexcol = spec.rsplit(':', 1)
    if not path.strip():
        raise ValueError(f"模型参数缺少路径：{spec!r}")
    return path, parse_hex(hexcol)


def rot(yaw, pitch):
    cy, sy = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    cp, sp = np.cos(np.radians(pitch)), np.sin(np.radians(pitch))
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return rx @ rz


def main():
    args = sys.argv[1:]
    if not args:
        raise ValueError("用法: render_stl.py OUT [模型:颜色 ...] [--yaw 角度] [--pitch 角度] [--size WxH] [--bg 颜色] [--title 标题]")
    out = args.pop(0)
    specs, yaw, pitch, size = [], 35.0, 22.0, (1600, 1100)
    bg = np.array([0.97, 0.96, 0.94])
    title = ''
    while args:
        a = args.pop(0)
        if a == '--yaw':
            yaw = float(args.pop(0))
        elif a == '--pitch':
            pitch = float(args.pop(0))
        elif a == '--size':
            w, h = args.pop(0).split('x')
            size = (int(w), int(h))
        elif a == '--bg':
            bg = parse_hex(args.pop(0))
        elif a == '--title':
            title = args.pop(0)
        else:
            specs.append(parse_spec(a))

    R = rot(yaw, pitch)
    light1 = np.array([0.35, -0.55, 0.75]); light1 /= np.linalg.norm(light1)
    light2 = np.array([-0.6, 0.3, 0.4]); light2 /= np.linalg.norm(light2)

    parts = []
    for path, col in specs:
        T = load_stl(path)
        P = T.reshape(-1, 3) @ R.T
        parts.append((P.reshape(-1, 3, 3), col))
    if not parts:
        raise ValueError("至少需要一个 模型:颜色 参数")
    allp = np.concatenate([p[0].reshape(-1, 3) for p in parts], 0)
    lo, hi = allp.min(0), allp.max(0)
    ctr = (lo + hi) / 2.0
    span = (hi - lo)[:2]
    W, H = size
    margin = 0.08

    ss = 2  # 超采样
    Wb, Hb = W * ss, H * ss
    denom = [float(s) if float(s) > 1e-9 else np.inf for s in span]
    if not np.isfinite(denom).any():
        raise ValueError("模型在投影平面内没有跨度，无法渲染")
    scale = min(Wb * (1 - 2 * margin) / denom[0], Hb * (1 - 2 * margin) / denom[1])
    img = np.tile(bg, (Hb, Wb, 1))
    zbuf = np.full((Hb, Wb), -1e18)   # 相机在 +z 方向：z 越大越近

    for T, col in parts:
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        nl = np.linalg.norm(n, axis=1)
        nl[nl == 0] = 1
        n = n / nl[:, None]
        # 双面光照：法线朝向镜头就翻过来（STL 法线方向不可靠）
        flip = n[:, 2] < 0
        n[flip] *= -1
        shade = 0.30 + 0.62 * np.clip(n @ light1, 0, 1) + 0.22 * np.clip(n @ light2, 0, 1)
        shade = np.clip(shade, 0, 1.25)

        for i in range(len(T)):
            p = T[i]
            x = (p[:, 0] - ctr[0]) * scale + Wb / 2
            y = -(p[:, 1] - ctr[1]) * scale + Hb / 2
            z = p[:, 2]
            x0, x1 = int(np.floor(x.min())), int(np.ceil(x.max()))
            y0, y1 = int(np.floor(y.min())), int(np.ceil(y.max()))
            x0, y0 = max(x0, 0), max(y0, 0)
            x1, y1 = min(x1, Wb - 1), min(y1, Hb - 1)
            if x1 < x0 or y1 < y0:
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
            zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
            sub = zbuf[y0:y1 + 1, x0:x1 + 1]
            upd = m & (zz > sub)
            if not upd.any():
                continue
            sub[upd] = zz[upd]
            colimg = np.clip(col * shade[i], 0, 1)
            region = img[y0:y1 + 1, x0:x1 + 1]
            region[upd] = colimg

    img8 = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    im = Image.fromarray(img8).resize((W, H), Image.LANCZOS)
    if title:
        d = ImageDraw.Draw(im)
        try:
            font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 34)
        except Exception:
            font = ImageFont.load_default()
        d.text((28, 22), title, fill=(40, 40, 40), font=font)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    im.save(out)
    print('wrote', out, im.size)


if __name__ == '__main__':
    try:
        main()
    except ValueError as exc:
        print(f'render_stl: {exc}', file=sys.stderr)
        raise SystemExit(2)