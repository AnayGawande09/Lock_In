"""
Main Window Container for LockIn application.
Manages screen transitions via QStackedWidget and handles responsive layout bounds.
"""

from PySide6.QtWidgets import QMainWindow, QStackedWidget, QMessageBox
from src.views.screens.dashboard_screen import WelcomeScreen
from src.views.screens.session_setup_screen import SessionSetupScreen
from src.views.screens.focus_session_screen import (
    FocusSessionScreen, EARLY_EXIT_TITLE, EARLY_EXIT_MESSAGE
)
from src.views.screens.settings_screen import SettingsScreen
from src.services.block_service import BlockService
from src.services.lock_service import WindowsLockService
from src.services.storage_service import StorageService
from src.styles.theme_manager import ThemeManager


class MainWindow(QMainWindow):
    """
    Main application window hosting screen navigation.
    """
    def __init__(self):
        super().__init__()

        # Must run before anything else touches the database.
        StorageService.init_db()

        # Must run before any session can start: restores the taskbar if the
        # previous run crashed hard while a session was locked.
        WindowsLockService.recover_from_crash()

        # Must also run before any session can start: strips a leftover
        # website-block entry from the hosts file if a previous run crashed
        # mid-session.
        BlockService.recover_from_crash()

        # Marks any session row left open by a crash as interrupted, so
        # dashboard stats don't count it as either completed or still running.
        StorageService.recover_abandoned_sessions()

        self.setWindowTitle("LockIn - Focus & Productivity")
        self.resize(1080, 720)
        self.setMinimumSize(840, 560)

        # Central Stacked Widget for Page Navigation
        self.stacked_widget = QStackedWidget(self)
        self.setCentralWidget(self.stacked_widget)

        # 1. Welcome Screen (Index 0)
        self.welcome_screen = WelcomeScreen(self)
        self.welcome_screen.timer_selected.connect(self.navigate_to_session_setup)
        self.welcome_screen.settings_requested.connect(self.navigate_to_settings)
        self.stacked_widget.addWidget(self.welcome_screen)

        # 2. Session Setup Screen (Index 1)
        self.session_setup_screen = SessionSetupScreen(self)
        self.session_setup_screen.back_requested.connect(self.navigate_to_welcome)
        self.session_setup_screen.start_session_requested.connect(self.navigate_to_focus_session)
        self.stacked_widget.addWidget(self.session_setup_screen)

        # 3. Focus Session Screen (Index 2)
        self.focus_session_screen = FocusSessionScreen(self)
        self.focus_session_screen.end_session_requested.connect(self.navigate_to_welcome)
        self.stacked_widget.addWidget(self.focus_session_screen)

        # 4. Settings Screen (Index 3)
        self.settings_screen = SettingsScreen(self)
        self.settings_screen.back_requested.connect(self.navigate_to_welcome)
        self.stacked_widget.addWidget(self.settings_screen)

        # Apply last-used theme (persisted in settings), and persist future changes
        saved_theme = StorageService.get_setting("theme", "dark")
        ThemeManager.instance().set_theme(saved_theme)
        ThemeManager.instance().theme_changed.connect(
            lambda theme_name: StorageService.set_setting("theme", theme_name)
        )

    def navigate_to_session_setup(self, duration_seconds: int):
        """Navigate from Welcome Screen to Session Setup Page."""
        self.session_setup_screen.set_duration(duration_seconds)
        self.stacked_widget.setCurrentIndex(1)

    def navigate_to_focus_session(self, duration_seconds: int, files: list,
                                   blocked_apps: list = None, blocked_domains: list = None):
        """Navigate from Session Setup to Focus Session Page."""
        self.focus_session_screen.start_session(duration_seconds, files, blocked_apps, blocked_domains)
        self.stacked_widget.setCurrentIndex(2)

    def navigate_to_welcome(self):
        """Navigate back to Welcome Screen."""
        self.welcome_screen.refresh_stats()
        self.stacked_widget.setCurrentIndex(0)

    def navigate_to_settings(self):
        """Navigate to the Settings Screen."""
        self.stacked_widget.setCurrentIndex(3)

    def closeEvent(self, event):
        """
        Blocks the window from being closed (title-bar X, Alt+F4 that slips
        past the keyboard hook, taskbar right-click > Close) while a focus
        session is actively locked. This is defense-in-depth alongside the
        keyboard hook and frameless window, not a replacement for it.
        """
        if self.focus_session_screen._locked_active:
            event.ignore()
            QMessageBox.warning(self, EARLY_EXIT_TITLE, EARLY_EXIT_MESSAGE)
            return
        event.accept()
