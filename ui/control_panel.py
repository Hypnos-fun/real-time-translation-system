"""
控制面板 — 主应用窗口
高级 UI，毛玻璃卡片，渐变高光，实时转录日志。
"""

import html
import logging
import threading
import time
from collections import deque
from queue import Queue, Empty
from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, Slot, QSize, Signal
from PySide6.QtGui import QIcon, QFont, QCloseEvent, QLinearGradient, QColor, QPainter, QAction
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QComboBox, QPushButton,
    QTextEdit, QStatusBar, QApplication,
    QMessageBox, QSizePolicy, QFrame, QSpacerItem,
    QMenu, QStackedWidget,
)

from ui.i18n import trans, set_language, get_language, LANG_EN, LANG_ZH

from audio.capture import get_audio_devices, AudioCapture
from config import (
    AUDIO_SAMPLE_RATE,
    WHISPER_MODEL_SIZES,
    WHISPER_DEFAULT_MODEL,
    TRANSLATE_DEFAULT_ENGINE,
    TARGET_LANGUAGES,
    TARGET_LANG_DEFAULT,
    SOURCE_LANGUAGES,
    SOURCE_LANG_DEFAULT,
    LATENCY_PROFILES,
    LATENCY_PROFILE_DEFAULT,
    VAD_MODE_DEFAULT,
    VAD_MODES,
)
from pipeline import TranslationPipeline
from engine.translator import TextTranslator, is_openai_available
from ui.overlay import SubtitleOverlay
from ui.styles import MAIN_WINDOW_STYLE, COLORS

logger = logging.getLogger(__name__)


