"""Command-line entry point."""
from __future__ import annotations

import argparse
import os
import signal
import sys
from datetime import datetime

from . import APP_ID, __version__


def _print_usage() -> None:
    from .config import load_config
    from .providers import active_providers, safe_fetch
    from .util import fmt_reset

    providers = active_providers(load_config())
    if not providers:
        print("No providers set up (log in with `claude` / `codex login`, or add an API key).")
    for p in providers:
        r = safe_fetch(p)
        print(f"{r.name}" + (f" ({r.plan})" if r.plan else ""))
        if r.error:
            print(f"  ! {r.error}")
        for w in r.windows:
            line = f"  {w.label:<22} {w.left_percent:5.1f}% left   {fmt_reset(w.resets_at)}"
            if w.detail:
                line += f"   ({w.detail})"
            out_at = w.runs_out_at()
            if out_at:
                line += f" - runs out ~{datetime.fromtimestamp(out_at):%a %H:%M} at this pace"
            print(line)
        for m in r.metrics:
            print(f"  {m.label:<22} {m.value}" + (f"   ({m.detail})" if m.detail else ""))


def _list_providers() -> None:
    from .config import load_config
    from .providers import active_providers, discover

    active = {p.id for p in active_providers(load_config())}
    for pid, cls in discover().items():
        print(f"  {pid:<12} {cls.name:<20} {'shown' if pid in active else 'not set up / disabled'}")


def main():
    parser = argparse.ArgumentParser(
        prog=APP_ID, description="Tray icon showing AI subscription limits and API credit.")
    parser.add_argument("--print", action="store_true", help="print current usage to the terminal and exit")
    parser.add_argument("--providers", action="store_true", help="list available providers and exit")
    parser.add_argument("--config", action="store_true", help="print the config file path (creating it) and exit")
    parser.add_argument("--autostart", choices=["on", "off"], help="enable/disable starting on login, then exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()

    if args.print:
        return _print_usage()
    if args.providers:
        return _list_providers()
    if args.config:
        from .config import ensure_config_file

        return print(ensure_config_file())
    if args.autostart:
        from .desktop.autostart import set_autostart

        set_autostart(args.autostart == "on")
        return print(f"Start on login: {args.autostart}")

    # On Linux Wayland, Qt can't place a window next to the tray; prefer XWayland if present.
    # Must be set before Qt is imported.
    if sys.platform.startswith("linux") and "QT_QPA_PLATFORM" not in os.environ:
        if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
            os.environ["QT_QPA_PLATFORM"] = "xcb;wayland"

    from PySide6.QtCore import QTimer
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from .ui.tray import Controller

    app = QApplication(sys.argv[:1])
    app.setApplicationName("AI Usage Tray")
    app.setQuitOnLastWindowClosed(False)

    # only one tray icon per user session
    probe = QLocalSocket()
    probe.connectToServer(APP_ID)
    if probe.waitForConnected(300):
        print("AI Usage Tray is already running.", file=sys.stderr)
        return
    QLocalServer.removeServer(APP_ID)  # stale socket from a crash
    instance_lock = QLocalServer()
    instance_lock.listen(APP_ID)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("No system tray available on this desktop "
              "(on GNOME, install the AppIndicator extension).", file=sys.stderr)
        sys.exit(1)
    _ctl = Controller(app)  # noqa: F841 - keep a reference
    # Make Ctrl+C / SIGTERM quit cleanly: Qt's event loop doesn't let Python see signals
    # unless some Python code runs, so wake the interpreter twice a second.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    wake = QTimer()
    wake.timeout.connect(lambda: None)
    wake.start(500)
    sys.exit(app.exec())
