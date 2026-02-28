"""
控制面板 — 主应用窗口
高级 UI，毛玻璃卡片，渐变高光，实时转录日志。
"""

import logging
import threading
from typing import Optional

from PySide6.QtCore import Qt, Slot, QSize, QTimer
from PySide6.QtGui import QIcon, QFont, QCloseEvent, QLinearGradient, QColor, QPainter, QAction
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QComboBox, QPushButton,
    QTextEdit, QStatusBar, QApplication,
    QMessageBox, QSizePolicy, QFrame, QSpacerItem,
    QMenu,
)

from ui.i18n import trans, set_language, get_language, LANG_EN, LANG_ZH

from audio.capture import get_audio_devices
from config import (
    WHISPER_MODEL_SIZES,
    WHISPER_DEFAULT_MODEL,
    TRANSLATE_ENGINES,
    TRANSLATE_DEFAULT_ENGINE,
    TARGET_LANGUAGES,
    TARGET_LANG_DEFAULT,
    SOURCE_LANGUAGES,
    SOURCE_LANG_DEFAULT,
    UI_SUBTITLE_FONT_SIZE,
    UI_SUBTITLE_MIN_FONT_SIZE,
    UI_SUBTITLE_MAX_FONT_SIZE,
)
from pipeline import TranslationPipeline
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

    def __init__(self):
        super().__init__()

        self._pipeline: Optional[TranslationPipeline] = None
        self._overlay: Optional[SubtitleOverlay] = None
        self._is_initialized = False

        self._setup_window()
        self._setup_ui()
        self._retranslate_ui()
        self._setup_pipeline()
        self._connect_signals()
        self._apply_styles()

        self._refresh_devices()
        self._start_btn.setEnabled(True)


    def _setup_window(self):
        """配置主窗口"""
        self.setWindowTitle(trans("app_title"))
        self.setMinimumSize(540, 960)
        self.resize(580, 1000)

    def _setup_ui(self):
        """构建高级 UI 组件"""
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(8)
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
        self._lang_menu.setStyleSheet("""
            QMenu {
                background-color: #1a1b26;
                color: #a9b1d6;
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 6px;
                padding: 4px;
            }
            QMenu::item {
                padding: 6px 24px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: rgba(124, 92, 252, 0.3);
                color: #ffffff;
            }
        """)
        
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

        
        # We save labels/buttons to self so we can dynamically retranslate them later.
        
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
            "base": trans("model_base_tooltip"),
            "small": trans("model_small_tooltip"),
            "medium": trans("model_medium_tooltip"),
            "large-v3": trans("model_large_tooltip"),
        }
        
        for model in WHISPER_MODEL_SIZES:
            self._model_combo.addItem(model)
            index = self._model_combo.count() - 1
            self._model_combo.setItemData(index, model_tooltips.get(model, ""), Qt.ItemDataRole.ToolTipRole)
            
        self._model_combo.setCurrentText(WHISPER_DEFAULT_MODEL)
        model_row.addWidget(self._model_combo)
        engine_layout.addLayout(model_row)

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
        self._translate_combo.addItems(TRANSLATE_ENGINES)
        self._translate_combo.setCurrentText(TRANSLATE_DEFAULT_ENGINE)
        self._translate_combo.currentTextChanged.connect(self._on_translate_engine_changed)
        translate_row.addWidget(self._translate_combo)
        engine_layout.addLayout(translate_row)
        
        # 提示信息
        self._engine_info = QLabel(trans("engine_info"))
        self._engine_info.setObjectName("subtitleInfo")
        self._engine_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._engine_info.setWordWrap(True)
        engine_layout.addWidget(self._engine_info)

        layout.addWidget(self._engine_group)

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

        layout.addLayout(control_row)

        # ── 实时转录日志 ──
        self._log_group = QGroupBox()
        log_layout = QVBoxLayout(self._log_group)
        log_layout.setSpacing(4)

        self._log_text = QTextEdit()
        self._log_text.setReadOnly(True)
        self._log_text.setMinimumHeight(180)
        log_layout.addWidget(self._log_text)

        layout.addWidget(self._log_group)

        # ── 状态栏 ──
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._status_label = QLabel()
        self._status_label.setObjectName("statusLabel")
        self._status_bar.addPermanentWidget(self._status_label)

    def _retranslate_ui(self):
        """Update all text in the UI dynamically when language changes."""
        self.setWindowTitle(trans("app_title"))
        self._title_label.setText(trans("app_name"))
        self._subtitle_label.setText(trans("app_subtitle"))
        self._audio_group.setTitle(f"  {trans('audio_source')}")
        self._device_label.setText(trans("device"))
        self._refresh_btn.setToolTip(trans("refresh_tooltip"))
        self._engine_group.setTitle(f"  {trans('engine_settings')}")
        self._model_label.setText(trans("recognition_model"))
        self._src_lang_label.setText(trans("source_lang"))
        self._tgt_lang_label.setText(trans("target_lang"))
        self._trans_label.setText(trans("translate_engine"))
        self._ui_lang_btn.setToolTip(trans("ui_language"))
        self._engine_info.setText(trans("engine_info"))
        
        # Adjust label widths based on language to align combo boxes
        label_width = 60 if get_language() == LANG_ZH else 115
        self._device_label.setFixedWidth(label_width)
        self._model_label.setFixedWidth(label_width)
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
        """连接流水线信号到 UI 槽"""
        self._pipeline.subtitle_ready.connect(self._on_subtitle_ready)
        self._pipeline.original_text.connect(self._on_original_text)
        self._pipeline.status_changed.connect(self._on_status_changed)
        self._pipeline.error_occurred.connect(self._on_error)

    def _apply_styles(self):
        """应用高级主题样式。"""
        self.setStyleSheet(MAIN_WINDOW_STYLE)

    def _refresh_devices(self):
        """刷新音频设备列表。"""
        self._device_combo.clear()
        devices = get_audio_devices()
        self._devices = devices

        mic_devices = [d for d in devices if not d["is_loopback"]]
        loopback_devices = [d for d in devices if d["is_loopback"]]

        if loopback_devices:
            for dev in loopback_devices:
                self._device_combo.addItem(
                    f"🔊  {dev['name']}",
                    userData=(dev["index"], True),
                )

        for dev in mic_devices:
            self._device_combo.addItem(
                f"🎤  {dev['name']}",
                userData=(dev["index"], False),
            )

        if loopback_devices:
            self._device_combo.setCurrentIndex(0)
        elif devices:
            self._device_combo.setCurrentIndex(0)

    # ─── 槽函数 ──────────────────────────────────────────────

    @Slot()
    def _on_start(self):
        """启动流水线"""
        device_index = None
        is_loopback = False
        if self._device_combo.currentIndex() >= 0:
            data = self._device_combo.currentData()
            if data is not None:
                device_index, is_loopback = data

        model_size = self._model_combo.currentText()
        translate_engine = self._translate_combo.currentText()
        target_lang = self._lang_combo.currentText()
        
        # Get source language whisper code from dict
        source_lang_name = self._src_lang_combo.currentText()
        source_lang = SOURCE_LANGUAGES.get(source_lang_name)

        self._start_btn.setEnabled(False)
        self._model_combo.setEnabled(False)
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
                    )
                    self._is_initialized = True
                self._pipeline.start(device_index=device_index, is_loopback=is_loopback)
            except Exception as e:
                self._pipeline.error_occurred.emit(str(e))
                self._start_btn.setEnabled(True)
                self._model_combo.setEnabled(True)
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
        self._start_btn.setText(trans("stopping"))
        # Re-enable controls immediately
        self._start_btn.setEnabled(True)
        self._model_combo.setEnabled(True)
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

    @Slot(str)
    def _on_subtitle_ready(self, text: str):
        """处理中文字幕"""
        self._overlay.update_subtitle(text)
        self._log_text.append(
            f'<span style="color: {COLORS["accent_light"]}; font-weight: 700;">{trans("chinese")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> · </span>'
            f'<span style="color: {COLORS["text_primary"]};">{text}</span>'
        )
        self._log_text.ensureCursorVisible()

    @Slot(str)
    def _on_original_text(self, text: str):
        """处理英文原文"""
        self._overlay.update_original(text)
        self._log_text.append(
            f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{trans("english")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> · </span>'
            f'<span style="color: {COLORS["text_secondary"]};">{text}</span>'
        )
        self._log_text.ensureCursorVisible()

    @Slot(str)
    def _on_status_changed(self, status: str):
        """更新状态栏"""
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
        }
        # Try exact match first, then partial
        display = status_map.get(status)
        if display is None:
            if "Loading Whisper" in status:
                display = trans("status_loading_whisper")
            elif "Loading" in status:
                display = f"⏳  {status}" # Fallback for other loading messages
            else:
                display = f"•  {status}" # Generic status
        self._status_label.setText(display)
        self._status_label.setStyleSheet(f"color: {COLORS['cyan']}; font-weight: 700;")

    @Slot(str)
    def _on_error(self, error: str):
        """显示错误"""
        self._status_label.setText(f"⚠  {trans('error')}: {error}")
        self._status_label.setStyleSheet(f"color: {COLORS['error']}; font-weight: 700;")
        self._log_text.append(
            f'<span style="color: {COLORS["error"]}; font-weight: 700;">{trans("error")}</span>'
            f'<span style="color: {COLORS["text_muted"]};"> · </span>'
            f'<span style="color: {COLORS["error"]};">{error}</span>'
        )
        logger.error(error)
        QMessageBox.critical(self, trans("error"), error)


    @Slot(str)
    def _on_translate_engine_changed(self, engine: str):
        """切换翻译引擎"""
        if self._pipeline and self._is_initialized:
            try:
                self._pipeline.change_translate_engine(engine)
                msg = trans("translate_engine_changed", engine=engine)
                system_tag = trans("system")
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{system_tag}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> · </span>'
                    f'<span style="color: {COLORS["text_secondary"]};">{msg}</span>'
                )
            except Exception as e:
                self._on_error(trans("switch_failed", error=e))

    @Slot(str)
    def _on_source_lang_changed(self, lang_name: str):
        """切换识别语言（源语言）"""
        if self._pipeline and self._is_initialized:
            try:
                code = SOURCE_LANGUAGES.get(lang_name)
                self._pipeline.change_source_language(code)
                msg = trans("source_lang_changed", lang=lang_name)
                system_tag = trans("system")
                self._log_text.append(
                    f'<span style="color: {COLORS["cyan"]}; font-weight: 700;">{system_tag}</span>'
                    f'<span style="color: {COLORS["text_muted"]};"> · </span>'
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
                    f'<span style="color: {COLORS["text_muted"]};"> · </span>'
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

    def closeEvent(self, event: QCloseEvent):
        """关闭窗口 — 停止流水线并关闭字幕浮窗。"""
        if self._pipeline and self._pipeline.is_running:
            self._pipeline.stop()
        if self._overlay:
            self._overlay.close()
        event.accept()
