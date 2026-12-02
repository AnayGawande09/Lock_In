"""
Theme Manager Singleton for loading and dynamically toggling QSS stylesheets.
"""

from pathlib import Path
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

STYLES_DIR = Path(__file__).parent

class ThemeManager(QObject):
    theme_changed = Signal(str)  # Emits current theme name ("dark" or "light")

    _instance = None

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = ThemeManager()
        return cls._instance

    def __init__(self):
        super().__init__()
        self._current_theme = "dark"

    @property
    def current_theme(self) -> str:
        return self._current_theme

    def toggle_theme(self):
        new_theme = "light" if self._current_theme == "dark" else "dark"
        self.set_theme(new_theme)

    def set_theme(self, theme_name: str):
        if theme_name not in ["dark", "light"]:
            theme_name = "dark"
        self._current_theme = theme_name

        qss_file = STYLES_DIR / f"{theme_name}.qss"
        if qss_file.exists():
            try:
                qss_content = qss_file.read_text(encoding="utf-8")
                app = QApplication.instance()
                if app:
                    app.setStyleSheet(qss_content)
                self.theme_changed.emit(self._current_theme)
            except Exception as e:
                print(f"Error applying theme {theme_name}: {e}")
