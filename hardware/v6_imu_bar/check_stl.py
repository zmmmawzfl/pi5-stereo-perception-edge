#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v6.3.3 支架 STL 自检（纯标准库）：水密/连通/外廓/体积 + 顶面垫片槽、底面全平与通孔环。

v6.3.3（2026-12-29）：取消 v6.3.2 的底面 Ø7.4×0.4 浅槽，底面全平；保留顶面 Ø7.4×1.6
沉台与 8×Ø11.2 加强耳。几何等同 v6.3.1（8,804 三角面 / 4,364 顶点 / 55.58 cm³）。

用法：
    python3 check_stl.py stl/camera_mount_b80_fpc_down_imu.stl
全部通过返回 0；有问题打印明细并返回 1。
"""
import math
import sys
from collections import defaultdict

EXPECTED = {
    'triangles': 8804,
    'vertices': 4364,
    'components': 1,
    'bbox': ((-64.0, 64.0), (-31.6, 9.6), (0.0, 48.0)),
    'volume_mm3': 55583.0,
    'hole_centers': [(sx * hx, hy) for hx in (52, 28) for sx in (-1, 1) for hy in (4, -26)],
    'pocket_r': 3.7,
    'through_r': 1.8,
    'top_pocket_z': (6.4, 8.0),
    'through_z': (0.0, 6.4),
    'bottom_flat_z': 0.0,
}


def load_ascii_stl(path):
    """读取 ASCII STL -> 三角形顶点列表（每项为 3 个 (x,y,z)）。"""
    tris = []
    cur = []
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        for line in f:
            s = line.strip()
            if s.startswith('vertex '):
                parts = s.split()
                if len(parts) != 4:
                    raise ValueError('bad vertex line: %r' % line)
                cur.append((float(parts[1]), float(parts[2]), float(parts[3])))
                if len(cur) == 3:
                    tris.append(tuple(cur))
                    cur = []
    if cur:
        raise ValueError('truncated triangle at EOF')
    if not tris:
        raise ValueError('no triangles found')
    return tris


def analyze(tris):
    """返回网格拓扑/外廓/体积信息。"""
    vmap = {}
    ids = []
    for t in tris:
        tri = []
        for v in t:
            k = (round(v[0], 5), round(v[1], 5), round(v[2], 5))
            if k not in vmap:
                vmap[k] = len(vmap)
            tri.append(vmap[k])
        ids.append(tuple(tri))
    edges = defaultdict(int)
    for a, b, c in ids:
        for u, v in ((a, b), (b, c), (c, a)):
            edges[tuple(sorted((u, v)))] += 1
    bad_edges = sum(1 for n in edges.values() if n != 2)
    nonmanifold = sum(1 for n in edges.values() if n > 2)

    parent = list(range(len(vmap)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for a, b, c in ids:
        union(a, b)
        union(b, c)
    comps = defaultdict(int)
    for t in ids:
        comps[find(t[0])] += 1

    keys = list(vmap.keys())
    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    zs = [k[2] for k in keys]
    bbox = ((min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs)))
    vol = 0.0
    for t in tris:
        a, b, c = t
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return {
        'triangles': len(tris),
        'vertices': len(vmap),
        'bad_edges': bad_edges,
        'nonmanifold_edges': nonmanifold,
        'components': len(comps),
        'bbox': bbox,
        'volume_mm3': vol,
        'vertices_xyz': keys,
    }


def _ring_count(verts, hx, hy, z, radius):
    return sum(1 for x, y, zz in verts
               if abs(zz - z) < 1e-4 and abs(math.hypot(x - hx, y - hy) - radius) < 0.05)


def check_v633(info, expected=EXPECTED):
    """核对 v6.3.3 关键几何；返回问题列表（空表示通过）。"""
    problems = []
    for key in ('triangles', 'vertices', 'components'):
        if info[key] != expected[key]:
            problems.append('%s %d != %d' % (key, info[key], expected[key]))
    if info['bad_edges'] or info['nonmanifold_edges']:
        problems.append('mesh not watertight: bad_edges=%d nonmanifold=%d' % (
            info['bad_edges'], info['nonmanifold_edges']))
    for axis, got in zip('xyz', info['bbox']):
        exp = expected['bbox']['xyz'.index(axis)]
        if abs(got[0] - exp[0]) > 0.01 or abs(got[1] - exp[1]) > 0.01:
            problems.append('bbox %s %r != %r' % (axis, got, exp))
    if abs(info['volume_mm3'] - expected['volume_mm3']) > 20.0:
        problems.append('volume %.1f mm^3 != %.1f (+/-20)' % (info['volume_mm3'], expected['volume_mm3']))
    verts = info['vertices_xyz']
    vr = expected['pocket_r']
    tr = expected['through_r']
    for hx, hy in expected['hole_centers']:
        for z in expected['top_pocket_z']:
            got = _ring_count(verts, hx, hy, z, vr)
            if got != 48:
                problems.append('hole (%s,%s) z=%s top pocket ring count %d != 48' % (hx, hy, z, got))
        for z in expected['through_z']:
            got = _ring_count(verts, hx, hy, z, tr)
            if got != 32:
                problems.append('hole (%s,%s) z=%s through ring count %d != 32' % (hx, hy, z, got))
        # 底面必须全平：z=0 不得有 Ø7.4 垫片环，z=0.4 不得有任何孔环顶点
        if _ring_count(verts, hx, hy, 0.0, vr) != 0:
            problems.append('hole (%s,%s) bottom z=0 has pocket ring (bottom not flat)' % (hx, hy))
        for z in (0.4,):
            if _ring_count(verts, hx, hy, z, vr) or _ring_count(verts, hx, hy, z, tr):
                problems.append('hole (%s,%s) unexpected ring at z=%s (obsolete bottom pocket)' % (hx, hy, z))
    return problems


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1 or argv[0] in ('-h', '--help'):
        print('usage: check_stl.py <camera_mount_b80_fpc_down_imu.stl>')
        return 2 if not argv or argv[0] not in ('-h', '--help') else 0
    try:
        tris = load_ascii_stl(argv[0])
        info = analyze(tris)
    except Exception as exc:
        print('ERROR:', exc)
        return 1
    print('triangles=%d vertices=%d components=%d bad_edges=%d nonmanifold=%d' % (
        info['triangles'], info['vertices'], info['components'],
        info['bad_edges'], info['nonmanifold_edges']))
    print('bbox x=(%.3f,%.3f) y=(%.3f,%.3f) z=(%.3f,%.3f) volume=%.2f mm^3' % (
        info['bbox'][0][0], info['bbox'][0][1], info['bbox'][1][0], info['bbox'][1][1],
        info['bbox'][2][0], info['bbox'][2][1], info['volume_mm3']))
    problems = check_v633(info)
    if problems:
        print('FAIL (%d):' % len(problems))
        for p in problems:
            print(' -', p)
        return 1
    print('PASS: v6.3.3 watertight, bottom flat, 8 top washer pockets (z=6.4..8.0) OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
