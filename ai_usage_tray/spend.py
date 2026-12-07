"""Estimate spending for prepaid-credit providers that only expose a current balance.

Each balance reading is compared with the previous one: a drop is counted as spend
for that day, a rise (top-up, granted credit) is ignored. History lives in the app's
state folder, so totals cover the time since the app first saw that balance.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .config import state_dir

_lock = threading.Lock()
KEEP_DAYS = 400


@dataclass
class Spend:
    today: float
    this_month: float
    since: str  # ISO date tracking started


class SpendTracker:
    def __init__(self, key: str, path: Path | None = None):
        self.path = path or state_dir() / f"spend-{key}.json"

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".spend-")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)

    def record(self, currency: str, balance: float, today: date | None = None) -> Spend:
        """Record a balance reading and return spend totals for this currency."""
        today = today or date.today()
        day = today.isoformat()
        with _lock:
            data = self._load()
            entry = data.setdefault(currency, {"last": None, "since": day, "days": {}})
            last = entry.get("last")
            if last is not None and balance < last - 1e-9:
                entry["days"][day] = round(entry["days"].get(day, 0.0) + (last - balance), 6)
            entry["last"] = balance
            if len(entry["days"]) > KEEP_DAYS:
                for old in sorted(entry["days"])[:-KEEP_DAYS]:
                    del entry["days"][old]
            self._save(data)
        month = day[:7]
        return Spend(
            today=entry["days"].get(day, 0.0),
            this_month=sum(v for d, v in entry["days"].items() if d.startswith(month)),
            since=entry["since"],
        )
