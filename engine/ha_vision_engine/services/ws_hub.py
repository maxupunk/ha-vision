"""WebSocket client hub supporting thread-safe broadcasts from worker threads."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketHub:
    """Manages active WebSocket connections and fans out JSON events."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task[None]] = set()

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
        await websocket.send_json(initial_message)
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        """Unregister a WebSocket connection."""
        self._connections.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Send a JSON event to every connected WebSocket client."""
        if not self._connections:
            return
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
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
