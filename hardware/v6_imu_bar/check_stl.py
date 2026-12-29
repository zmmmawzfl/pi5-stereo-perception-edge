#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v6.3.2 支架 STL 自检（纯标准库）：水密/连通/外廓/体积 + 8 个双面垫片槽的环。

用法：
    python3 check_stl.py stl/camera_mount_b80_fpc_down_imu.stl
全部通过返回 0；有问题打印明细并返回 1。
"""
import math
import sys
from collections import defaultdict

EXPECTED = {
    'triangles': 10340,
    'vertices': 5132,
    'components': 1,
    'bbox': ((-64.0, 64.0), (-31.6, 9.6), (0.0, 48.0)),
    'volume_mm3': 55478.5,
    'hole_centers': [(sx * hx, hy) for hx in (52, 28) for sx in (-1, 1) for hy in (4, -26)],
    'pocket_r': 3.7,
    'through_r': 1.8,
    'z_levels': (0.0, 0.4, 6.4, 8.0),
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


def check_v632(info, expected=EXPECTED):
    """核对 v6.3.2 关键几何；返回问题列表（空表示通过）。"""
    problems = []
    if info['triangles'] != expected['triangles']:
        problems.append('triangles %d != %d' % (info['triangles'], expected['triangles']))
    if info['vertices'] != expected['vertices']:
        problems.append('vertices %d != %d' % (info['vertices'], expected['vertices']))
    if info['components'] != expected['components']:
        problems.append('components %d != %d' % (info['components'], expected['components']))
    if info['bad_edges'] or info['nonmanifold_edges']:
        problems.append('mesh not watertight: bad_edges=%d nonmanifold=%d' % (
            info['bad_edges'], info['nonmanifold_edges']))
    for axis, got in zip('xyz', info['bbox']):
        exp = expected['bbox']['xyz'.index(axis)]
        if abs(got[0] - exp[0]) > 0.01 or abs(got[1] - exp[1]) > 0.01:
            problems.append('bbox %s %r != %r' % (axis, got, exp))
    if abs(info['volume_mm3'] - expected['volume_mm3']) > 20.0:
        problems.append('volume %.1f mm^3 != %.1f (+/-20)' % (info['volume_mm3'], expected['volume_mm3']))
    # 8 holes: ring vertex counts at z levels
    vr = expected['pocket_r']
    tr = expected['through_r']
    verts = info['vertices_xyz']
    for hx, hy in expected['hole_centers']:
        for z in expected['z_levels']:
            rp = sum(1 for x, y, zz in verts
                     if abs(zz - z) < 1e-4 and abs(math.hypot(x - hx, y - hy) - vr) < 0.05)
            if z in (0.0, 0.4, 6.4, 8.0) and rp != 48:
                problems.append('hole (%s,%s) z=%s pocket ring count %d != 48' % (hx, hy, z, rp))
            if z in (0.4, 6.4):
                rh = sum(1 for x, y, zz in verts
                         if abs(zz - z) < 1e-4 and abs(math.hypot(x - hx, y - hy) - tr) < 0.05)
                if rh != 32:
                    problems.append('hole (%s,%s) z=%s through ring count %d != 32' % (hx, hy, z, rh))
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
    problems = check_v632(info)
    if problems:
        print('FAIL (%d):' % len(problems))
        for p in problems:
            print(' -', p)
        return 1
    print('PASS: v6.3.2 watertight, 8 double-sided washer pockets (top z=6.4 / bottom z=0.4) OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
