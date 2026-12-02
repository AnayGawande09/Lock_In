"""
Settings Screen for LockIn.
Shows backend/environment status (Gemini key, document-conversion backends,
Administrator status) and lets the user clear locally stored data.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, Signal
from src.styles.theme_manager import ThemeManager
from src.services.storage_service import StorageService
from src.services.ai_service import GeminiService
from src.services.office_convert_service import find_soffice, word_com_available, powerpoint_com_available
from src.services.block_service import is_admin


def _status_row(label_text: str, ok: bool, ok_text: str, missing_text: str) -> QFrame:
    row = QFrame()
    row.setObjectName("fileItemFrame")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(12, 8, 12, 8)

    label = QLabel(label_text)
    label.setStyleSheet("font-size: 13px;")
    layout.addWidget(label, stretch=1)

    status = QLabel(f"✅ {ok_text}" if ok else f"⚠️ {missing_text}")
    status.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {'#A6E3A1' if ok else '#F9A8A8'};")
    layout.addWidget(status)
    return row


class SettingsScreen(QWidget):
    back_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme_manager = ThemeManager.instance()
        self.theme_manager.theme_changed.connect(self._on_theme_changed)
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(40, 25, 40, 30)
        main_layout.setSpacing(16)

        top_bar = QHBoxLayout()
        self.back_btn = QPushButton("← Back")
        self.back_btn.setObjectName("themeToggleBtn")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.clicked.connect(self.back_requested.emit)
        top_bar.addWidget(self.back_btn)
        top_bar.addSpacing(15)

        title = QLabel("⚙️ Settings")
        title.setObjectName("appNameLabel")
        title.setStyleSheet("font-size: 20px; font-weight: 800;")
        top_bar.addWidget(title)
        top_bar.addStretch()

        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeToggleBtn")
        self._update_theme_btn_text()
        self.theme_btn.clicked.connect(self.theme_manager.toggle_theme)
        top_bar.addWidget(self.theme_btn)

        main_layout.addLayout(top_bar)

        card = QFrame()
        card.setObjectName("welcomeCard")
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(10)
        card_layout.setContentsMargins(24, 20, 24, 20)

        card_layout.addWidget(self._section_label("AI Study Companion"))
        gemini_key_set = bool(GeminiService.get_api_key())
        card_layout.addWidget(_status_row(
            f"Gemini API key ({GeminiService.get_model()})",
            gemini_key_set, "Configured", "Not set — add GEMINI_API_KEY to .env",
        ))

        card_layout.addWidget(self._section_label("Document Conversion (PPT/PPTX/DOC/DOCX)"))
        card_layout.addWidget(_status_row(
            "LibreOffice", bool(find_soffice()), "Found", "Not found"
        ))
        card_layout.addWidget(_status_row(
            "Microsoft Word (COM)", word_com_available(), "Available", "Not available"
        ))
        card_layout.addWidget(_status_row(
            "Microsoft PowerPoint (COM)", powerpoint_com_available(), "Available", "Not available"
        ))

        card_layout.addWidget(self._section_label("Website Blocking"))
        card_layout.addWidget(_status_row(
            "Running as Administrator", is_admin(),
            "Yes — website blocking available", "No — website blocking will be skipped",
        ))

        card_layout.addWidget(self._section_label("Local Data"))
        data_row = QHBoxLayout()
        data_row.setSpacing(10)

        clear_todos_btn = QPushButton("Clear Todo List")
        clear_todos_btn.setObjectName("themeToggleBtn")
        clear_todos_btn.setCursor(Qt.PointingHandCursor)
        clear_todos_btn.clicked.connect(self._clear_todos)
        data_row.addWidget(clear_todos_btn)

        clear_history_btn = QPushButton("Clear Session History")
        clear_history_btn.setObjectName("themeToggleBtn")
        clear_history_btn.setCursor(Qt.PointingHandCursor)
        clear_history_btn.clicked.connect(self._clear_history)
        data_row.addWidget(clear_history_btn)

        clear_blocks_btn = QPushButton("Clear Saved Block Lists")
        clear_blocks_btn.setObjectName("themeToggleBtn")
        clear_blocks_btn.setCursor(Qt.PointingHandCursor)
        clear_blocks_btn.clicked.connect(self._clear_block_lists)
        data_row.addWidget(clear_blocks_btn)

        card_layout.addLayout(data_row)

        card_layout.addWidget(self._section_label("About"))
        about_label = QLabel(
            "LockIn — Focus & Study Productivity Suite\n"
            "Distraction-blocking shell, document workspace, and AI study partner in one locked session."
        )
        about_label.setStyleSheet("font-size: 12px; color: #A6ADC8;")
        about_label.setWordWrap(True)
        card_layout.addWidget(about_label)

        main_layout.addWidget(card)
        main_layout.addStretch()

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-size: 14px; font-weight: 700; margin-top: 8px;")
        return label

    def _clear_todos(self):
        if self._confirm("Clear your entire todo list? This cannot be undone."):
            StorageService.replace_all_todos([])
            QMessageBox.information(self, "Cleared", "Todo list cleared.")

    def _clear_history(self):
        if self._confirm("Clear all session history (streak, completed count, total focus time)? This cannot be undone."):
            StorageService.clear_session_history()
            QMessageBox.information(self, "Cleared", "Session history cleared.")

    def _clear_block_lists(self):
        if self._confirm("Clear your saved blocked-apps and blocked-websites lists? This cannot be undone."):
            StorageService.set_setting_list("blocked_apps", [])
            StorageService.set_setting_list("blocked_domains", [])
            QMessageBox.information(self, "Cleared", "Saved block lists cleared.")

    def _confirm(self, message: str) -> bool:
        reply = QMessageBox.question(
            self, "Confirm", message, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        return reply == QMessageBox.Yes

    def _on_theme_changed(self, _new_theme: str):
        self._update_theme_btn_text()

    def _update_theme_btn_text(self):
        if self.theme_manager.current_theme == "dark":
            self.theme_btn.setText("☀️ Light Mode")
        else:
            self.theme_btn.setText("🌙 Dark Mode")
