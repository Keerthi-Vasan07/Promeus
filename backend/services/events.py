"""In-process event hub used by the WebSocket endpoint. Thread-safe publish from sync workers."""
from __future__ import annotations

import asyncio
import time


class EventHub:
    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queues: set[asyncio.Queue] = set()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self.queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.queues.discard(q)

    async def _fanout(self, event: dict) -> None:
        for q in list(self.queues):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(event)

    def publish(self, event: dict) -> None:
        if self.loop is None or not self.queues:
            return
        event = {"ts": time.time(), **event}
        asyncio.run_coroutine_threadsafe(self._fanout(event), self.loop)


class NullHub(EventHub):
    def publish(self, event: dict) -> None:  # experiments run silently
        return
