"""Configuration helpers for the Lighter Telegram bot."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os
import tomllib
from typing import Iterable


DEFAULT_POLL_INTERVAL = 300  # 5 minutes
DEFAULT_NOTIFICATION_TTL = 1800  # 30 minutes
DEFAULT_LEVERAGE = 10


@dataclass(slots=True)
class TokenConfig:
    """Configuration for a token to monitor."""

    symbol: str
    enabled: bool = True


@dataclass(slots=True)
class Config:
    """Top-level configuration container."""

    telegram_token: str
    lighter_api_key: str
    lighter_base_url: str = "https://api.lighter.com"
    tokens: list[TokenConfig] = field(default_factory=list)
    poll_interval_seconds: int = DEFAULT_POLL_INTERVAL
    notification_ttl_seconds: int = DEFAULT_NOTIFICATION_TTL
    leverage: int = DEFAULT_LEVERAGE

    @property
    def enabled_symbols(self) -> list[str]:
        return [token.symbol for token in self.tokens if token.enabled]


def _parse_tokens(raw_tokens: Iterable[dict[str, object]]) -> list[TokenConfig]:
    tokens: list[TokenConfig] = []
    for token in raw_tokens:
        if "symbol" not in token:
            raise ValueError("Token configuration requires a 'symbol' field")
        tokens.append(
            TokenConfig(
                symbol=str(token["symbol"]).upper(),
                enabled=bool(token.get("enabled", True)),
            )
        )
    return tokens


def load_config(path: str | os.PathLike[str] | None = None) -> Config:
    """Load configuration from a TOML file and environment variables.

    Environment variables override file values. The following variables are
    recognised:

    ``TELEGRAM_BOT_TOKEN``: Bot token provided by BotFather.
    ``LIGHTER_API_KEY``: API key for the Lighter trading API.
    ``LIGHTER_BASE_URL``: Optional override for the API base URL.
    ``POLL_INTERVAL``: Interval in seconds between RSI checks.
    ``NOTIFICATION_TTL``: Time in seconds before signal notifications expire.
    ``DEFAULT_LEVERAGE``: Preferred leverage for trades (capped by the exchange).
    ``MONITOR_TOKENS``: Comma separated list of token symbols to monitor.
    """

    file_data: dict[str, object] = {}
    if path:
        with Path(path).expanduser().open("rb") as fh:
            file_data = tomllib.load(fh)

    settings = file_data.get("settings", {}) if isinstance(file_data, dict) else {}

    telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN") or str(
        settings.get("telegram_token", "")
    )
    lighter_api_key = os.environ.get("LIGHTER_API_KEY") or str(
        settings.get("lighter_api_key", "")
    )
    if not telegram_token:
        raise ValueError("Telegram bot token must be provided via TELEGRAM_BOT_TOKEN or config file")
    if not lighter_api_key:
        raise ValueError("Lighter API key must be provided via LIGHTER_API_KEY or config file")

    base_url = os.environ.get("LIGHTER_BASE_URL") or str(
        settings.get("lighter_base_url", "https://api.lighter.com")
    )

    poll_interval = int(os.environ.get("POLL_INTERVAL", settings.get("poll_interval_seconds", DEFAULT_POLL_INTERVAL)))
    notification_ttl = int(
        os.environ.get(
            "NOTIFICATION_TTL",
            settings.get("notification_ttl_seconds", DEFAULT_NOTIFICATION_TTL),
        )
    )
    leverage = int(
        os.environ.get("DEFAULT_LEVERAGE", settings.get("leverage", DEFAULT_LEVERAGE))
    )

    if "MONITOR_TOKENS" in os.environ:
        tokens = [TokenConfig(symbol=symbol.strip().upper()) for symbol in os.environ["MONITOR_TOKENS"].split(",") if symbol.strip()]
    else:
        raw_tokens = settings.get("tokens", []) if isinstance(settings, dict) else []
        if isinstance(raw_tokens, list):
            tokens = _parse_tokens(token for token in raw_tokens if isinstance(token, dict))
        else:
            tokens = []

    if not tokens:
        raise ValueError("At least one token symbol must be configured via MONITOR_TOKENS or config file")

    return Config(
        telegram_token=telegram_token,
        lighter_api_key=lighter_api_key,
        lighter_base_url=base_url,
        tokens=tokens,
        poll_interval_seconds=poll_interval,
        notification_ttl_seconds=notification_ttl,
        leverage=leverage,
    )
