"""Tests for optional X-Api-Key authentication on HTTP and WebSocket endpoints."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ha_vision_engine.vision.recognition.index import FaceIndex
from tests.conftest import FakeVisionEngine


def test_http_endpoints_require_api_key_except_health(
    make_test_app: Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]],
) -> None:
    app, _, _ = make_test_app(api_key="my-secret-key")
    with TestClient(app) as client:
        # Health remains open without credentials
        assert client.get("/api/health").status_code == 200

        # Protected endpoints reject missing or wrong key
        assert client.get("/api/config").status_code == 401
        assert client.get("/api/persons").status_code == 401
        assert client.get("/api/faces").status_code == 401
        assert client.get("/api/persons", headers={"X-Api-Key": "wrong"}).status_code == 401

        # Correct key succeeds
        headers = {"X-Api-Key": "my-secret-key"}
        assert client.get("/api/config", headers=headers).status_code == 200
        assert client.get("/api/persons", headers=headers).status_code == 200
        assert (
            client.post("/api/persons", json={"name": "Maxuel"}, headers=headers).status_code == 201
        )


def test_websocket_auth_header_and_query_param(
    make_test_app: Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]],
) -> None:
    app, _, _ = make_test_app(api_key="ws-secret")
    with TestClient(app) as client:
        # Unauthorized fails
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/ws"):
            pass

        with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            "/api/ws?api_key=wrong"
        ):
            pass

        # Header auth succeeds and immediately sends snapshot
        with client.websocket_connect("/api/ws", headers={"X-Api-Key": "ws-secret"}) as ws:
            msg = ws.receive_json()
            assert msg["type"] == "snapshot"

        # Query param auth succeeds and immediately sends snapshot
        with client.websocket_connect("/api/ws?api_key=ws-secret") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "snapshot"
