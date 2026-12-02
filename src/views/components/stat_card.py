"""
Compact stat display widget for the dashboard (streak, sessions completed, total focus time).
"""

from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel
from PySide6.QtCore import Qt


class StatCard(QFrame):
    def __init__(self, icon: str, value: str, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("timerBox")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignCenter)

        self.value_label = QLabel(f"{icon} {value}")
        self.value_label.setObjectName("timerDisplay")
        self.value_label.setStyleSheet("font-size: 18px; font-weight: 800;")
        self.value_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.value_label)

        caption = QLabel(label)
        caption.setStyleSheet("font-size: 11px; color: #A6ADC8;")
        caption.setAlignment(Qt.AlignCenter)
        layout.addWidget(caption)

    def set_value(self, icon: str, value: str):
        self.value_label.setText(f"{icon} {value}")
