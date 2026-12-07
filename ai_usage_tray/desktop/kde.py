"""KDE Plasma helpers: find the system tray and the real cursor position.

Linux tray clicks don't tell the app where they happened, and under Wayland the cursor
position Qt sees is often stale, so ask Plasma (tray location) and KWin (cursor).
"""
from __future__ import annotations

import json
import os

from PySide6.QtCore import QObject, QRect, QTimer
from PySide6.QtWidgets import QApplication

_KDE_SCRIPT = """
var r = null;
panels().forEach(function (p) {
  if (r) return;
  var t = p.widgets().filter(function (w) { return w.type == "org.kde.plasma.systemtray"; })[0];
  if (!t) return;
  r = {screen: p.screen, loc: p.location, align: p.alignment, offset: p.offset, len: p.length,
       h: p.height, mode: p.lengthMode, floating: p.floating, tray: t.geometry, screens: []};
  for (var i = 0; i < screenCount; i++) r.screens.push(screenGeometry(i));
});
print(JSON.stringify(r));
"""


def kde_tray_location(cursor: tuple[int, int] | None = None):
    """Ask Plasma where the system tray is. Returns (QScreen, QRect global, edge) or None.

    `cursor` is the real pointer position from KWin (compositor coordinates); when given,
    the returned rect is narrowed to it, so the popup lines up with the clicked icon.

    Linux tray clicks don't tell the app where they happened, and under Wayland the cursor
    position Qt sees can be stale (often on another monitor), so ask the panel itself.
    """
    if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return None
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusInterface

        iface = QDBusInterface("org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell",
                               QDBusConnection.sessionBus())
        reply = iface.call("evaluateScript", _KDE_SCRIPT)
        args = reply.arguments()
        if not args:
            return None
        info = json.loads(str(args[0]).strip() or "null")
        if not info:
            return None
        pscreens = info["screens"]
        idx = info["screen"]
        # map Plasma's screen index to a Qt screen by left-to-right / top-to-bottom order
        porder = sorted(range(len(pscreens)), key=lambda i: (pscreens[i]["x"], pscreens[i]["y"]))
        qscreens = sorted(QApplication.screens(), key=lambda s: (s.geometry().x(), s.geometry().y()))
        if len(qscreens) != len(pscreens):
            return None
        qs = qscreens[porder.index(idx)]
        ps = pscreens[idx]
        sw, sh = ps["width"], ps["height"]
        qg = qs.geometry()
        fx, fy = qg.width() / sw, qg.height() / sh  # in case Qt and Plasma disagree on scaling

        loc = info["loc"]
        horizontal = loc in ("top", "bottom")
        span = sw if horizontal else sh
        length = span if info.get("mode") == "fill" else min(info["len"], span)
        align, off = info.get("align"), info.get("offset", 0)
        if align == "center":
            start = (span - length) / 2 + off
        elif align == "right":
            start = span - length - off
        else:
            start = off
        thick = info["h"] + (8 if info.get("floating") else 0)
        t = info["tray"]
        # cursor relative to the tray's screen, if it is on that screen
        rel = None
        if cursor:
            cx, cy = cursor[0] - ps["x"], cursor[1] - ps["y"]
            if 0 <= cx < sw and 0 <= cy < sh:
                rel = (cx, cy)
        if horizontal:
            tx, tw = start + t["x"], t["width"]
            if rel:
                tx, tw = rel[0], 1
            ty = sh - thick if loc == "bottom" else 0
            rect = (tx, ty, tw, thick)
        else:
            ty, th = start + t["y"], t["height"]
            if rel:
                ty, th = rel[1], 1
            tx = sw - thick if loc == "right" else 0
            rect = (tx, ty, thick, th)
        x, y, w, h = rect
        g = QRect(qg.x() + int(x * fx), qg.y() + int(y * fy), max(1, int(w * fx)), max(1, int(h * fy)))
        return qs, g, loc
    except Exception:
        return None


class KWinCursor(QObject):
    """Gets the real pointer position on KDE (Wayland or X11) via a one-shot KWin script.

    Qt can't see the cursor while it is over the Plasma panel under Wayland, so KWin runs
    a tiny script that calls back into this object over D-Bus with workspace.cursorPos.
    """

    PLUGIN = f"aiusagetray-cursor-{os.getpid()}"

    def __init__(self):
        super().__init__()
        self._pending = None
        self._ok = False
        self._script_path = None
        if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
            return
        try:
            from PySide6.QtCore import ClassInfo, Slot
            from PySide6.QtDBus import QDBusConnection, QDBusInterface

            outer = self

            @ClassInfo({"D-Bus Interface": "local.AiUsageTray"})
            class Receiver(QObject):
                @Slot(int, int)
                def cursor(self, x, y):
                    outer._deliver((x, y))

            self._bus = QDBusConnection.sessionBus()
            self._recv = Receiver()
            if not self._bus.registerObject("/aiusagetray", self._recv, QDBusConnection.ExportAllSlots):
                return
            import tempfile

            fd, self._script_path = tempfile.mkstemp(prefix="aiusagetray-", suffix=".js")
            with os.fdopen(fd, "w") as f:
                f.write(f'callDBus("{self._bus.baseService()}", "/aiusagetray", "local.AiUsageTray", '
                        '"cursor", workspace.cursorPos.x, workspace.cursorPos.y);')
            self._kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
            self._ok = self._kwin.isValid()
        except Exception:
            self._ok = False

    def request(self, callback, timeout_ms: int = 400):
        """Call callback((x, y)) with the cursor position, or callback(None) on failure."""
        if not self._ok:
            callback(None)
            return
        self._pending = callback
        self._seq = getattr(self, "_seq", 0) + 1
        seq = self._seq
        try:
            self._kwin.call("unloadScript", self.PLUGIN)
            self._kwin.call("loadScript", self._script_path, self.PLUGIN)
            self._kwin.call("start")
        except Exception:
            self._deliver(None)
            return
        QTimer.singleShot(timeout_ms, lambda: seq == self._seq and self._deliver(None))

    def _deliver(self, pos):
        cb, self._pending = self._pending, None
        if cb:
            cb(pos)
            if self._ok:
                self._kwin.call("unloadScript", self.PLUGIN)

    def cleanup(self):
        if self._script_path and os.path.exists(self._script_path):
            os.unlink(self._script_path)

