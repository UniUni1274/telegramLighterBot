"""RSI polling logic that emits trading signals."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Awaitable, Callable, Iterable

from .lighter_client import LighterClient
from .models import RsiCrossType, RsiSignal


Timeframes = ("1h", "2h", "4h", "8h", "12h", "1D", "1W")


class RsiMonitor:
    """Poll RSI values and notify listeners on crossover events."""

    def __init__(
        self,
        client: LighterClient,
        symbols: Iterable[str],
        *,
        timeframes: Iterable[str] = Timeframes,
        on_signal: Callable[[RsiSignal], Awaitable[None]] | None = None,
    ) -> None:
        self._client = client
        self._symbols = list(dict.fromkeys(symbols))
        self._timeframes = list(dict.fromkeys(timeframes))
        self._on_signal = on_signal
        self._previous_values: dict[tuple[str, str], float] = {}

    async def poll(self) -> list[RsiSignal]:
        """Fetch RSI data for all configured pairs and return signals."""

        signals: list[RsiSignal] = []
        for symbol in self._symbols:
            for timeframe in self._timeframes:
                current_rsi = await self._client.fetch_rsi(symbol, timeframe)
                previous_rsi = self._previous_values.get((symbol, timeframe))
                if previous_rsi is not None:
                    cross = detect_cross(previous_rsi, current_rsi)
                    if cross:
                        signal = RsiSignal(
                            symbol=symbol,
                            timeframe=timeframe,
                            cross=cross,
                            previous_value=previous_rsi,
                            current_value=current_rsi,
                            triggered_at=datetime.now(timezone.utc),
                        )
                        signals.append(signal)
                        if self._on_signal:
                            await self._on_signal(signal)
                self._previous_values[(symbol, timeframe)] = current_rsi
        return signals

    def reset(self, *, keep_symbols: bool = True) -> None:
        """Clear stored RSI history."""

        if keep_symbols:
            self._previous_values.clear()
        else:
            self._previous_values.clear()
            self._symbols.clear()

    def update_symbols(self, symbols: Iterable[str]) -> None:
        self._symbols = list(dict.fromkeys(symbols))
        # reset history for symbols that are no longer tracked
        self._previous_values = {
            key: value
            for key, value in self._previous_values.items()
            if key[0] in self._symbols
        }


def detect_cross(previous: float, current: float) -> RsiCrossType | None:
    """Determine which threshold, if any, was crossed."""

    # 1. Upwards cross above 66
    if previous < 66 <= current:
        return RsiCrossType.CROSS_UP_66
    # 2. Downwards cross below 66
    if previous > 66 >= current:
        return RsiCrossType.CROSS_DOWN_66
    # 3. Downwards cross below 34
    if previous > 34 >= current:
        return RsiCrossType.CROSS_DOWN_34
    # 4. Upwards cross above 34
    if previous < 34 <= current:
        return RsiCrossType.CROSS_UP_34
    return None
