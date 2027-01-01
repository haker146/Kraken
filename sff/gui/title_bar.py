# SteaMidra - Steam game setup and manifest tool (SFF)
# Copyright (c) 2025-2026 Midrag (https://github.com/Midrags)
#
# This file is part of SteaMidra.
#
# SteaMidra is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# SteaMidra is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with SteaMidra.  If not, see <https://www.gnu.org/licenses/>.

from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMenu, QWidget

TITLEBAR_H = 40
BUTTON_W = 46


def _find_kraken_logo() -> Path | None:
    candidates = []
    try:
        from sff.core.utils import root_folder
        root = root_folder()
        candidates = [
            root / "kraken.png",
            root / "sff" / "webui_react" / "kraken.png",
            root / "frontend" / "public" / "kraken.png",
            root / "frontend" / "src" / "assets" / "kraken.png",
            Path(__file__).resolve().parents[2] / "frontend" / "src" / "assets" / "kraken.png",
        ]
    except Exception:
        candidates = [Path("kraken.png")]
    for path in candidates:
        if path.exists():
            return path
    return None


class CaptionButton(QWidget):
    clicked = pyqtSignal()

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._hover = False
        self._down = False
        self._maximized = False
        self._active = True
        self._close = QColor("#ef4444")
        self._fg = QColor("#e2e8f0")
        self.setFixedSize(BUTTON_W, TITLEBAR_H)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_palette(self, fg: str, close_color: str):
        self._fg = QColor(fg)
        self._close = QColor(close_color)
        self.update()

    def set_maximized(self, maximized: bool):
        self._maximized = maximized
        self.update()

    def set_active(self, active: bool):
        self._active = active
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._down = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._down = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            was_down = self._down
            self._down = False
            self.update()
            if was_down and self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        kind = self._kind
        hover = self._hover
        close = kind == "close"

        if hover:
            fill = QColor(self._close) if close else QColor(255, 255, 255, 22)
            if self._down:
                fill = QColor(self._close).darker(118) if close else QColor(255, 255, 255, 34)
            painter.fillRect(self.rect(), fill)
        elif self._down:
            painter.fillRect(self.rect(), QColor(255, 255, 255, 18))

        if close and hover:
            ink = QColor("#ffffff")
        else:
            ink = QColor(self._fg)
            if not self._active:
                ink.setAlpha(120)

        pen = QPen(ink, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx = self.width() / 2
        cy = self.height() / 2
        if kind == "min":
            painter.drawLine(int(cx - 5), int(cy), int(cx + 5), int(cy))
        elif kind == "max":
            if self._maximized:
                painter.drawRoundedRect(QRectF(cx - 3.5, cy - 5.5, 8, 8), 1.4, 1.4)
                path = QPainterPath()
                path.addRoundedRect(QRectF(cx - 6.5, cy - 2.5, 8, 8), 1.4, 1.4)
                painter.setClipRect(QRectF(cx - 7, cy - 3, 6.2, 10))
                painter.drawPath(path)
            else:
                painter.drawRoundedRect(QRectF(cx - 5, cy - 5, 10, 10), 1.6, 1.6)
        else:
            painter.drawLine(int(cx - 4.5), int(cy - 4.5), int(cx + 4.5), int(cy + 4.5))
            painter.drawLine(int(cx + 4.5), int(cy - 4.5), int(cx - 4.5), int(cy + 4.5))


class TitleBarWidget(QWidget):
    def __init__(self, window, parent=None):
        super().__init__(parent)
        self._window = window
        self._maximized = False
        self._active = True
        self._colors = {
            "bg": "#0d1118",
            "fg": "#f1f5f9",
            "accent": "#38bdf8",
            "close": "#ef4444",
            "border": "#1e293b",
        }
        self.setFixedHeight(TITLEBAR_H)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._build_ui()
        self._apply_styles()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 0, 0)
        layout.setSpacing(0)

        self._logo_wrap = QWidget()
        self._logo_wrap.setFixedSize(26, 26)
        self._logo_wrap.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._logo_wrap.setStyleSheet(
            "background: rgba(139, 92, 246, 0.16);"
            "border: 1px solid rgba(167, 139, 250, 0.38);"
            "border-radius: 8px;"
        )
        wrap_lay = QHBoxLayout(self._logo_wrap)
        wrap_lay.setContentsMargins(3, 3, 3, 3)
        wrap_lay.setSpacing(0)
        self._logo = QLabel()
        self._logo.setScaledContents(True)
        self._logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        logo_path = _find_kraken_logo()
        if logo_path is not None:
            pix = QPixmap(str(logo_path))
            if not pix.isNull():
                self._logo.setPixmap(pix.scaled(
                    20, 20,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))
        wrap_lay.addWidget(self._logo)
        layout.addWidget(self._logo_wrap)
        layout.addSpacing(9)

        self._title = QLabel("Kraken")
        self._title.setObjectName("TitleBarLabel")
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._title)
        layout.addStretch()

        self._min_btn = CaptionButton("min", self)
        self._max_btn = CaptionButton("max", self)
        self._close_btn = CaptionButton("close", self)
        self._min_btn.clicked.connect(self._window.showMinimized)
        self._max_btn.clicked.connect(self._toggle_maximize)
        self._close_btn.clicked.connect(self._window.close)
        layout.addWidget(self._min_btn)
        layout.addWidget(self._max_btn)
        layout.addWidget(self._close_btn)

    def _apply_styles(self):
        c = self._colors
        fg = c["fg"] if self._active else "#7b8594"
        self._title.setStyleSheet(
            f"QLabel#TitleBarLabel {{"
            f"  color: {fg}; font-size: 13px; font-weight: 700;"
            f"  letter-spacing: 0.3px; background: transparent; padding: 0;"
            f"}}"
        )
        self._logo.setStyleSheet("background: transparent;")
        self._min_btn.set_palette(fg, c["close"])
        self._max_btn.set_palette(fg, c["close"])
        self._close_btn.set_palette(fg, c["close"])
        self.update()

    def set_colors(self, bg, fg, accent, close="#ef4444", border="#1e293b", close_color=None):
        self._colors = {
            "bg": bg, "fg": fg, "accent": accent,
            "close": close_color or close, "border": border,
        }
        self._apply_styles()

    def set_active(self, active: bool):
        self._active = bool(active)
        self._min_btn.set_active(self._active)
        self._max_btn.set_active(self._active)
        self._close_btn.set_active(self._active)
        self._apply_styles()

    def _toggle_maximize(self):
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def set_maximized(self, maximized):
        self._maximized = bool(maximized)
        self._max_btn.set_maximized(self._maximized)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(self._colors["bg"])
        painter.fillRect(self.rect(), bg)
        painter.fillRect(0, 0, self.width(), 1, QColor(255, 255, 255, 16 if self._active else 8))
        painter.fillRect(0, self.height() - 1, self.width(), 1, QColor(255, 255, 255, 20 if self._active else 10))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if isinstance(child, CaptionButton):
                super().mousePressEvent(event)
                return
            handle = self._window.windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_system_menu(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, CaptionButton):
                self._toggle_maximize()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def _show_system_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #0b1220; color: #e2e8f0; border: 1px solid rgba(56,189,248,0.18);"
            " padding: 6px; border-radius: 10px; }"
            "QMenu::item { padding: 6px 18px; border-radius: 6px; }"
            "QMenu::item:selected { background: rgba(56,189,248,0.16); color: #7dd3fc; }"
            "QMenu::separator { height: 1px; background: rgba(255,255,255,0.08); margin: 4px 8px; }"
        )
        restore_a = menu.addAction("Przywróć")
        min_a = menu.addAction("Minimalizuj")
        max_a = menu.addAction("Maksymalizuj")
        menu.addSeparator()
        close_a = menu.addAction("Zamknij")
        restore_a.triggered.connect(self._window.showNormal)
        min_a.triggered.connect(self._window.showMinimized)
        max_a.triggered.connect(self._window.showMaximized)
        close_a.triggered.connect(self._window.close)
        restore_a.setEnabled(self._window.isMaximized())
        max_a.setEnabled(not self._window.isMaximized())
        menu.exec(pos)
