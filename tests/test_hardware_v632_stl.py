# -*- coding: utf-8 -*-
"""v6.3.2 打印件（双面垫片槽）与文档/自检脚本的轻量回归测试。"""
import contextlib
import importlib.util
import io
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HW = ROOT / 'hardware' / 'v6_imu_bar'
STL = HW / 'stl' / 'camera_mount_b80_fpc_down_imu.stl'


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HardwareV632Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = _load('v632_check_stl', HW / 'check_stl.py')
        cls.tris = cls.check.load_ascii_stl(str(STL))
        cls.info = cls.check.analyze(cls.tris)

    def test_mesh_is_watertight_single_component_and_expected_size(self):
        self.assertEqual(self.info['triangles'], 10340)
        self.assertEqual(self.info['vertices'], 5132)
        self.assertEqual(self.info['components'], 1)
        self.assertEqual(self.info['bad_edges'], 0)
        self.assertEqual(self.info['nonmanifold_edges'], 0)
        self.assertEqual(self.info['bbox'], ((-64.0, 64.0), (-31.6, 9.6), (0.0, 48.0)))
        self.assertAlmostEqual(self.info['volume_mm3'], 55478.0, delta=25.0)

    def test_eight_double_sided_washer_pockets_and_through_holes(self):
        problems = self.check.check_v632(self.info)
        self.assertEqual(problems, [])
        # 每个孔：z=0 与 z=0.4 底槽口/底槽顶、z=6.4 顶槽底、z=8 顶槽口各有 48 个 Ø7.4 环顶点
        verts = self.info['vertices_xyz']
        for hx, hy in self.check.EXPECTED['hole_centers']:
            for z, want in ((0.0, 48), (0.4, 48), (6.4, 48), (8.0, 48)):
                got = sum(1 for x, y, zz in verts
                          if abs(zz - z) < 1e-4 and abs(((x - hx) ** 2 + (y - hy) ** 2) ** 0.5 - 3.7) < 0.05)
                self.assertEqual(got, want, (hx, hy, z))
            self.assertEqual(sum(1 for x, y, zz in verts
                                 if abs(zz - 0.4) < 1e-4 and abs(((x - hx) ** 2 + (y - hy) ** 2) ** 0.5 - 1.8) < 0.05), 32)

    def test_scad_has_both_washer_pockets_and_expected_values(self):
        scad = (HW / 'camera_mount.scad').read_text(encoding='utf-8')
        self.assertRegex(scad, r'chassis_hole_d\s*=\s*3\.6')
        self.assertRegex(scad, r'chassis_washer_od\s*=\s*7\.0')
        self.assertRegex(scad, r'chassis_washer_clear\s*=\s*0\.4')
        self.assertRegex(scad, r'chassis_washer_depth\s*=\s*1\.6\b')
        self.assertRegex(scad, r'chassis_washer_depth_bottom\s*=\s*0\.4\b')
        self.assertRegex(scad, r'chassis_pad_d\s*=\s*11\.2')
        self.assertIn('chassis_washer_depth_bottom + 0.1', scad)
        # 上下槽合计 2.0，中间余 8-2.0=6.0（由测试与文档共同约束）
        self.assertAlmostEqual(8.0 - 1.6 - 0.4, 6.0)

    def test_readme_documents_v632_choices(self):
        readme = (HW / 'README.md').read_text(encoding='utf-8')
        for token in ('v6.3.2', 'Ø7.4×0.4', 'M3×14', 'M3×5', 'M3×8', '6.0', 'camera_mount_80_v632_washer_pockets.png'):
            self.assertIn(token, readme)
        self.assertIn('M3×5 仅适合车底板≤2 mm', readme)
        self.assertNotIn('8804 三角面', readme)

    def test_self_check_cli_passes(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.check.main([str(STL)])
        self.assertEqual(rc, 0)
        self.assertIn('PASS: v6.3.2', buf.getvalue())


if __name__ == '__main__':
    unittest.main()
