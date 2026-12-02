"""
Welcome Screen & Timer Selection Modal for LockIn.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QDialog, QSpinBox, QFormLayout, QGroupBox
)
from PySide6.QtCore import Qt, Signal
from src.views.components.mascot import StaticMascotWidget
from src.views.components.stat_card import StatCard
from src.styles.theme_manager import ThemeManager
from src.services.storage_service import StorageService


class SetTimerDialog(QDialog):
    """
    Timer Selection Dialog providing:
    - 30 Minutes
    - 1 Hour
    - Custom Duration (Hours & Minutes)
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Focus Duration")
        self.setFixedWidth(340)
        self.selected_seconds = 1800  # Default 30 min

        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        title = QLabel("Select Focus Duration")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        layout.addWidget(title)

        # 1. Option: 30 Minutes Button
        self.btn_30m = QPushButton("⏱️  30 Minutes")
        self.btn_30m.setObjectName("setTimerBtn")
        self.btn_30m.setCursor(Qt.PointingHandCursor)
        self.btn_30m.setStyleSheet("font-size: 15px; padding: 12px;")
        self.btn_30m.clicked.connect(lambda: self._select_and_accept(30 * 60))
        layout.addWidget(self.btn_30m)

        # 2. Option: 1 Hour Button
        self.btn_1h = QPushButton("⌛  1 Hour")
        self.btn_1h.setObjectName("setTimerBtn")
        self.btn_1h.setCursor(Qt.PointingHandCursor)
        self.btn_1h.setStyleSheet("font-size: 15px; padding: 12px;")
        self.btn_1h.clicked.connect(lambda: self._select_and_accept(60 * 60))
        layout.addWidget(self.btn_1h)

        # Separator line
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line)

        # 3. Option: Custom Duration Section
        custom_box = QGroupBox("Custom Duration")
        custom_box.setStyleSheet("QGroupBox { font-weight: 600; font-size: 14px; margin-top: 6px; }")
        custom_layout = QVBoxLayout(custom_box)
        custom_layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.hrs_spin = QSpinBox()
        self.hrs_spin.setRange(0, 23)
        self.hrs_spin.setValue(0)

        self.mins_spin = QSpinBox()
        self.mins_spin.setRange(0, 59)
        self.mins_spin.setValue(45)

        form.addRow("Hours:", self.hrs_spin)
        form.addRow("Minutes:", self.mins_spin)
        custom_layout.addLayout(form)

        self.btn_custom = QPushButton("Set Custom Duration")
        self.btn_custom.setObjectName("themeToggleBtn")
        self.btn_custom.setCursor(Qt.PointingHandCursor)
        self.btn_custom.clicked.connect(self._accept_custom)
        custom_layout.addWidget(self.btn_custom)

        layout.addWidget(custom_box)

    def _select_and_accept(self, seconds: int):
        self.selected_seconds = seconds
        self.accept()

    def _accept_custom(self):
        hrs = self.hrs_spin.value()
        mins = self.mins_spin.value()
        total_secs = (hrs * 3600) + (mins * 60)
        if total_secs <= 0:
            total_secs = 60  # Minimum 1 min fallback
        self.selected_seconds = total_secs
        self.accept()


