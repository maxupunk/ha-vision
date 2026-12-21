"""Optional shared-secret API key authentication for HTTP and WebSocket routes."""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, Request, WebSocket, status


def _keys_match(provided: str | None, expected: str) -> bool:
    if not provided:
        return False
    return secrets.compare_digest(provided, expected)


def verify_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
) -> None:
    """FastAPI dependency enforcing ``X-Api-Key`` when ``HA_VISION_API_KEY`` is configured."""
    expected: str | None = getattr(request.app.state, "api_key", None)
    if not expected:
        return
    if not _keys_match(x_api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )


def is_ws_authorized(websocket: WebSocket, expected: str | None) -> bool:
    """Validate ``X-Api-Key`` header or ``?api_key=`` query param on WebSocket handshake."""
    if not expected:
        return True
    header_key = websocket.headers.get("x-api-key")
    query_key = websocket.query_params.get("api_key")
    return _keys_match(header_key, expected) or _keys_match(query_key, expected)
