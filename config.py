"""Configuration constants and defaults for the Real-Time Translation application."""

# -----------------------------
# Audio Settings
# -----------------------------
AUDIO_SAMPLE_RATE = 16000
AUDIO_CHANNELS = 1
AUDIO_BLOCK_DURATION_MS = 30
AUDIO_DTYPE = "float32"

# -----------------------------
# VAD Settings
# -----------------------------
VAD_THRESHOLD = 0.35
VAD_MIN_SPEECH_DURATION_MS = 250
VAD_MIN_SILENCE_DURATION_MS = 450
VAD_WINDOW_SIZE_SAMPLES = 512
VAD_ENERGY_FALLBACK_RMS = 0.008
VAD_PROB_FLOOR = 0.12
VAD_MAX_SEGMENT_MS = 6500

# Adaptive energy fallback tuning (for loopback/media audio)
VAD_ENERGY_EMA_ALPHA = 0.08
VAD_NOISE_EMA_ALPHA = 0.04
VAD_DYNAMIC_ENERGY_RATIO = 0.30
VAD_DYNAMIC_ENERGY_MIN = 0.0010
VAD_DYNAMIC_ENERGY_MAX = 0.0600
VAD_FALLBACK_NOISE_MULTIPLIER = 2.0

# -----------------------------
# Pipeline segmentation settings
# -----------------------------
PIPELINE_ENERGY_FALLBACK_RMS = 0.009
PIPELINE_ENERGY_FALLBACK_MIN_SEC = 1.2

# No-VAD mode (fixed chunking) tuned for sentence completeness
PIPELINE_NO_VAD_FINAL_SEC = 4.8
PIPELINE_NO_VAD_MIN_SEG_SEC = 2.2
PIPELINE_NO_VAD_PAUSE_MS = 520
PIPELINE_NO_VAD_SILENCE_RMS_RATIO = 0.22
PIPELINE_NO_VAD_SILENCE_RMS_FLOOR = 0.0012
PIPELINE_NO_VAD_ENABLE_CONNECTOR_CUT = True
PIPELINE_NO_VAD_CONNECTOR_MIN_WORDS = 14
PIPELINE_NO_VAD_CONNECTOR_COOLDOWN_MS = 1200
PIPELINE_NO_VAD_SEMANTIC_PROBE_MS = 1500
PIPELINE_NO_VAD_SEMANTIC_TAIL_SEC = 2.8

# Final transcript fragment merge policy (all VAD modes)
PIPELINE_FRAGMENT_MERGE_ENABLED = True
PIPELINE_FRAGMENT_MAX_WORDS = 3
PIPELINE_FRAGMENT_MAX_DURATION_SEC = 1.9
PIPELINE_FRAGMENT_DANGLING_MAX_DURATION_SEC = 3.2
PIPELINE_FRAGMENT_HOLD_MS = 900

# -----------------------------
# Loopback AGC
# -----------------------------
LOOPBACK_AGC_ENABLED = True
LOOPBACK_AGC_TARGET_RMS = 0.07
LOOPBACK_AGC_NOISE_FLOOR = 0.0007
LOOPBACK_AGC_MIN_GAIN = 1.0
LOOPBACK_AGC_MAX_GAIN = 12.0
LOOPBACK_AGC_ATTACK = 0.22

# -----------------------------
# VAD mode options
# -----------------------------
VAD_MODE_STRICT = "strict"
VAD_MODE_HYBRID = "hybrid"
VAD_MODE_DISABLED = "disabled"
VAD_MODE_DEFAULT = VAD_MODE_HYBRID
VAD_MODES = {
    VAD_MODE_STRICT: {
        "label_en": "Strict",
        "label_zh": "严格",
    },
    VAD_MODE_HYBRID: {
        "label_en": "Hybrid",
        "label_zh": "混合（推荐）",
    },
    VAD_MODE_DISABLED: {
        "label_en": "Bypass",
        "label_zh": "关闭（固定分段）",
    },
}

# -----------------------------
# Latency profiles
# -----------------------------
LATENCY_PROFILE_LOW = "low_latency"
LATENCY_PROFILE_BALANCED = "balanced"
LATENCY_PROFILE_HIGH = "high_quality"
LATENCY_PROFILE_DEFAULT = LATENCY_PROFILE_LOW

