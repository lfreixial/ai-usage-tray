"""Decide which desktop notifications to show. Pure logic: the UI only displays them.

State is saved so restarting the app doesn't repeat alerts that were already shown.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .config import state_dir
from .models import ProviderUsage
from .util import fmt_reset

DEFAULT_THRESHOLDS = (80, 95)
# Reset times can jitter by a fraction of a second between readings; anything that
# moves by more than this means a new window has started.
RESET_JITTER = 120


@dataclass
class Alert:
    title: str
    message: str
    critical: bool = False


@dataclass
class AlertSettings:
    enabled: bool = True
    thresholds: tuple[float, ...] = DEFAULT_THRESHOLDS
    on_reset: bool = True

    @classmethod
    def from_config(cls, cfg: dict) -> AlertSettings:
        a = cfg.get("alerts", {})
        thresholds = tuple(sorted(float(t) for t in a.get("thresholds", DEFAULT_THRESHOLDS)))
        return cls(enabled=a.get("enabled", True), thresholds=thresholds, on_reset=a.get("on_reset", True))


class AlertTracker:
    def __init__(self, path: Path | None = None):
        self.path = path or state_dir() / "alerts.json"
        try:
            self.state: dict = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.state = {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".alerts-")
            with os.fdopen(fd, "w") as f:
                json.dump(self.state, f)
            os.replace(tmp, self.path)
        except OSError:
            pass  # alerts may repeat after a restart; not worth failing over

    def check(self, results: list[ProviderUsage], settings: AlertSettings,
              now: float | None = None) -> list[Alert]:
        now = time.time() if now is None else now
        alerts: list[Alert] = []
        for r in results:
            # only judge fresh data: stale numbers could re-trigger or miss alerts
            if not r.provider_id or r.stale or r.error:
                continue
            for w in r.windows:
                alerts += self._check_window(r, w, settings, now)
            for m in r.metrics:
                key = f"{r.provider_id}|metric|{m.label}"
                if m.alert and self.state.get(key) != m.alert:
                    alerts.append(Alert(r.name, m.alert, critical=True))
                    self.state[key] = m.alert
                elif not m.alert:
                    self.state.pop(key, None)
        self._save()
        return alerts if settings.enabled else []

    def _check_window(self, r: ProviderUsage, w, settings: AlertSettings, now: float) -> list[Alert]:
        key = f"{r.provider_id}|window|{w.label}"
        st = self.state.get(key)
        out: list[Alert] = []
        first = settings.thresholds[0] if settings.thresholds else 100

        new_window = (
            st is not None and w.resets_at is not None and st.get("resets_at") is not None
            and w.resets_at > st["resets_at"] + RESET_JITTER
        )
        if st is None or new_window:
            if new_window and settings.on_reset and st.get("peak", 0) >= first:
                out.append(Alert(r.name, f"{w.label} limit has reset - {w.left_percent:.0f}% available"))
            st = {"level": 0, "peak": 0}
        st["resets_at"] = w.resets_at
        st["peak"] = max(st.get("peak", 0), w.used_percent)

        crossed = [t for t in settings.thresholds if w.used_percent >= t]
        level = max(crossed, default=0)
        if level > st.get("level", 0):
            reset = fmt_reset(w.resets_at)
            msg = f"{w.label}: {w.used_percent:.0f}% used, {w.left_percent:.0f}% left"
            out.append(Alert(r.name, msg + (f" - {reset}" if reset else ""), critical=level >= 95))
            st["level"] = level
        self.state[key] = st
        return out
