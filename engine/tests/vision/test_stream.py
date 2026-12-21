"""Unit tests for FFmpeg commands, credential redaction, caching, and stderr draining."""

from __future__ import annotations

import io
import subprocess
import threading
from collections import deque

import numpy as np
import pytest

from ha_vision_engine.contracts import (
    MissingEnvVarError,
    expand_env_placeholders,
    redact_text,
    redact_url,
)
from ha_vision_engine.vision.stream import (
    RETRY_ANALYZE_DURATION_US,
    RETRY_PROBE_SIZE_BYTES,
    FFmpegFrameReader,
    _read_exact,
    _start_stderr_drainer,
    build_ffmpeg_cmd,
    build_ffprobe_cmd,
    clear_dimensions_cache,
    clear_hwaccel_fallback_cache,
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
    assert sw_cmd[sw_cmd.index("-threads") + 1] == "2"
    assert "bgr24" in sw_cmd
    assert "fps=3.000" in sw_cmd

    vaapi_cmd = build_ffmpeg_cmd(url, fps=5.0, hwaccel="vaapi")
    assert "-hwaccel" in vaapi_cmd
    assert "vaapi" in vaapi_cmd
    assert "/dev/dri/renderD128" in vaapi_cmd
    assert vaapi_cmd[vaapi_cmd.index("-threads") + 1] == "1"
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


def test_redact_query_and_path_credentials_nvr_url() -> None:
    nvr_url = "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"
    redacted_url = redact_url(nvr_url)
    assert "SECRET" not in redacted_url
    assert (
        redacted_url
        == "rtsp://10.0.0.10:554/user=teste&password=***&channel=2&stream=1.sdp?real_stream"
    )

    err_text = f"[rtsp @ 0xabc] {nvr_url}: 401 Unauthorized"
    redacted_err = redact_text(err_text)
    assert "SECRET" not in redacted_err
    assert (
        "rtsp://10.0.0.10:554/user=teste&password=***&channel=2&stream=1.sdp?real_stream"
        in redacted_err
    )

    # All credential parameter variants (case-insensitive) and without scheme
    variants = (
        "passwd=S1&PWD=S2&pass=S3&token=S4&api_key=S5&APIKEY=S6;ok=1?real_stream"
    )
    redacted_variants = redact_text(variants)
    for secret in ("S1", "S2", "S3", "S4", "S5", "S6"):
        assert secret not in redacted_variants
    assert (
        redacted_variants
        == "passwd=***&PWD=***&pass=***&token=***&api_key=***&APIKEY=***;ok=1?real_stream"
    )

    # Combined user:pass@ and path password=
    both = "rtsp://admin:TOP1@10.0.0.10:554/user=teste&password=TOP2&channel=2"
    redacted_both = redact_url(both)
    assert "TOP1" not in redacted_both
    assert "TOP2" not in redacted_both
    assert redacted_both == "rtsp://***:***@10.0.0.10:554/user=teste&password=***&channel=2"


def test_probe_and_reader_redact_nvr_path_password_in_errors() -> None:
    clear_dimensions_cache()
    nvr_url = "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"

    def failing_runner(cmd, **kwargs):
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=1,
            stdout="",
            stderr=f"{nvr_url}: Server returned 401 Unauthorized\n",
        )

    with pytest.raises(RuntimeError) as exc_info:
        probe_stream_dimensions(nvr_url, runner=failing_runner)
    assert "SECRET" not in str(exc_info.value)
    assert "password=***&channel=2" in str(exc_info.value)

    def timeout_runner(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=5.0)

    with pytest.raises(RuntimeError) as exc_timeout:
        probe_stream_dimensions(nvr_url, runner=timeout_runner)
    assert "SECRET" not in str(exc_timeout.value)

    recorded: list[tuple[str, str | None]] = []
    reader = FFmpegFrameReader(
        nvr_url,
        fps=3.0,
        on_status=lambda status, err: recorded.append((status, err)),
    )
    assert "SECRET" not in reader._safe_url
    reader._emit_status("offline", f"Error opening {nvr_url}")
    assert recorded[0][1] is not None
    assert "SECRET" not in recorded[0][1]
    assert "password=***&channel=2" in recorded[0][1]

    fake_stderr = io.BytesIO(f"{nvr_url}: decode error\n".encode())
    lines: deque[str] = deque(maxlen=10)
    t = _start_stderr_drainer(fake_stderr, lines, name="test-nvr-stderr")
    assert t is not None
    t.join(timeout=2.0)
    assert len(lines) == 1
    assert "SECRET" not in lines[0]


