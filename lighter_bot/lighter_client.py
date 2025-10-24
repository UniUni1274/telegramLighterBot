"""HTTP client wrapper around the Lighter trading API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
import httpx

from .models import AccountSnapshot, TradeInstruction, TradeResult, TradeSide


class LighterAPIError(RuntimeError):
    """Raised when the Lighter API returns an error."""


@dataclass(slots=True)
class OpenTradeResponse:
    trade_id: str


class LighterClient:
    """Thin async wrapper for Lighter API endpoints used by the bot."""

    def __init__(self, base_url: str, api_key: str, *, timeout: float = 10.0) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_rsi(self, symbol: str, timeframe: str) -> float:
        response = await self._client.get(
            "/indicators/rsi",
            params={"symbol": symbol.upper(), "timeframe": timeframe},
        )
        data = self._handle_response(response)
        try:
            return float(data["value"])
        except (KeyError, TypeError, ValueError) as exc:
            raise LighterAPIError("Unexpected RSI payload") from exc

    async def fetch_account(self) -> AccountSnapshot:
        response = await self._client.get("/account")
        data = self._handle_response(response)
        try:
            balance = float(data["balance"])
            available_margin = float(data.get("available_margin", balance))
        except (KeyError, TypeError, ValueError) as exc:
            raise LighterAPIError("Unexpected account payload") from exc
        return AccountSnapshot(
            balance=balance,
            available_margin=available_margin,
            timestamp=datetime.now(timezone.utc),
        )

    async def fetch_max_leverage(self, symbol: str) -> int:
        response = await self._client.get("/markets/leverage", params={"symbol": symbol.upper()})
        data = self._handle_response(response)
        try:
            return int(data.get("max_leverage", 10))
        except (TypeError, ValueError) as exc:
            raise LighterAPIError("Unexpected leverage payload") from exc

    async def open_trade(self, instruction: TradeInstruction) -> OpenTradeResponse:
        payload = {
            "symbol": instruction.signal.symbol,
            "side": instruction.side.value,
            "leverage": instruction.leverage,
            "amount": instruction.amount_usd,
            "take_profit_targets": instruction.take_profits,
            "stop_loss": instruction.stop_loss,
            "metadata": {
                "timeframe": instruction.signal.timeframe,
                "trigger": instruction.signal.cross.value,
                "triggered_at": instruction.signal.triggered_at.isoformat(),
            },
        }
        response = await self._client.post("/trades", json=payload)
        data = self._handle_response(response)
        try:
            trade_id = str(data["id"])
        except (KeyError, TypeError) as exc:
            raise LighterAPIError("Unexpected trade response payload") from exc
        return OpenTradeResponse(trade_id=trade_id)

    async def fetch_trade_result(self, trade_id: str) -> TradeResult | None:
        response = await self._client.get(f"/trades/{trade_id}")
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        data = self._handle_response(response)
        if data.get("status") != "closed":
            return None
        try:
            pnl = float(data.get("pnl", 0.0))
            pnl_pct = float(data.get("pnl_percentage", 0.0))
            amount = float(data.get("amount", 0.0))
            closed_at_raw = data.get("closed_at")
            closed_at = (
                datetime.fromisoformat(closed_at_raw)
                if isinstance(closed_at_raw, str)
                else datetime.now(timezone.utc)
            )
            side = TradeSide(str(data.get("side", "long")).lower())
        except (TypeError, ValueError) as exc:
            raise LighterAPIError("Unexpected trade result payload") from exc
        return TradeResult(
            trade_id=trade_id,
            symbol=str(data.get("symbol", "")),
            side=side,
            amount_usd=amount,
            pnl=pnl,
            pnl_percentage=pnl_pct,
            closed_at=closed_at,
        )

    @staticmethod
    def _handle_response(response: httpx.Response) -> Any:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            message = exc.response.text
            raise LighterAPIError(f"Lighter API error: {message}") from exc
        try:
            return response.json()
        except ValueError as exc:
            raise LighterAPIError("Failed to parse JSON response") from exc
