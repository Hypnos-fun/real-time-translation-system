"""
Real-Time English Audio → Chinese Subtitle Translator
Main entry point.
"""

import logging
import sys
import os

# Configure logging before importing other modules
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


def main():
    """Application entry point."""
    # Suppress noisy loggers
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    logging.getLogger("ctranslate2").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    logger.info("Starting Real-Time Translator...")

    # Ensure we're in the correct directory for imports
    app_dir = os.path.dirname(os.path.abspath(__file__))
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)

    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont
    from ui.control_panel import ControlPanel

    # Create Qt application
    app = QApplication(sys.argv)
    app.setApplicationName("Real-Time Translator")
    app.setApplicationDisplayName("Real-Time EN → CN Translator")

    # Set default font
    font = QFont("Microsoft YaHei", 10)
    app.setFont(font)

    # Create and show main window
    window = ControlPanel()
    window.show()

    logger.info("Application ready")

    # Run event loop
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
