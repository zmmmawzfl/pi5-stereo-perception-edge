"""Camera capture should not copy frames twice (picamera2 make_array already copies)."""
import unittest

import numpy as np

from pi.capture.picamera2_backend import _owned_capture_array


class _Req:
    def __init__(self, arr):
        self.arr = arr
        self.names = []

    def make_array(self, name):
        self.names.append(name)
        return self.arr


class OwnedCaptureArrayTest(unittest.TestCase):
    def test_owning_contiguous_array_is_reused(self):
        arr = np.arange(3 * 4 * 3, dtype=np.uint8).reshape(3, 4, 3).copy()
        self.assertTrue(arr.flags.owndata)
        self.assertTrue(arr.flags.c_contiguous)
        req = _Req(arr)
        got = _owned_capture_array(req)
        self.assertIs(got, arr)
        self.assertEqual(req.names, ['main'])
        np.testing.assert_array_equal(got, arr)

    def test_non_owning_view_is_copied_and_contiguous(self):
        base = np.arange(4 * 6 * 3, dtype=np.uint8).reshape(4, 6, 3)
        view = base[:, ::2, :]
        self.assertFalse(view.flags.owndata)
        got = _owned_capture_array(_Req(view))
        self.assertIsNot(got, view)
        self.assertTrue(got.flags.owndata)
        self.assertTrue(got.flags.c_contiguous)
        np.testing.assert_array_equal(got, view)
        base[...] = 0
        self.assertNotEqual(int(got.sum()), 0)

    def test_owning_non_contiguous_array_is_made_c_contiguous(self):
        arr = np.asfortranarray(np.arange(3 * 4 * 3, dtype=np.uint8).reshape(3, 4, 3))
        self.assertTrue(arr.flags.owndata)
        self.assertFalse(arr.flags.c_contiguous)
        got = _owned_capture_array(_Req(arr))
        self.assertIsNot(got, arr)
        self.assertTrue(got.flags.owndata)
        self.assertTrue(got.flags.c_contiguous)
        np.testing.assert_array_equal(got, arr)


if __name__ == '__main__':
    unittest.main()
