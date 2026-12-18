"""录一段无损双目数据（阶段一：压缩伪影量化的输入）。

    python -m pi.tools.record_pairs --out data/recordings/calib_scene --frames 300

无相机时 backend=synthetic，同样会写出标准 pairs.jsonl + PNG。

真值/弱纹理采集可显式指定配置和手动曝光，例如：

    python -m pi.tools.record_pairs \\
      --config configs/pi_stream640_live.yaml --fps 15 \\
      --exposure-us 20000 --gain 4.0 --max-skew-ms 1000 \\
      --out /home/chenai/桌面/深度/runs/weak_wall_075 --frames 100
"""
from __future__ import annotations

import argparse
import math
import sys
from typing import Optional

from pi.capture.factory import build_backend
from pi.stream.publisher import FilePublisher
from shared.config import AppConfig, load_config
from shared.recording import write_json


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="录制无损双目帧对")
    ap.add_argument("--out", required=True)
    ap.add_argument("--frames", type=int, default=100)
    ap.add_argument("--config", default=None, help="YAML/JSON 配置；默认用内置默认值")
    ap.add_argument("--backend", default=None, choices=["auto", "picamera2", "synthetic"])
    ap.add_argument("--fps", type=int, default=None)
    ap.add_argument("--exposure-us", type=int, default=None, help="手动曝光；必须和 --gain 同时给")
    ap.add_argument("--gain", type=float, default=None, help="手动增益；必须和 --exposure-us 同时给")
    ap.add_argument("--max-skew-ms", type=float, default=None, help="静态采集可放宽到 1000")
    ap.add_argument("--jpeg", action="store_true", help="默认 PNG 无损；加此项存 JPEG")
    return ap


def build_config(args: argparse.Namespace) -> AppConfig:
    """把命令行覆盖项压到配置里；没给的项保持配置文件/默认值。"""
    if args.frames < 1:
        raise SystemExit("--frames 必须 >= 1")
    overrides = {}
    if args.backend is not None:
        overrides["camera.backend"] = args.backend
    if args.fps is not None:
        if args.fps <= 0:
            raise SystemExit("--fps 必须 > 0")
        overrides["camera.fps"] = args.fps
    if args.max_skew_ms is not None:
        if not math.isfinite(args.max_skew_ms) or args.max_skew_ms <= 0:
            raise SystemExit("--max-skew-ms 必须为正数")
        overrides["camera.max_skew_ms"] = args.max_skew_ms
    if (args.exposure_us is None) != (args.gain is None):
        raise SystemExit("--exposure-us 和 --gain 必须同时给")
    if args.exposure_us is not None:
        if args.exposure_us <= 0:
            raise SystemExit("--exposure-us 必须 > 0")
        if not math.isfinite(args.gain) or args.gain <= 0:
            raise SystemExit("--gain 必须为正数")
        overrides["camera.exposure_time_us"] = args.exposure_us
        overrides["camera.analogue_gain"] = args.gain
    return load_config(args.config, overrides)


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if not str(args.out).strip():
        print("[capture] 参数错误：--out 不能为空", file=sys.stderr)
        return 2
    try:
        cfg = build_config(args)
    except SystemExit:
        raise
    except (OSError, ValueError) as exc:
        print(f"[capture] 配置错误：{exc}", file=sys.stderr)
        return 2
    cam = cfg.camera
    print(
        f"[capture] {cam.width}x{cam.height}@{cam.fps} "
        f"isp_output={cam.isp_output} max_skew_ms={cam.max_skew_ms} "
        f"exposure_us={cam.exposure_time_us} gain={cam.analogue_gain}",
        flush=True,
    )
    backend = None
    pub = None
    n = 0
    error: Optional[BaseException] = None
    try:
        backend = build_backend(cfg)
        pub = FilePublisher(args.out, image_format="jpg" if args.jpeg else "png")
        backend.start()
        for _ in range(args.frames):
            pair = backend.read()
            if pair is None:
                print("[capture] 回放数据已耗尽，提前结束", flush=True)
                break
            pub.publish(pair)
            n += 1
            if n % 50 == 0:
                print(f"  {n}/{args.frames}", flush=True)
    except KeyboardInterrupt:
        print(f"[capture] 收到中断：已保存 {n} 对", flush=True)
    except Exception as exc:
        error = exc
        print(f"[capture] 采集失败：{exc}", file=sys.stderr)
    finally:
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass
        if pub is not None:
            try:
                pub.close()
            except Exception:
                pass
    if error is None or n > 0:
        try:
            write_json(
                f"{args.out}/capture.json",
                {
                    "frames": n,
                    "backend": args.backend or cam.backend,
                    "format": "jpg" if args.jpeg else "png",
                    "rotation_deg": 0,
                    "camera": {
                        "width": cam.width,
                        "height": cam.height,
                        "fps": cam.fps,
                        "isp_output": cam.isp_output,
                        "max_skew_ms": cam.max_skew_ms,
                        "exposure_time_us": cam.exposure_time_us,
                        "analogue_gain": cam.analogue_gain,
                    },
                },
            )
        except OSError as exc:
            print(f"[capture] 写 capture.json 失败：{exc}", file=sys.stderr)
            return 2
    if error is not None:
        return 2
    print(f"完成：{n} 对 -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())