"""不用相机：按 Picamera2 请求的格式打包颜色，验证采集到线格式的 BGR 契约。"""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from pi.capture.picamera2_backend import Picamera2Backend
from pi.stream.publisher import ZmqPublisher
from shared.messages import FramePacket


# 模拟场景给出已知的 RGB 色块。两眼的 G 也不一样，不会把左右互换误认作红蓝通道互换。
TARGET_RGB = {"left": (239, 47, 17), "right": (13, 83, 219)}
WIDTH, HEIGHT = 32, 16


def camera_for(rgb):
    cam = Mock()
    cam.create_video_configuration.side_effect = lambda **opts: opts
    cam.capture_metadata.return_value = {"SensorTimestamp": 1_000_000}

    def configure(config):
        main = config["main"]
        w, h = main["size"]
        # Picamera2 的数组保留 DRM 小端打包字节，不能无条件让假相机返回 BGR。
        pixel = {"RGB888": rgb[::-1], "BGR888": rgb}[main["format"]]
        request = cam.capture_request.return_value
        request.make_array.side_effect = {"main": np.full((h, w, 3), pixel, np.uint8)}.__getitem__
        request.get_metadata.return_value = cam.capture_metadata.return_value

    cam.configure.side_effect = configure
    return cam


def expected_bgr(side):
    return np.full((HEIGHT, WIDTH, 3), TARGET_RGB[side][::-1], dtype=np.uint8)


class TestCaptureColor(unittest.TestCase):
    def setUp(self):
        self.cameras = [camera_for(TARGET_RGB[side]) for side in ("left", "right")]
        fake = SimpleNamespace(Picamera2=self.cameras.__getitem__)
        backend = Picamera2Backend(width=WIDTH, height=HEIGHT, warmup_frames=0)
        self.addCleanup(backend.close)
        with patch.dict(sys.modules, {"picamera2": fake}), patch("pi.capture.picamera2_backend.time"):
            self.pair = backend.read()  # 走实机后端的 start、_open、_grab_once；相机设备是假的

    def test_requests_bgr_bytes_on_both_cameras(self):
        for side, cam in zip(("left", "right"), self.cameras):
            with self.subTest(side=side, check="main.format"):
                main = cam.create_video_configuration.call_args.kwargs["main"]
                self.assertEqual(main["format"], "RGB888")
            with self.subTest(side=side, check="CapturedPair"):
                frame = getattr(self.pair, side)
                self.assertEqual(frame.dtype, np.uint8)
                np.testing.assert_array_equal(frame, expected_bgr(side))

    def test_published_jpeg_and_raw_preserve_each_colour(self):
        for encoding in ("jpeg", "raw_bgr8"):
            # 只替换网络传输，publish 中的 OpenCV JPEG 编码、raw 打包和帧头都照常运行。
            with patch("zmq.Context.instance") as context:
                pub = ZmqPublisher("inproc://color-test", encoding=encoding)
                pub.publish(self.pair)
                pub.close()
                sent = context.return_value.socket.return_value.send_multipart.call_args_list
            packets = [FramePacket.from_parts(call.args[0]) for call in sent]
            self.assertCountEqual([p.side for p in packets], ["left", "right"])
            for p in packets:
                with self.subTest(side=p.side, encoding=encoding):
                    self.assertEqual(p.encoding, encoding)
                    self.assertEqual((p.width, p.height), (WIDTH, HEIGHT))
                    data = np.frombuffer(p.payload, np.uint8)
                    expected = expected_bgr(p.side)
                    if encoding == "raw_bgr8":
                        np.testing.assert_array_equal(data.reshape(expected.shape), expected)
                    else:
                        decoded = cv2.imdecode(data, cv2.IMREAD_COLOR)
                        np.testing.assert_allclose(decoded, expected, rtol=0, atol=3)


if __name__ == "__main__":
    unittest.main()
