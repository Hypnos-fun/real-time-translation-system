"""Floating subtitle overlay widget."""

import html
import logging
from typing import Optional

from PySide6.QtCore import Qt, QPoint, QTimer, QRect
from PySide6.QtGui import QColor, QPainter, QMouseEvent, QBrush, QPen, QLinearGradient, QEnterEvent
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QGraphicsDropShadowEffect

from config import (
    UI_SUBTITLE_BG_OPACITY,
    UI_SUBTITLE_FONT_SIZE,
    UI_SUBTITLE_HEIGHT,
    UI_SUBTITLE_MAX_FONT_SIZE,
    UI_SUBTITLE_MIN_FONT_SIZE,
    UI_SUBTITLE_WIDTH,
)
from ui.styles import get_subtitle_style

logger = logging.getLogger(__name__)


class SubtitleOverlay(QWidget):
    """Always-on-top subtitle overlay with drag/resize interactions."""

    EDGE_SIZE = 14
    SUBTITLE_LINE_SOFT_LIMIT = 18

    def __init__(self, parent=None):
        super().__init__(parent)

        self._font_size = UI_SUBTITLE_FONT_SIZE
        self._bg_opacity = UI_SUBTITLE_BG_OPACITY
        self._current_subtitle = ""
        self._current_original = ""

        self._drag_pos: Optional[QPoint] = None
        self._is_dragging = False
        self._resize_direction: Optional[str] = None
        self._resize_start_pos = QPoint()
        self._resize_start_font_size = 0
        self._resize_start_geometry = QRect()

        self._is_hovered = False
        self._bg_opacity_current = 0
        self._bg_fade_timer = QTimer(self)
        self._bg_fade_timer.setInterval(16)
        self._bg_fade_timer.timeout.connect(self._animate_bg_opacity)

        self._setup_window()
        self._setup_ui()
        self._setup_animations()
        self._position_on_screen()

    def _setup_window(self):
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumWidth(300)
        self.setMinimumHeight(50)
        self.resize(UI_SUBTITLE_WIDTH, UI_SUBTITLE_HEIGHT)
        self.setMouseTracking(True)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(0)

        self._subtitle_label = QLabel("")
        self._subtitle_label.setObjectName("subtitleText")
        self._subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle_label.setWordWrap(True)
        self._subtitle_label.setMouseTracking(True)

        subtitle_shadow = QGraphicsDropShadowEffect(self._subtitle_label)
        subtitle_shadow.setColor(QColor(0, 0, 0, 165))
        subtitle_shadow.setBlurRadius(6)
        subtitle_shadow.setOffset(0, 1)
        self._subtitle_label.setGraphicsEffect(subtitle_shadow)

        self._original_label = QLabel("")
        self._original_label.setObjectName("originalText")
        self._original_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._original_label.setWordWrap(True)
        self._original_label.setMouseTracking(True)

        original_shadow = QGraphicsDropShadowEffect(self._original_label)
        original_shadow.setColor(QColor(0, 0, 0, 145))
        original_shadow.setBlurRadius(5)
        original_shadow.setOffset(0, 1)
        self._original_label.setGraphicsEffect(original_shadow)

        layout.addWidget(self._subtitle_label)
        layout.addWidget(self._original_label)

        self._apply_styles()

    def _setup_animations(self):
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_hide_timeout)

    def _apply_styles(self):
        self.setStyleSheet(get_subtitle_style(self._font_size, self._bg_opacity))

    def _position_on_screen(self):
        from PySide6.QtWidgets import QApplication

        screen = QApplication.primaryScreen()
        if screen:
            geometry = screen.availableGeometry()
            x = (geometry.width() - self.width()) // 2 + geometry.x()
            y = geometry.height() - self.height() - 80 + geometry.y()
            self.move(x, y)

    def _get_edge(self, pos) -> Optional[str]:
        x, y = pos.x(), pos.y()
        w, h = self.width(), self.height()
        e = self.EDGE_SIZE

        if y <= e:
            return "top"
        if y >= h - e:
            return "bottom"
        if x <= e:
            return "left"
        if x >= w - e:
            return "right"
        return None

    def _update_cursor(self, pos):
        edge = self._get_edge(pos)
        if edge in ("top", "bottom"):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif edge in ("left", "right"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _animate_bg_opacity(self):
        target = self._bg_opacity if self._is_hovered else 0
        step = 10

        if self._bg_opacity_current < target:
            self._bg_opacity_current = min(target, self._bg_opacity_current + step)
        elif self._bg_opacity_current > target:
            self._bg_opacity_current = max(target, self._bg_opacity_current - step)
        else:
            self._bg_fade_timer.stop()

        self.update()

    def paintEvent(self, event):
        if self._bg_opacity_current <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        alpha = self._bg_opacity_current

        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0.0, QColor(16, 20, 28, alpha))
        gradient.setColorAt(0.5, QColor(20, 26, 36, alpha))
        gradient.setColorAt(1.0, QColor(22, 29, 40, alpha))
        painter.setBrush(QBrush(gradient))

        border_alpha = min(alpha, 42)
        painter.setPen(QPen(QColor(79, 140, 255, border_alpha), 1.2))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)

        if alpha > 30:
            highlight = QLinearGradient(0, 0, self.width(), 0)
            highlight.setColorAt(0.0, QColor(255, 255, 255, 0))
            highlight.setColorAt(0.3, QColor(79, 140, 255, min(alpha // 5, 18)))
            highlight.setColorAt(0.7, QColor(79, 140, 255, min(alpha // 5, 18)))
            highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(QPen(QBrush(highlight), 1))
        painter.drawLine(20, 2, self.width() - 20, 2)

        painter.end()

    @staticmethod
    def _contains_cjk(text: str) -> bool:
        return any("\u4e00" <= char <= "\u9fff" for char in text)

    @classmethod
    def _format_subtitle_html(cls, text: str) -> str:
        if not text:
            return ""
        if "\n" in text:
            return html.escape(text).replace("\n", "<br>")

        compact_text = "".join(text.split())
        if not compact_text or not cls._contains_cjk(compact_text):
            return html.escape(text)
        if len(compact_text) <= cls.SUBTITLE_LINE_SOFT_LIMIT + 2:
            return html.escape(compact_text)

        midpoint = len(compact_text) // 2
        break_candidates = [
            idx + 1
            for idx, char in enumerate(compact_text[:-1])
            if char in "，。！？；：、"
        ]
        split_at = None
        if break_candidates:
            split_at = min(break_candidates, key=lambda pos: abs(pos - midpoint))

        min_split = max(6, cls.SUBTITLE_LINE_SOFT_LIMIT // 2)
        max_split = len(compact_text) - min_split
        if split_at is None or split_at < min_split or split_at > max_split:
            split_at = min(cls.SUBTITLE_LINE_SOFT_LIMIT, len(compact_text) - 1)

        first_line = compact_text[:split_at].rstrip()
        second_line = compact_text[split_at:].lstrip()
        if not second_line:
            return html.escape(first_line)
        return f"{html.escape(first_line)}<br>{html.escape(second_line)}"

    def update_subtitle(self, chinese_text: str, is_partial: bool = False):
        self._current_subtitle = chinese_text
        color = "rgba(224, 232, 245, 0.76)" if is_partial else "#EEF2F8"
        self._subtitle_label.setText(
            f'<span style="color:{color};">{self._format_subtitle_html(chinese_text)}</span>'
        )

        if not self.isVisible():
            self.show()

        self._hide_timer.start(15000)

    def update_original(self, english_text: str, is_partial: bool = False):
        self._current_original = english_text
        color = "rgba(168, 178, 194, 0.66)" if is_partial else "rgba(184, 194, 208, 0.84)"
        self._original_label.setText(
            f'<span style="color:{color};">{html.escape(english_text)}</span>'
        )

    def _on_hide_timeout(self):
        self._subtitle_label.setText("")
        self._original_label.setText("")

    def set_font_size(self, size: int):
        self._font_size = max(UI_SUBTITLE_MIN_FONT_SIZE, min(UI_SUBTITLE_MAX_FONT_SIZE, size))
        self._apply_styles()

    def set_bg_opacity(self, opacity: int):
        self._bg_opacity = opacity

    def retranslate_ui(self):
        pass

    def enterEvent(self, event: QEnterEvent):
        self._is_hovered = True
        self._bg_fade_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self._is_dragging and self._resize_direction is None:
            self._is_hovered = False
            self._bg_fade_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        edge = self._get_edge(event.position())

        if edge:
            self._resize_direction = edge
            self._is_dragging = False
            self._resize_start_pos = event.globalPosition().toPoint()
            self._resize_start_font_size = self._font_size
            self._resize_start_geometry = self.geometry()
        else:
            self._is_dragging = True
            self._resize_direction = None
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._resize_direction:
            global_pos = event.globalPosition().toPoint()
            delta = global_pos - self._resize_start_pos
            geo = self._resize_start_geometry

            if self._resize_direction in ("top", "bottom"):
                delta_font = -delta.y() // 6
                new_size = self._resize_start_font_size + delta_font
                new_size = max(UI_SUBTITLE_MIN_FONT_SIZE, min(UI_SUBTITLE_MAX_FONT_SIZE, new_size))
                if new_size != self._font_size:
                    self.set_font_size(new_size)

            elif self._resize_direction == "left":
                new_x = geo.x() + delta.x()
                new_width = geo.width() - delta.x()
                if new_width >= self.minimumWidth():
                    self.setGeometry(new_x, geo.y(), new_width, geo.height())

            elif self._resize_direction == "right":
                new_width = geo.width() + delta.x()
                if new_width >= self.minimumWidth():
                    self.setGeometry(geo.x(), geo.y(), new_width, geo.height())

            event.accept()

        elif self._is_dragging and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

        else:
            self._update_cursor(event.position())
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        was_interacting = self._is_dragging or self._resize_direction is not None

        self._is_dragging = False
        self._resize_direction = None
        self._drag_pos = None

        self._update_cursor(event.position())

        if was_interacting and not self.rect().contains(event.position().toPoint()):
            self._is_hovered = False
            self._bg_fade_timer.start()

        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        self.hide()
        event.accept()