class GlowSeparator(QFrame):
    """紫光分隔线"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setStyleSheet(
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 transparent, stop:0.3 {COLORS['accent']}, "
            f"stop:0.7 {COLORS['accent']}, stop:1 transparent);"
        )


class ControlPanel(QMainWindow):
    """主控制面板窗口"""
    RESPONSIVE_BREAKPOINT = 1080
    SELF_CHECK_INPUT_STARTUP_SEC = 1.5
    SELF_CHECK_LOOPBACK_STARTUP_SEC = 5.0
    SELF_CHECK_SAMPLE_WINDOW_SEC = 2.0
    SELF_CHECK_QUEUE_TIMEOUT_SEC = 0.12
    self_check_done = Signal(object)

    def __init__(self):
        super().__init__()

        self._pipeline: Optional[TranslationPipeline] = None
        self._overlay: Optional[SubtitleOverlay] = None
        self._is_initialized = False
        self._runtime_profile_key = LATENCY_PROFILE_DEFAULT
        self._runtime_stt_latency_ms: Optional[float] = None
        self._runtime_translate_latency_ms: Optional[float] = None
        self._runtime_engine = TRANSLATE_DEFAULT_ENGINE
        self._runtime_vad_mode = VAD_MODE_DEFAULT
        self._runtime_audio_rms: float = 0.0
        self._runtime_vad_active = False
        self._runtime_vad_prob: float = 0.0
        self._runtime_vad_energy_threshold: float = 0.0
        self._runtime_vad_energy_fallback = False
        self._runtime_segment_words: Optional[int] = None
        self._runtime_segment_duration_sec: Optional[float] = None
        self._runtime_segment_merged = False
        self._runtime_short_fragment_ratio: float = 0.0
        self._audio_level_history = deque(maxlen=100)
        self._vad_state_history = deque(maxlen=100)
        self._segment_quality_history = deque(maxlen=30)
        self._pending_log_originals = deque()
        self._pending_log_originals_by_segment: dict[int, str] = {}
        self._use_structured_final_pairing = False
        self._self_check_running = False
        self._metric_labels: dict[str, QLabel] = {}
        self._metric_values: dict[str, QLabel] = {}
        self._is_compact_mode = False
        self._stop_request_seq = 0

        self._setup_window()
        self._setup_ui()
        self._retranslate_ui()
        self._setup_pipeline()
        self._connect_signals()
        self._apply_styles()
        self._update_responsive_mode(force=True)

        self._refresh_devices()
        self._start_btn.setEnabled(True)


    def _setup_window(self):
        """配置主窗口"""
        self.setWindowTitle(trans("app_title"))
        self.setMinimumSize(620, 760)
        self.resize(1220, 860)

    def _setup_ui(self):
        """构建高级 UI 组件"""
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(10)
        layout.setContentsMargins(24, 16, 24, 12)

        # ── 标题 ──
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 4)
        header_layout.setSpacing(4)

        title_widget = QWidget()
        title_layout = QVBoxLayout(title_widget)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(4)

        self._title_label = QLabel(trans("app_name"))
        self._title_label.setObjectName("titleLabel")
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        title_layout.addWidget(self._title_label)

        self._subtitle_label = QLabel(trans("app_subtitle"))
        self._subtitle_label.setObjectName("subtitleInfo")
        self._subtitle_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        title_layout.addWidget(self._subtitle_label)

        header_layout.addWidget(title_widget)
        header_layout.addStretch()

        self._settings_nav_btn = QPushButton()
        self._settings_nav_btn.setObjectName("headerGhostButton")
        self._settings_nav_btn.setFixedHeight(36)
        self._settings_nav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_nav_btn.clicked.connect(self._on_settings_nav_clicked)
        header_layout.addWidget(self._settings_nav_btn, alignment=Qt.AlignmentFlag.AlignTop)

        self._ui_lang_btn = QPushButton()
        import os
        from PySide6.QtGui import QIcon
        from PySide6.QtCore import QSize
        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "logo_transparent.png")
        self._ui_lang_btn.setIcon(QIcon(icon_path))
        self._ui_lang_btn.setIconSize(QSize(28, 28))
        self._ui_lang_btn.setFixedSize(40, 40)
        self._ui_lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ui_lang_btn.setToolTip(trans("ui_language"))
        self._ui_lang_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: 1px solid rgba(255, 255, 255, 0.05);
                border-radius: 8px;
                padding: 0px;
            }
            QPushButton:hover, QPushButton:pressed, QPushButton:open {
                background-color: rgba(255, 255, 255, 0.1);
                border: 1px solid rgba(255, 255, 255, 0.2);
            }
            QPushButton::menu-indicator {
                image: none;
                width: 0px;
                padding: 0px;
                border: none;
            }
        """)
        
        # Create dropdown menu for UI language
        self._lang_menu = QMenu(self)
        self._lang_menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: {COLORS['bg_card_solid']};
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['glass_border']};
                border-radius: 6px;
                padding: 4px;
            }}
            QMenu::item {{
                padding: 6px 24px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: {COLORS['accent_subtle']};
                color: {COLORS['text_primary']};
            }}
        """
        )
        
        action_en = QAction("English", self)
        action_en.triggered.connect(lambda: self._on_ui_lang_dropdown_changed(LANG_EN))
        self._lang_menu.addAction(action_en)

        action_zh = QAction("中文", self)
        action_zh.triggered.connect(lambda: self._on_ui_lang_dropdown_changed(LANG_ZH))
        self._lang_menu.addAction(action_zh)

        self._ui_lang_btn.setMenu(self._lang_menu)
        header_layout.addWidget(self._ui_lang_btn, alignment=Qt.AlignmentFlag.AlignTop)

        layout.addWidget(header)
        layout.addWidget(GlowSeparator())

        # ── 响应式容器（桌面双栏 / 移动双页） ──
        self._responsive_stack = QStackedWidget()
        layout.addWidget(self._responsive_stack, 1)

        # Desktop page: dual-column
        self._desktop_page = QWidget()
        desktop_layout = QHBoxLayout(self._desktop_page)
        desktop_layout.setContentsMargins(0, 0, 0, 0)
        desktop_layout.setSpacing(12)

        self._desktop_main_host = QWidget()
        self._desktop_main_host.setObjectName("mainHost")
        self._desktop_main_host_layout = QVBoxLayout(self._desktop_main_host)
        self._desktop_main_host_layout.setContentsMargins(0, 0, 0, 0)
        self._desktop_main_host_layout.setSpacing(10)

        self._desktop_settings_host = QWidget()
        self._desktop_settings_host.setObjectName("settingsHost")
        self._desktop_settings_host_layout = QVBoxLayout(self._desktop_settings_host)
        self._desktop_settings_host_layout.setContentsMargins(0, 0, 0, 0)
        self._desktop_settings_host_layout.setSpacing(10)
        self._desktop_settings_host.setMinimumWidth(420)
        self._desktop_settings_host.setMaximumWidth(520)

        desktop_layout.addWidget(self._desktop_main_host, 3)
        desktop_layout.addWidget(self._desktop_settings_host, 2)
        self._responsive_stack.addWidget(self._desktop_page)

        # Compact page: two sub-pages
        self._compact_page = QWidget()
        compact_layout = QVBoxLayout(self._compact_page)
        compact_layout.setContentsMargins(0, 0, 0, 0)
        compact_layout.setSpacing(0)
        self._compact_stack = QStackedWidget()
        compact_layout.addWidget(self._compact_stack)

        self._compact_live_page = QWidget()
        compact_live_layout = QVBoxLayout(self._compact_live_page)
        compact_live_layout.setContentsMargins(0, 0, 0, 0)
        compact_live_layout.setSpacing(10)
        self._compact_main_host = QWidget()
        self._compact_main_host_layout = QVBoxLayout(self._compact_main_host)
        self._compact_main_host_layout.setContentsMargins(0, 0, 0, 0)
        self._compact_main_host_layout.setSpacing(10)
        compact_live_layout.addWidget(self._compact_main_host)

        self._compact_settings_page = QWidget()
        compact_settings_layout = QVBoxLayout(self._compact_settings_page)
        compact_settings_layout.setContentsMargins(0, 0, 0, 0)
        compact_settings_layout.setSpacing(8)
        self._compact_settings_title = QLabel()
        self._compact_settings_title.setObjectName("sectionLabel")
        compact_settings_layout.addWidget(self._compact_settings_title)
        self._compact_settings_host = QWidget()
        self._compact_settings_host_layout = QVBoxLayout(self._compact_settings_host)
        self._compact_settings_host_layout.setContentsMargins(0, 0, 0, 0)
        self._compact_settings_host_layout.setSpacing(10)
        compact_settings_layout.addWidget(self._compact_settings_host)
        compact_settings_layout.addStretch()

        self._compact_stack.addWidget(self._compact_live_page)
        self._compact_stack.addWidget(self._compact_settings_page)
        self._responsive_stack.addWidget(self._compact_page)

        # ── 音频设置 ──
        self._audio_group = QGroupBox()
        audio_layout = QVBoxLayout(self._audio_group)
        audio_layout.setSpacing(16)

        device_row = QHBoxLayout()
        self._device_label = QLabel()
        device_row.addWidget(self._device_label)

        self._device_combo = QComboBox()
        self._device_combo.setMinimumHeight(40)
        self._device_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        device_row.addWidget(self._device_combo)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("refreshButton")
        self._refresh_btn.setFixedSize(40, 40)
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self._refresh_devices)
        device_row.addWidget(self._refresh_btn)

        audio_layout.addLayout(device_row)
        self._self_check_btn = QPushButton()
        self._self_check_btn.setObjectName("headerGhostButton")
        self._self_check_btn.setFixedHeight(34)
        self._self_check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._self_check_btn.clicked.connect(self._on_self_check_clicked)
        audio_layout.addWidget(self._self_check_btn, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self._audio_group)

        # ── 引擎设置 ──
        self._engine_group = QGroupBox()
        engine_layout = QVBoxLayout(self._engine_group)
        engine_layout.setSpacing(16)

        # Whisper 模型
        model_row = QHBoxLayout()
        self._model_label = QLabel()
        model_row.addWidget(self._model_label)
        self._model_combo = QComboBox()
        
        model_tooltips = {
            "tiny": trans("model_tiny_tooltip"),
            "tiny.en": f"{trans('model_tiny_tooltip')} (English-only)",
            "base": trans("model_base_tooltip"),
            "base.en": f"{trans('model_base_tooltip')} (English-only)",
            "small": trans("model_small_tooltip"),
            "small.en": f"{trans('model_small_tooltip')} (English-only)",
            "medium": trans("model_medium_tooltip"),
            "medium.en": f"{trans('model_medium_tooltip')} (English-only)",
            "large-v3": trans("model_large_tooltip"),
        }
        
        for model in WHISPER_MODEL_SIZES:
            self._model_combo.addItem(model)
            index = self._model_combo.count() - 1
            self._model_combo.setItemData(index, model_tooltips.get(model, ""), Qt.ItemDataRole.ToolTipRole)
            
        self._model_combo.setCurrentText(WHISPER_DEFAULT_MODEL)
        model_row.addWidget(self._model_combo)
        engine_layout.addLayout(model_row)

        # 延迟预设
        latency_row = QHBoxLayout()
        self._latency_label = QLabel()
        latency_row.addWidget(self._latency_label)
        self._latency_combo = QComboBox()
        self._latency_combo.currentIndexChanged.connect(self._on_latency_profile_changed)
        latency_row.addWidget(self._latency_combo)
        engine_layout.addLayout(latency_row)

        # VAD mode
        vad_mode_row = QHBoxLayout()
        self._vad_mode_label = QLabel()
        vad_mode_row.addWidget(self._vad_mode_label)
        self._vad_mode_combo = QComboBox()
        self._vad_mode_combo.currentIndexChanged.connect(self._on_vad_mode_changed)
        vad_mode_row.addWidget(self._vad_mode_combo)
        engine_layout.addLayout(vad_mode_row)

        # 识别语言 (源语言)
        src_lang_row = QHBoxLayout()
        self._src_lang_label = QLabel()
        src_lang_row.addWidget(self._src_lang_label)
        self._src_lang_combo = QComboBox()
        self._src_lang_combo.addItems(list(SOURCE_LANGUAGES.keys()))
        self._src_lang_combo.setCurrentText(SOURCE_LANG_DEFAULT)
        self._src_lang_combo.currentTextChanged.connect(self._on_source_lang_changed)
        src_lang_row.addWidget(self._src_lang_combo)
        engine_layout.addLayout(src_lang_row)

        # 翻译语言
        lang_row = QHBoxLayout()
        self._tgt_lang_label = QLabel()
        lang_row.addWidget(self._tgt_lang_label)
        self._lang_combo = QComboBox()
        self._lang_combo.addItems(list(TARGET_LANGUAGES.keys()))
        self._lang_combo.setCurrentText(TARGET_LANG_DEFAULT)
        self._lang_combo.currentTextChanged.connect(self._on_target_lang_changed)
        lang_row.addWidget(self._lang_combo)
        engine_layout.addLayout(lang_row)

        # 翻译器
        translate_row = QHBoxLayout()
        self._trans_label = QLabel()
        translate_row.addWidget(self._trans_label)
        self._translate_combo = QComboBox()
        self._populate_translate_engines()
        self._translate_combo.currentTextChanged.connect(self._on_translate_engine_changed)
        translate_row.addWidget(self._translate_combo)
        engine_layout.addLayout(translate_row)
        
        # 提示信息
        self._engine_info = QLabel(trans("engine_info"))
        self._engine_info.setObjectName("subtitleInfo")
        self._engine_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._engine_info.setWordWrap(True)
        engine_layout.addWidget(self._engine_info)

        self._settings_panel = QWidget()
        settings_panel_layout = QVBoxLayout(self._settings_panel)
        settings_panel_layout.setContentsMargins(0, 0, 0, 0)
        settings_panel_layout.setSpacing(10)
        settings_panel_layout.addWidget(self._audio_group)
        settings_panel_layout.addWidget(self._engine_group)
        settings_panel_layout.addStretch()

        # ── 操作按钮 ──
        control_row = QHBoxLayout()
        control_row.setSpacing(12)

        self._start_btn = QPushButton()
        self._start_btn.setFixedHeight(52)
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.clicked.connect(self._on_start)
        control_row.addWidget(self._start_btn)

        self._stop_btn = QPushButton()
        self._stop_btn.setObjectName("stopButton")
        self._stop_btn.setFixedHeight(52)
        self._stop_btn.setEnabled(False)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.clicked.connect(self._on_stop)
        control_row.addWidget(self._stop_btn)

        # ── 运行指标 ──
        self._metrics_group = QGroupBox()
        metrics_layout = QVBoxLayout(self._metrics_group)
        metrics_layout.setSpacing(10)

        metrics_row_1 = QHBoxLayout()
        metrics_row_1.setSpacing(10)
        metrics_row_1.addWidget(self._create_metric_card("profile"))
        metrics_row_1.addWidget(self._create_metric_card("engine"))
        metrics_layout.addLayout(metrics_row_1)

        metrics_row_2 = QHBoxLayout()
        metrics_row_2.setSpacing(10)
        metrics_row_2.addWidget(self._create_metric_card("stt"))
        metrics_row_2.addWidget(self._create_metric_card("translate"))
        metrics_row_2.addWidget(self._create_metric_card("segment"))
        metrics_layout.addLayout(metrics_row_2)
        self._signal_hint = QLabel()
        self._signal_hint.setObjectName("subtitleInfo")
        self._signal_hint.setAlignment(Qt.AlignmentFlag.AlignLeft)
        metrics_layout.addWidget(self._signal_hint)

        # ── 实时转录日志 ──
        self._log_group = QGroupBox()
        log_layout = QVBoxLayout(self._log_group)
        log_layout.setSpacing(4)

        self._log_text = QTextEdit()
        self._log_text.setReadOnly(True)
        self._log_text.setMinimumHeight(260)
        log_layout.addWidget(self._log_text)

        self._main_panel = QWidget()
        main_panel_layout = QVBoxLayout(self._main_panel)
        main_panel_layout.setContentsMargins(0, 0, 0, 0)
        main_panel_layout.setSpacing(10)
        main_panel_layout.addLayout(control_row)
        main_panel_layout.addWidget(self._metrics_group)
        main_panel_layout.addWidget(self._log_group, 1)

        # ── 状态栏 ──
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._status_label = QLabel()
        self._status_label.setObjectName("statusLabel")
        self._status_bar.addPermanentWidget(self._status_label)

        self._place_panels_for_mode(compact=False)

    def _populate_translate_engines(self):
        """Populate translation engines and keep OpenAI visible with availability hint."""
        current_engine = self._translate_combo.currentData() if self._translate_combo.count() else None
        self._translate_combo.clear()
        self._translate_combo.addItem("google", userData="google")
        self._translate_combo.addItem("argos", userData="argos")

        openai_ok = is_openai_available()
        if openai_ok:
            self._translate_combo.addItem("openai", userData="openai")
        else:
            self._translate_combo.addItem(f"openai ({trans('disabled')})", userData="__openai_disabled__")
            idx = self._translate_combo.count() - 1
            model = self._translate_combo.model()
            item = model.item(idx) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(False)

        preferred = current_engine if current_engine not in (None, "__openai_disabled__") else TRANSLATE_DEFAULT_ENGINE
        index = self._translate_combo.findData(preferred)
        if index >= 0:
            self._translate_combo.setCurrentIndex(index)
        elif self._translate_combo.count() > 0:
            self._translate_combo.setCurrentIndex(0)

    def _refresh_latency_profiles(self):
        """Refresh latency profile labels according to UI language."""
        current_profile = self._latency_combo.currentData() or LATENCY_PROFILE_DEFAULT
        self._latency_combo.blockSignals(True)
        self._latency_combo.clear()

        is_zh = get_language() == LANG_ZH
        for key, cfg in LATENCY_PROFILES.items():
            label = cfg["label_zh"] if is_zh else cfg["label_en"]
            self._latency_combo.addItem(label, userData=key)

        target_profile = (
            current_profile if current_profile in LATENCY_PROFILES else LATENCY_PROFILE_DEFAULT
        )
        for i in range(self._latency_combo.count()):
            if self._latency_combo.itemData(i) == target_profile:
                self._latency_combo.setCurrentIndex(i)
                break
        self._latency_combo.blockSignals(False)

    def _refresh_vad_modes(self):
        current_mode = self._vad_mode_combo.currentData() or VAD_MODE_DEFAULT
        self._vad_mode_combo.blockSignals(True)
        self._vad_mode_combo.clear()
        is_zh = get_language() == LANG_ZH
        for key, cfg in VAD_MODES.items():
            label = cfg["label_zh"] if is_zh else cfg["label_en"]
            self._vad_mode_combo.addItem(label, userData=key)
        target_mode = current_mode if current_mode in VAD_MODES else VAD_MODE_DEFAULT
        for i in range(self._vad_mode_combo.count()):
            if self._vad_mode_combo.itemData(i) == target_mode:
                self._vad_mode_combo.setCurrentIndex(i)
                break
        self._vad_mode_combo.blockSignals(False)

    @staticmethod
    def _move_panel_to_host(panel: QWidget, host_layout: QVBoxLayout):
        old_parent = panel.parentWidget()
        if old_parent is not None and old_parent.layout() is not None:
            old_parent.layout().removeWidget(panel)
        host_layout.addWidget(panel)

    def _place_panels_for_mode(self, compact: bool):
        if compact:
            self._move_panel_to_host(self._main_panel, self._compact_main_host_layout)
            self._move_panel_to_host(self._settings_panel, self._compact_settings_host_layout)
            self._responsive_stack.setCurrentWidget(self._compact_page)
        else:
            self._move_panel_to_host(self._main_panel, self._desktop_main_host_layout)
            self._move_panel_to_host(self._settings_panel, self._desktop_settings_host_layout)
            self._responsive_stack.setCurrentWidget(self._desktop_page)
            self._compact_stack.setCurrentIndex(0)

    def _update_settings_nav(self):
        if not self._is_compact_mode:
            self._settings_nav_btn.hide()
            return

        self._settings_nav_btn.show()
        on_settings_page = self._compact_stack.currentIndex() == 1
        self._settings_nav_btn.setText(
            trans("back_to_main") if on_settings_page else trans("open_settings")
        )

    def _profile_display_name(self, profile_key: str) -> str:
        cfg = LATENCY_PROFILES.get(profile_key)
        if not cfg:
            return profile_key
        return cfg["label_zh"] if get_language() == LANG_ZH else cfg["label_en"]

    def _vad_mode_display_name(self, mode_key: str) -> str:
        cfg = VAD_MODES.get(mode_key)
        if not cfg:
            return mode_key
        return cfg["label_zh"] if get_language() == LANG_ZH else cfg["label_en"]

    def _create_metric_card(self, key: str) -> QFrame:
        card = QFrame()
        card.setObjectName("metricCard")
        card.setMinimumHeight(68)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        label = QLabel()
        label.setObjectName("metricLabel")
        value = QLabel()
        value.setObjectName("metricValue")

        layout.addWidget(label)
        layout.addWidget(value)
        self._metric_labels[key] = label
        self._metric_values[key] = value
        return card

    def _refresh_runtime_metrics(self):
        if "profile" in self._metric_values:
            self._metric_values["profile"].setText(self._profile_display_name(self._runtime_profile_key))
        if "stt" in self._metric_values:
            stt_text = (
                f"{self._runtime_stt_latency_ms:.0f} ms"
                if self._runtime_stt_latency_ms is not None
                else trans("metric_na")
            )
            self._metric_values["stt"].setText(stt_text)
        if "translate" in self._metric_values:
            translate_text = (
                f"{self._runtime_translate_latency_ms:.0f} ms"
                if self._runtime_translate_latency_ms is not None
                else trans("metric_na")
            )
            self._metric_values["translate"].setText(translate_text)
        if "engine" in self._metric_values:
            self._metric_values["engine"].setText(self._runtime_engine)
        if "segment" in self._metric_values:
            if self._runtime_segment_words is None or self._runtime_segment_duration_sec is None:
                self._metric_values["segment"].setText(trans("metric_na"))
            else:
                merged_flag = "merge" if self._runtime_segment_merged else "raw"
                self._metric_values["segment"].setText(
                    f"{self._runtime_segment_words}w/{self._runtime_segment_duration_sec:.1f}s · {merged_flag}"
                )
        if hasattr(self, "_signal_hint"):
            level = int(min(100, self._runtime_audio_rms * 1400))
            avg_rms = (
                sum(self._audio_level_history) / len(self._audio_level_history)
                if self._audio_level_history
                else self._runtime_audio_rms
            )
            vad_text = trans("vad_active") if self._runtime_vad_active else trans("vad_idle")
            mode_text = self._vad_mode_display_name(self._runtime_vad_mode)
            status_text = trans(
                "signal_status",
                level=level,
                vad=vad_text,
                prob=f"{self._runtime_vad_prob:.2f}",
                mode=mode_text,
            )
            if self._runtime_vad_energy_threshold > 0:
                fb_flag = "EFB:on" if self._runtime_vad_energy_fallback else "EFB:off"
                status_text = (
                    f"{status_text} · Thr:{self._runtime_vad_energy_threshold:.4f} · {fb_flag}"
                )
            if self._runtime_segment_words is not None and self._runtime_segment_duration_sec is not None:
                quality = (
                    trans("segment_quality_fragmented")
                    if self._runtime_short_fragment_ratio >= 0.40
                    else trans("segment_quality_stable")
                )
                status_text = (
                    f"{status_text} · "
                    f"{trans('segment_status', words=self._runtime_segment_words, duration=f'{self._runtime_segment_duration_sec:.1f}', frag_ratio=int(self._runtime_short_fragment_ratio * 100), quality=quality)}"
                )

            diagnosis = trans("diagnosis_normal")
            if avg_rms < 0.0015:
                diagnosis = trans("diagnosis_hardware")
            elif self._runtime_short_fragment_ratio >= 0.40:
                diagnosis = trans("diagnosis_program")
            status_text = f"{status_text} · {diagnosis}"
            self._signal_hint.setText(
                status_text
            )

    def _retranslate_ui(self):
        """Update all text in the UI dynamically when language changes."""
        self.setWindowTitle(trans("app_title"))
        self._title_label.setText(trans("app_name"))
        self._subtitle_label.setText(trans("app_subtitle"))
        self._audio_group.setTitle(f"  {trans('audio_source')}")
        self._device_label.setText(trans("device"))
        self._refresh_btn.setToolTip(trans("refresh_tooltip"))
        self._self_check_btn.setText(trans("audio_self_check"))
        self._self_check_btn.setToolTip(trans("audio_self_check_tooltip"))
        self._engine_group.setTitle(f"  {trans('engine_settings')}")
        self._model_label.setText(trans("recognition_model"))
        self._latency_label.setText(trans("latency_profile"))
        self._vad_mode_label.setText(trans("vad_mode"))
        self._src_lang_label.setText(trans("source_lang"))
        self._tgt_lang_label.setText(trans("target_lang"))
        self._trans_label.setText(trans("translate_engine"))
        self._ui_lang_btn.setToolTip(trans("ui_language"))
        if is_openai_available():
            self._engine_info.setText(trans("engine_info"))
        else:
            self._engine_info.setText(trans("engine_info_openai_disabled"))
        self._refresh_devices()
        self._populate_translate_engines()
        self._compact_settings_title.setText(trans("settings_panel_title"))
        self._refresh_latency_profiles()
        self._refresh_vad_modes()
        self._metrics_group.setTitle(f"  {trans('runtime_metrics')}")
        if "profile" in self._metric_labels:
            self._metric_labels["profile"].setText(trans("metric_profile"))
        if "engine" in self._metric_labels:
            self._metric_labels["engine"].setText(trans("metric_engine"))
        if "stt" in self._metric_labels:
            self._metric_labels["stt"].setText(trans("metric_stt"))
        if "translate" in self._metric_labels:
            self._metric_labels["translate"].setText(trans("metric_translate"))
        if "segment" in self._metric_labels:
            self._metric_labels["segment"].setText(trans("metric_segment"))
        self._refresh_runtime_metrics()
        
        # Adjust label widths based on language to align combo boxes
        label_width = 78 if get_language() == LANG_ZH else 125
        self._device_label.setFixedWidth(label_width)
        self._model_label.setFixedWidth(label_width)
        self._latency_label.setFixedWidth(label_width)
        self._vad_mode_label.setFixedWidth(label_width)
        self._src_lang_label.setFixedWidth(label_width)
        self._tgt_lang_label.setFixedWidth(label_width)
        self._trans_label.setFixedWidth(label_width)
        
        # Update Whisper Model Dropdown Tooltips
        model_tooltips = {
            "tiny": trans("model_tiny_tooltip"),
            "base": trans("model_base_tooltip"),
            "small": trans("model_small_tooltip"),
            "medium": trans("model_medium_tooltip"),
            "large-v3": trans("model_large_tooltip"),
        }
        for i in range(self._model_combo.count()):
            model_name = self._model_combo.itemText(i)
            if model_name in model_tooltips:
                self._model_combo.setItemData(i, model_tooltips[model_name], Qt.ItemDataRole.ToolTipRole)
        
        if not self._pipeline or not self._pipeline.is_running:
            self._start_btn.setText(trans("start"))
            self._stop_btn.setText(trans("stop"))
        else:
            self._start_btn.setText(trans("listening"))
            self._stop_btn.setText(trans("stop"))
            
        self._log_group.setTitle(f"  {trans('realtime_transcript')}")
        self._log_text.setPlaceholderText(trans("log_placeholder"))
        self._update_settings_nav()
        
        if not self._pipeline or not self._pipeline.is_running:
            self._status_label.setText(trans("ready"))
        else:
            # If pipeline is running, its status will update the label
            pass

    def _setup_pipeline(self):
        """创建流水线和字幕浮窗，连接信号。"""
        self._pipeline = TranslationPipeline()
        self._overlay = SubtitleOverlay()

    def _connect_signals(self):
        """连接流水线信号到 UI 槽。"""
        self._pipeline.subtitle_ready.connect(self._on_subtitle_ready)
        self._pipeline.original_text.connect(self._on_original_text)
        self._pipeline.subtitle_partial.connect(self._on_subtitle_partial)
        self._pipeline.original_partial.connect(self._on_original_partial)
        segment_finalized = getattr(self._pipeline, "segment_finalized", None)
        if segment_finalized is not None:
            segment_finalized.connect(self._on_segment_finalized)
        subtitle_finalized = getattr(self._pipeline, "subtitle_finalized", None)
        if subtitle_finalized is not None:
            subtitle_finalized.connect(self._on_subtitle_finalized)
            self._use_structured_final_pairing = True
        self._pipeline.engine_fallback.connect(self._on_engine_fallback)
        self._pipeline.metrics_updated.connect(self._on_metrics_updated)
        self._pipeline.status_changed.connect(self._on_status_changed)
        self._pipeline.error_occurred.connect(self._on_error)
        self.self_check_done.connect(self._finish_self_check)

    def _apply_styles(self):
        """应用高级主题样式。"""
        self.setStyleSheet(MAIN_WINDOW_STYLE)

    def _update_responsive_mode(self, force: bool = False):
        compact = self.width() < self.RESPONSIVE_BREAKPOINT
        if (not force) and compact == self._is_compact_mode:
            return
        self._is_compact_mode = compact
        self._place_panels_for_mode(compact=compact)
        self._update_settings_nav()

    @Slot()
    def _on_settings_nav_clicked(self):
        if not self._is_compact_mode:
            return
        show_settings = self._compact_stack.currentIndex() == 0
        self._compact_stack.setCurrentIndex(1 if show_settings else 0)
        self._update_settings_nav()

    def _refresh_devices(self):
        """刷新音频设备列表。"""
        current_data = self._device_combo.currentData()
        self._device_combo.clear()
        devices = get_audio_devices()
        self._devices = devices

        mic_devices = [d for d in devices if not d["is_loopback"]]
        loopback_devices = sorted(
            (d for d in devices if d["is_loopback"]),
            key=lambda d: (not bool(d.get("is_default")), str(d.get("name", "")).lower()),
        )

        if loopback_devices:
            for dev in loopback_devices:
                default_suffix = (
                    f" [{trans('default_device_tag')}]"
                    if dev.get("is_default")
                    else ""
                )
                self._device_combo.addItem(
                    f"🔊  {dev['name']}{default_suffix}",
                    userData=(dev["index"], True),
                )

        for dev in mic_devices:
            self._device_combo.addItem(
                f"🎤  {dev['name']}",
                userData=(dev["index"], False),
            )

        restored_index = -1
        if current_data is not None:
            for i in range(self._device_combo.count()):
                if self._device_combo.itemData(i) == current_data:
                    restored_index = i
                    break

        if restored_index >= 0:
            self._device_combo.setCurrentIndex(restored_index)
        elif loopback_devices:
            self._device_combo.setCurrentIndex(0)
        elif devices:
            self._device_combo.setCurrentIndex(0)

    @staticmethod
    def _english_model_variant(model_name: str) -> str:
        if model_name.endswith(".en"):
            return model_name
        candidate = f"{model_name}.en"
        return candidate if candidate in WHISPER_MODEL_SIZES else model_name

    @staticmethod
    def _multilingual_model_variant(model_name: str) -> str:
        if model_name.endswith(".en"):
            candidate = model_name[:-3]
            if candidate in WHISPER_MODEL_SIZES:
                return candidate
        return model_name

    def _sync_model_to_source_language(
        self,
        lang_name: str,
        *,
        apply_runtime: bool,
        announce: bool,
    ) -> str:
        current_model = self._model_combo.currentText()
        if not current_model:
            return current_model

        target_model = (
            self._english_model_variant(current_model)
            if lang_name == "English"
            else self._multilingual_model_variant(current_model)
        )
        if target_model == current_model:
            return current_model

        self._model_combo.blockSignals(True)
        self._model_combo.setCurrentText(target_model)
        self._model_combo.blockSignals(False)

        if apply_runtime and self._pipeline and self._is_initialized:
            self._pipeline.change_model(target_model)

        if announce:
            msg = trans("model_auto_switched", model=target_model, lang=lang_name)
            system_tag = trans("system")
            self._log_text.append(
                f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{system_tag}</span>'
                f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
                f'<span style="color: {COLORS["text_secondary"]};">{msg}</span>'
            )

        return target_model

    @staticmethod
    def _classify_signal(avg_rms: float, max_rms: float, vad_ratio: float) -> str:
        if max_rms < 0.003 and avg_rms < 0.0015:
            return "no_signal"
        if vad_ratio < 0.15:
            return "signal_no_voice"
        return "voice_ok"

    def _summarize_self_check(self, avg_rms: float, max_rms: float, vad_ratio: float) -> tuple[str, str]:
        verdict = self._classify_signal(avg_rms, max_rms, vad_ratio)
        if verdict == "no_signal":
            return (
                trans("self_check_no_signal_title"),
                trans("self_check_no_signal_body", avg=f"{avg_rms:.4f}", peak=f"{max_rms:.4f}"),
            )
        if verdict == "signal_no_voice":
            return (
                trans("self_check_signal_title"),
                trans("self_check_signal_body", avg=f"{avg_rms:.4f}", peak=f"{max_rms:.4f}", vad=f"{int(vad_ratio*100)}"),
            )
        return (
            trans("self_check_ok_title"),
            trans("self_check_ok_body", avg=f"{avg_rms:.4f}", peak=f"{max_rms:.4f}", vad=f"{int(vad_ratio*100)}"),
        )

    def _run_self_check_live(self) -> dict:
        levels: list[float] = []
        vad_states: list[bool] = []
        end_time = time.time() + 3.0
        while time.time() < end_time:
            levels.append(float(self._runtime_audio_rms))
            vad_states.append(bool(self._runtime_vad_active))
            time.sleep(0.1)

        avg_rms = sum(levels) / max(1, len(levels))
        max_rms = max(levels) if levels else 0.0
        vad_ratio = (sum(1 for v in vad_states if v) / max(1, len(vad_states)))
        title, detail = self._summarize_self_check(avg_rms, max_rms, vad_ratio)
        return {"title": title, "detail": detail, "ok": self._classify_signal(avg_rms, max_rms, vad_ratio) == "voice_ok"}

    def _run_self_check_capture(self) -> dict:
        if self._device_combo.currentIndex() < 0:
            return {"title": trans("self_check_fail_title"), "detail": trans("self_check_no_device"), "ok": False}

        data = self._device_combo.currentData()
        if data is None:
            return {"title": trans("self_check_fail_title"), "detail": trans("self_check_no_device"), "ok": False}

        device_index, is_loopback = data
        q: Queue = Queue(maxsize=200)
        capture = AudioCapture(
            output_queue=q,
            device=device_index,
            sample_rate=AUDIO_SAMPLE_RATE,
            is_loopback=is_loopback,
        )
        levels: list[float] = []
        speech_hits = 0
        samples = 0

        try:
            capture.start()
            startup_deadline = time.time() + (
                self.SELF_CHECK_LOOPBACK_STARTUP_SEC
                if is_loopback
                else self.SELF_CHECK_INPUT_STARTUP_SEC
            )
            analysis_deadline = None

            while True:
                now = time.time()
                if analysis_deadline is None:
                    if now >= startup_deadline:
                        break
                elif now >= analysis_deadline:
                    break

                try:
                    chunk = q.get(timeout=self.SELF_CHECK_QUEUE_TIMEOUT_SEC)
                except Empty:
                    continue

                if len(chunk) == 0:
                    continue
                if analysis_deadline is None:
                    analysis_deadline = time.time() + self.SELF_CHECK_SAMPLE_WINDOW_SEC
                rms = float(np.sqrt(np.mean(np.square(chunk.astype(np.float32)))))
                levels.append(rms)
                # Lightweight speech activity estimate for self-check:
                # this avoids heavy model loading and keeps the check responsive.
                if rms >= 0.004:
                    speech_hits += 1
                samples += 1
        except Exception as e:
            return {"title": trans("self_check_fail_title"), "detail": trans("self_check_error", error=str(e)), "ok": False}
        finally:
            try:
                capture.stop()
            except Exception:
                pass

        if samples == 0:
            return {"title": trans("self_check_fail_title"), "detail": trans("self_check_empty"), "ok": False}

        avg_rms = sum(levels) / max(1, len(levels))
        max_rms = max(levels) if levels else 0.0
        vad_ratio = speech_hits / max(1, samples)
        title, detail = self._summarize_self_check(avg_rms, max_rms, vad_ratio)
        return {"title": title, "detail": detail, "ok": self._classify_signal(avg_rms, max_rms, vad_ratio) == "voice_ok"}

    @Slot(object)
    def _finish_self_check(self, result: object):
        if not isinstance(result, dict):
            result = {"title": trans("self_check_fail_title"), "detail": trans("self_check_error", error="invalid result"), "ok": False}
        self._self_check_running = False
        self._self_check_btn.setEnabled(True)
        self._self_check_btn.setText(trans("audio_self_check"))
        ok = bool(result.get("ok"))
        title = result.get("title", trans("self_check_fail_title"))
        detail = result.get("detail", "")
        if ok:
            self._status_label.setText(f"✅{title}")
            self._status_label.setStyleSheet(f"color: {COLORS['success']}; font-weight: 700;")
            QMessageBox.information(self, title, detail)
        else:
            self._status_label.setText(f"❌{title}")
            self._status_label.setStyleSheet(f"color: {COLORS['warning']}; font-weight: 700;")
            QMessageBox.warning(self, title, detail)

    @Slot()
    def _on_self_check_clicked(self):
        if self._self_check_running:
            return
        self._self_check_running = True
        self._self_check_btn.setEnabled(False)
        self._self_check_btn.setText(trans("self_check_running"))
        self._status_label.setText(trans("self_check_running"))
        self._status_label.setStyleSheet(f"color: {COLORS['cyan']}; font-weight: 700;")

        def _run():
            if self._pipeline and self._pipeline.is_running:
                result = self._run_self_check_live()
            else:
                result = self._run_self_check_capture()
            self.self_check_done.emit(result)

        threading.Thread(target=_run, daemon=True).start()

    # ─── 槽函数 ──────────────────────────────────────────────────

    @Slot()
    def _on_start(self):
        """启动流水线"""
        device_index = None
        is_loopback = False
        if self._device_combo.currentIndex() >= 0:
            data = self._device_combo.currentData()
            if data is not None:
                device_index, is_loopback = data

        source_lang_name = self._src_lang_combo.currentText()
        source_lang = SOURCE_LANGUAGES.get(source_lang_name)
        model_size = self._sync_model_to_source_language(
            source_lang_name,
            apply_runtime=False,
            announce=False,
        ) or self._model_combo.currentText()
        translate_engine = self._translate_combo.currentData()
        if translate_engine == "__openai_disabled__":
            self._on_error(trans("openai_not_ready"))
            return
        if not translate_engine:
            translate_engine = self._translate_combo.currentText()
        target_lang = self._lang_combo.currentText()
        latency_profile = self._latency_combo.currentData()
        vad_mode = self._vad_mode_combo.currentData() or VAD_MODE_DEFAULT

        self._runtime_profile_key = latency_profile or LATENCY_PROFILE_DEFAULT
        self._runtime_engine = translate_engine
        self._runtime_vad_mode = vad_mode
        self._runtime_stt_latency_ms = None
        self._runtime_translate_latency_ms = None
        self._runtime_audio_rms = 0.0
        self._runtime_vad_active = False
        self._runtime_vad_prob = 0.0
        self._runtime_vad_energy_threshold = 0.0
        self._runtime_vad_energy_fallback = False
        self._runtime_segment_words = None
        self._runtime_segment_duration_sec = None
        self._runtime_segment_merged = False
        self._runtime_short_fragment_ratio = 0.0
        self._audio_level_history.clear()
        self._segment_quality_history.clear()
        self._pending_log_originals.clear()
        self._pending_log_originals_by_segment.clear()
        self._refresh_runtime_metrics()

        self._start_btn.setEnabled(False)
        self._model_combo.setEnabled(False)
        self._latency_combo.setEnabled(False)
        self._vad_mode_combo.setEnabled(False)
        self._device_combo.setEnabled(False)
        self._lang_combo.setEnabled(False)
        self._src_lang_combo.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._start_btn.setText(trans("listening"))

        def _init_and_start():
            try:
                if not self._is_initialized:
                    self._pipeline.initialize(
                        model_size=model_size,
                        device_index=device_index,
                        translate_engine=translate_engine,
                        source_lang=source_lang,
                        target_lang=target_lang,
                        latency_profile=latency_profile or LATENCY_PROFILE_DEFAULT,
                        vad_mode=vad_mode,
                    )
                    self._is_initialized = True
                else:
                    self._pipeline.change_source_language(source_lang)
                    self._pipeline.change_target_language(target_lang)
                    self._pipeline.change_translate_engine(translate_engine)
                    self._pipeline.change_latency_profile(latency_profile or LATENCY_PROFILE_DEFAULT)
                    self._pipeline.change_vad_mode(vad_mode)
                self._pipeline.start(device_index=device_index, is_loopback=is_loopback)
            except Exception as e:
                self._pipeline.error_occurred.emit(str(e))
                self._start_btn.setEnabled(True)
                self._model_combo.setEnabled(True)
                self._latency_combo.setEnabled(True)
                self._vad_mode_combo.setEnabled(True)
                self._device_combo.setEnabled(True)
                self._lang_combo.setEnabled(True)
                self._src_lang_combo.setEnabled(True)
                self._stop_btn.setEnabled(False)
                self._start_btn.setText(trans("start"))

        thread = threading.Thread(target=_init_and_start, daemon=True)
        thread.start()
        self._overlay.show()

    @Slot()
    def _on_stop(self):
        """停止流水线（非阻塞）"""
        self._stop_request_seq += 1
        stop_seq = self._stop_request_seq
        self._start_btn.setText(trans("stopping"))
        self._runtime_stt_latency_ms = None
        self._runtime_translate_latency_ms = None
        self._runtime_audio_rms = 0.0
        self._runtime_vad_active = False
        self._runtime_vad_prob = 0.0
        self._runtime_vad_energy_threshold = 0.0
        self._runtime_vad_energy_fallback = False
        self._runtime_segment_words = None
        self._runtime_segment_duration_sec = None
        self._runtime_segment_merged = False
        self._runtime_short_fragment_ratio = 0.0
        self._audio_level_history.clear()
        self._segment_quality_history.clear()
        self._pending_log_originals.clear()
        self._pending_log_originals_by_segment.clear()
        self._refresh_runtime_metrics()
        # Re-enable controls immediately
        self._start_btn.setEnabled(True)
        self._model_combo.setEnabled(True)
        self._latency_combo.setEnabled(True)
        self._vad_mode_combo.setEnabled(True)
        self._device_combo.setEnabled(True)
        self._lang_combo.setEnabled(True)
        self._src_lang_combo.setEnabled(True)
        self._stop_btn.setEnabled(False)

        # Run stop in background to avoid freezing UI
        def _do_stop():
            try:
                self._pipeline.stop()
            except Exception as e:
                logger.error(f"Stop error: {e}")

        thread = threading.Thread(target=_do_stop, daemon=True)
        thread.start()

        # Watchdog: recover UI state if backend stop signal is delayed/lost.
        def _stop_watchdog():
            time.sleep(4.0)
            if stop_seq != self._stop_request_seq:
                return
            if self._pipeline and not self._pipeline.is_running:
                self._pipeline.status_changed.emit("Stopped")

        threading.Thread(target=_stop_watchdog, daemon=True).start()

    @Slot(str)
    def _on_subtitle_ready(self, text: str):
        """处理中文字幕"""
        if self._use_structured_final_pairing:
            return
        self._overlay.update_subtitle(text, is_partial=False)
        original_text = self._pending_log_originals.popleft() if self._pending_log_originals else ""
        self._append_bilingual_log_pair(original_text, text)

    @Slot(str)
    def _on_original_text(self, text: str):
        """处理英文原文"""
        self._overlay.update_original(text, is_partial=False)
        if not self._use_structured_final_pairing:
            self._pending_log_originals.append(text)

    @Slot(object)
    def _on_segment_finalized(self, event):
        """缓存带 segment_id 的最终原文，避免最终日志错配。"""
        text = getattr(event, "text", "") if event else ""
        segment_id = getattr(event, "segment_id", None) if event else None
        if not text or not isinstance(segment_id, int):
            return
        self._pending_log_originals_by_segment[segment_id] = text
        if len(self._pending_log_originals_by_segment) > 32:
            oldest_segment = min(self._pending_log_originals_by_segment)
            self._pending_log_originals_by_segment.pop(oldest_segment, None)

    @Slot(object)
    def _on_subtitle_finalized(self, event):
        """按 segment_id 严格配对最终中文，避免英中日志串位。"""
        text = getattr(event, "text", "") if event else ""
        if not text:
            return

        self._overlay.update_subtitle(text, is_partial=False)

        segment_id = getattr(event, "segment_id", None) if event else None
        original_text = ""
        if isinstance(segment_id, int):
            original_text = self._pending_log_originals_by_segment.pop(segment_id, "")
        if not original_text and self._pending_log_originals:
            original_text = self._pending_log_originals.popleft()

        self._append_bilingual_log_pair(original_text, text)

    @Slot(object)
    def _on_subtitle_partial(self, event):
        """处理中文 partial 字幕"""
        if event and getattr(event, "text", ""):
            self._overlay.update_subtitle(event.text, is_partial=True)

    @Slot(object)
    def _on_original_partial(self, event):
        """处理英文 partial 原文"""
        if event and getattr(event, "text", ""):
            self._overlay.update_original(event.text, is_partial=True)

    def _append_log_html(self, html_text: str):
        self._log_text.append(html_text)
        self._log_text.ensureCursorVisible()

    def _append_bilingual_log_pair(self, original_text: str, translated_text: str):
        original_html = (
            f'<div style="margin-bottom: 4px;">'
            f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{trans("english")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> · </span>'
            f'<span style="color: {COLORS["text_secondary"]};">{html.escape(original_text)}</span>'
            f'</div>'
            if original_text
            else ""
        )
        translated_html = (
            f'<div>'
            f'<span style="color: {COLORS["accent_light"]}; font-weight: 700;">{trans("chinese")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> · </span>'
            f'<span style="color: {COLORS["text_primary"]};">{html.escape(translated_text)}</span>'
            f'</div>'
        )
        self._append_log_html(
            f'<div style="margin: 0 0 10px 0; padding: 8px 10px; '
            f'border: 1px solid {COLORS["glass_border"]}; border-radius: 12px; '
            f'background: rgba(255, 255, 255, 0.02);">'
            f'{original_html}{translated_html}</div>'
        )

    @Slot(object)
    def _on_metrics_updated(self, payload: object):
        """处理流水线运行指标。"""
        if not isinstance(payload, dict):
            return
        metric_type = payload.get("type", "")
        latency_ms = payload.get("latency_ms")

        if metric_type.startswith("stt_") and isinstance(latency_ms, (int, float)):
            self._runtime_stt_latency_ms = float(latency_ms)
        elif metric_type.startswith("translate_") and isinstance(latency_ms, (int, float)):
            self._runtime_translate_latency_ms = float(latency_ms)
            engine = payload.get("engine")
            if isinstance(engine, str) and engine:
                self._runtime_engine = engine
        elif metric_type == "audio_level":
            rms = payload.get("rms")
            vad_active = payload.get("vad_active")
            if isinstance(rms, (int, float)):
                self._runtime_audio_rms = float(rms)
                self._audio_level_history.append(self._runtime_audio_rms)
            if isinstance(vad_active, bool):
                self._runtime_vad_active = vad_active
            vad_prob = payload.get("vad_prob")
            if isinstance(vad_prob, (int, float)):
                self._runtime_vad_prob = float(vad_prob)
            energy_threshold = payload.get("vad_energy_threshold")
            if isinstance(energy_threshold, (int, float)):
                self._runtime_vad_energy_threshold = float(energy_threshold)
            energy_fallback = payload.get("vad_energy_fallback")
            if isinstance(energy_fallback, bool):
                self._runtime_vad_energy_fallback = energy_fallback
        elif metric_type == "segment_quality":
            words = payload.get("words")
            duration = payload.get("duration_sec")
            merged_fragment = payload.get("merged_fragment")
            mode = payload.get("mode")
            if isinstance(words, (int, float)):
                self._runtime_segment_words = int(words)
            if isinstance(duration, (int, float)):
                self._runtime_segment_duration_sec = float(duration)
            if isinstance(merged_fragment, bool):
                self._runtime_segment_merged = merged_fragment
            if isinstance(mode, str) and mode:
                self._runtime_vad_mode = mode

            if (
                self._runtime_segment_words is not None
                and self._runtime_segment_duration_sec is not None
            ):
                is_short_fragment = (
                    self._runtime_segment_words <= 3
                    and self._runtime_segment_duration_sec <= 1.9
                    and (not self._runtime_segment_merged)
                )
                self._segment_quality_history.append(1 if is_short_fragment else 0)
                if self._segment_quality_history:
                    self._runtime_short_fragment_ratio = (
                        sum(self._segment_quality_history) / len(self._segment_quality_history)
                    )
        self._refresh_runtime_metrics()

    @Slot(str)
    def _on_status_changed(self, status: str):
        """更新状态栏"""
        if status == "Stopped":
            self._stop_request_seq += 1
            self._start_btn.setText(trans("start"))
            self._stop_btn.setEnabled(False)
            self._start_btn.setEnabled(True)
            self._model_combo.setEnabled(True)
            self._latency_combo.setEnabled(True)
            self._vad_mode_combo.setEnabled(True)
            self._device_combo.setEnabled(True)
            self._lang_combo.setEnabled(True)
            self._src_lang_combo.setEnabled(True)
        elif status == "Listening...":
            self._start_btn.setText(trans("listening"))
        elif status == "Stopping...":
            self._start_btn.setText(trans("stopping"))

        status_map = {
            "Listening...": trans("status_listening"),
            "Transcribing...": trans("status_transcribing"),
            "Translating...": trans("status_translating"),
            "Ready": trans("ready"),
            "Stopping...": trans("status_stopping"),
            "Stopped": trans("stopped"),
            "Loading models...": trans("status_loading_models"),
            "Loading VAD model...": trans("status_loading_vad"),
            "Loading translator (google)...": trans("status_loading_translator_google"),
            "Loading translator (argos)...": trans("status_loading_translator_argos"),
            "Loading translator (openai)...": trans("status_loading_translator_openai"),
        }
        # Try exact match first, then partial
        display = status_map.get(status)
        if display is None:
            if "Loading Whisper" in status:
                display = trans("status_loading_whisper")
            elif "Loading" in status:
                display = f"⏳ {status}"  # Fallback for other loading messages
            else:
                display = f"● {status}"  # Generic status
        profile_key = self._latency_combo.currentData() or LATENCY_PROFILE_DEFAULT
        self._status_label.setText(
            f"{display} 路 {trans('profile_short')}: {self._profile_display_name(profile_key)}"
        )
        self._status_label.setStyleSheet(f"color: {COLORS['cyan']}; font-weight: 700;")

    @Slot(str)
    def _on_error(self, error: str):
        """显示错误"""
        self._status_label.setText(f"❌ {trans('error')}: {error}")
        self._status_label.setStyleSheet(f"color: {COLORS['error']}; font-weight: 700;")
        self._log_text.append(
            f'<span style="color: {COLORS["error"]}; font-weight: 700;">{trans("error")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
            f'<span style="color: {COLORS["error"]};">{error}</span>'
        )
        logger.error(error)
        QMessageBox.critical(self, trans("error"), error)


    @Slot(str)
    def _on_translate_engine_changed(self, _engine_text: str):
        """切换翻译引擎"""
        engine = self._translate_combo.currentData()
        if engine == "__openai_disabled__":
            return
        if not engine:
            engine = self._translate_combo.currentText()
        self._runtime_engine = engine
        self._refresh_runtime_metrics()
        if self._pipeline and self._is_initialized:
            try:
                self._pipeline.change_translate_engine(engine)
                msg = trans("translate_engine_changed", engine=engine)
                system_tag = trans("system")
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{system_tag}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
                    f'<span style="color: {COLORS["text_secondary"]};">{msg}</span>'
                )
            except Exception as e:
                self._on_error(trans("switch_failed", error=e))

    @Slot(int)
    def _on_latency_profile_changed(self, _index: int):
        """切换延迟预设。"""
        profile_key = self._latency_combo.currentData()
        if not profile_key:
            return
        self._runtime_profile_key = profile_key
        self._refresh_runtime_metrics()

        if self._pipeline and self._is_initialized:
            try:
                self._pipeline.change_latency_profile(profile_key)
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{trans("system")}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
                    f'<span style="color: {COLORS["text_secondary"]};">'
                    f'{trans("latency_profile_changed", profile=profile_key)}</span>'
                )
            except Exception as e:
                self._on_error(trans("switch_failed", error=e))

    @Slot(int)
    def _on_vad_mode_changed(self, _index: int):
        mode_key = self._vad_mode_combo.currentData() or VAD_MODE_DEFAULT
        self._runtime_vad_mode = mode_key
        self._refresh_runtime_metrics()

        if self._pipeline and self._is_initialized:
            try:
                self._pipeline.change_vad_mode(mode_key)
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{trans("system")}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
                    f'<span style="color: {COLORS["text_secondary"]};">'
                    f'{trans("vad_mode_changed", mode=self._vad_mode_display_name(mode_key))}</span>'
                )
            except Exception as e:
                self._on_error(trans("switch_failed", error=e))
    @Slot(object)
    def _on_engine_fallback(self, payload: object):
        """显示翻译引擎回退信息。"""
        if not isinstance(payload, dict):
            return
        from_engine = payload.get("from_engine")
        to_engine = payload.get("to_engine")
        if not from_engine or not to_engine:
            return
        msg = trans("fallback_notice", from_engine=from_engine, to_engine=to_engine)
        self._runtime_engine = to_engine
        self._refresh_runtime_metrics()
        self._status_label.setText(f"❌ {msg}")
        self._status_label.setStyleSheet(f"color: {COLORS['warning']}; font-weight: 700;")
        self._log_text.append(
            f'<span style="color: {COLORS["warning"]}; font-weight: 700;">{trans("system")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
            f'<span style="color: {COLORS["warning"]};">{msg}</span>'
        )

    @Slot(str)
    def _on_source_lang_changed(self, lang_name: str):
        """切换识别语言（源语言）"""
        try:
            self._sync_model_to_source_language(
                lang_name,
                apply_runtime=bool(self._pipeline and self._is_initialized),
                announce=True,
            )
        except Exception as e:
            self._on_error(trans("switch_failed", error=e))
            return

        if self._pipeline and self._is_initialized:
            try:
                code = SOURCE_LANGUAGES.get(lang_name)
                self._pipeline.change_source_language(code)
                msg = trans("source_lang_changed", lang=lang_name)
                system_tag = trans("system")
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{system_tag}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
                    f'<span style="color: {COLORS["text_secondary"]};">{msg}</span>'
                )
            except Exception as e:
                self._on_error(trans("switch_failed", error=e))

    @Slot(str)
    def _on_target_lang_changed(self, lang_name: str):
        """切换目标语言"""
        if self._pipeline and self._is_initialized:
            try:
                self._pipeline.change_target_language(lang_name)
                msg = trans("target_lang_changed", lang=lang_name)
                system_tag = trans("system")
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{system_tag}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> 路 </span>'
                    f'<span style="color: {COLORS["text_secondary"]};">{msg}</span>'
                )
            except Exception as e:
                self._on_error(trans("switch_failed", error=e))

    @Slot(str)
    def _on_ui_lang_dropdown_changed(self, ui_lang: str):
        if get_language() != ui_lang:
            set_language(ui_lang)
            self._retranslate_ui()
            self._overlay.retranslate_ui()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_responsive_mode()

    def closeEvent(self, event: QCloseEvent):
        """关闭窗口 — 停止流水线并关闭字幕浮窗。"""
        if self._pipeline and self._pipeline.is_running:
            self._pipeline.stop()
        if self._overlay:
            self._overlay.close()
        event.accept()
