"""
Qt Stylesheets for the application.
Premium dark theme with glassmorphism-inspired effects,
curated HSL color palette, and modern micro-interactions.

Design inspiration: macOS Ventura, Spotify, Arc Browser, Linear App
"""

# ─── Curated Color Palette ────────────────────────────────────────
# Based on a harmonious HSL palette with violet/indigo accent
COLORS = {
    # Backgrounds — deep space-grade blacks with subtle blue undertone
    "bg_primary":     "#0B0D17",      # Deepest background
    "bg_secondary":   "#111425",      # Slightly lifted
    "bg_card":        "rgba(22, 27, 52, 0.85)",  # Glass card with translucency
    "bg_card_solid":  "#161B34",      # Solid fallback
    "bg_elevated":    "#1C2140",      # Elevated surfaces
    "bg_input":       "#0E1128",      # Sunken input fields
    "bg_hover":       "#1E2448",      # Hover state

    # Accent — vibrant violet-cyan gradient feel
    "accent":         "#7C5CFC",      # Primary violet
    "accent_light":   "#9D85FF",      # Lighter violet
    "accent_dark":    "#5B3DD4",      # Pressed violet
    "accent_glow":    "rgba(124, 92, 252, 0.25)",  # Glow effect
    "accent_subtle":  "rgba(124, 92, 252, 0.12)",  # Subtle tint

    # Secondary accent — cyan/teal
    "cyan":           "#06D6A0",      # Fresh cyan-green
    "cyan_glow":      "rgba(6, 214, 160, 0.20)",

    # Status colors
    "success":        "#06D6A0",
    "warning":        "#FFD166",
    "error":          "#EF476F",
    "info":           "#118AB2",

    # Text hierarchy
    "text_primary":   "#F0F0FF",      # Pure white with cool tint
    "text_secondary": "#8B8FA8",      # Muted lavender
    "text_muted":     "#4A4E6A",      # Very muted
    "text_accent":    "#B8A9FF",      # Accent-tinted text

    # Borders and dividers
    "border":         "rgba(255, 255, 255, 0.06)",
    "border_subtle":  "rgba(255, 255, 255, 0.03)",
    "border_focus":   "#7C5CFC",
    "border_glow":    "rgba(124, 92, 252, 0.40)",

    # Glass effect
    "glass":          "rgba(255, 255, 255, 0.04)",
    "glass_border":   "rgba(255, 255, 255, 0.08)",
    "glass_strong":   "rgba(255, 255, 255, 0.07)",

    # Shadows
    "shadow":         "rgba(0, 0, 0, 0.5)",
    "shadow_accent":  "rgba(124, 92, 252, 0.15)",
}


