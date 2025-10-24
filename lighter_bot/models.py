"""Shared models and enumerations for the Lighter Telegram bot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Sequence


class RsiCrossType(str, Enum):
    """Type of RSI crossing event."""

    CROSS_UP_66 = "cross_up_66"
    CROSS_DOWN_66 = "cross_down_66"
    CROSS_DOWN_34 = "cross_down_34"
    CROSS_UP_34 = "cross_up_34"

    @property
    def label(self) -> str:
        match self:
            case RsiCrossType.CROSS_UP_66:
                return "Up cross 66"
            case RsiCrossType.CROSS_DOWN_66:
                return "Down cross 66"
            case RsiCrossType.CROSS_DOWN_34:
                return "Down cross 34"
            case RsiCrossType.CROSS_UP_34:
                return "Up cross 34"

    @property
    def direction_text(self) -> str:
        if self in {RsiCrossType.CROSS_UP_66, RsiCrossType.CROSS_UP_34}:
            return "Up"
        return "Down"

    @property
    def threshold_value(self) -> int:
        if self in {RsiCrossType.CROSS_UP_66, RsiCrossType.CROSS_DOWN_66}:
            return 66
        return 34


class TradeSide(str, Enum):
    LONG = "long"
    SHORT = "short"


@dataclass(slots=True)
class RsiSignal:
    symbol: str
    timeframe: str
    cross: RsiCrossType
    previous_value: float
    current_value: float
    triggered_at: datetime

    @property
    def formatted_time(self) -> str:
        return self.triggered_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass(slots=True)
class TradeTargets:
    take_profits: dict[str, float]
    stop_loss: float


@dataclass(slots=True)
class TradeInstruction:
    signal: RsiSignal
    side: TradeSide
    leverage: int
    amount_usd: float
    take_profits: dict[str, float]
    stop_loss: float


@dataclass(slots=True)
class TradeResult:
    trade_id: str
    symbol: str
    side: TradeSide
    amount_usd: float
    pnl: float
    pnl_percentage: float
    closed_at: datetime


@dataclass(slots=True)
class AccountSnapshot:
    balance: float
    available_margin: float
    timestamp: datetime


PercentageOptions: Sequence[int] = (10, 20, 25, 40, 50, 60, 75, 80, 90, 100)
