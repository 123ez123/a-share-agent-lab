"""Central Event Bus and WebSocket Dispatcher with sequenced unique events."""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Set
from fastapi import WebSocket
from ashare_agent.schemas.models import AgentState, TrainingEvent


class EventBus:
    """Manages ordered event broadcasting over WebSockets and maintains in-memory event buffer."""

    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self.event_history: List[TrainingEvent] = []
        self._seq = 0
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)
        # Send recent events upon connect
        for evt in self.event_history[-30:]:
            await websocket.send_text(evt.model_dump_json())

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def emit(
        self,
        episode_id: str,
        agent: str,
        state: AgentState,
        message: str,
        rule_ids: Optional[List[str]] = None,
        strategy_version: str = "V1.0",
        metrics: Optional[Dict[str, Any]] = None,
        severity: str = "info",
    ) -> TrainingEvent:
        async with self._lock:
            self._seq += 1
            event = TrainingEvent(
                event_id=f"evt_{uuid.uuid4().hex[:8]}",
                sequence=self._seq,
                timestamp=datetime.now().isoformat(),
                episode_id=episode_id,
                agent=agent,
                state=state,
                message=message,
                rule_ids=rule_ids or [],
                strategy_version=strategy_version,
                metrics=metrics or {},
                severity=severity,
            )
            self.event_history.append(event)
            if len(self.event_history) > 1000:
                self.event_history.pop(0)

        # Broadcast to all live clients
        dead_conns = []
        msg_json = event.model_dump_json()
        for conn in list(self.active_connections):
            try:
                await conn.send_text(msg_json)
            except Exception:
                dead_conns.append(conn)

        for dc in dead_conns:
            self.disconnect(dc)

        return event

    def get_recent_events(self, limit: int = 100) -> List[TrainingEvent]:
        return self.event_history[-limit:]
