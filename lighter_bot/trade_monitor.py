"""Periodic polling of trade results."""

from __future__ import annotations

from typing import Awaitable, Callable, Dict

from .lighter_client import LighterClient
from .models import TradeResult


class TradeMonitor:
    def __init__(
        self,
        client: LighterClient,
        on_trade_closed: Callable[[TradeResult, str], Awaitable[None]],
    ) -> None:
        self._client = client
        self._on_trade_closed = on_trade_closed
        self._pending: Dict[str, str] = {}

    def watch(self, trade_id: str, session_id: str) -> None:
        self._pending[trade_id] = session_id

    def unwatch(self, trade_id: str) -> None:
        self._pending.pop(trade_id, None)

    async def poll(self) -> None:
        to_remove: list[str] = []
        for trade_id in list(self._pending):
            result = await self._client.fetch_trade_result(trade_id)
            if result:
                session_id = self._pending.get(trade_id, "")
                await self._on_trade_closed(result, session_id)
                to_remove.append(trade_id)
        for trade_id in to_remove:
            self.unwatch(trade_id)

    @property
    def pending(self) -> Dict[str, str]:
        return dict(self._pending)
