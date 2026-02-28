"""
浮动字幕覆盖窗口
- 默认背景全透明，只显示文字（带阴影保证可读性）
- 鼠标悬停时显示半透明毛玻璃背景
- 中间区域拖动移动
- 上下边缘拖动调整字体大小
- 左右边缘拖动调整窗口宽度
"""

import logging
from typing import Optional

from PySide6.QtCore import Qt, QPoint, QTimer, QPropertyAnimation, QEasingCurve, QRect
from PySide6.QtGui import (
    QColor, QPainter, QFont, QMouseEvent, QBrush, QPen,
    QLinearGradient, QCursor, QEnterEvent,
)
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QGraphicsOpacityEffect, QGraphicsDropShadowEffect

from config import (
    UI_SUBTITLE_FONT_SIZE,
    UI_SUBTITLE_FONT_FAMILY,
    UI_SUBTITLE_BG_OPACITY,
    UI_SUBTITLE_TEXT_COLOR,
    UI_SUBTITLE_WIDTH,
    UI_SUBTITLE_HEIGHT,
    UI_SUBTITLE_MARGIN,
    UI_SUBTITLE_MIN_FONT_SIZE,
    UI_SUBTITLE_MAX_FONT_SIZE,
)
from ui.styles import get_subtitle_style, COLORS

logger = logging.getLogger(__name__)


