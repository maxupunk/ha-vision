"""Unit tests for FFmpeg command construction, credential redaction, and latest-frame queue."""

from __future__ import annotations

import numpy as np

from ha_vision_engine.contracts import redact_url
from ha_vision_engine.vision.stream import (
    FFmpegFrameReader,
    build_ffmpeg_cmd,
    build_ffprobe_cmd,
)


def test_redact_url_hides_rtsp_credentials() -> None:
    assert (
        redact_url("rtsp://admin:supersecret@10.0.0.10:554/cam/realmonitor?channel=4&subtype=1")
        == "rtsp://***:***@10.0.0.10:554/cam/realmonitor?channel=4&subtype=1"
    )
    assert redact_url("rtsp://10.0.0.10:554/live") == "rtsp://10.0.0.10:554/live"
    assert redact_url(None) == ""


def test_build_ffmpeg_and_ffprobe_cmds_with_tcp_and_vaapi() -> None:
    url = "rtsp://user:pass@10.0.0.10:554/ch4"
    probe_cmd = build_ffprobe_cmd(url)
    assert "-rtsp_transport" in probe_cmd
    assert "tcp" in probe_cmd
    assert "-timeout" in probe_cmd

    sw_cmd = build_ffmpeg_cmd(url, fps=3.0, hwaccel="none")
    assert "-rtsp_transport" in sw_cmd
    assert "-hwaccel" not in sw_cmd
    assert "bgr24" in sw_cmd
    assert "fps=3.000" in sw_cmd

    vaapi_cmd = build_ffmpeg_cmd(url, fps=5.0, hwaccel="vaapi")
    assert "-hwaccel" in vaapi_cmd
    assert "vaapi" in vaapi_cmd
    assert "/dev/dri/renderD128" in vaapi_cmd
    assert "fps=5.000" in vaapi_cmd


def test_ffmpeg_frame_reader_latest_frame_drops_stale_frames() -> None:
    reader = FFmpegFrameReader("rtsp://10.0.0.10:554/test", fps=5.0)
    f1 = np.full((10, 10, 3), 10, dtype=np.uint8)
    f2 = np.full((10, 10, 3), 20, dtype=np.uint8)
    f3 = np.full((10, 10, 3), 30, dtype=np.uint8)

    # Publish 3 frames before consumer reads -> consumer must get ONLY the latest (f3)
    reader._publish_frame(f1, 1.0)
    reader._publish_frame(f2, 2.0)
    reader._publish_frame(f3, 3.0)

    item = reader.read(timeout_s=0.1)
    assert item is not None
    frame, ts = item
    assert ts == 3.0
    assert int(frame[0, 0, 0]) == 30

    # No new frame published -> read times out and returns None
    assert reader.read(timeout_s=0.05) is None