def test_expand_env_placeholders_prefix_only_and_missing_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    template = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    monkeypatch.setenv("HA_VISION_NVR_PASSWORD", "SECRET")
    expanded = expand_env_placeholders(template)
    assert (
        expanded
        == "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"
    )

    # Arbitrary non-HA_VISION_ placeholders must NOT be expanded
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setenv("HOME", "/root")
    other = "rtsp://10.0.0.10:554/path={PATH}&home={HOME}&empty={HA_VISION_}&low={ha_vision_pw}"
    assert expand_env_placeholders(other) == other

    # Missing env var raises MissingEnvVarError
    monkeypatch.delenv("HA_VISION_NVR_PASSWORD", raising=False)
    with pytest.raises(MissingEnvVarError) as exc_missing:
        expand_env_placeholders(template)
    assert exc_missing.value.env_var == "HA_VISION_NVR_PASSWORD"
    assert str(exc_missing.value) == "missing env HA_VISION_NVR_PASSWORD"

    # Empty env var also raises MissingEnvVarError
    monkeypatch.setenv("HA_VISION_NVR_PASSWORD", "")
    with pytest.raises(MissingEnvVarError) as exc_empty:
        expand_env_placeholders(template)
    assert exc_empty.value.env_var == "HA_VISION_NVR_PASSWORD"
    assert str(exc_empty.value) == "missing env HA_VISION_NVR_PASSWORD"


def test_build_cmds_expand_placeholders_only_at_command_build_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    template = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    monkeypatch.setenv("HA_VISION_NVR_PASSWORD", "SECRET")

    probe_cmd = build_ffprobe_cmd(template)
    assert (
        probe_cmd[-1]
        == "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"
    )

    ffmpeg_cmd = build_ffmpeg_cmd(template, fps=3.0)
    idx = ffmpeg_cmd.index("-i")
    assert (
        ffmpeg_cmd[idx + 1]
        == "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"
    )

    # Reader stores placeholder URL only, never the expanded secret; logs keep placeholder form
    reader = FFmpegFrameReader(template, fps=3.0)
    assert reader._url == template
    assert reader._safe_url == template
    assert "SECRET" not in reader._url
    assert "SECRET" not in reader._safe_url

    # Malformed/trailing secret after placeholder is still redacted
    leaked = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}SECRET"
        "&channel=2&stream=1.sdp?real_stream"
    )
    assert "SECRET" not in redact_url(leaked)
    assert "password=***&channel=2" in redact_url(leaked)


def test_ffmpeg_frame_reader_missing_env_emits_error_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_dimensions_cache()
    monkeypatch.delenv("HA_VISION_X", raising=False)
    template = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_X}"
        "&channel=2&stream=1.sdp?real_stream"
    )

    got_error = threading.Event()
    statuses: list[tuple[str, str | None]] = []

    def on_status(status: str, err: str | None) -> None:
        statuses.append((status, err))
        if status == "error":
            got_error.set()

    reader = FFmpegFrameReader(
        template,
        fps=3.0,
        on_status=on_status,
        backoff_initial_s=0.1,
        backoff_max_s=0.2,
    )
    reader.start()
    try:
        assert got_error.wait(timeout=2.0)
        assert reader.is_running is True
        assert ("error", "missing env HA_VISION_X") in statuses
    finally:
        reader.stop()

    # Also verify fixed_dimensions path (build_ffmpeg_cmd)
    got_error_fixed = threading.Event()
    statuses_fixed: list[tuple[str, str | None]] = []

    def on_status_fixed(status: str, err: str | None) -> None:
        statuses_fixed.append((status, err))
        if status == "error":
            got_error_fixed.set()

    reader_fixed = FFmpegFrameReader(
        template,
        fps=3.0,
        on_status=on_status_fixed,
        backoff_initial_s=0.1,
        backoff_max_s=0.2,
        fixed_dimensions=(640, 480),
    )
    reader_fixed.start()
    try:
        assert got_error_fixed.wait(timeout=2.0)
        assert reader_fixed.is_running is True
        assert ("error", "missing env HA_VISION_X") in statuses_fixed
    finally:
        reader_fixed.stop()


def test_read_exact_zero_copy_bytearray() -> None:
    payload = bytes(range(12))
    raw = _read_exact(io.BytesIO(payload), 12)
    assert isinstance(raw, bytearray)
    frame = np.frombuffer(raw, dtype=np.uint8).reshape((2, 2, 3))
    assert frame.flags.writeable is True
    assert int(frame[0, 0, 0]) == 0
    raw[0] = 99
    assert int(frame[0, 0, 0]) == 99  # zero-copy view directly over bytearray
    assert _read_exact(io.BytesIO(b"short"), 12) is None


