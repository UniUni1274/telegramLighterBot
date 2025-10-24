"""Manage lifecycle of interactive trade notifications."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable
import uuid

from .models import AccountSnapshot, RsiSignal


@dataclass(slots=True)
class SignalSession:
    session_id: str
    chat_id: int
    signal: RsiSignal
    account: AccountSnapshot
    created_at: datetime
    expires_at: datetime
    message_id: int | None = None
    percentage: int | None = None
    amount_usd: float | None = None
    trade_id: str | None = None
    expired: bool = False
    cancelled: bool = False

    def mark_expired(self) -> None:
        self.expired = True

    def mark_cancelled(self) -> None:
        self.cancelled = True
        self.expired = True

    def is_active(self) -> bool:
        return not self.expired and datetime.now(timezone.utc) < self.expires_at


class SessionStore:
    """In-memory store for signal sessions."""

    def __init__(self) -> None:
        self._sessions: Dict[str, SignalSession] = {}

    def create(
        self,
        chat_id: int,
        signal: RsiSignal,
        account: AccountSnapshot,
        *,
        ttl_seconds: int,
    ) -> SignalSession:
        session_id = uuid.uuid4().hex[:32]
        now = datetime.now(timezone.utc)
        session = SignalSession(
            session_id=session_id,
            chat_id=chat_id,
            signal=signal,
            account=account,
            created_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        self._sessions[session_id] = session
        return session

    def get(self, session_id: str) -> SignalSession | None:
        return self._sessions.get(session_id)

    def all(self) -> Iterable[SignalSession]:
        return list(self._sessions.values())

    def mark_expired(self, session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session:
            session.mark_expired()

    def set_message_id(self, session_id: str, message_id: int) -> None:
        session = self._sessions.get(session_id)
        if session:
            session.message_id = message_id

    def update_selection(
        self,
        session_id: str,
        percentage: int,
        amount_usd: float,
        trade_id: str | None = None,
    ) -> None:
        session = self._sessions.get(session_id)
        if not session:
            return
        session.percentage = percentage
        session.amount_usd = amount_usd
        session.trade_id = trade_id

    def remove(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
