"""WebSocket client hub supporting thread-safe broadcasts from worker threads."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


DEFAULT_WS_SEND_TIMEOUT_S = 5.0


class WebSocketHub:
    """Manages active WebSocket connections and fans out JSON events."""

    def __init__(self, *, send_timeout_s: float = DEFAULT_WS_SEND_TIMEOUT_S) -> None:
        self._connections: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._send_timeout_s = max(0.05, float(send_timeout_s))

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the asyncio event loop used for thread-safe marshaling."""
        self._loop = loop

    @property
    def connection_count(self) -> int:
        """Return number of currently connected WebSocket clients."""
        return len(self._connections)

    async def connect(self, websocket: WebSocket, initial_message: dict[str, Any]) -> None:
        """Accept a WebSocket connection, send the initial snapshot, and register it."""
        await websocket.accept()
        await asyncio.wait_for(websocket.send_json(initial_message), timeout=self._send_timeout_s)
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        """Unregister a WebSocket connection."""
        self._connections.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Fan out a JSON event concurrently, timing out and evicting stalled clients."""
        clients = list(self._connections)
        if not clients:
            return

        async def _send_one(ws: WebSocket) -> bool:
            try:
                await asyncio.wait_for(ws.send_json(message), timeout=self._send_timeout_s)
                return True
            except Exception:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(ws.close(), timeout=1.0)
                return False

        results = await asyncio.gather(
            *(_send_one(ws) for ws in clients),
            return_exceptions=True,
        )
        for ws, outcome in zip(clients, results, strict=True):
            if outcome is not True:
                self._connections.discard(ws)

    def publish_from_thread(self, message: dict[str, Any]) -> None:
        """Schedule a broadcast safely from a non-event-loop worker thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        def _schedule() -> None:
            task = loop.create_task(self.broadcast(message))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        try:
            loop.call_soon_threadsafe(_schedule)
        except RuntimeError:
            logger.debug("Event loop closed while scheduling WS broadcast.")

    async def close_all(self) -> None:
        """Close all connected WebSockets cleanly on shutdown."""
        for ws in list(self._connections):
            with contextlib.suppress(Exception):
                await ws.close()
        self._connections.clear()
