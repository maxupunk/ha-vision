"""FastAPI HTTP and WebSocket API package for HA Vision Engine."""

from __future__ import annotations

from .routes import register_exception_handlers, router

__all__ = ["register_exception_handlers", "router"]
