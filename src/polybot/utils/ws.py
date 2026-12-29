"""Helpers for the websockets 16 asyncio connection API."""

from __future__ import annotations

from typing import Any

from websockets.protocol import State


def ws_is_open(ws: Any | None) -> bool:
    """Return True when a websocket connection is open."""
    return ws is not None and getattr(ws, "state", None) is State.OPEN


def ws_is_closed(ws: Any | None) -> bool:
    """Return True when a websocket is missing or closed."""
    return ws is None or getattr(ws, "state", None) is State.CLOSED
