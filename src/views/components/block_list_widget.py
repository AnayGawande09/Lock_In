"""
Reusable tag-list input widget for LockIn's manual app/website block lists.
Same add/remove interaction pattern as TodoListWidget, for a plain string list.
"""

from typing import List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QScrollArea
)
from PySide6.QtCore import Qt, Signal


class BlockChipRow(QFrame):
    remove_clicked = Signal(str)

    def __init__(self, value: str, parent=None):
        super().__init__(parent)
        self.value = value
        self.setObjectName("fileItemFrame")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(10)

        label = QLabel(value)
        label.setStyleSheet("font-size: 13px;")
        layout.addWidget(label, stretch=1)

        remove_btn = QPushButton("✕")
        remove_btn.setObjectName("removeFileBtn")
        remove_btn.setToolTip("Remove")
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.clicked.connect(lambda: self.remove_clicked.emit(self.value))
        layout.addWidget(remove_btn)


class BlockListWidget(QFrame):
    """Compact add/remove list for entering blocked app names or domains."""
    items_changed = Signal()

    def __init__(self, title: str, placeholder: str, parent=None):
        super().__init__(parent)
        self.items: List[str] = []
        self._title = title
        self._placeholder = placeholder
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(6)

        title_label = QLabel(self._title)
        title_label.setStyleSheet("font-size: 13px; font-weight: 700;")
        main_layout.addWidget(title_label)

        add_layout = QHBoxLayout()
        add_layout.setSpacing(6)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText(self._placeholder)
        self.input_field.returnPressed.connect(self._on_add)
        add_layout.addWidget(self.input_field, stretch=1)

        add_btn = QPushButton("+ Add")
        add_btn.setObjectName("themeToggleBtn")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(self._on_add)
        add_layout.addWidget(add_btn)

        main_layout.addLayout(add_layout)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedHeight(90)
        self.scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.list_layout = QVBoxLayout(self.scroll_content)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(4)
        self.list_layout.addStretch()

        self.scroll.setWidget(self.scroll_content)
        main_layout.addWidget(self.scroll)

    def set_items(self, items: List[str]):
        self.items = list(items)
        self._refresh_list()

    def add_item(self, text: str):
        clean = text.strip()
        if not clean or clean in self.items:
            return
        self.items.append(clean)
        self._refresh_list()
        self.items_changed.emit()

    def remove_item(self, text: str):
        self.items = [v for v in self.items if v != text]
        self._refresh_list()
        self.items_changed.emit()

    def _on_add(self):
        text = self.input_field.text()
        if text.strip():
            self.add_item(text)
            self.input_field.clear()

    def _refresh_list(self):
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        for value in self.items:
            row = BlockChipRow(value)
            row.remove_clicked.connect(self.remove_item)
            self.list_layout.insertWidget(self.list_layout.count() - 1, row)