class SubtitleOverlay(QWidget):
    """
    浮动字幕覆盖窗口。

    功能：
    - 始终置顶、无边框
    - 默认背景全透明（只有文字+阴影），悬停时显示毛玻璃背景
    - 鼠标在中间区域 → 拖动移动（光标: ✋）
    - 鼠标在上/下边缘 → 上下拖动调整字体大小（光标: ↕）
    - 鼠标在左/右边缘 → 左右拖动调整窗口宽度（光标: ↔）
    - 双击隐藏
    """

    EDGE_SIZE = 14  # 边缘检测像素范围

    def __init__(self, parent=None):
        super().__init__(parent)

        self._font_size = UI_SUBTITLE_FONT_SIZE
        self._bg_opacity = UI_SUBTITLE_BG_OPACITY
        self._current_subtitle = ""
        self._current_original = ""

        # 交互状态
        self._drag_pos: Optional[QPoint] = None
        self._is_dragging = False
        self._resize_direction = None  # None, 'vertical', 'horizontal', 'top', 'bottom', 'left', 'right'
        self._resize_start_pos = QPoint()
        self._resize_start_font_size = 0
        self._resize_start_geometry = QRect()

        # 背景显示状态
        self._is_hovered = False
        self._bg_opacity_current = 0  # 0 = 全透明, 255 = 完全显示
        self._bg_fade_timer = QTimer(self)
        self._bg_fade_timer.setInterval(16)  # ~60fps
        self._bg_fade_timer.timeout.connect(self._animate_bg_opacity)

        self._setup_window()
        self._setup_ui()
        self._setup_animations()
        self._position_on_screen()

    def _setup_window(self):
        """配置窗口属性"""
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
        """创建字幕标签（带文字阴影）"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(0)

        # 中文字幕（主要）
        self._subtitle_label = QLabel("")
        self._subtitle_label.setObjectName("subtitleText")
        self._subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle_label.setWordWrap(True)
        self._subtitle_label.setMouseTracking(True)

        # 文字阴影 — 保证在透明背景时可读
        shadow = QGraphicsDropShadowEffect(self._subtitle_label)
        shadow.setColor(QColor(0, 0, 0, 200))
        shadow.setBlurRadius(8)
        shadow.setOffset(1, 1)
        self._subtitle_label.setGraphicsEffect(shadow)

        # 英文原文（次要）
        self._original_label = QLabel("")
        self._original_label.setObjectName("originalText")
        self._original_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._original_label.setWordWrap(True)
        self._original_label.setMouseTracking(True)

        # 英文也加阴影
        shadow2 = QGraphicsDropShadowEffect(self._original_label)
        shadow2.setColor(QColor(0, 0, 0, 180))
        shadow2.setBlurRadius(6)
        shadow2.setOffset(1, 1)
        self._original_label.setGraphicsEffect(shadow2)

        layout.addWidget(self._subtitle_label)
        layout.addWidget(self._original_label)

        self._apply_styles()

    def _setup_animations(self):
        """设置淡入淡出动画"""
        # 自动隐藏计时器
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_hide_timeout)

    def _apply_styles(self):
        """根据当前字体大小应用样式"""
        self.setStyleSheet(get_subtitle_style(self._font_size, self._bg_opacity))

    def _position_on_screen(self):
        """将字幕放置在屏幕底部居中"""
        from PySide6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            geometry = screen.availableGeometry()
            x = (geometry.width() - self.width()) // 2 + geometry.x()
            y = geometry.height() - self.height() - 80 + geometry.y()
            self.move(x, y)

    # ─── 边缘检测 ────────────────────────────────────────────

    def _get_edge(self, pos) -> Optional[str]:
        """检测鼠标在哪个边缘，返回 'top'/'bottom'/'left'/'right' 或 None"""
        x, y = pos.x(), pos.y()
        w, h = self.width(), self.height()
        e = self.EDGE_SIZE

        on_top = y <= e
        on_bottom = y >= h - e
        on_left = x <= e
        on_right = x >= w - e

        if on_top:
            return 'top'
        elif on_bottom:
            return 'bottom'
        elif on_left:
            return 'left'
        elif on_right:
            return 'right'
        return None

    def _update_cursor(self, pos):
        """根据鼠标位置更新光标形状"""
        edge = self._get_edge(pos)
        if edge in ('top', 'bottom'):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif edge in ('left', 'right'):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    # ─── 背景透明动画 ────────────────────────────────────────

    def _animate_bg_opacity(self):
        """逐步改变背景透明度"""
        target = self._bg_opacity if self._is_hovered else 0
        step = 15  # 每帧变化量

        if self._bg_opacity_current < target:
            self._bg_opacity_current = min(target, self._bg_opacity_current + step)
        elif self._bg_opacity_current > target:
            self._bg_opacity_current = max(target, self._bg_opacity_current - step)
        else:
            self._bg_fade_timer.stop()

        self.update()  # 触发重绘

    # ─── 绘制 ────────────────────────────────────────────────

    def paintEvent(self, event):
        """绘制背景 — 透明度根据悬停状态变化"""
        if self._bg_opacity_current <= 0:
            return  # 完全透明时不绘制

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        alpha = self._bg_opacity_current

        # 背景渐变
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0.0, QColor(11, 13, 23, alpha))
        gradient.setColorAt(0.5, QColor(17, 20, 37, alpha))
        gradient.setColorAt(1.0, QColor(22, 27, 52, alpha))
        painter.setBrush(QBrush(gradient))

        # 边框
        border_alpha = min(alpha, 60)
        painter.setPen(QPen(QColor(124, 92, 252, border_alpha), 1.5))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)

        # 顶部高光线
        if alpha > 30:
            highlight = QLinearGradient(0, 0, self.width(), 0)
            highlight.setColorAt(0.0, QColor(255, 255, 255, 0))
            highlight.setColorAt(0.3, QColor(124, 92, 252, min(alpha // 4, 30)))
            highlight.setColorAt(0.7, QColor(124, 92, 252, min(alpha // 4, 30)))
            highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(QPen(QBrush(highlight), 1))
            painter.drawLine(20, 2, self.width() - 20, 2)

        painter.end()

    # ─── 公共接口 ─────────────────────────────────────────────

    def update_subtitle(self, chinese_text: str):
        """更新中文字幕"""
        self._current_subtitle = chinese_text
        self._subtitle_label.setText(chinese_text)

        if not self.isVisible():
            self.show()

        self._hide_timer.start(15000)

    def update_original(self, english_text: str):
        """更新英文原文"""
        self._current_original = english_text
        self._original_label.setText(english_text)

    def _on_hide_timeout(self):
        """超时后淡出隐藏"""
        self._subtitle_label.setText("")
        self._original_label.setText("")

    def set_font_size(self, size: int):
        """更新字幕字体大小"""
        self._font_size = max(UI_SUBTITLE_MIN_FONT_SIZE, min(UI_SUBTITLE_MAX_FONT_SIZE, size))
        self._apply_styles()

    def set_bg_opacity(self, opacity: int):
        """更新最大背景透明度"""
        self._bg_opacity = opacity

    def retranslate_ui(self):
        """动态更新翻译（目前悬浮窗没有固定文本，这只做预留）"""
        pass
        
    # ─── 鼠标事件 ────────────────────────────────────────────

    def enterEvent(self, event: QEnterEvent):
        """鼠标进入 → 显示背景"""
        self._is_hovered = True
        self._bg_fade_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        """鼠标离开 → 隐藏背景"""
        if not self._is_dragging and self._resize_direction is None:
            self._is_hovered = False
            self._bg_fade_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        edge = self._get_edge(event.position())

        if edge:
            # 在边缘 → 开始调整大小
            self._resize_direction = edge
            self._is_dragging = False
            self._resize_start_pos = event.globalPosition().toPoint()
            self._resize_start_font_size = self._font_size
            self._resize_start_geometry = self.geometry()
        else:
            # 在中间 → 开始拖动
            self._is_dragging = True
            self._resize_direction = None
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._resize_direction:
            # 调整大小
            global_pos = event.globalPosition().toPoint()
            delta = global_pos - self._resize_start_pos
            geo = self._resize_start_geometry

            if self._resize_direction in ('top', 'bottom'):
                # 上下拖动 → 调整字体大小
                # 向上拖 = 字体变大, 向下拖 = 字体变小
                delta_font = -delta.y() // 6
                new_size = self._resize_start_font_size + delta_font
                new_size = max(UI_SUBTITLE_MIN_FONT_SIZE, min(UI_SUBTITLE_MAX_FONT_SIZE, new_size))
                if new_size != self._font_size:
                    self.set_font_size(new_size)

            elif self._resize_direction == 'left':
                # 左边缘拖动 → 调整宽度（左侧）
                new_x = geo.x() + delta.x()
                new_width = geo.width() - delta.x()
                if new_width >= self.minimumWidth():
                    self.setGeometry(new_x, geo.y(), new_width, geo.height())

            elif self._resize_direction == 'right':
                # 右边缘拖动 → 调整宽度（右侧）
                new_width = geo.width() + delta.x()
                if new_width >= self.minimumWidth():
                    self.setGeometry(geo.x(), geo.y(), new_width, geo.height())

            event.accept()

        elif self._is_dragging and self._drag_pos is not None:
            # 拖动移动
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

        else:
            # 仅更新光标
            self._update_cursor(event.position())
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        was_interacting = self._is_dragging or self._resize_direction is not None

        self._is_dragging = False
        self._resize_direction = None
        self._drag_pos = None

        # 更新光标
        self._update_cursor(event.position())

        # 检查是否应该恢复透明背景
        if was_interacting and not self.rect().contains(event.position().toPoint()):
            self._is_hovered = False
            self._bg_fade_timer.start()

        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        """双击隐藏字幕"""
        self.hide()
        event.accept()