LATENCY_PROFILES = {
    LATENCY_PROFILE_LOW: {
        "label_en": "Low Latency",
        "label_zh": "低延迟",
        "partial_emit_ms": 220,
        "beam_size": 1,
        "vad_min_silence_ms": 360,
        "vad_max_segment_ms": 4200,
        "rolling_window_sec": 1.4,
    },
    LATENCY_PROFILE_BALANCED: {
        "label_en": "Balanced",
        "label_zh": "均衡",
        "partial_emit_ms": 320,
        "beam_size": 2,
        "vad_min_silence_ms": 560,
        "vad_max_segment_ms": 5600,
        "rolling_window_sec": 2.0,
    },
    LATENCY_PROFILE_HIGH: {
        "label_en": "High Quality",
        "label_zh": "高质量",
        "partial_emit_ms": 800,
        "beam_size": 5,
        "vad_min_silence_ms": 900,
        "vad_max_segment_ms": 7200,
        "rolling_window_sec": 4.0,
    },
}

# -----------------------------
# Whisper settings
# -----------------------------
WHISPER_MODEL_SIZES = [
    "tiny",
    "tiny.en",
    "base",
    "base.en",
    "small",
    "small.en",
    "medium",
    "medium.en",
    "large-v3",
]
WHISPER_DEFAULT_MODEL = "base.en"
WHISPER_LANGUAGE = "en"  # None = auto-detect
WHISPER_BEAM_SIZE = 5
WHISPER_BEST_OF = 5
WHISPER_MIN_AUDIO_LENGTH_SEC = 1.0
WHISPER_MAX_AUDIO_LENGTH_SEC = 10.0
PIPELINE_PARTIAL_MIN_AUDIO_SEC = 0.3

# -----------------------------
# Translation settings
# -----------------------------
TRANSLATE_ENGINE_GOOGLE = "google"
TRANSLATE_ENGINE_ARGOS = "argos"
TRANSLATE_ENGINE_OPENAI = "openai"
TRANSLATE_ENGINES = [
    TRANSLATE_ENGINE_GOOGLE,
    TRANSLATE_ENGINE_ARGOS,
    TRANSLATE_ENGINE_OPENAI,
]
TRANSLATE_DEFAULT_ENGINE = TRANSLATE_ENGINE_GOOGLE
CONTEXT_WINDOW_SIZE = 6

OPENAI_ENABLED = False
OPENAI_MODEL = "gpt-4.1-mini"
OPENAI_TIMEOUT_SEC = 8
OPENAI_MAX_CONTEXT_CHARS = 1800

# Source language options: display_name -> whisper_code
SOURCE_LANGUAGES = {
    "Auto-Detect / 自动检测（较慢）": None,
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

# Target language options: display_name -> (google_code, argos_code)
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

# -----------------------------
# UI settings
# -----------------------------
UI_SUBTITLE_FONT_SIZE = 28
UI_SUBTITLE_FONT_FAMILY = "Microsoft YaHei"
UI_SUBTITLE_MIN_FONT_SIZE = 14
UI_SUBTITLE_MAX_FONT_SIZE = 72
UI_SUBTITLE_BG_OPACITY = 180
UI_SUBTITLE_TEXT_COLOR = "#FFFFFF"
UI_SUBTITLE_BG_COLOR = "#1F2430"
UI_SUBTITLE_ACCENT_COLOR = "#5C8DFF"
UI_SUBTITLE_WIDTH = 900
UI_SUBTITLE_HEIGHT = 120
UI_SUBTITLE_MARGIN = 20

# -----------------------------
# Queue / backpressure settings
# -----------------------------
PIPELINE_AUDIO_QUEUE_MAXSIZE = 100
PIPELINE_TEXT_QUEUE_MAXSIZE = 50
PIPELINE_STT_QUEUE_MAXSIZE = 12
PIPELINE_PARTIAL_SKIP_WHEN_AUDIO_QSIZE = 12
PIPELINE_AUDIO_BACKLOG_HARD_LIMIT = 40
PIPELINE_AUDIO_BACKLOG_RECOVER_TO = 8

# In no-VAD mode, prioritize complete final segments over partial updates.
PIPELINE_NO_VAD_ENABLE_PARTIAL = False
