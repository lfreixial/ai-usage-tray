"""Claude Pro/Max limits, using the Claude Code CLI's login."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from ..models import Window
from ..util import ProviderError, get_json, iso_to_ts
from . import register
from .base import Provider

LABELS = {
    "session": "5-hour session",
    "weekly_all": "Weekly (all models)",
    "weekly_opus": "Weekly (Opus)",
    "weekly_sonnet": "Weekly (Sonnet)",
}
LEGACY_KEYS = (("five_hour", "5-hour session"), ("seven_day", "Weekly (all models)"),
               ("seven_day_opus", "Weekly (Opus)"), ("seven_day_sonnet", "Weekly (Sonnet)"))
HOUR, WEEK = 3600, 7 * 86400


def window_seconds(kind: str) -> int | None:
    if kind in ("session", "five_hour"):
        return 5 * HOUR
    if kind.startswith(("weekly", "seven_day")):
        return WEEK
    return None


def _credentials_file() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / ".credentials.json"


def read_credentials() -> dict | None:
    path = _credentials_file()
    if path.exists():
        return json.loads(path.read_text()).get("claudeAiOauth")
    if sys.platform == "darwin":  # Claude Code on macOS keeps the login in the Keychain
        try:
            out = subprocess.run(
                ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                return json.loads(out.stdout).get("claudeAiOauth")
        except Exception:
            pass
    return None


@register
class Claude(Provider):
    id = "claude"
    name = "Claude"
    order = 10

    def is_configured(self) -> bool:
        return _credentials_file().exists() or sys.platform == "darwin" and read_credentials() is not None

    def fetch(self):
        try:
            creds = read_credentials()
        except Exception as e:
            raise ProviderError(f"Could not read Claude login: {e}") from e
        if not creds or not creds.get("accessToken"):
            raise ProviderError("Not logged in - run `claude` and log in")
        plan = (creds.get("subscriptionType") or "").capitalize()
        exp = creds.get("expiresAt")
        if exp and exp / 1000 < time.time():
            raise ProviderError("Login token expired - run `claude` once to refresh it")

        data = get_json(
            "https://api.anthropic.com/api/oauth/usage",
            {"Authorization": f"Bearer {creds['accessToken']}", "anthropic-beta": "oauth-2025-04-20"},
            login_hint="Login expired - run `claude` once to refresh it",
        )
        windows = []
        for lim in data.get("limits") or []:
            pct = lim.get("percent_precise", lim.get("percent"))
            if pct is None:
                continue
            kind = lim.get("kind", "")
            label = LABELS.get(kind, kind.replace("_", " ").capitalize())
            windows.append(Window(label, float(pct), iso_to_ts(lim.get("resets_at")), window_seconds(kind)))
        if not windows:  # older response shape
            for key, label in LEGACY_KEYS:
                w = data.get(key)
                if w and w.get("utilization") is not None:
                    windows.append(Window(label, float(w["utilization"]), iso_to_ts(w.get("resets_at")),
                                          window_seconds(key)))
        if not windows:
            raise ProviderError("No limits reported")
        return self.result(plan, windows)