def test_vaapi_fallback_caches_per_url_preserves_dimensions_and_closes_pipes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_dimensions_cache()
    clear_hwaccel_fallback_cache()
    url = "rtsp://10.0.0.10:554/hevc_ch7"
    frame_bytes = bytes([42] * (4 * 4 * 3))

    probe_calls = 0

    def fake_probe(probe_url, **kwargs):
        nonlocal probe_calls
        probe_calls += 1
        return (4, 4)

    class FakePipe(io.BytesIO):
        def __init__(self, data: bytes) -> None:
            super().__init__(data)
            self.was_closed = False

        def close(self) -> None:
            self.was_closed = True
            super().close()

    class FakePopen:
        def __init__(self, cmd: list[str], stdout_data: bytes, stderr_data: bytes = b"") -> None:
            self.cmd = cmd
            self.stdout = FakePipe(stdout_data)
            self.stderr = FakePipe(stderr_data)

        def terminate(self) -> None:
            pass

        def kill(self) -> None:
            pass

        def wait(self, timeout: float | None = None) -> int:
            return 0

    spawned: list[FakePopen] = []

    def fake_popen(cmd, **kwargs):
        if "-hwaccel" in cmd:
            proc = FakePopen(cmd, b"", b"Nothing was written into output file\n")
        else:
            proc = FakePopen(cmd, frame_bytes)
        spawned.append(proc)
        return proc

    monkeypatch.setattr("ha_vision_engine.vision.stream.probe_stream_dimensions", fake_probe)
    monkeypatch.setattr("ha_vision_engine.vision.stream.subprocess.Popen", fake_popen)

    # First reader tries VAAPI -> fails -> keeps dimensions cache (use_cache=True) ->
    # retries with software + larger analyzeduration/probesize -> delivers frame!
    reader1 = FFmpegFrameReader(
        url,
        fps=5.0,
        hwaccel="vaapi",
        backoff_initial_s=0.05,
        backoff_max_s=0.1,
    )
    reader1.start()
    try:
        item = reader1.read(timeout_s=2.0)
        assert item is not None
        frame, _ts = item
        assert frame.shape == (4, 4, 3)
        assert int(frame[0, 0, 0]) == 42
    finally:
        reader1.stop()

    assert len(spawned) >= 2
    assert "-hwaccel" in spawned[0].cmd
    assert "-hwaccel" not in spawned[1].cmd
    assert spawned[1].cmd[spawned[1].cmd.index("-analyzeduration") + 1] == str(
        RETRY_ANALYZE_DURATION_US
    )
    assert spawned[1].cmd[spawned[1].cmd.index("-probesize") + 1] == str(RETRY_PROBE_SIZE_BYTES)
    assert spawned[0].stdout.was_closed is True
    assert spawned[0].stderr.was_closed is True

    # Second reader for the same URL must use cached software fallback directly (no VAAPI retry!)
    spawned.clear()
    reader2 = FFmpegFrameReader(
        url,
        fps=5.0,
        hwaccel="vaapi",
        backoff_initial_s=0.05,
        backoff_max_s=0.1,
    )
    reader2.start()
    try:
        item2 = reader2.read(timeout_s=2.0)
        assert item2 is not None
    finally:
        reader2.stop()

    assert len(spawned) >= 1
    assert "-hwaccel" not in spawned[0].cmd
    assert spawned[0].stdout.was_closed is True
    assert spawned[0].stderr.was_closed is True

    # Clearing fallback cache allows VAAPI attempt again
    clear_hwaccel_fallback_cache(url)
    spawned.clear()
    reader3 = FFmpegFrameReader(
        url,
        fps=5.0,
        hwaccel="vaapi",
        backoff_initial_s=0.05,
        backoff_max_s=0.1,
    )
    reader3.start()
    try:
        item3 = reader3.read(timeout_s=2.0)
        assert item3 is not None
    finally:
        reader3.stop()
    assert "-hwaccel" in spawned[0].cmd


def test_reader_stopped_during_ffprobe_never_spawns_ffmpeg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_dimensions_cache()
    clear_hwaccel_fallback_cache()
    probe_started = threading.Event()
    release_probe = threading.Event()
    popen_called = False

    def slow_probe(url, **kwargs):
        probe_started.set()
        release_probe.wait(timeout=2.0)
        return (640, 480)

    def fail_popen(cmd, **kwargs):
        nonlocal popen_called
        popen_called = True
        raise AssertionError("Popen should never be called after stop()")

    monkeypatch.setattr("ha_vision_engine.vision.stream.probe_stream_dimensions", slow_probe)
    monkeypatch.setattr("ha_vision_engine.vision.stream.subprocess.Popen", fail_popen)

    reader = FFmpegFrameReader("rtsp://10.0.0.10:554/slow_probe", fps=3.0)
    reader.start()
    assert probe_started.wait(timeout=2.0)
    # Signal stop while probe is still blocking, then unblock probe
    stop_thread = threading.Thread(target=reader.stop)
    stop_thread.start()
    release_probe.set()
    stop_thread.join(timeout=2.0)
    assert popen_called is False
