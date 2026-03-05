"""Qt stylesheets for a comfortable, high-contrast dark UI."""

COLORS = {
    # Surfaces
    "bg_primary": "#10141C",
    "bg_secondary": "#151B26",
    "bg_card": "rgba(25, 32, 44, 0.90)",
    "bg_card_solid": "#1A2230",
    "bg_elevated": "#202A3A",
    "bg_input": "#131A26",
    "bg_hover": "#1C2635",

    # Accent (no purple bias)
    "accent": "#4F8CFF",
    "accent_light": "#7AA8FF",
    "accent_dark": "#3C71D4",
    "accent_glow": "rgba(79, 140, 255, 0.22)",
    "accent_subtle": "rgba(79, 140, 255, 0.14)",

    # Secondary accent
    "cyan": "#2CB9A8",
    "cyan_glow": "rgba(44, 185, 168, 0.20)",

    # Status colors
    "success": "#39B980",
    "warning": "#D6A443",
    "error": "#E06464",
    "info": "#4BA3C7",

    # Text
    "text_primary": "#EEF2F8",
    "text_secondary": "#B3BCCB",
    "text_muted": "#7C879A",
    "text_accent": "#C7D9FF",

    # Borders / glass
    "border": "rgba(255, 255, 255, 0.08)",
    "border_subtle": "rgba(255, 255, 255, 0.04)",
    "border_focus": "#4F8CFF",
    "border_glow": "rgba(79, 140, 255, 0.35)",
    "glass": "rgba(255, 255, 255, 0.03)",
    "glass_border": "rgba(255, 255, 255, 0.10)",
    "glass_strong": "rgba(255, 255, 255, 0.07)",

    # Shadows
    "shadow": "rgba(0, 0, 0, 0.45)",
    "shadow_accent": "rgba(79, 140, 255, 0.12)",
}


MAIN_WINDOW_STYLE = f"""
QMainWindow {{
    background: qlineargradient(
        x1:0, y1:0, x2:1, y2:1,
        stop:0.0 {COLORS['bg_primary']},
        stop:1.0 #0E1219
    );
}}

QWidget {{
    color: {COLORS['text_primary']};
    font-family: "Segoe UI Variable", "Microsoft YaHei UI", "SF Pro Display", sans-serif;
    font-size: 13px;
}}

QGroupBox {{
    background-color: {COLORS['bg_card']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 14px;
    margin-top: 22px;
    padding: 22px 18px 18px 18px;
    font-weight: 600;
    font-size: 13px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 5px 12px;
    background-color: {COLORS['bg_elevated']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    color: {COLORS['text_primary']};
    font-size: 12px;
    font-weight: 700;
    left: 14px;
    top: 3px;
}}

QPushButton {{
    background: {COLORS['accent']};
    color: {COLORS['text_primary']};
    border: none;
    border-radius: 10px;
    padding: 11px 24px;
    font-weight: 700;
    font-size: 14px;
    min-height: 22px;
}}
QPushButton:hover {{
    background: {COLORS['accent_light']};
}}
QPushButton:pressed {{
    background: {COLORS['accent_dark']};
}}
QPushButton:disabled {{
    background-color: {COLORS['bg_elevated']};
    color: {COLORS['text_muted']};
    border: 1px solid {COLORS['border']};
}}

QPushButton#stopButton {{
    background: transparent;
    border: 2px solid {COLORS['error']};
    color: {COLORS['error']};
}}
QPushButton#stopButton:hover {{
    background-color: rgba(224, 100, 100, 0.14);
}}
QPushButton#stopButton:pressed {{
    background-color: rgba(224, 100, 100, 0.22);
}}
QPushButton#stopButton:disabled {{
    border: 1px solid {COLORS['border']};
    color: {COLORS['text_muted']};
}}

QPushButton#refreshButton,
QPushButton#headerGhostButton {{
    background-color: {COLORS['glass_strong']};
    border: 1px solid {COLORS['glass_border']};
    color: {COLORS['text_primary']};
}}
QPushButton#refreshButton {{
    border-radius: 10px;
    font-size: 16px;
    padding: 0;
}}
QPushButton#headerGhostButton {{
    border-radius: 10px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
    min-height: 24px;
}}
QPushButton#refreshButton:hover,
QPushButton#headerGhostButton:hover {{
    background-color: {COLORS['accent_subtle']};
    border-color: {COLORS['accent']};
}}

QComboBox {{
    background-color: {COLORS['bg_input']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 10px;
    padding: 9px 12px;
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
    width: 20px;
}}
QComboBox::down-arrow {{
    image: none;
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

QLabel {{
    color: {COLORS['text_secondary']};
    font-size: 13px;
    background: transparent;
}}
QLabel#titleLabel {{
    color: {COLORS['text_primary']};
    font-size: 24px;
    font-weight: 800;
    padding: 6px 0;
}}
QLabel#subtitleInfo {{
    color: {COLORS['text_muted']};
    font-size: 11px;
}}
QLabel#statusLabel {{
    color: {COLORS['cyan']};
    font-size: 13px;
    font-weight: 700;
}}
QLabel#sectionLabel {{
    color: {COLORS['text_accent']};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}

QFrame#metricCard {{
    background-color: {COLORS['bg_input']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 10px;
}}
QFrame#metricCard:hover {{
    border-color: {COLORS['accent_subtle']};
    background-color: {COLORS['bg_hover']};
}}
QLabel#metricLabel {{
    color: {COLORS['text_muted']};
    font-size: 11px;
    font-weight: 600;
}}
QLabel#metricValue {{
    color: {COLORS['text_primary']};
    font-size: 14px;
    font-weight: 700;
}}

QTextEdit, QPlainTextEdit {{
    background-color: {COLORS['bg_input']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 12px;
    padding: 11px;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    line-height: 1.45;
    selection-background-color: {COLORS['accent_subtle']};
}}
QTextEdit:focus, QPlainTextEdit:focus {{
    border-color: {COLORS['accent']};
}}

QStatusBar {{
    background-color: {COLORS['bg_card_solid']};
    color: {COLORS['text_secondary']};
    border-top: 1px solid {COLORS['border']};
    font-size: 12px;
    padding: 4px 8px;
    min-height: 24px;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 7px;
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
    height: 7px;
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

QToolTip {{
    background-color: {COLORS['bg_elevated']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['glass_border']};
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}}
"""


def get_subtitle_style(font_size: int = 28, bg_opacity: int = 200) -> str:
    """Subtitle label stylesheet."""
    _ = bg_opacity
    return f"""
    QLabel#subtitleText {{
        color: {COLORS['text_primary']};
        font-size: {font_size}px;
        font-family: "Microsoft YaHei UI", "Segoe UI Variable", "SF Pro Display", sans-serif;
        font-weight: 700;
        padding: 14px 24px;
        background: transparent;
    }}
    QLabel#originalText {{
        color: rgba(196, 205, 220, 0.80);
        font-size: {max(13, font_size * 2 // 5)}px;
        font-family: "Segoe UI Variable", "Cascadia Code", sans-serif;
        font-weight: 400;
        padding: 3px 24px 10px 24px;
        background: transparent;
    }}
    """
