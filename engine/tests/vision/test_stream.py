"""Unit tests for FFmpeg commands, credential redaction, caching, and stderr draining."""

from __future__ import annotations

import io
import subprocess
from collections import deque

import numpy as np
import pytest

from ha_vision_engine.contracts import redact_text, redact_url
from ha_vision_engine.vision.stream import (
    FFmpegFrameReader,
    _start_stderr_drainer,
    build_ffmpeg_cmd,
    build_ffprobe_cmd,
    clear_dimensions_cache,
    probe_stream_dimensions,
)


def test_redact_url_and_redact_text_hide_rtsp_credentials() -> None:
    assert (
        redact_url("rtsp://admin:supersecret@10.0.0.10:554/cam/realmonitor?channel=4&subtype=1")
        == "rtsp://***:***@10.0.0.10:554/cam/realmonitor?channel=4&subtype=1"
    )
    assert redact_url("rtsp://10.0.0.10:554/live") == "rtsp://10.0.0.10:554/live"
    assert redact_url(None) == ""

    raw_err = (
        "[rtsp @ 0x123] rtsp://testuser:verysecret999@smoke-mediamtx:8554/nonexistent: "
        "Server returned 404 Not Found"
    )
    sanitized = redact_text(raw_err)
    assert "verysecret999" not in sanitized
    assert "testuser" not in sanitized
    assert "rtsp://***:***@smoke-mediamtx:8554/nonexistent" in sanitized


def test_build_ffmpeg_and_ffprobe_cmds_with_tcp_low_latency_and_vaapi() -> None:
    url = "rtsp://user:pass@10.0.0.10:554/ch4"
    probe_cmd = build_ffprobe_cmd(url)
    assert "-rtsp_transport" in probe_cmd
    assert "tcp" in probe_cmd
    assert "-timeout" in probe_cmd
    assert "-analyzeduration" in probe_cmd
    assert "-probesize" in probe_cmd

    sw_cmd = build_ffmpeg_cmd(url, fps=3.0, hwaccel="none")
    assert "-rtsp_transport" in sw_cmd
    assert "-fflags" in sw_cmd
    assert "nobuffer" in sw_cmd
    assert "-flags" in sw_cmd
    assert "low_delay" in sw_cmd
    assert "-analyzeduration" in sw_cmd
    assert "-probesize" in sw_cmd
    assert "-hwaccel" not in sw_cmd
    assert "bgr24" in sw_cmd
    assert "fps=3.000" in sw_cmd

    vaapi_cmd = build_ffmpeg_cmd(url, fps=5.0, hwaccel="vaapi")
    assert "-hwaccel" in vaapi_cmd
    assert "vaapi" in vaapi_cmd
    assert "/dev/dri/renderD128" in vaapi_cmd
    assert "fps=5.000" in vaapi_cmd


def test_probe_stream_dimensions_redacts_errors_and_caches_dimensions() -> None:
    clear_dimensions_cache()
    secret_url = "rtsp://testuser:verysecret999@smoke-mediamtx:8554/nonexistent"

    def failing_runner(cmd, **kwargs):
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=1,
            stdout="",
            stderr=f"{secret_url}: Server returned 404 Not Found\n",
        )

    with pytest.raises(RuntimeError) as exc_info:
        probe_stream_dimensions(secret_url, runner=failing_runner)
    err_msg = str(exc_info.value)
    assert "verysecret999" not in err_msg
    assert "testuser" not in err_msg
    assert "rtsp://***:***@smoke-mediamtx:8554/nonexistent" in err_msg

    # Verify TimeoutExpired containing command args is also redacted
    def timeout_runner(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=5.0)

    with pytest.raises(RuntimeError) as exc_timeout:
        probe_stream_dimensions(secret_url, runner=timeout_runner)
    assert "verysecret999" not in str(exc_timeout.value)

    # Verify caching avoids invoking ffprobe twice for the same URL
    ok_url = "rtsp://10.0.0.10:554/cached"
    calls = 0

    def ok_runner(cmd, **kwargs):
        nonlocal calls
        calls += 1
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="1920x1080\n", stderr="")

    assert probe_stream_dimensions(ok_url, runner=ok_runner) == (1920, 1080)
    assert probe_stream_dimensions(ok_url, runner=ok_runner) == (1920, 1080)
    assert calls == 1
    clear_dimensions_cache(ok_url)


def test_ffmpeg_frame_reader_redacts_status_errors_and_drains_stderr() -> None:
    recorded: list[tuple[str, str | None]] = []
    reader = FFmpegFrameReader(
        "rtsp://admin:topsecret@10.0.0.10:554/ch1",
        fps=5.0,
        on_status=lambda status, err: recorded.append((status, err)),
    )
    reader._emit_status("offline", "Error opening rtsp://admin:topsecret@10.0.0.10:554/ch1")
    assert len(recorded) == 1
    assert recorded[0][0] == "offline"
    assert recorded[0][1] is not None
    assert "topsecret" not in recorded[0][1]
    assert "rtsp://***:***@10.0.0.10:554/ch1" in recorded[0][1]

    # Verify bounded stderr drainer handles >128KB output without blocking and redacts secrets
    big_lines = (
        b"rtsp://admin:topsecret@10.0.0.10:554/ch1: h264 decode warning " + b"x" * 100 + b"\n"
    ) * 1500
    fake_stderr = io.BytesIO(big_lines)
    lines: deque[str] = deque(maxlen=20)
    t = _start_stderr_drainer(fake_stderr, lines, name="test-stderr-drainer")
    assert t is not None
    t.join(timeout=2.0)
    assert not t.is_alive()
    assert len(lines) == 20
    assert all("topsecret" not in line for line in lines)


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
