"""Utility helpers for simple JSON-backed persistence."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(slots=True)
class SubscriptionStore:
    path: Path

    def load(self) -> set[int]:
        if not self.path.exists():
            return set()
        data = json.loads(self.path.read_text("utf-8"))
        return {int(chat_id) for chat_id in data.get("chat_ids", [])}

    def save(self, chat_ids: Iterable[int]) -> None:
        payload = {"chat_ids": sorted(int(chat_id) for chat_id in chat_ids)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, indent=2), "utf-8")
