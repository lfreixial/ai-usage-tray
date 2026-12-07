"""GitHub Copilot quotas (premium requests, chat, completions).

Uses the endpoint Copilot's editor extensions read their quota from, authenticated with
your GitHub login: the GitHub CLI (`gh auth token`), GITHUB_TOKEN, a token in config, or
the Copilot editor plugins' saved login.
"""
from __future__ import annotations

import calendar
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from ..models import Metric, Window
from ..util import ProviderError, get_json, iso_to_ts
from . import register
from .base import Provider

QUOTAS = (("premium_interactions", "Premium requests"), ("chat", "Chat"), ("completions", "Completions"))

# `gh` may not be on PATH when the app is started at login (e.g. installed via mise/brew)
GH_CANDIDATES = (
    "~/.local/share/mise/shims/gh", "~/.local/bin/gh", "~/bin/gh",
    "/opt/homebrew/bin/gh", "/usr/local/bin/gh", "/usr/bin/gh",
    r"C:\Program Files\GitHub CLI\gh.exe",
)


def _find_gh(configured: str | None) -> str | None:
    for c in (configured, shutil.which("gh"), *GH_CANDIDATES):
        if c and Path(os.path.expanduser(c)).is_file():
            return os.path.expanduser(c)
    return None


def _editor_plugin_token() -> str | None:
    """Login saved by copilot.vim / copilot.lua / JetBrains in apps.json or hosts.json."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    for name in ("apps.json", "hosts.json"):
        try:
            data = json.loads((base / "github-copilot" / name).read_text())
        except (OSError, ValueError):
            continue
        for key, entry in data.items():
            if key.startswith("github.com") and isinstance(entry, dict) and entry.get("oauth_token"):
                return entry["oauth_token"]
    return None


def _month_before(ts: float) -> float:
    d = datetime.fromtimestamp(ts, timezone.utc)
    year, month = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    day = min(d.day, calendar.monthrange(year, month)[1])
    return d.replace(year=year, month=month, day=day).timestamp()


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


@register
class Copilot(Provider):
    id = "copilot"
    name = "GitHub Copilot"
    order = 25

    def _token(self) -> str | None:
        tok = self.config.get("token") or os.environ.get("GITHUB_TOKEN")
        if tok:
            return tok
        gh = _find_gh(self.config.get("gh_path"))
        if gh:
            try:
                out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10)
                if out.returncode == 0 and out.stdout.strip():
                    return out.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
        return _editor_plugin_token()

    def is_configured(self) -> bool:
        return bool(self._token())

    def fetch(self):
        tok = self._token()
        if not tok:
            raise ProviderError("Not logged in - run `gh auth login`")
        data = get_json("https://api.github.com/copilot_internal/user",
                        {"Authorization": f"token {tok}"},
                        login_hint="GitHub login rejected or no Copilot access - run `gh auth login`")
        snaps = data.get("quota_snapshots")
        if not isinstance(snaps, dict):
            raise ProviderError("No Copilot quota reported for this account")

        resets_at = iso_to_ts(data.get("quota_reset_date_utc")) or iso_to_ts(data.get("quota_reset_date"))
        period = int(resets_at - _month_before(resets_at)) if resets_at else None
        reset_text = ""
        if resets_at:
            d = datetime.fromtimestamp(resets_at)
            reset_text = f"resets {d:%a} {d.day} {d:%b}"

        windows, metrics = [], []
        for key, label in QUOTAS:
            q = snaps.get(key)
            if not isinstance(q, dict):
                continue
            used_credits = _num(q.get("credits_used"))
            overage = _num(q.get("overage_count"))
            if q.get("unlimited"):
                # unlimited quotas: only worth a row if there's usage to report
                if key != "premium_interactions" and not used_credits:
                    continue
                parts = []
                if used_credits:
                    parts.append(f"{used_credits:,.0f} credits used this month")
                if reset_text:
                    parts.append(reset_text)
                metrics.append(Metric(label, "Unlimited", " · ".join(parts),
                                      short=f"{used_credits:,.0f} credits used" if used_credits else ""))
                continue
            entitlement = _num(q.get("entitlement"))
            remaining = _num(q.get("remaining", q.get("quota_remaining")))
            pct_left = q.get("percent_remaining")
            if pct_left is None and entitlement:
                pct_left = 100.0 * remaining / entitlement
            if pct_left is None:
                continue
            detail = f"{entitlement - remaining:,.0f} of {entitlement:,.0f} used" if entitlement else ""
            if overage:
                detail += f" + {overage:,.0f} over the limit"
            windows.append(Window(label, max(0.0, 100.0 - float(pct_left)), resets_at, period, detail))

        if not windows and not metrics:
            raise ProviderError("No Copilot quota reported for this account")
        plan = (data.get("copilot_plan") or "").replace("_", " ").title()
        return self.result(plan, windows, metrics)
