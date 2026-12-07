"""Small helpers shared by providers and the UI."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from . import __version__

TIMEOUT = 20
USER_AGENT = f"ai-usage-tray/{__version__}"


class ProviderError(Exception):
    """Raise from Provider.fetch() with a short, user-facing message."""


def get_json(url: str, headers: dict | None = None, *, login_hint: str = "") -> dict:
    """GET a JSON document; turns HTTP/network failures into a readable ProviderError."""
    req = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ProviderError(login_hint or "Not authorized - check your login / API key") from e
        raise ProviderError(f"HTTP {e.code} from {urllib.parse.urlparse(url).hostname}") from e
    except urllib.error.URLError as e:
        raise ProviderError(f"Network error: {e.reason}") from e
    except json.JSONDecodeError as e:
        raise ProviderError("Unexpected (non-JSON) response") from e


def iso_to_ts(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def fmt_reset(ts: float | None) -> str:
    if ts is None:
        return ""
    secs = int(ts - time.time())
    if secs <= 0:
        return "resets now"
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    span = f"{d}d {h}h" if d else f"{h}h {m}m" if h else f"{m}m"
    return f"resets in {span} ({datetime.fromtimestamp(ts).strftime('%a %H:%M')})"


CURRENCY_SYMBOLS = {"USD": "$", "CNY": "¥", "EUR": "€", "GBP": "£", "JPY": "¥"}


def fmt_money(amount: float, currency: str) -> str:
    sym = CURRENCY_SYMBOLS.get(currency.upper())
    return f"{sym}{amount:,.2f}" if sym else f"{amount:,.2f} {currency}"
