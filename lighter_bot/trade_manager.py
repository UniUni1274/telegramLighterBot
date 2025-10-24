"""Translate RSI signals into concrete trade instructions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .lighter_client import LighterClient, OpenTradeResponse
from .models import (
    AccountSnapshot,
    RsiCrossType,
    RsiSignal,
    TradeInstruction,
    TradeSide,
)


@dataclass(slots=True)
class TradeRule:
    side: TradeSide
    take_profits: Mapping[str, float]
    stop_loss: float


TRADE_RULES: Mapping[RsiCrossType, TradeRule] = {
    RsiCrossType.CROSS_UP_66: TradeRule(
        side=TradeSide.LONG,
        take_profits={"1h": 0.03, "2h": 0.05, "4h": 0.07, "8h": 0.09, "12h": 0.12, "1D": 0.15, "1W": 0.17},
        stop_loss=0.20,
    ),
    RsiCrossType.CROSS_DOWN_66: TradeRule(
        side=TradeSide.SHORT,
        take_profits={"1h": 0.05, "2h": 0.08, "4h": 0.12, "8h": 0.15, "12h": 0.20, "1D": 0.30, "1W": 0.50},
        stop_loss=0.20,
    ),
    RsiCrossType.CROSS_DOWN_34: TradeRule(
        side=TradeSide.SHORT,
        take_profits={"1h": 0.03, "2h": 0.05, "4h": 0.07, "8h": 0.09, "12h": 0.12, "1D": 0.15, "1W": 0.17},
        stop_loss=0.20,
    ),
    RsiCrossType.CROSS_UP_34: TradeRule(
        side=TradeSide.SHORT,
        take_profits={"1h": 0.05, "2h": 0.08, "4h": 0.12, "8h": 0.15, "12h": 0.20, "1D": 0.30, "1W": 0.50},
        stop_loss=0.20,
    ),
}


class TradeManager:
    """Create and submit trade instructions based on signals."""

    def __init__(self, client: LighterClient, default_leverage: int) -> None:
        self._client = client
        self._default_leverage = default_leverage

    async def build_instruction(
        self,
        signal: RsiSignal,
        account: AccountSnapshot,
        percentage: int,
    ) -> TradeInstruction:
        if percentage <= 0 or percentage > 100:
            raise ValueError("Percentage must be between 1 and 100")
        rule = TRADE_RULES[signal.cross]
        max_leverage = await self._client.fetch_max_leverage(signal.symbol)
        leverage = min(self._default_leverage, max_leverage)
        amount = account.available_margin * (percentage / 100)
        if amount <= 0:
            raise ValueError("Calculated trade amount is zero; check account balance")
        return TradeInstruction(
            signal=signal,
            side=rule.side,
            leverage=leverage,
            amount_usd=amount,
            take_profits=dict(rule.take_profits),
            stop_loss=rule.stop_loss,
        )

    async def execute(
        self,
        signal: RsiSignal,
        account: AccountSnapshot,
        percentage: int,
    ) -> OpenTradeResponse:
        instruction = await self.build_instruction(signal, account, percentage)
        return await self._client.open_trade(instruction)
