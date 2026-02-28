"""
Internationalization (i18n) support for the UI.
Provides a simple dictionary-based translation system.
"""

# Available UI languages
LANG_EN = "English"
LANG_ZH = "中文"

# Current language state
_current_lang = LANG_EN

TRANSLATIONS = {
    LANG_EN: {
        "app_title": "Real-Time EN → CN Translator",
        "audio_source": "Audio Source",
        "device": "Device",
        "engine_settings": "Engine Settings",
        "recognition_model": "Whisper Model",
        "source_lang": "Spoken Lang",
        "target_lang": "Target Lang",
        "translate_engine": "Translator",
        "start": "▶ Start",
        "stop": "■ Stop",
        "listening": "Listening...",
        "stopping": "Stopping...",
        "stopped": "Stopped",
        "loading_models": "Loading models...",
        "loading_vad": "Loading VAD model...",
        "loading_whisper": "Loading Whisper ({model})...",
        "loading_translator": "Loading translator ({engine})...",
        "ready": "Ready",
        "init_failed": "Initialization failed: {error}",
        "switch_failed": "Switch failed: {error}",
        "translate_engine_changed": "Translator switched to {engine}",
        "target_lang_changed": "Target language switched to {lang}",
        "source_lang_changed": "Spoken language switched to {lang}",
        "log_placeholder": "Transcriptions and translations will appear here...",
        "system": "System",
        "speaker": "Speaker",
        "refresh_tooltip": "Refresh device list",
        "overlay_placeholder": "Listening...",
        "ui_language": "UI Language",
        "app_name": "Real-Time Translator",
        "app_subtitle": "English Voice → Chinese Subtitles  ·  Powered by Whisper AI",
        "engine_info": "google = Online (Best Quality) · argos = Offline (Local)",
        "realtime_transcript": "Real-Time Transcript",
        "model_tiny_tooltip": "tiny (39M) - ⚡Fastest, Average accuracy. Good for low-end PCs",
        "model_base_tooltip": "base (74M) - ⚡Very fast, Decent accuracy",
        "model_small_tooltip": "small (244M) - ⚡Fast, Good accuracy (★ Recommended)",
        "model_medium_tooltip": "medium (769M) - Normal speed, High accuracy (Requires 5GB+ VRAM)",
        "model_large_tooltip": "large-v3 (1550M) - 🐢Slowest, Extreme accuracy (Requires 10GB+ VRAM)",
        "error": "Error",
        "chinese": "Chinese",
        "english": "English",
        "status_listening": "🎧 Listening...",
        "status_transcribing": "⚡ Transcribing...",
        "status_translating": "🌐 Translating...",
        "status_stopping": "⏹ Stopping...",
        "status_loading_models": "⏳ Loading models...",
        "status_loading_vad": "⏳ Loading VAD model...",
        "status_loading_translator_google": "⏳ Loading Google translator...",
        "status_loading_translator_argos": "⏳ Loading offline translator...",
        "status_loading_whisper": "⏳ Loading Whisper model...",
    },
    LANG_ZH: {
        "app_title": "实时翻译器 — 英文 → 中文",
        "audio_source": "音频源",
        "device": "设备",
        "engine_settings": "引擎设置",
        "recognition_model": "识别模型",
        "source_lang": "识别语言",
        "target_lang": "翻译语言",
        "translate_engine": "翻译引擎",
        "start": "▶ 开始监听",
        "stop": "■ 停止",
        "listening": "正在监听...",
        "stopping": "正在停止...",
        "stopped": "已停止",
        "loading_models": "正在加载模型...",
        "loading_vad": "正在加载 VAD 模型...",
        "loading_whisper": "正在加载 Whisper ({model})...",
        "loading_translator": "正在加载翻译器 ({engine})...",
        "ready": "就绪",
        "init_failed": "初始化失败: {error}",
        "switch_failed": "切换失败: {error}",
        "translate_engine_changed": "已切换到 {engine} 翻译引擎",
        "target_lang_changed": "目标语言已切换为 {lang}",
        "source_lang_changed": "识别语言已切换为 {lang}",
        "log_placeholder": "转录和翻译内容将显示在此处...",
        "system": "系统",
        "speaker": "发音人",
        "refresh_tooltip": "刷新设备列表",
        "overlay_placeholder": "正在听...",
        "ui_language": "界面语言",
        "app_name": "实时翻译器",
        "app_subtitle": "英文语音 → 中文字幕  ·  Powered by Whisper AI",
        "engine_info": "google = 在线（质量最佳） · argos = 离线（本地运行）",
        "realtime_transcript": "实时转录",
        "model_tiny_tooltip": "tiny (39M参数) - ⚡极速，精确度一般，适合低配电脑",
        "model_base_tooltip": "base (74M参数) - ⚡很快，精确度尚可（基本够用）",
        "model_small_tooltip": "small (244M参数) - ⚡较快，精确度良好（★强烈推荐）",
        "model_medium_tooltip": "medium (769M参数) - 速度一般，精确度很高（需 5GB 以上显存）",
        "model_large_tooltip": "large-v3 (1550M参数) - 🐢最慢，极度精准（需 10GB 以上显存）",
        "error": "错误",
        "chinese": "中文",
        "english": "英文",
        "status_listening": "🎧 正在监听...",
        "status_transcribing": "⚡ 正在识别...",
        "status_translating": "🌐 正在翻译...",
        "status_stopping": "⏹ 正在停止...",
        "status_loading_models": "⏳ 正在加载模型...",
        "status_loading_vad": "⏳ 正在加载 VAD 模型...",
        "status_loading_translator_google": "⏳ 正在加载在线翻译引擎...",
        "status_loading_translator_argos": "⏳ 正在加载离线翻译引擎...",
        "status_loading_whisper": "⏳ 正在加载 Whisper 模型...",
    }
}

def set_language(lang: str):
    """Set the global UI language."""
    global _current_lang
    if lang in TRANSLATIONS:
        _current_lang = lang

def get_language() -> str:
    return _current_lang

def trans(key: str, **kwargs) -> str:
    """
    Get translated string for the given key in the current language.
    If kwargs are provided, formats the string with them.
    """
    lang_dict = TRANSLATIONS.get(_current_lang, TRANSLATIONS[LANG_EN])
    text = lang_dict.get(key, key)
    
    if kwargs and isinstance(text, str):
        try:
            return text.format(**kwargs)
        except KeyError:
            return text
            
    return text
