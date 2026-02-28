"""
Configuration constants and defaults for the Real-Time Translation application.
"""

# ─── Audio Settings ───────────────────────────────────────────────
AUDIO_SAMPLE_RATE = 16000        # Whisper requires 16kHz
AUDIO_CHANNELS = 1               # Mono
AUDIO_BLOCK_DURATION_MS = 30     # Duration of each audio block in ms
AUDIO_DTYPE = "float32"

# ─── VAD Settings ─────────────────────────────────────────────────
VAD_THRESHOLD = 0.5              # Speech probability threshold (0.0 - 1.0)
VAD_MIN_SPEECH_DURATION_MS = 250 # Minimum speech duration to trigger transcription
VAD_MIN_SILENCE_DURATION_MS = 800  # Silence duration to finalize a speech segment
VAD_WINDOW_SIZE_SAMPLES = 512    # Silero VAD expects 512 samples at 16kHz

# ─── Whisper STT Settings ────────────────────────────────────────
WHISPER_MODEL_SIZES = ["tiny", "base", "small", "medium", "large-v3"]
WHISPER_DEFAULT_MODEL = "base"
WHISPER_LANGUAGE = "en"  # Default 'en' back for stability; None = auto-detect
WHISPER_BEAM_SIZE = 5
WHISPER_BEST_OF = 5

# Accumulate audio before sending to Whisper (seconds)
WHISPER_MIN_AUDIO_LENGTH_SEC = 1.0
WHISPER_MAX_AUDIO_LENGTH_SEC = 10.0

# ─── Translation Settings ────────────────────────────────────────
# Translation engine options
TRANSLATE_ENGINE_GOOGLE = "google"
TRANSLATE_ENGINE_ARGOS = "argos"
TRANSLATE_ENGINES = [TRANSLATE_ENGINE_GOOGLE, TRANSLATE_ENGINE_ARGOS]
TRANSLATE_DEFAULT_ENGINE = TRANSLATE_ENGINE_GOOGLE

# Source language options: display_name → whisper_code
SOURCE_LANGUAGES = {
    "Auto-Detect / 自动检测 (Slower)": None,
    "English": "en",
    "中文": "zh",
    "日本語": "ja",
    "한국어": "ko",
    "Français": "fr",
    "Español": "es",
    "Deutsch": "de",
    "Русский": "ru",
}
SOURCE_LANG_DEFAULT = "English"

# Target language options: display_name → (google_code, argos_code)
TARGET_LANGUAGES = {
    "中文": ("zh-CN", "zh"),
    "English": ("en", "en"),
    "日本語": ("ja", "ja"),
    "한국어": ("ko", "ko"),
    "Français": ("fr", "fr"),
    "Español": ("es", "es"),
    "Deutsch": ("de", "de"),
    "Русский": ("ru", "ru"),
    "Português": ("pt", "pt"),
    "العربية": ("ar", "ar"),
}
TARGET_LANG_DEFAULT = "中文"

# ─── UI Settings ──────────────────────────────────────────────────
UI_SUBTITLE_FONT_SIZE = 28
UI_SUBTITLE_FONT_FAMILY = "Microsoft YaHei"
UI_SUBTITLE_MIN_FONT_SIZE = 14
UI_SUBTITLE_MAX_FONT_SIZE = 72
UI_SUBTITLE_BG_OPACITY = 180     # 0-255, background transparency
UI_SUBTITLE_TEXT_COLOR = "#FFFFFF"
UI_SUBTITLE_BG_COLOR = "#1A1A2E"
UI_SUBTITLE_ACCENT_COLOR = "#E94560"
UI_SUBTITLE_WIDTH = 900
UI_SUBTITLE_HEIGHT = 120
UI_SUBTITLE_MARGIN = 20

# ─── Pipeline Settings ───────────────────────────────────────────
PIPELINE_AUDIO_QUEUE_MAXSIZE = 100
PIPELINE_TEXT_QUEUE_MAXSIZE = 50
