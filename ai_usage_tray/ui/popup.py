"""The popup card shown when the tray icon is clicked.

Each provider is a one-line summary that expands to full detail when clicked, so the
popup stays small with many providers. Beyond a height cap, the list scrolls.
"""
from __future__ import annotations

import json
from datetime import datetime

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..config import state_dir
from ..models import ProviderUsage, Window
from ..summary import by_urgency, headline
from ..util import fmt_reset
from .icon import AMBER, RED, color_for

MAX_HEIGHT_FRACTION = 0.7  # of the screen, before the list scrolls


class UsageBar(QWidget):
    """Rounded progress bar for a limit, coloured by how much is used."""

    def __init__(self, used: float, height: int = 8, width: int | None = None):
        super().__init__()
        self.used = min(max(used, 0.0), 100.0) / 100
        self.setFixedHeight(height)
        if width:
            self.setFixedWidth(width)
        else:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        radius = self.height() / 2
        track = QPainterPath()
        track.addRoundedRect(r, radius, radius)
        p.fillPath(track, self.palette().midlight())
        if self.used > 0:
            p.setClipPath(track)
            p.fillRect(QRectF(r.x(), r.y(), r.width() * self.used, r.height()), color_for(self.used * 100))
        p.end()


class RowHeader(QFrame):
    """Clickable provider header."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("rowhead")
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


def pace_warning(w: Window) -> str:
    """If the current rate would exhaust the limit before it resets, say when."""
    out_at = w.runs_out_at()
    if out_at is None:
        return ""
    return f"⚠ At this pace you'll run out ~{datetime.fromtimestamp(out_at):%a %H:%M}"


class ExpandedState:
    """Which providers the user has expanded; remembered between sessions."""

    def __init__(self):
        self.path = state_dir() / "ui.json"
        try:
            self.state: dict[str, bool] = json.loads(self.path.read_text()).get("expanded", {})
        except (OSError, ValueError, AttributeError):
            self.state = {}

    def get(self, pid: str, default: bool) -> bool:
        return self.state.get(pid, default)

    def set(self, pid: str, value: bool) -> None:
        self.state[pid] = value
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"expanded": self.state}))
        except OSError:
            pass


class UsagePopup(QWidget):
    refresh_requested = Signal()
    WIDTH = 350
    MARGIN = 14

    def __init__(self):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.expanded = ExpandedState()
        self._last = ([], False, {})
        self._placement = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame()
        self.card.setObjectName("card")
        outer.addWidget(self.card)
        card = QVBoxLayout(self.card)
        card.setContentsMargins(1, 6, 1, 10)
        card.setSpacing(4)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().setAutoFillBackground(False)
        card.addWidget(self.scroll)

        self.foot = QHBoxLayout()
        self.foot.setContentsMargins(self.MARGIN, 0, self.MARGIN, 0)
        self.stamp = self._label("", "sub")
        self.foot.addWidget(self.stamp)
        self.foot.addStretch()
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        self.foot.addWidget(self.refresh_btn)
        card.addLayout(self.foot)

        self.setStyleSheet(f"""
            #card {{ background: palette(window); border: 1px solid palette(mid); border-radius: 10px; }}
            #content {{ background: transparent; }}
            #rowhead {{ border-radius: 6px; }}
            #rowhead:hover {{ background: palette(midlight); }}
            QLabel#provider {{ font-size: 14px; font-weight: 600; }}
            QLabel#chevron {{ color: palette(placeholder-text); }}
            QLabel#plan {{ color: palette(placeholder-text); }}
            QLabel#headline {{ color: palette(text); }}
            QLabel#sub {{ color: palette(placeholder-text); font-size: 11px; }}
            QLabel#err {{ color: {RED}; }}
            QLabel#stale, QLabel#attn {{ color: {AMBER}; }}
            QLabel#stale {{ font-size: 11px; }}
        """)

    # ------------------------------------------------------------------ helpers
    def _label(self, text: str, name: str = "", wrap: bool = False) -> QLabel:
        lbl = QLabel(text)
        if name:
            lbl.setObjectName(name)
        lbl.setWordWrap(wrap)
        return lbl

    @property
    def _text_width(self) -> int:
        return self.WIDTH - 2 - 2 * self.MARGIN

    def _wrapped(self, lay: QVBoxLayout, text: str, name: str):
        """Word-wrapped label. Qt sizes these before the stylesheet font applies, so set
        the height explicitly once the label is in the popup and styled."""
        lbl = self._label(text, name, wrap=True)
        lay.addWidget(lbl)
        lbl.ensurePolished()
        lbl.setMinimumHeight(lbl.heightForWidth(self._text_width))

    def _row(self, lay: QVBoxLayout, left: str, right: str):
        row = QHBoxLayout()
        row.addWidget(QLabel(left))
        row.addStretch()
        row.addWidget(QLabel(right))
        lay.addLayout(row)

    # ------------------------------------------------------------------ provider blocks
    def _header(self, r: ProviderUsage, expanded: bool, collapsible: bool) -> QWidget:
        head = RowHeader() if collapsible else QFrame()
        lay = QHBoxLayout(head)
        lay.setContentsMargins(self.MARGIN - 6, 5, self.MARGIN - 6, 5)
        lay.setSpacing(6)
        if collapsible:
            chevron = self._label("▾" if expanded else "▸", "chevron")
            chevron.setFixedWidth(10)
            lay.addWidget(chevron)
        name = self._label(r.name, "provider")
        lay.addWidget(name)
        lay.addStretch()
        if expanded:
            if r.plan:
                lay.addWidget(self._label(r.plan, "plan"))
            return head

        h = headline(r)
        if h.bars:
            stack = QVBoxLayout()
            stack.setSpacing(3 if len(h.bars) > 1 else 0)
            for used in h.bars:  # one thin bar per limit, stacked
                stack.addWidget(UsageBar(used, height=6 if len(h.bars) == 1 else 4, width=48))
            lay.addLayout(stack)
        text = self._label("", "err" if r.error and not r.has_data else "headline")
        room = self._text_width - 24 - name.sizeHint().width() - (54 if h.bars else 0)
        room -= 16 if h.attention else 0
        text.setText(text.fontMetrics().elidedText(h.text, Qt.ElideRight, max(60, room)))
        text.setToolTip(h.text)
        lay.addWidget(text)
        if h.attention and not (r.error and not r.has_data):
            lay.addWidget(self._label("⚠", "attn"))
        return head

    def _details(self, r: ProviderUsage) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(self.MARGIN, 0, self.MARGIN, 6)
        lay.setSpacing(5)
        if r.error and not r.has_data:
            self._wrapped(lay, r.error, "err")
            return box
        if r.stale:
            since = datetime.fromtimestamp(r.fetched_at).strftime("%H:%M")
            self._wrapped(lay, f"⚠ Couldn't refresh ({r.error}) - showing data from {since}", "stale")
        for w in r.windows:
            self._row(lay, w.label, f"<b>{w.left_percent:.0f}% left</b>  ({w.used_percent:.0f}% used)")
            lay.addWidget(UsageBar(w.used_percent))
            sub = " · ".join(t for t in (w.detail, fmt_reset(w.resets_at)) if t)
            if sub:
                self._wrapped(lay, sub, "sub")
            warning = pace_warning(w)
            if warning:
                self._wrapped(lay, warning, "stale")
        for m in r.metrics:
            value = f"<b style='color:{RED}'>{m.value}</b>" if m.warn else f"<b>{m.value}</b>"
            self._row(lay, m.label, value)
            if m.detail:
                self._wrapped(lay, m.detail, "sub")
        return box

    def _toggle(self, pid: str, now_expanded: bool):
        self.expanded.set(pid, not now_expanded)
        self.render(*self._last)
        if self._placement and self.isVisible():
            self.show_at(*self._placement)

    # ------------------------------------------------------------------ render
    def render(self, results: list[ProviderUsage], loading: bool, cfg: dict | None = None):
        cfg = cfg if cfg is not None else self._last[2]
        self._last = (results, loading, cfg)
        if cfg.get("ui", {}).get("sort") == "urgency":
            results = by_urgency(results)
        pcfg = cfg.get("providers", {})

        content = QWidget()
        content.setObjectName("content")
        content.setFixedWidth(self.WIDTH - 2)
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(2)
        single = len(results) == 1
        for i, r in enumerate(results):
            if i:
                line = QFrame()
                line.setFrameShape(QFrame.HLine)
                line.setStyleSheet("color: palette(mid); margin: 0 8px;")
                body.addWidget(line)
            collapsible = bool(r.provider_id) and not single
            default = bool(pcfg.get(r.provider_id, {}).get("expanded", False))
            expanded = not collapsible or self.expanded.get(r.provider_id, default)
            head = self._header(r, expanded, collapsible)
            if collapsible:
                head.clicked.connect(lambda pid=r.provider_id, e=expanded: self._toggle(pid, e))
            body.addWidget(head)
            if expanded:
                body.addWidget(self._details(r))
        body.addStretch()

        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        self.scroll.setWidget(content)

        # size: content height up to a cap, then scroll (widening for the scrollbar)
        content.adjustSize()
        want = content.sizeHint().height()
        screen = self.screen() or QApplication.primaryScreen()
        cap = int(screen.availableGeometry().height() * MAX_HEIGHT_FRACTION) - 60
        scrolling = want > cap
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if scrolling else Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(min(want, cap))
        extra = self.scroll.verticalScrollBar().sizeHint().width() if scrolling else 0
        self.setFixedWidth(self.WIDTH + extra)

        if loading:
            self.stamp.setText("Loading...")
        elif results:
            self.stamp.setText("Updated " + datetime.fromtimestamp(min(r.fetched_at for r in results))
                               .strftime("%H:%M:%S"))
        else:
            self.stamp.setText("No data")
        self.refresh_btn.setEnabled(not loading)
        self._fit()

    def _fit(self):
        """Resize to the new content now; Qt otherwise applies layout changes a step late."""
        self.card.layout().invalidate()
        self.card.layout().activate()
        self.layout().activate()
        self.resize(self.sizeHint())

    # ------------------------------------------------------------------ placement
    def show_near(self, anchor: QPoint):
        """Generic placement next to a point (Windows tray geometry / cursor fallback)."""
        screen = QApplication.screenAt(anchor) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        # open upward if the click was in the bottom half (bottom panel), else downward
        edge = "bottom" if anchor.y() > geo.center().y() else "top"
        self.show_at(screen, QRect(anchor, QSize(1, 1)), edge, 12)

    def show_at(self, screen, tray: QRect, edge: str, gap: int = 8):
        """Place the popup beside `tray` (global coords), on the side away from screen `edge`."""
        self._placement = (screen, tray, edge, gap)
        self._fit()
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        if edge in ("bottom", "top"):
            x = tray.center().x() - w // 2
            y = tray.top() - h - gap if edge == "bottom" else tray.bottom() + gap
        else:
            y = tray.center().y() - h // 2
            x = tray.right() + gap if edge == "left" else tray.left() - w - gap
        x = min(max(x, geo.left() + 8), geo.right() - w - 8)
        y = min(max(y, geo.top() + 8), geo.bottom() - h - 8)
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
