"""FFmpeg-based RTSP/video frame reader with auto-reconnect and latest-frame queue."""

from __future__ import annotations

import contextlib
import logging
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import (
    CameraStatus,
    MissingEnvVarError,
    expand_env_placeholders,
    redact_text,
    redact_url,
)
from ha_vision_engine.vision.protocols import FrameReader, FrameReaderFactory, StatusCallback

logger = logging.getLogger(__name__)

DEFAULT_ANALYZE_DURATION_US = 500_000
DEFAULT_PROBE_SIZE_BYTES = 500_000
RETRY_ANALYZE_DURATION_US = 1_500_000
RETRY_PROBE_SIZE_BYTES = 2_000_000
DEFAULT_DIMENSIONS_CACHE_TTL_S = 300.0
DEFAULT_HWACCEL_FALLBACK_TTL_S = 3600.0

_DIMENSIONS_CACHE_LOCK = threading.Lock()
_DIMENSIONS_CACHE: dict[str, tuple[tuple[int, int], float]] = {}

_HWACCEL_FALLBACK_LOCK = threading.Lock()
_HWACCEL_FALLBACK_CACHE: dict[str, tuple[str, float]] = {}


def clear_dimensions_cache(url: str | None = None) -> None:
    """Clear cached stream dimensions for one URL or all URLs."""
    with _DIMENSIONS_CACHE_LOCK:
        if url is None:
            _DIMENSIONS_CACHE.clear()
        else:
            _DIMENSIONS_CACHE.pop(url, None)


def clear_hwaccel_fallback_cache(url: str | None = None) -> None:
    """Clear cached hwaccel fallbacks for one URL or all URLs."""
    with _HWACCEL_FALLBACK_LOCK:
        if url is None:
            _HWACCEL_FALLBACK_CACHE.clear()
        else:
            _HWACCEL_FALLBACK_CACHE.pop(url, None)


def _get_cached_hwaccel_fallback(
    url: str,
    ttl_s: float = DEFAULT_HWACCEL_FALLBACK_TTL_S,
) -> str | None:
    now = time.monotonic()
    with _HWACCEL_FALLBACK_LOCK:
        entry = _HWACCEL_FALLBACK_CACHE.get(url)
        if entry is None:
            return None
        hwaccel, cached_at = entry
        if (now - cached_at) > ttl_s:
            _HWACCEL_FALLBACK_CACHE.pop(url, None)
            return None
        return hwaccel


def _set_cached_hwaccel_fallback(url: str, hwaccel: str) -> None:
    with _HWACCEL_FALLBACK_LOCK:
        _HWACCEL_FALLBACK_CACHE[url] = (hwaccel, time.monotonic())


def _get_cached_dimensions(url: str, ttl_s: float) -> tuple[int, int] | None:
    now = time.monotonic()
    with _DIMENSIONS_CACHE_LOCK:
        entry = _DIMENSIONS_CACHE.get(url)
        if entry is None:
            return None
        dims, cached_at = entry
        if (now - cached_at) > ttl_s:
            _DIMENSIONS_CACHE.pop(url, None)
            return None
        return dims


def _set_cached_dimensions(url: str, dims: tuple[int, int]) -> None:
    with _DIMENSIONS_CACHE_LOCK:
        _DIMENSIONS_CACHE[url] = (dims, time.monotonic())


def _is_rtsp_url(url: str) -> bool:
    lowered = url.lower()
    return lowered.startswith("rtsp://") or lowered.startswith("rtsps://")


def build_ffprobe_cmd(
    url: str,
    timeout_us: int = 10_000_000,
    *,
    analyzeduration_us: int = DEFAULT_ANALYZE_DURATION_US,
    probesize_bytes: int = DEFAULT_PROBE_SIZE_BYTES,
) -> list[str]:
    """Build low-latency ``ffprobe`` command to determine video stream ``(width, height)``.

    Expands ``{HA_VISION_*}`` placeholders solely in the returned command list.
    """
    expanded_url = expand_env_placeholders(url)
    cmd = ["ffprobe", "-v", "error"]
    if _is_rtsp_url(expanded_url):
        cmd.extend(["-rtsp_transport", "tcp", "-timeout", str(timeout_us)])
    cmd.extend(
        [
            "-analyzeduration",
            str(analyzeduration_us),
            "-probesize",
            str(probesize_bytes),
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0:s=x",
            expanded_url,
        ]
    )
    return cmd