# ─── Main Window Stylesheet ─────────────────────────────────────
MAIN_WINDOW_STYLE = f"""
/* ═══ Global ═══ */
QMainWindow {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:1,
        stop:0.0 {COLORS['bg_primary']},
        stop:0.5 #0D1020,
        stop:1.0 #100E22
    );
}}

QWidget {{
    color: {COLORS['text_primary']};
    font-family: "Segoe UI Variable", "Segoe UI", "Microsoft YaHei UI", "SF Pro Display", sans-serif;
    font-size: 13px;
}}

/* ═══ Glass Cards (QGroupBox) ═══ */
QGroupBox {{
    background-color: {COLORS['bg_card']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 16px;
    margin-top: 24px;
    padding: 24px 20px 20px 20px;
    font-weight: 600;
    font-size: 13px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 6px 16px;
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 {COLORS['accent']},
        stop:1 #9D85FF
    );
    border-radius: 10px;
    color: {COLORS['text_primary']};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.5px;
    left: 14px;
    top: 2px;
}}

/* ═══ Primary Buttons ═══ */
QPushButton {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:1,
        stop:0 {COLORS['accent']},
        stop:1 {COLORS['accent_light']}
    );
    color: {COLORS['text_primary']};
    border: none;
    border-radius: 12px;
    padding: 12px 28px;
    font-weight: 700;
    font-size: 14px;
    min-height: 22px;
    letter-spacing: 0.3px;
}}
QPushButton:hover {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:1,
        stop:0 {COLORS['accent_light']},
        stop:1 #B8A9FF
    );
}}
QPushButton:pressed {{
    background-color: {COLORS['accent_dark']};
}}
QPushButton:disabled {{
    background-color: {COLORS['bg_elevated']};
    color: {COLORS['text_muted']};
    border: 1px solid {COLORS['border']};
}}

/* Stop button — outlined danger style */
QPushButton#stopButton {{
    background: transparent;
    border: 2px solid {COLORS['error']};
    color: {COLORS['error']};
}}
QPushButton#stopButton:hover {{
    background-color: rgba(239, 71, 111, 0.15);
    border-color: #FF6B8A;
    color: #FF6B8A;
}}
QPushButton#stopButton:pressed {{
    background-color: rgba(239, 71, 111, 0.25);
}}
QPushButton#stopButton:disabled {{
    background: transparent;
    border: 1px solid {COLORS['border']};
    color: {COLORS['text_muted']};
}}

/* Refresh button — ghost style */
QPushButton#refreshButton {{
    background-color: {COLORS['glass_strong']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 10px;
    font-size: 16px;
    padding: 0;
}}
QPushButton#refreshButton:hover {{
    background-color: {COLORS['accent_subtle']};
    border-color: {COLORS['accent']};
}}

/* ═══ Combo Boxes (Dropdown Selectors) ═══ */
QComboBox {{
    background-color: {COLORS['bg_input']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 10px;
    padding: 10px 14px;
    min-height: 22px;
    font-size: 13px;
    selection-background-color: {COLORS['accent']};
}}
QComboBox:hover {{
    border-color: {COLORS['accent']};
    background-color: {COLORS['bg_hover']};
}}
QComboBox:focus {{
    border-color: {COLORS['accent']};
    border-width: 2px;
}}
QComboBox::drop-down {{
    border: none;
    padding-right: 12px;
    width: 24px;
}}
QComboBox::down-arrow {{
    image: none;
    border: none;
    width: 0;
    height: 0;
}}
QComboBox QAbstractItemView {{
    background-color: {COLORS['bg_card_solid']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 10px;
    selection-background-color: {COLORS['accent']};
    selection-color: white;
    padding: 6px;
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    padding: 8px 12px;
    border-radius: 6px;
    min-height: 28px;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: {COLORS['accent_subtle']};
}}

/* ═══ Sliders ═══ */
QSlider::groove:horizontal {{
    height: 6px;
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 {COLORS['bg_input']},
        stop:1 {COLORS['bg_elevated']}
    );
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: qradialgradient(
        cx:0.5, cy:0.5, radius:0.5,
        fx:0.5, fy:0.3,
        stop:0 white,
        stop:0.3 {COLORS['accent_light']},
        stop:1 {COLORS['accent']}
    );
    width: 20px;
    height: 20px;
    margin: -7px 0;
    border-radius: 10px;
    border: 2px solid {COLORS['accent_dark']};
}}
QSlider::handle:horizontal:hover {{
    border-color: {COLORS['accent_light']};
    width: 22px;
    height: 22px;
    margin: -8px 0;
    border-radius: 11px;
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 {COLORS['accent']},
        stop:1 {COLORS['accent_light']}
    );
    border-radius: 3px;
}}

/* ═══ Labels ═══ */
QLabel {{
    color: {COLORS['text_secondary']};
    font-size: 13px;
    background: transparent;
}}
QLabel#titleLabel {{
    color: {COLORS['text_primary']};
    font-size: 26px;
    font-weight: 800;
    letter-spacing: -0.5px;
    padding: 8px 0;
}}
QLabel#subtitleInfo {{
    color: {COLORS['text_muted']};
    font-size: 11px;
    letter-spacing: 0.3px;
}}
QLabel#statusLabel {{
    color: {COLORS['cyan']};
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.5px;
}}
QLabel#sectionLabel {{
    color: {COLORS['text_accent']};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    text-transform: uppercase;
}}

/* ═══ Text Areas (Log) ═══ */
QTextEdit, QPlainTextEdit {{
    background-color: {COLORS['bg_input']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 12px;
    padding: 12px;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    line-height: 1.5;
    selection-background-color: {COLORS['accent_subtle']};
}}
QTextEdit:focus, QPlainTextEdit:focus {{
    border-color: {COLORS['accent']};
}}

/* ═══ Status Bar ═══ */
QStatusBar {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:0,
        stop:0 {COLORS['bg_card_solid']},
        stop:1 {COLORS['bg_secondary']}
    );
    color: {COLORS['text_secondary']};
    border-top: 1px solid {COLORS['border']};
    font-size: 12px;
    padding: 4px 8px;
    min-height: 24px;
}}

/* ═══ Scroll Bars — Ultra-thin modern ═══ */
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    border-radius: 3px;
    margin: 4px 2px;
}}
QScrollBar::handle:vertical {{
    background-color: {COLORS['glass_strong']};
    border-radius: 3px;
    min-height: 40px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {COLORS['text_muted']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
    background: transparent;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 6px;
    border-radius: 3px;
}}
QScrollBar::handle:horizontal {{
    background-color: {COLORS['glass_strong']};
    border-radius: 3px;
    min-width: 40px;
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {COLORS['text_muted']};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
    background: transparent;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

/* ═══ Tooltips ═══ */
QToolTip {{
    background-color: {COLORS['bg_elevated']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}}
"""


# ─── Subtitle Overlay Stylesheet ────────────────────────────────
def get_subtitle_style(font_size: int = 28, bg_opacity: int = 200) -> str:
    return f"""
    QLabel#subtitleText {{
        color: {COLORS['text_primary']};
        font-size: {font_size}px;
        font-family: "Microsoft YaHei UI", "Segoe UI Variable", "SF Pro Display", sans-serif;
        font-weight: 700;
        padding: 16px 28px;
        background: transparent;
        letter-spacing: 0.5px;
    }}
    QLabel#originalText {{
        color: rgba(160, 165, 200, 0.8);
        font-size: {max(13, font_size * 2 // 5)}px;
        font-family: "Segoe UI Variable", "Cascadia Code", sans-serif;
        font-weight: 400;
        padding: 4px 28px 12px 28px;
        background: transparent;
        letter-spacing: 0.2px;
    }}
    """
