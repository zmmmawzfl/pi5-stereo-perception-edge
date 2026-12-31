# -*- coding: utf-8 -*-
"""v6.3.3 打印件（底面全平 + 顶面垫片槽）与文档/自检脚本的轻量回归测试。"""
import contextlib
import importlib.util
import io
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HW = ROOT / 'hardware' / 'v6_imu_bar'
STL = HW / 'stl' / 'camera_mount_b80_fpc_down_imu.stl'


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HardwareV633Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = _load('v633_check_stl', HW / 'check_stl.py')
        cls.tris = cls.check.load_ascii_stl(str(STL))
        cls.info = cls.check.analyze(cls.tris)

    def test_mesh_is_watertight_single_component_and_expected_size(self):
        self.assertEqual(self.info['triangles'], 8804)
        self.assertEqual(self.info['vertices'], 4364)
        self.assertEqual(self.info['components'], 1)
        self.assertEqual(self.info['bad_edges'], 0)
        self.assertEqual(self.info['nonmanifold_edges'], 0)
        self.assertEqual(self.info['bbox'], ((-64.0, 64.0), (-31.6, 9.6), (0.0, 48.0)))
        self.assertAlmostEqual(self.info['volume_mm3'], 55583.0, delta=25.0)

    def test_top_washer_pockets_and_flat_bottom_with_through_holes(self):
        problems = self.check.check_v633(self.info)
        self.assertEqual(problems, [])
        verts = self.info['vertices_xyz']
        for hx, hy in self.check.EXPECTED['hole_centers']:
            # 顶槽口 z=8 与顶槽底 z=6.4 各 48 个 Ø7.4 环顶点；底面 z=0 只有 Ø3.6 通孔口
            for z in (6.4, 8.0):
                got = sum(1 for x, y, zz in verts
                          if abs(zz - z) < 1e-4 and abs(((x - hx) ** 2 + (y - hy) ** 2) ** 0.5 - 3.7) < 0.05)
                self.assertEqual(got, 48, (hx, hy, z))
            for z in (0.0, 6.4):
                got = sum(1 for x, y, zz in verts
                          if abs(zz - z) < 1e-4 and abs(((x - hx) ** 2 + (y - hy) ** 2) ** 0.5 - 1.8) < 0.05)
                self.assertEqual(got, 32, (hx, hy, z))
            self.assertEqual(sum(1 for x, y, zz in verts
                                 if abs(zz) < 1e-4 and abs(((x - hx) ** 2 + (y - hy) ** 2) ** 0.5 - 3.7) < 0.05), 0)
        # v6.3.2 底槽的 z=0.4 环必须完全消失，底面全平
        self.assertEqual(sum(1 for x, y, zz in verts if abs(zz - 0.4) < 1e-4), 0)

    def test_scad_has_top_pocket_only_and_flat_bottom_default(self):
        scad = (HW / 'camera_mount.scad').read_text(encoding='utf-8')
        self.assertRegex(scad, r'chassis_hole_d\s*=\s*3\.6')
        self.assertRegex(scad, r'chassis_washer_od\s*=\s*7\.0')
        self.assertRegex(scad, r'chassis_washer_clear\s*=\s*0\.4')
        self.assertRegex(scad, r'chassis_washer_depth\s*=\s*1\.6\b')
        self.assertRegex(scad, r'chassis_washer_depth_bottom\s*=\s*0\.0\b')
        self.assertRegex(scad, r'chassis_pad_d\s*=\s*11\.2')
        self.assertIn('chassis_washer_depth_bottom > 0', scad)
        # 顶槽 1.6，底平，中间余 8-1.6=6.4
        self.assertAlmostEqual(8.0 - 1.6 - 0.0, 6.4)
        self.assertNotRegex(scad, r'chassis_washer_depth_bottom\s*=\s*0\.4\b')

    def test_readme_documents_v633_choices(self):
        readme = (HW / 'README.md').read_text(encoding='utf-8')
        for token in ('v6.3.3', 'Ø7.4×1.6', 'M3×14', 'M3×12', 'M3×5', 'M3×8', '6.4',
                      '底面全平', 'camera_mount_80_v633_washer_pockets.png'):
            self.assertIn(token, readme)
        self.assertIn('M3×5 仅适合车底板≤2 mm', readme)
        self.assertIn('已取消', readme)
        for token in ('12.3–12.7', '12.8–13.6', '4.1–4.5', '无底垫片', '加底垫片'):
            self.assertIn(token, readme)
        self.assertNotIn('12.3–13.1', readme)
        fig = (HW / 'make_washer_pocket_views.py').read_text(encoding='utf-8')
        self.assertIn('12.3–12.7', fig)
        self.assertIn('12.8–13.6', fig)
        self.assertNotIn('12.3–13.1', fig)

    def test_self_check_cli_passes(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.check.main([str(STL)])
        self.assertEqual(rc, 0)
        self.assertIn('PASS: v6.3.3', buf.getvalue())

    def test_hole_pattern_and_figure_match_product_drawing(self):
        scad = (HW / 'camera_mount.scad').read_text(encoding='utf-8')
        vals = {}
        for key in ('chassis_hole_x_out', 'chassis_hole_x_in',
                    'chassis_hole_y_front', 'chassis_hole_row_dy'):
            m = re.search(r'%s\s*=\s*([0-9.]+)' % key, scad)
            self.assertIsNotNone(m, key)
            vals[key] = float(m.group(1))
        self.assertEqual(vals, {
            'chassis_hole_x_out': 52.0, 'chassis_hole_x_in': 28.0,
            'chassis_hole_y_front': 4.0, 'chassis_hole_row_dy': 30.0,
        })
        within = vals['chassis_hole_x_out'] - vals['chassis_hole_x_in']
        inner = 2.0 * vals['chassis_hole_x_in']
        outer = 2.0 * vals['chassis_hole_x_out']
        self.assertEqual((within, inner, outer), (24.0, 56.0, 104.0))
        expected = {(sx * hx, hy) for hx in (52.0, 28.0) for sx in (-1, 1)
                    for hy in (4.0, -26.0)}
        self.assertEqual(set(self.check.EXPECTED['hole_centers']), expected)
        fig = HW / 'camera_mount_80_mount_holes.png'
        self.assertTrue(fig.is_file())
        data = fig.read_bytes()
        self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack('>II', data[16:24]), (1800, 1170))
        script = (HW / 'make_mount_holes_views.py').read_text(encoding='utf-8')
        self.assertIn('camera_mount_80_mount_holes.png', script)
        readme = (HW / 'README.md').read_text(encoding='utf-8')
        for token in ('camera_mount_80_mount_holes.png', '24×30', '56 mm', '104 mm',
                      '12 / 36 / 92 / 116', '2.5 / 5.5 / 10.5', 'overlay_check.png'):
            self.assertIn(token, readme)


if __name__ == '__main__':
    unittest.main()
