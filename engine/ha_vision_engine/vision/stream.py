"""FFmpeg-based RTSP/video frame reader with auto-reconnect and latest-frame queue."""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import CameraStatus, redact_url
from ha_vision_engine.vision.protocols import FrameReader, FrameReaderFactory, StatusCallback

logger = logging.getLogger(__name__)


def _is_rtsp_url(url: str) -> bool:
    lowered = url.lower()
    return lowered.startswith("rtsp://") or lowered.startswith("rtsps://")


def build_ffprobe_cmd(url: str, timeout_us: int = 10_000_000) -> list[str]:
    """Build ``ffprobe`` command to determine video stream ``(width, height)``."""
    cmd = ["ffprobe", "-v", "error"]
    if _is_rtsp_url(url):
        cmd.extend(["-rtsp_transport", "tcp", "-timeout", str(timeout_us)])
    cmd.extend(
        [
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0:s=x",
            url,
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
) -> list[str]:
    """Build ``ffmpeg`` command decoding a stream to raw ``bgr24`` frames on stdout."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if _is_rtsp_url(url):
        cmd.extend(["-rtsp_transport", "tcp", "-timeout", str(timeout_us)])
    if hwaccel == "vaapi":
        cmd.extend(["-hwaccel", "vaapi", "-hwaccel_device", vaapi_device])
    cmd.extend(["-i", url])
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
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> tuple[int, int]:
    """Probe ``(width, height)`` of a video/RTSP stream via ``ffprobe``."""
    cmd = build_ffprobe_cmd(url, timeout_us=int(timeout_s * 1_000_000))
    proc = runner(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_s + 2.0,
        check=False,
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        msg = stderr[-1] if stderr else f"ffprobe exited with code {proc.returncode}"
        raise RuntimeError(msg)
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
                return width, height
    raise RuntimeError("ffprobe returned no valid video dimensions")


def _read_exact(stream, num_bytes: int) -> bytes | None:
    """Read exactly ``num_bytes`` from a binary pipe, or return ``None`` on EOF."""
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
    return bytes(buf)


class FFmpegFrameReader(FrameReader):
    """Continuously decodes frames from an RTSP/video URL in a dedicated daemon thread.

    Maintains a latest-frame-only slot so slow consumers never build latency queues.
    Automatically reconnects with exponential backoff when the stream drops.
    """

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

    @property
    def is_running(self) -> bool:
        return (
            self._thread is not None
            and self._thread.is_alive()
            and not self._stop_event.is_set()
        )

    def _emit_status(self, status: CameraStatus, error: str | None = None) -> None:
        if status == self._last_status and error is None:
            return
        self._last_status = status
        if self._on_status is not None:
            try:
                self._on_status(status, error)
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
            proc.terminate()
            proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=1.0)
            except Exception:
                pass

    def _run_loop(self) -> None:
        backoff = self._backoff_initial_s
        effective_hwaccel = self._hwaccel

        while not self._stop_event.is_set():
            got_frame = False
            try:
                if self._fixed_dimensions is not None:
                    width, height = self._fixed_dimensions
                else:
                    width, height = probe_stream_dimensions(self._url, timeout_s=self._timeout_s)
                frame_bytes = width * height * 3

                cmd = build_ffmpeg_cmd(
                    self._url,
                    self._fps,
                    hwaccel=effective_hwaccel,
                    timeout_us=int(self._timeout_s * 1_000_000),
                    vaapi_device=self._vaapi_device,
                )
                logger.info(
                    "Starting FFmpeg reader for %s (%dx%d @ %.1f fps, hwaccel=%s)",
                    self._safe_url,
                    width,
                    height,
                    self._fps,
                    effective_hwaccel,
                )
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=frame_bytes * 2,
                )
                with self._proc_lock:
                    self._proc = proc

                stdout = proc.stdout
                if stdout is None:
                    raise RuntimeError("FFmpeg stdout pipe unavailable")

                while not self._stop_event.is_set():
                    raw = _read_exact(stdout, frame_bytes)
                    if raw is None:
                        break
                    frame = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3)).copy()
                    if not got_frame:
                        got_frame = True
                        backoff = self._backoff_initial_s
                        self._emit_status("online", None)
                    self._publish_frame(frame, time.time())

                stderr_text = ""
                if proc.stderr is not None:
                    try:
                        stderr_bytes = proc.stderr.read() or b""
                        stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
                    except Exception:
                        stderr_text = ""
                self._terminate_proc()

                if self._stop_event.is_set():
                    break

                if not got_frame and effective_hwaccel == "vaapi":
                    logger.warning(
                        "VAAPI decode failed for %s (%s); falling back to software decode",
                        self._safe_url,
                        stderr_text.splitlines()[-1] if stderr_text else "no frames",
                    )
                    effective_hwaccel = "none"
                    continue

                err_line = stderr_text.splitlines()[-1] if stderr_text else "stream ended"
                logger.warning(
                    "FFmpeg stream %s disconnected (%s); reconnecting in %.1fs",
                    self._safe_url,
                    err_line,
                    backoff,
                )
                self._emit_status("offline", err_line)
            except Exception as exc:
                self._terminate_proc()
                if self._stop_event.is_set():
                    break
                logger.warning(
                    "Stream error for %s (%s); retrying in %.1fs",
                    self._safe_url,
                    exc,
                    backoff,
                )
                self._emit_status("offline", str(exc))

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
