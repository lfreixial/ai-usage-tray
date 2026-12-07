"""ChatGPT Plus/Pro Codex limits, using the Codex CLI's login."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..models import Window
from ..util import ProviderError, get_json
from . import register
from .base import Provider


def _auth_file() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"


def window_label(seconds: int | None) -> str:
    if not seconds:
        return "Limit"
    hours = round(seconds / 3600)
    if hours == 168:
        return "Weekly"
    if hours % 24 == 0:
        return f"{hours // 24}-day"
    return f"{hours}-hour"


@register
class Codex(Provider):
    id = "codex"
    name = "ChatGPT"
    order = 20

    def is_configured(self) -> bool:
        return _auth_file().exists()

    def fetch(self):
        path = _auth_file()
        if not path.exists():
            raise ProviderError("Not logged in - run `codex login`")
        try:
            tokens = json.loads(path.read_text()).get("tokens") or {}
        except Exception as e:
            raise ProviderError(f"Could not read Codex login: {e}") from e
        if not tokens.get("access_token"):
            raise ProviderError("Codex uses an API key, not a ChatGPT login - no plan limits")
        headers = {"Authorization": f"Bearer {tokens['access_token']}", "User-Agent": "codex_cli_rs"}
        if tokens.get("account_id"):
            headers["ChatGPT-Account-Id"] = tokens["account_id"]
        data = get_json("https://chatgpt.com/backend-api/wham/usage", headers,
                        login_hint="Login expired - run `codex` once to refresh it")

        windows: list[Window] = []

        def add(prefix: str, rl: dict | None):
            for key in ("primary_window", "secondary_window"):
                w = (rl or {}).get(key)
                if not w or w.get("used_percent") is None:
                    continue
                reset = w.get("reset_at")
                if reset is None and w.get("reset_after_seconds") is not None:
                    reset = time.time() + w["reset_after_seconds"]
                secs = w.get("limit_window_seconds")
                windows.append(Window(f"{prefix}{window_label(secs)}", float(w["used_percent"]), reset,
                                      int(secs) if secs else None))

        add("", data.get("rate_limit"))
        add("Code review - ", data.get("code_review_rate_limit"))
        for extra in data.get("additional_rate_limits") or []:
            if isinstance(extra, dict):
                name = extra.get("limit_name") or extra.get("name") or "Extra"
                add(f"{name} - ", extra.get("rate_limit", extra))
        windows.sort(key=lambda w: 0 if "hour" in w.label else 1)  # 5-hour before weekly
        if not windows:
            raise ProviderError("No limits reported")
        return self.result((data.get("plan_type") or "").capitalize(), windows)
