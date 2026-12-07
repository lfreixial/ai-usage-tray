"""One-line summaries for the collapsed popup rows, and urgency ordering. Qt-free."""
from __future__ import annotations

from dataclasses import dataclass

from .models import ProviderUsage, Window

ATTENTION_PERCENT = 80


MAX_SHOWN_WINDOWS = 2


@dataclass
class Headline:
    text: str
    bars: list[float]  # used % for each mini bar; empty for providers without limits
    attention: bool  # show a warning marker
    urgency: float  # higher = more pressing, used for sorting


def short_name(w: Window, compact: bool = False) -> str:
    """Name for a window: 5h, weekly/wk, monthly/mo... falls back to the label."""
    secs = w.window_seconds
    if secs:
        hours = secs / 3600
        if 27 * 24 <= hours <= 32 * 24:
            return "mo" if compact else "monthly"
        if round(hours) == 168:
            return "wk" if compact else "weekly"
        if round(hours) == 24:
            return "day" if compact else "daily"
        if hours < 24:
            return f"{round(hours)}h"
    return w.label


def shown_windows(windows: list[Window]) -> list[Window]:
    """Windows for the collapsed row: all of them if few, else the shortest plus the tightest."""
    if len(windows) <= MAX_SHOWN_WINDOWS:
        return list(windows)
    by_length = sorted(windows, key=lambda w: w.window_seconds or float("inf"))
    first = by_length[0]
    rest = [w for w in windows if w is not first]
    return [first, max(rest, key=lambda w: w.used_percent)]


def headline(r: ProviderUsage) -> Headline:
    if r.error and not r.has_data:
        return Headline(r.error, [], True, 90)
    if r.windows:
        tightest = max(w.used_percent for w in r.windows)
        runs_out = any(x.runs_out_at() is not None for x in r.windows)
        attention = r.stale or runs_out or tightest >= ATTENTION_PERCENT
        urgency = tightest + (100 if runs_out or tightest >= ATTENTION_PERCENT else 0)
        shown = shown_windows(r.windows)
        if len(shown) == 1:
            w = shown[0]
            text = f"{w.left_percent:.0f}% left · {short_name(w)}"
        else:
            text = " · ".join(f"{short_name(w, compact=True)} {w.left_percent:.0f}%" for w in shown) + " left"
        return Headline(text, [w.used_percent for w in shown], attention, urgency)
    m = r.metrics[0]
    text = f"{m.value} · {m.short}" if m.short else m.value
    warn = any(x.warn for x in r.metrics)
    return Headline(text, [], warn or r.stale, 200 if warn else 0)


def by_urgency(results: list[ProviderUsage]) -> list[ProviderUsage]:
    """Most pressing first; ties keep the configured order."""
    return sorted(results, key=lambda r: -headline(r).urgency)
