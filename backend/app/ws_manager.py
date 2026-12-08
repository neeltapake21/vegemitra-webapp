from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Dict, Optional, Set

from fastapi import WebSocket
from sqlalchemy.orm import Session

from .models import Notification


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: Dict[int, Set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[user_id].add(websocket)

    def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        if user_id in self._connections:
            self._connections[user_id].discard(websocket)
            if not self._connections[user_id]:
                del self._connections[user_id]

    async def send_to_user(self, user_id: int, payload: dict) -> None:
        sockets = list(self._connections.get(user_id, set()))
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(user_id, ws)


ws_manager = ConnectionManager()


def create_notification(
    db: Session,
    user_id: int,
    title: str,
    message: str,
    event_type: str,
    order_id: Optional[int] = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        event_type=event_type,
        order_id=order_id,
    )
    db.add(notif)
    db.flush()

    # Best-effort real-time push if running inside an active event loop
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(
            ws_manager.send_to_user(
                user_id,
                {
                    "type": "notification",
                    "id": notif.id,
                    "title": title,
                    "message": message,
                    "event_type": event_type,
                    "order_id": order_id,
                },
            )
        )
    except RuntimeError:
        pass

    return notif
