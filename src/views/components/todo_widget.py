"""
Compact Todo List Widget for LockIn Focus Session.
Provides adding tasks, deleting tasks, marking completion, and progress tracking.
"""

from typing import List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QCheckBox, QScrollArea
)
from PySide6.QtCore import Qt, Signal
from src.models.todo_model import Task


class TaskRowWidget(QFrame):
    """
    Compact single task row item with checkbox, title, and delete button.
    """
    status_changed = Signal(str, bool)  # (task_id, is_completed)
    delete_clicked = Signal(str)        # (task_id)

    def __init__(self, task: Task, parent=None):
        super().__init__(parent)
        self.task = task
        self.setObjectName("fileItemFrame")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(10)

        # Checkbox with task title
        self.checkbox = QCheckBox(task.title)
        self.checkbox.setChecked(task.is_completed)
        self._apply_style(task.is_completed)
        self.checkbox.stateChanged.connect(self._on_state_changed)
        layout.addWidget(self.checkbox, stretch=1)

        # Delete Button
        delete_btn = QPushButton("✕")
        delete_btn.setObjectName("removeFileBtn")
        delete_btn.setToolTip("Delete task")
        delete_btn.setCursor(Qt.PointingHandCursor)
        delete_btn.clicked.connect(lambda: self.delete_clicked.emit(self.task.id))
        layout.addWidget(delete_btn)

    def _on_state_changed(self, state: int):
        is_completed = (state == Qt.CheckState.Checked.value or state == 2)
        self.task.is_completed = is_completed
        self._apply_style(is_completed)
        self.status_changed.emit(self.task.id, is_completed)

    def _apply_style(self, is_completed: bool):
        if is_completed:
            self.checkbox.setStyleSheet("text-decoration: line-through; color: #A6ADC8; font-size: 13px;")
        else:
            self.checkbox.setStyleSheet("text-decoration: none; color: #CDD6F4; font-size: 13px; font-weight: 500;")


class TodoListWidget(QFrame):
    """
    Compact Todo List Widget for managing focus session milestones.
    """
    tasks_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("todoFrame")
        self.tasks: List[Task] = []

        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 10, 14, 10)
        main_layout.setSpacing(8)

        # --- Header ---
        header = QHBoxLayout()
        title = QLabel("📝 Session Tasks")
        title.setStyleSheet("font-size: 14px; font-weight: 700;")
        header.addWidget(title)

        header.addStretch()

        self.count_badge = QLabel("0/0 Completed")
        self.count_badge.setStyleSheet("font-size: 12px; color: #A6ADC8; font-weight: 600;")
        header.addWidget(self.count_badge)

        main_layout.addLayout(header)

        # --- Add Task Bar ---
        add_layout = QHBoxLayout()
        add_layout.setSpacing(8)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Add a focus milestone or task...")
        self.input_field.returnPressed.connect(self._on_add_task)
        add_layout.addWidget(self.input_field, stretch=1)

        self.add_btn = QPushButton("+ Add")
        self.add_btn.setObjectName("themeToggleBtn")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self._on_add_task)
        add_layout.addWidget(self.add_btn)

        main_layout.addLayout(add_layout)

        # --- Scrollable Task Rows Area ---
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.list_layout = QVBoxLayout(self.scroll_content)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(4)

        # Placeholder label when empty
        self.empty_label = QLabel("No tasks added yet. Type above to add your focus goals.")
        self.empty_label.setStyleSheet("color: #718096; font-size: 12px; font-style: italic;")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.list_layout.addWidget(self.empty_label)

        self.list_layout.addStretch()
        self.scroll.setWidget(self.scroll_content)

        main_layout.addWidget(self.scroll)

    def set_tasks(self, tasks: List[Task]):
        self.tasks = list(tasks)
        self._refresh_list()

    def add_task(self, title_text: str) -> Task:
        clean_text = title_text.strip()
        if not clean_text:
            return None
        new_task = Task(title=clean_text)
        self.tasks.append(new_task)
        self._refresh_list()
        self.tasks_changed.emit()
        return new_task

    def delete_task(self, task_id: str):
        self.tasks = [t for t in self.tasks if t.id != task_id]
        self._refresh_list()
        self.tasks_changed.emit()

    def toggle_task(self, task_id: str, is_completed: bool):
        for t in self.tasks:
            if t.id == task_id:
                t.is_completed = is_completed
                break
        self._update_badge()
        self.tasks_changed.emit()

    def _on_add_task(self):
        text = self.input_field.text()
        if self.add_task(text):
            self.input_field.clear()

    def _refresh_list(self):
        # Clear existing items
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        if not self.tasks:
            self.empty_label = QLabel("No tasks added yet. Type above to add your focus goals.")
            self.empty_label.setStyleSheet("color: #718096; font-size: 12px; font-style: italic;")
            self.empty_label.setAlignment(Qt.AlignCenter)
            self.list_layout.insertWidget(0, self.empty_label)
        else:
            for task in self.tasks:
                row = TaskRowWidget(task)
                row.status_changed.connect(self.toggle_task)
                row.delete_clicked.connect(self.delete_task)
                self.list_layout.insertWidget(self.list_layout.count() - 1, row)

        self._update_badge()

    def _update_badge(self):
        completed = sum(1 for t in self.tasks if t.is_completed)
        self.count_badge.setText(f"{completed}/{len(self.tasks)} Completed")
