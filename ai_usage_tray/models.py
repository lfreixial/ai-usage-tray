"""Data returned by providers. Kept free of Qt so providers can be used headless (--print, tests)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

# Ignore pace projections this early in a window: a few minutes of data say little.
MIN_ELAPSED_FOR_PACE = 0.05


@dataclass
class Window:
    """A rate-limit window shown as a progress bar, e.g. "5-hour session: 23% used"."""

    label: str
    used_percent: float
    resets_at: float | None = None  # unix timestamp
    window_seconds: int | None = None  # length of the window, enables pace display
    detail: str = ""  # extra line, e.g. "240 of 300 requests used"

    @property
    def left_percent(self) -> float:
        return max(0.0, 100.0 - self.used_percent)

    def elapsed_fraction(self, now: float | None = None) -> float | None:
        """How far through the window we are in time (0..1), if known."""
        if not self.resets_at or not self.window_seconds:
            return None
        now = time.time() if now is None else now
        left = self.resets_at - now
        return min(1.0, max(0.0, 1.0 - left / self.window_seconds))

    def runs_out_at(self, now: float | None = None) -> float | None:
        """When the limit will be hit at the current average rate, if that's before the reset."""
        now = time.time() if now is None else now
        frac = self.elapsed_fraction(now)
        if frac is None or frac < MIN_ELAPSED_FOR_PACE or self.used_percent <= 0:
            return None
        if self.used_percent >= 100:
            return now
        elapsed = frac * self.window_seconds
        rate = self.used_percent / elapsed  # percent per second
        at = now + (100.0 - self.used_percent) / rate
        return at if at < self.resets_at else None


@dataclass
class Metric:
    """A plain value row, e.g. "Balance: $4.20" with an optional smaller detail line."""

    label: str
    value: str
    detail: str = ""
    warn: bool = False  # highlight the value (e.g. balance ran out)
    alert: str | None = None  # set to notify the user once, e.g. "balance below $2.00"
    short: str = ""  # extra text for the collapsed one-line summary, e.g. "397 credits used"


@dataclass
class ProviderUsage:
    name: str
    plan: str = ""
    windows: list[Window] = field(default_factory=list)
    metrics: list[Metric] = field(default_factory=list)
    error: str | None = None
    fetched_at: float = field(default_factory=time.time)
    provider_id: str = ""
    #: True when this is older data kept because the latest refresh failed (see `error`)
    stale: bool = False

    @property
    def has_data(self) -> bool:
        return bool(self.windows or self.metrics)

    def summary(self) -> str:
        """One-line summary for tooltips and the tray menu."""
        if self.error and not self.has_data:
            return f"{self.name}: {self.error}"
        parts = [f"{w.label} {w.left_percent:.0f}% left" for w in self.windows]
        parts += [f"{m.label} {m.value}" for m in self.metrics]
        return f"{self.name}: " + ", ".join(parts) + (" (stale)" if self.stale else "")


def keep_last_good(previous: list[ProviderUsage], latest: list[ProviderUsage],
                   now: float | None = None) -> list[ProviderUsage]:
    """Replace failed results with the previous good data, marked stale, plus the error."""
    now = time.time() if now is None else now
    prev = {r.provider_id: r for r in previous if r.provider_id and r.has_data}
    out = []
    for r in latest:
        old = prev.get(r.provider_id)
        if r.error and not r.has_data and old is not None:
            windows = [
                # a window that reset since the last good reading starts again from 0
                replace(w, used_percent=0.0, resets_at=None) if w.resets_at and w.resets_at <= now else w
                for w in old.windows
            ]
            r = replace(old, windows=windows, error=r.error, stale=True)
        out.append(r)
    return out
