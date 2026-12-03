"""Трансляція подій на табло вахтера через WebSocket (/ws/dashboard)."""

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

log = logging.getLogger(__name__)


class Broadcaster:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def _send_all(self, message: str) -> None:
        for ws in list(self._clients):
            try:
                await ws.send_text(message)
            except Exception:  # клієнт відвалився
                self.disconnect(ws)

    def publish(self, event: str, data: dict[str, Any]) -> None:
        """Потокобезпечна публікація: викликається із синхронних обробників FastAPI."""
        if self._loop is None or not self._clients:
            return
        message = json.dumps({"event": event, "data": data}, ensure_ascii=False, default=str)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._loop.create_task(self._send_all(message))
        else:
            asyncio.run_coroutine_threadsafe(self._send_all(message), self._loop)
