"""Thread-safe in-memory SSE event broker per investigation."""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any, Dict, List


class InvestigationEventBroker:
    """Stores history of SSE events and fans them out to live subscribers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._history: Dict[str, List[Dict[str, Any]]] = {}
        self._subscribers: Dict[str, List[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}

    def publish(self, investigation_id: str, event_type: str, data: Dict[str, Any]) -> None:
        event = {"type": event_type, "data": data}
        with self._lock:
            self._history.setdefault(investigation_id, []).append(event)
            subs = list(self._subscribers.get(investigation_id, []))
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, event)
            except RuntimeError:
                pass

    def subscribe(self, investigation_id: str, loop: asyncio.AbstractEventLoop) -> tuple[List[Dict[str, Any]], asyncio.Queue]:
        queue: asyncio.Queue = asyncio.Queue()
        with self._lock:
            history = list(self._history.get(investigation_id, []))
            self._subscribers.setdefault(investigation_id, []).append((loop, queue))
        return history, queue

    def unsubscribe(self, investigation_id: str, queue: asyncio.Queue) -> None:
        with self._lock:
            subs = self._subscribers.get(investigation_id, [])
            self._subscribers[investigation_id] = [(l, q) for (l, q) in subs if q is not queue]

    @staticmethod
    def format_sse(event_type: str, data: Dict[str, Any]) -> str:
        payload = json.dumps(data, default=str)
        return f"event: {event_type}\ndata: {payload}\n\n"


broker = InvestigationEventBroker()
