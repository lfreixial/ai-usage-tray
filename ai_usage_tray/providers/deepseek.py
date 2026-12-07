"""DeepSeek API credit balance, plus spending estimated from balance changes.

DeepSeek only exposes the current balance (GET /user/balance), so "spent" is worked
out locally by spend.SpendTracker from successive readings.
"""
from __future__ import annotations

import os

from ..models import Metric
from ..spend import SpendTracker
from ..util import ProviderError, fmt_money, get_json
from . import register
from .base import Provider


@register
class DeepSeek(Provider):
    id = "deepseek"
    name = "DeepSeek"
    order = 30

    def _api_key(self) -> str | None:
        return os.environ.get("DEEPSEEK_API_KEY") or self.config.get("api_key")

    def is_configured(self) -> bool:
        return bool(self._api_key())

    def fetch(self):
        key = self._api_key()
        if not key:
            raise ProviderError("No API key - set DEEPSEEK_API_KEY or add it to config.toml")
        data = get_json("https://api.deepseek.com/user/balance",
                        {"Authorization": f"Bearer {key}"},
                        login_hint="API key rejected - check your DeepSeek API key")
        infos = data.get("balance_infos") or []
        if not infos:
            raise ProviderError("No balance reported")

        tracker = SpendTracker(self.id)
        low = self.config.get("low_balance")  # optional alert threshold, in the account currency
        metrics = []
        for info in infos:
            cur = info.get("currency", "")
            total = float(info.get("total_balance") or 0)
            granted = float(info.get("granted_balance") or 0)
            topped = float(info.get("topped_up_balance") or 0)
            spend = tracker.record(cur, total)
            alert = None
            if not data.get("is_available", True):
                alert = "Out of credit - API calls will fail until you top up"
            elif low is not None and total < float(low):
                alert = f"Balance {fmt_money(total, cur)} is below {fmt_money(float(low), cur)}"
            metrics.append(Metric(
                "Balance", fmt_money(total, cur),
                f"topped up {fmt_money(topped, cur)} · granted {fmt_money(granted, cur)}",
                warn=alert is not None, alert=alert))
            metrics.append(Metric(
                "Spent", f"{fmt_money(spend.today, cur)} today",
                f"{fmt_money(spend.this_month, cur)} this month · tracked since {spend.since}"))
        plan = "Pay as you go" if data.get("is_available", True) else "Out of credit"
        return self.result(plan, metrics=metrics)
