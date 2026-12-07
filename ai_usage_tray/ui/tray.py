"""Tray icon, menu, refresh loop and popup placement."""
from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ..alerts import AlertSettings, AlertTracker
from ..config import ensure_config_file, load_config, refresh_seconds
from ..desktop.autostart import autostart_enabled, set_autostart
from ..desktop.kde import KWinCursor, kde_tray_location
from ..models import ProviderUsage, keep_last_good
from ..providers import active_providers, safe_fetch
from ..util import fmt_reset
from .icon import make_icon
from .popup import UsagePopup

NOTHING_SET_UP = ("No providers set up. Log in with `claude` or `codex login`, "
                  "or add an API key (right-click → Open config file).")


def collect() -> tuple[list[ProviderUsage], dict]:
    """Load config, fetch every active provider. Re-reads config each time, so edits apply live."""
    try:
        cfg = load_config()
        AlertSettings.from_config(cfg)  # validate early so a typo shows up as a config error
    except Exception as e:
        return [ProviderUsage("Config", error=f"config.toml: {e}")], {"alerts": {"enabled": False}}
    providers = active_providers(cfg)
    if not providers:
        return [ProviderUsage("AI Usage Tray", error=NOTHING_SET_UP)], cfg
    return [safe_fetch(p) for p in providers], cfg


class Controller(QObject):
    fetched = Signal(object)

    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.results: list[ProviderUsage] = []
        self.loading = False
        self.alerts = AlertTracker()
        self.cfg: dict = {}

        self.tray = QSystemTrayIcon(make_icon(None))
        self.tray.setToolTip("AI usage - loading...")
        self.popup = UsagePopup()
        self.popup.refresh_requested.connect(self.refresh)
        self.kwin_cursor = KWinCursor()
        app.aboutToQuit.connect(self.kwin_cursor.cleanup)

        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._rebuild_menu)
        self.tray.setContextMenu(self.menu)
        self._rebuild_menu()

        self.tray.activated.connect(self._on_activated)
        self.fetched.connect(self._on_fetched)

        try:
            interval = refresh_seconds(load_config())
        except Exception:
            interval = 300
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(interval * 1000)
        # re-render countdowns every minute while open
        self.tick = QTimer(self)
        self.tick.timeout.connect(lambda: self.popup.isVisible() and self.popup.render(self.results, self.loading))
        self.tick.start(60_000)

        self.tray.show()
        self.refresh()

    # ------------------------------------------------------------------ menu
    # The menu also carries a text summary, because on macOS (and some Linux panels)
    # clicking the tray icon opens the menu instead of sending a click.
    def _rebuild_menu(self):
        self.menu.clear()
        for r in self.results:
            self.menu.addAction(r.name + (f"  ({r.plan})" if r.plan else "")).setEnabled(False)
            if r.stale:
                self.menu.addAction(f"    Couldn't refresh ({r.error}) - older data:").setEnabled(False)
            elif r.error:
                self.menu.addAction(f"    {r.error}").setEnabled(False)
            for w in r.windows:
                self.menu.addAction(
                    f"    {w.label}: {w.left_percent:.0f}% left  - {fmt_reset(w.resets_at)}").setEnabled(False)
            for m in r.metrics:
                self.menu.addAction(f"    {m.label}: {m.value}").setEnabled(False)
        if self.results:
            self.menu.addSeparator()
        self.menu.addAction("Show details", self.show_popup)
        self.menu.addAction("Refresh now", self.refresh)
        self.menu.addAction("Open config file", self._open_config)
        auto = self.menu.addAction("Start on login")
        auto.setCheckable(True)
        auto.setChecked(autostart_enabled())
        auto.toggled.connect(self._toggle_autostart)
        self.menu.addSeparator()
        self.menu.addAction("Quit", self.app.quit)

    def _open_config(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(ensure_config_file())))

    def _toggle_autostart(self, on: bool):
        try:
            set_autostart(on)
        except Exception as e:
            self.tray.showMessage("AI Usage Tray", f"Could not change start on login: {e}")

    # ------------------------------------------------------------------ popup
    def _on_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.popup.isVisible():
                self.popup.hide()
                return
            self.show_popup()

    def show_popup(self):
        self.popup.render(self.results, self.loading, self.cfg)
        geo = self.tray.geometry()  # valid on Windows / X11 xembed trays
        if geo.isValid() and not geo.isEmpty():
            self.popup.show_near(geo.center())
            return
        self.kwin_cursor.request(self._show_popup_at_cursor)

    def _show_popup_at_cursor(self, cursor):
        kde = kde_tray_location(cursor)
        if kde:
            self.popup.show_at(*kde)
        else:
            self.popup.show_near(QCursor.pos())

    # ------------------------------------------------------------------ data
    def refresh(self):
        if self.loading:
            return
        self.loading = True
        if self.popup.isVisible():
            self.popup.render(self.results, True)
        threading.Thread(target=lambda: self.fetched.emit(collect()), daemon=True).start()

    def _on_fetched(self, payload):
        latest, cfg = payload
        self.loading = False
        results = keep_last_good(self.results, latest)
        self.results = results
        try:
            for a in self.alerts.check(results, AlertSettings.from_config(cfg)):
                icon = QSystemTrayIcon.Critical if a.critical else QSystemTrayIcon.Information
                self.tray.showMessage(a.title, a.message, icon, 10_000)
        except Exception:
            traceback.print_exc()  # a broken alert must never stop the display updating
        worst = max((w.used_percent for r in results for w in r.windows), default=None)
        self.tray.setIcon(make_icon(worst))
        self.tray.setToolTip("\n".join(r.summary() for r in results))
        self.cfg = cfg
        if self.popup.isVisible():
            self.popup.render(self.results, False, cfg)