def build_ffmpeg_cmd(
    url: str,
    fps: float,
    *,
    hwaccel: str = "none",
    timeout_us: int = 10_000_000,
    vaapi_device: str = "/dev/dri/renderD128",
    analyzeduration_us: int = DEFAULT_ANALYZE_DURATION_US,
    probesize_bytes: int = DEFAULT_PROBE_SIZE_BYTES,
    threads: int | None = None,
) -> list[str]:
    """Build low-latency ``ffmpeg`` command decoding a stream to raw ``bgr24`` frames.

    Expands ``{HA_VISION_*}`` placeholders solely in the returned command list.
    """
    expanded_url = expand_env_placeholders(url)
    resolved_threads = threads if threads is not None else (1 if hwaccel == "vaapi" else 2)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-filter_threads",
        "1",
        "-filter_complex_threads",
        "1",
    ]
    if _is_rtsp_url(expanded_url):
        cmd.extend(["-rtsp_transport", "tcp", "-timeout", str(timeout_us)])
    cmd.extend(
        [
            "-fflags",
            "nobuffer",
            "-flags",
            "low_delay",
            "-analyzeduration",
            str(analyzeduration_us),
            "-probesize",
            str(probesize_bytes),
        ]
    )
    if hwaccel == "vaapi":
        cmd.extend(["-hwaccel", "vaapi", "-hwaccel_device", vaapi_device])
    cmd.extend(["-threads", str(max(1, int(resolved_threads))), "-i", expanded_url])
    if fps > 0:
        cmd.extend(["-vf", f"fps={fps:.3f}"])
    cmd.extend(
        [
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-an",
            "-sn",
            "-dn",
            "pipe:1",
        ]
    )
    return cmd