class WelcomeScreen(QWidget):
    """
    Welcome Screen for LockIn desktop application.
    """
    timer_selected = Signal(int)  # Emits selected duration in seconds
    settings_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.seconds_set = 0
        self.theme_manager = ThemeManager.instance()
        self.theme_manager.theme_changed.connect(self._on_theme_changed)

        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(40, 30, 40, 40)
        main_layout.setSpacing(20)

        # --- Top Bar (Logo & Theme Toggle) ---
        top_bar = QHBoxLayout()

        logo_container = QHBoxLayout()
        logo_container.setSpacing(8)

        logo_icon = QLabel("🔒")
        logo_icon.setStyleSheet("font-size: 24px;")
        logo_container.addWidget(logo_icon)

        app_title = QLabel("LockIn")
        app_title.setObjectName("appNameLabel")
        logo_container.addWidget(app_title)

        top_bar.addLayout(logo_container)
        top_bar.addStretch()

        # Settings Button
        self.settings_btn = QPushButton("⚙️ Settings")
        self.settings_btn.setObjectName("themeToggleBtn")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        top_bar.addWidget(self.settings_btn)

        # Light / Dark Theme Toggle Button
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeToggleBtn")
        self._update_theme_btn_text()
        self.theme_btn.clicked.connect(self._toggle_theme)
        top_bar.addWidget(self.theme_btn)

        main_layout.addLayout(top_bar)
        main_layout.addStretch(1)

        # --- Main Hero Card Container ---
        hero_card = QFrame()
        hero_card.setObjectName("welcomeCard")

        card_layout = QVBoxLayout(hero_card)
        card_layout.setAlignment(Qt.AlignCenter)
        card_layout.setSpacing(20)
        card_layout.setContentsMargins(30, 40, 30, 40)

        # 1. Simple Static Mascot
        self.mascot = StaticMascotWidget(size=130)
        card_layout.addWidget(self.mascot, alignment=Qt.AlignCenter)

        # 2. Greeting Title ("Welcome, User")
        welcome_title = QLabel("Welcome, User")
        welcome_title.setObjectName("titleLabel")
        welcome_title.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(welcome_title)

        # 3. Subtitle ("Ready to focus?")
        subtitle = QLabel("Ready to focus?")
        subtitle.setObjectName("subtitleLabel")
        subtitle.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(subtitle)

        # 4. Static Timer Display showing "00:00:00"
        timer_box = QFrame()
        timer_box.setObjectName("timerBox")
        timer_box_layout = QHBoxLayout(timer_box)
        timer_box_layout.setContentsMargins(25, 10, 25, 10)

        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("timerDisplay")
        self.timer_label.setAlignment(Qt.AlignCenter)
        timer_box_layout.addWidget(self.timer_label)

        card_layout.addWidget(timer_box, alignment=Qt.AlignCenter)

        # 5. "Set Timer" Button
        self.set_timer_btn = QPushButton("Set Timer")
        self.set_timer_btn.setObjectName("setTimerBtn")
        self.set_timer_btn.setCursor(Qt.PointingHandCursor)
        self.set_timer_btn.clicked.connect(self._open_set_timer_dialog)
        card_layout.addWidget(self.set_timer_btn, alignment=Qt.AlignCenter)

        # 6. Session History Stats
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(12)

        self.streak_card = StatCard("🔥", "0", "Day Streak")
        stats_layout.addWidget(self.streak_card)

        self.sessions_card = StatCard("✅", "0", "Sessions Completed")
        stats_layout.addWidget(self.sessions_card)

        self.focus_time_card = StatCard("⏱️", "0h 0m", "Total Focus Time")
        stats_layout.addWidget(self.focus_time_card)

        card_layout.addLayout(stats_layout)

        main_layout.addWidget(hero_card, alignment=Qt.AlignCenter)
        main_layout.addStretch(2)

        self.refresh_stats()

    def refresh_stats(self):
        """Re-reads session history stats from the DB. Call whenever this
        screen becomes visible, since a session may have just completed."""
        stats = StorageService.get_session_stats()
        hrs = stats.total_focus_seconds // 3600
        mins = (stats.total_focus_seconds % 3600) // 60
        self.streak_card.set_value("🔥", str(stats.current_streak_days))
        self.sessions_card.set_value("✅", str(stats.total_completed))
        self.focus_time_card.set_value("⏱️", f"{hrs}h {mins}m")

    def _toggle_theme(self):
        self.theme_manager.toggle_theme()

    def _on_theme_changed(self, new_theme: str):
        self._update_theme_btn_text()
        self.mascot.update()

    def _update_theme_btn_text(self):
        curr = self.theme_manager.current_theme
        if curr == "dark":
            self.theme_btn.setText("☀️ Light Mode")
        else:
            self.theme_btn.setText("🌙 Dark Mode")

    def _open_set_timer_dialog(self):
        dialog = SetTimerDialog(self)
        if dialog.exec() == QDialog.Accepted:
            self.seconds_set = dialog.selected_seconds
            hrs = self.seconds_set // 3600
            mins = (self.seconds_set % 3600) // 60
            secs = self.seconds_set % 60
            self.timer_label.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")
            # Emit signal to navigate to Session Setup page
            self.timer_selected.emit(self.seconds_set)
