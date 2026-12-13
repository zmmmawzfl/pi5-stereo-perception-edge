"""record_pairs 的配置覆盖：不碰相机，只验证参数落到 AppConfig。"""

from __future__ import annotations

import pytest

from pi.tools.record_pairs import build_config, build_parser


def parse(argv):
    return build_parser().parse_args(argv)


def test_defaults_match_dataclass():
    cfg = build_config(parse(["--out", "/tmp/x"]))
    assert (cfg.camera.width, cfg.camera.height, cfg.camera.fps) == (640, 480, 30)
    assert cfg.camera.isp_output is False
    assert cfg.camera.exposure_time_us is None


def test_config_and_exposure_overrides(tmp_path):
    path = tmp_path / "capture.yaml"
    path.write_text(
        "camera:\n"
        "  width: 1640\n"
        "  height: 1232\n"
        "  fps: 15\n"
        "  isp_output: true\n"
        "stream:\n"
        "  width: 640\n"
        "  height: 480\n",
        encoding="utf-8",
    )
    cfg = build_config(
        parse(
            [
                "--out", "/tmp/x",
                "--config", str(path),
                "--exposure-us", "20000",
                "--gain", "4.0",
                "--max-skew-ms", "1000",
            ]
        )
    )
    assert (cfg.camera.width, cfg.camera.height, cfg.camera.fps) == (1640, 1232, 15)
    assert cfg.camera.isp_output is True
    assert cfg.camera.exposure_time_us == 20000
    assert cfg.camera.analogue_gain == 4.0
    assert cfg.camera.max_skew_ms == 1000


def test_exposure_and_gain_must_pair():
    with pytest.raises(SystemExit):
        build_config(parse(["--out", "/tmp/x", "--exposure-us", "20000"]))
    with pytest.raises(SystemExit):
        build_config(parse(["--out", "/tmp/x", "--gain", "4.0"]))