def probe_stream_dimensions(
    url: str,
    *,
    timeout_s: float = 10.0,
    use_cache: bool = True,
    cache_ttl_s: float = DEFAULT_DIMENSIONS_CACHE_TTL_S,
    analyzeduration_us: int = DEFAULT_ANALYZE_DURATION_US,
    probesize_bytes: int = DEFAULT_PROBE_SIZE_BYTES,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> tuple[int, int]:
    """Probe ``(width, height)`` of a video/RTSP stream via ``ffprobe``, with caching.

    All error messages are sanitized to redact embedded URL credentials before raising.
    """
    cmd = build_ffprobe_cmd(
        url,
        timeout_us=int(timeout_s * 1_000_000),
        analyzeduration_us=analyzeduration_us,
        probesize_bytes=probesize_bytes,
    )
    if use_cache:
        cached = _get_cached_dimensions(url, cache_ttl_s)
        if cached is not None:
            return cached
    try:
        proc = runner(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s + 2.0,
            check=False,
        )
    except Exception as exc:
        raise RuntimeError(redact_text(str(exc))) from None

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        msg = stderr[-1] if stderr else f"ffprobe exited with code {proc.returncode}"
        raise RuntimeError(redact_text(msg))
    for line in (proc.stdout or "").splitlines():
        token = line.strip()
        if "x" in token:
            parts = token.split("x", 1)
            try:
                width = int(parts[0])
                height = int(parts[1])
            except ValueError:
                continue
            if width > 0 and height > 0:
                if use_cache:
                    _set_cached_dimensions(url, (width, height))
                return width, height
    raise RuntimeError("ffprobe returned no valid video dimensions")


def _read_exact(stream, num_bytes: int) -> bytearray | None:
    """Read exactly ``num_bytes`` from a binary pipe into a fresh bytearray, or None on EOF."""
    buf = bytearray(num_bytes)
    view = memoryview(buf)
    offset = 0
    while offset < num_bytes:
        chunk = stream.read(num_bytes - offset)
        if not chunk:
            return None
        n = len(chunk)
        view[offset : offset + n] = chunk
        offset += n
    return buf


def _start_stderr_drainer(
    stderr_pipe,
    lines: deque[str],
    *,
    name: str,
) -> threading.Thread | None:
    """Continuously drain FFmpeg stderr into a bounded deque to prevent pipe deadlocks."""
    if stderr_pipe is None:
        return None

    def _drain() -> None:
        try:
            for raw_line in iter(stderr_pipe.readline, b""):
                text = raw_line.decode("utf-8", errors="replace").strip()
                if text:
                    lines.append(redact_text(text))
        except Exception:
            pass

    thread = threading.Thread(target=_drain, name=name, daemon=True)
    thread.start()
    return thread


class FFmpegFrameReader(FrameReader):
    """Continuously decodes frames from an RTSP/video URL in a dedicated daemon thread.

    Maintains a latest-frame-only slot so slow consumers never build latency queues.
    Drains FFmpeg stderr asynchronously to avoid 64 KB pipe deadlocks and reconnects
    with exponential backoff when the stream drops.
    """

    uses_monotonic_intervals: bool = True

    def __init__(
        self,
        url: str,
        fps: float = 3.0,
        *,
        hwaccel: str = "none",
        on_status: StatusCallback | None = None,
        timeout_s: float = 10.0,
        backoff_initial_s: float = 1.0,
        backoff_max_s: float = 30.0,
        vaapi_device: str = "/dev/dri/renderD128",
        fixed_dimensions: tuple[int, int] | None = None,
        hwaccel_fallback_ttl_s: float = DEFAULT_HWACCEL_FALLBACK_TTL_S,
    ) -> None:
        self._url = url
        self._safe_url = redact_url(url)
        self._fps = max(0.1, float(fps))
        self._hwaccel = hwaccel
        self._on_status = on_status
        self._timeout_s = max(1.0, float(timeout_s))
        self._backoff_initial_s = max(0.1, float(backoff_initial_s))
        self._backoff_max_s = max(self._backoff_initial_s, float(backoff_max_s))
        self._vaapi_device = vaapi_device
        self._fixed_dimensions = fixed_dimensions
        self._hwaccel_fallback_ttl_s = max(0.0, float(hwaccel_fallback_ttl_s))

        self._stop_event = threading.Event()
        self._cond = threading.Condition()
        self._latest_frame: NDArray[np.uint8] | None = None
        self._latest_ts: float = 0.0
        self._frame_seq: int = 0
        self._last_read_seq: int = 0
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._proc_lock = threading.Lock()
        self._last_status: CameraStatus | None = None
        self._last_error: str | None = None

    @property
    def is_running(self) -> bool:
        return (
            self._thread is not None
            and self._thread.is_alive()
            and not self._stop_event.is_set()
        )

    def _emit_status(self, status: CameraStatus, error: str | None = None) -> None:
        safe_error = redact_text(error) if error else None
        if status == self._last_status and safe_error == self._last_error:
            return
        self._last_status = status
        self._last_error = safe_error
        if self._on_status is not None:
            try:
                self._on_status(status, safe_error)
            except Exception:
                logger.exception("Error in stream status callback for %s", self._safe_url)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._emit_status("starting", None)
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"ffmpeg-reader-{abs(hash(self._safe_url)) % 10000}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._terminate_proc()
        with self._cond:
            self._cond.notify_all()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3.0)
        self._thread = None

    def read(self, timeout_s: float = 1.0) -> tuple[NDArray[np.uint8], float] | None:
        """Wait up to ``timeout_s`` for a fresh frame, dropping any stale intermediate frames."""
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        with self._cond:
            while self._frame_seq <= self._last_read_seq and not self._stop_event.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    return None
                self._cond.wait(timeout=remaining)
            if self._frame_seq <= self._last_read_seq or self._latest_frame is None:
                return None
            self._last_read_seq = self._frame_seq
            return self._latest_frame, self._latest_ts

    def _publish_frame(self, frame: NDArray[np.uint8], ts: float) -> None:
        with self._cond:
            self._latest_frame = frame
            self._latest_ts = ts
            self._frame_seq += 1
            self._cond.notify_all()

    def _terminate_proc(self) -> None:
        with self._proc_lock:
            proc = self._proc
            self._proc = None
        if proc is None:
            return
        try:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                with contextlib.suppress(Exception):
                    proc.kill()
                    proc.wait(timeout=1.0)
        finally:
            if proc.stdout is not None:
                with contextlib.suppress(Exception):
                    proc.stdout.close()
            if proc.stderr is not None:
                with contextlib.suppress(Exception):
                    proc.stderr.close()

    def _run_loop(self) -> None:
        backoff = self._backoff_initial_s
        effective_hwaccel = self._hwaccel
        use_retry_probe = False
        if effective_hwaccel != "none":
            cached_hwaccel = _get_cached_hwaccel_fallback(
                self._url,
                ttl_s=self._hwaccel_fallback_ttl_s,
            )
            if cached_hwaccel is not None:
                effective_hwaccel = cached_hwaccel
                use_retry_probe = True
        use_probe_cache = True

        while not self._stop_event.is_set():
            got_frame = False
            stderr_lines: deque[str] = deque(maxlen=20)
            stderr_thread: threading.Thread | None = None
            try:
                analyze_us = (
                    RETRY_ANALYZE_DURATION_US if use_retry_probe else DEFAULT_ANALYZE_DURATION_US
                )
                probe_bytes = (
                    RETRY_PROBE_SIZE_BYTES if use_retry_probe else DEFAULT_PROBE_SIZE_BYTES
                )
                if self._fixed_dimensions is not None:
                    width, height = self._fixed_dimensions
                else:
                    width, height = probe_stream_dimensions(
                        self._url,
                        timeout_s=self._timeout_s,
                        use_cache=use_probe_cache,
                        analyzeduration_us=analyze_us,
                        probesize_bytes=probe_bytes,
                    )
                frame_bytes = width * height * 3

                cmd = build_ffmpeg_cmd(
                    self._url,
                    self._fps,
                    hwaccel=effective_hwaccel,
                    timeout_us=int(self._timeout_s * 1_000_000),
                    vaapi_device=self._vaapi_device,
                    analyzeduration_us=analyze_us,
                    probesize_bytes=probe_bytes,
                )
                logger.info(
                    "Starting FFmpeg reader for %s (%dx%d @ %.1f fps, hwaccel=%s)",
                    self._safe_url,
                    width,
                    height,
                    self._fps,
                    effective_hwaccel,
                )
                with self._proc_lock:
                    if self._stop_event.is_set():
                        break
                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        bufsize=frame_bytes * 2,
                    )
                    self._proc = proc

                stderr_thread = _start_stderr_drainer(
                    proc.stderr,
                    stderr_lines,
                    name=f"ffmpeg-stderr-{abs(hash(self._safe_url)) % 10000}",
                )

                stdout = proc.stdout
                if stdout is None:
                    raise RuntimeError("FFmpeg stdout pipe unavailable")

                while not self._stop_event.is_set():
                    raw = _read_exact(stdout, frame_bytes)
                    if raw is None:
                        break
                    frame = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3))
                    if not got_frame:
                        got_frame = True
                        use_probe_cache = True
                        backoff = self._backoff_initial_s
                        self._emit_status("online", None)
                    self._publish_frame(frame, time.time())

                self._terminate_proc()
                if stderr_thread is not None:
                    stderr_thread.join(timeout=0.5)

                if self._stop_event.is_set():
                    break

                err_line = stderr_lines[-1] if stderr_lines else "stream ended"

                if not got_frame and effective_hwaccel == "vaapi":
                    logger.warning(
                        "VAAPI decode failed for %s (%s); caching software fallback",
                        self._safe_url,
                        err_line,
                    )
                    _set_cached_hwaccel_fallback(self._url, "none")
                    effective_hwaccel = "none"
                    use_retry_probe = True
                    continue

                if not got_frame:
                    # Invalidate cached dimensions in case stream resolution changed
                    clear_dimensions_cache(self._url)
                    use_probe_cache = False
                    use_retry_probe = True

                logger.warning(
                    "FFmpeg stream %s disconnected (%s); reconnecting in %.1fs",
                    self._safe_url,
                    err_line,
                    backoff,
                )
                self._emit_status("offline", err_line)
            except MissingEnvVarError as exc:
                self._terminate_proc()
                if stderr_thread is not None:
                    stderr_thread.join(timeout=0.5)
                if self._stop_event.is_set():
                    break
                err_msg = f"missing env {exc.env_var}"
                logger.error(
                    "Missing required environment variable %s for stream %s",
                    exc.env_var,
                    self._safe_url,
                )
                self._emit_status("error", err_msg)
            except Exception as exc:
                self._terminate_proc()
                if stderr_thread is not None:
                    stderr_thread.join(timeout=0.5)
                if self._stop_event.is_set():
                    break
                safe_err = redact_text(str(exc))
                logger.warning(
                    "Stream error for %s (%s); retrying in %.1fs",
                    self._safe_url,
                    safe_err,
                    backoff,
                )
                self._emit_status("offline", safe_err)

            if self._stop_event.wait(timeout=backoff):
                break
            backoff = min(self._backoff_max_s, backoff * 2.0)


class FFmpegFrameReaderFactory(FrameReaderFactory):
    """Default ``FrameReaderFactory`` creating ``FFmpegFrameReader`` instances."""

    def __init__(self, timeout_s: float = 10.0) -> None:
        self._timeout_s = timeout_s

    def create(
        self,
        url: str,
        fps: float,
        hwaccel: str = "none",
        on_status: StatusCallback | None = None,
    ) -> FrameReader:
        return FFmpegFrameReader(
            url=url,
            fps=fps,
            hwaccel=hwaccel,
            on_status=on_status,
            timeout_s=self._timeout_s,
        )
