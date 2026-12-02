"""
Session Setup Screen for LockIn.
Displays selected session duration, study file upload list, file removal, and start session controls.
"""

from typing import List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QFileDialog, QScrollArea
)
from PySide6.QtCore import Qt, Signal
from src.styles.theme_manager import ThemeManager
from src.services.file_service import FileService
from src.services.storage_service import StorageService
from src.models.document_model import DocumentItem
from src.views.components.block_list_widget import BlockListWidget


class FileItemWidget(QFrame):
    """
    Custom widget row displaying an uploaded file with icon, name, size badge, and remove button.
    """
    remove_clicked = Signal(str)  # Emits file_path to remove

    def __init__(self, doc_item: DocumentItem, parent=None):
        super().__init__(parent)
        self.doc_item = doc_item
        self.setObjectName("fileItemFrame")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        # File Icon
        icon_str = FileService.get_file_icon(doc_item.file_type)
        icon_label = QLabel(icon_str)
        icon_label.setStyleSheet("font-size: 20px;")
        layout.addWidget(icon_label)

        # File Details (Name & Type/Size)
        details_layout = QVBoxLayout()
        details_layout.setSpacing(2)

        name_label = QLabel(doc_item.name)
        name_label.setObjectName("fileNameLabel")
        details_layout.addWidget(name_label)

        size_str = FileService.format_file_size(doc_item.file_size_bytes)
        meta_label = QLabel(f"{doc_item.file_type.upper()} • {size_str}")
        meta_label.setObjectName("fileMetaLabel")
        details_layout.addWidget(meta_label)

        layout.addLayout(details_layout, stretch=1)

        # Remove File Button
        remove_btn = QPushButton("✕")
        remove_btn.setObjectName("removeFileBtn")
        remove_btn.setToolTip("Remove file from session")
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.clicked.connect(lambda: self.remove_clicked.emit(doc_item.file_path))
        layout.addWidget(remove_btn)


class SessionSetupScreen(QWidget):
    """
    Session Setup Page displayed after duration selection.
    """
    back_requested = Signal()
    # (duration_seconds, list_of_DocumentItems, blocked_apps, blocked_domains)
    start_session_requested = Signal(int, list, list, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration_seconds = 1800  # Default 30 min
        self.uploaded_files: List[DocumentItem] = []
        self.theme_manager = ThemeManager.instance()
        self.theme_manager.theme_changed.connect(self._on_theme_changed)

        self.init_ui()

        # Restore the last-used block lists so the user doesn't retype them every session.
        self.blocked_apps_widget.set_items(StorageService.get_setting_list("blocked_apps"))
        self.blocked_domains_widget.set_items(StorageService.get_setting_list("blocked_domains"))
        self.blocked_apps_widget.items_changed.connect(
            lambda: StorageService.set_setting_list("blocked_apps", self.blocked_apps_widget.items)
        )
        self.blocked_domains_widget.items_changed.connect(
            lambda: StorageService.set_setting_list("blocked_domains", self.blocked_domains_widget.items)
        )

    def set_duration(self, seconds: int):
        self.duration_seconds = seconds
        self._update_duration_display()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(40, 25, 40, 30)
        main_layout.setSpacing(16)

        # --- Top Bar (Back Button, Logo Header & Theme Toggle) ---
        top_bar = QHBoxLayout()

        self.back_btn = QPushButton("← Back")
        self.back_btn.setObjectName("themeToggleBtn")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.clicked.connect(self.back_requested.emit)
        top_bar.addWidget(self.back_btn)

        top_bar.addSpacing(15)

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

        # Theme Toggle Button
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeToggleBtn")
        self._update_theme_btn_text()
        self.theme_btn.clicked.connect(self._toggle_theme)
        top_bar.addWidget(self.theme_btn)

        main_layout.addLayout(top_bar)

        # --- Main Setup Card Container ---
        setup_card = QFrame()
        setup_card.setObjectName("welcomeCard")

        card_layout = QVBoxLayout(setup_card)
        card_layout.setSpacing(16)
        card_layout.setContentsMargins(30, 25, 30, 25)

        # 1. Title
        title_label = QLabel("Session Setup")
        title_label.setObjectName("titleLabel")
        title_label.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(title_label)

        # 2. Selected Duration Display
        self.duration_title = QLabel("Selected Focus Duration")
        self.duration_title.setObjectName("subtitleLabel")
        self.duration_title.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(self.duration_title)

        timer_box = QFrame()
        timer_box.setObjectName("timerBox")
        timer_box_layout = QHBoxLayout(timer_box)
        timer_box_layout.setContentsMargins(20, 8, 20, 8)

        self.timer_label = QLabel("00:30:00")
        self.timer_label.setObjectName("timerDisplay")
        self.timer_label.setAlignment(Qt.AlignCenter)
        timer_box_layout.addWidget(self.timer_label)

        card_layout.addWidget(timer_box, alignment=Qt.AlignCenter)

        # 3. File Upload Header & Action
        upload_header_layout = QHBoxLayout()
        upload_title = QLabel("Study Materials")
        upload_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        upload_header_layout.addWidget(upload_title)

        upload_header_layout.addStretch()

        self.upload_btn = QPushButton("📁 Upload Files")
        self.upload_btn.setObjectName("uploadFilesBtn")
        self.upload_btn.setCursor(Qt.PointingHandCursor)
        self.upload_btn.clicked.connect(self._open_file_dialog)
        upload_header_layout.addWidget(self.upload_btn)

        card_layout.addLayout(upload_header_layout)

        # 4. Scrollable Uploaded Files List Container
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setObjectName("fileListWidget")
        self.scroll_area.setFixedHeight(180)

        self.scroll_content = QWidget()
        self.files_layout = QVBoxLayout(self.scroll_content)
        self.files_layout.setContentsMargins(8, 8, 8, 8)
        self.files_layout.setSpacing(8)

        # Placeholder label when list is empty
        self.empty_label = QLabel("No files attached yet.\nSupported formats: PDF, PPT/PPTX, DOC/DOCX, Images, Text, Video.")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet("color: #718096; font-size: 13px; padding: 30px;")
        self.files_layout.addWidget(self.empty_label)
        self.files_layout.addStretch()

        self.scroll_area.setWidget(self.scroll_content)
        card_layout.addWidget(self.scroll_area)

        # 5. Block Lists (manual selection only — no predefined lists)
        block_lists_layout = QHBoxLayout()
        block_lists_layout.setSpacing(16)

        self.blocked_apps_widget = BlockListWidget(
            "🚫 Block Apps (optional)", "e.g. chrome.exe"
        )
        block_lists_layout.addWidget(self.blocked_apps_widget, stretch=1)

        self.blocked_domains_widget = BlockListWidget(
            "🚫 Block Websites (optional)", "e.g. youtube.com"
        )
        block_lists_layout.addWidget(self.blocked_domains_widget, stretch=1)

        card_layout.addLayout(block_lists_layout)

        self.block_hint_label = QLabel(
            "Website blocking requires running LockIn as Administrator."
        )
        self.block_hint_label.setStyleSheet("color: #718096; font-size: 11px;")
        self.block_hint_label.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(self.block_hint_label)

        # 6. Start Session Button
        self.start_btn = QPushButton("Start Focus Session 🚀")
        self.start_btn.setObjectName("setTimerBtn")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self._on_start_clicked)
        card_layout.addWidget(self.start_btn, alignment=Qt.AlignCenter)

        main_layout.addWidget(setup_card)

    def _update_duration_display(self):
        hrs = self.duration_seconds // 3600
        mins = (self.duration_seconds % 3600) // 60
        secs = self.duration_seconds % 60
        self.timer_label.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")

        if hrs > 0 and mins > 0:
            text = f"Selected: {hrs} Hours {mins} Mins"
        elif hrs > 0:
            text = f"Selected: {hrs} Hours"
        else:
            text = f"Selected: {mins} Minutes"
        self.duration_title.setText(text)

    def _open_file_dialog(self):
        file_filter = (
            "All Supported Files (*.pdf *.ppt *.pptx *.doc *.docx *.png *.jpg *.jpeg *.webp *.gif *.txt *.md *.py *.json *.mp4 *.mkv *.avi *.mov);;"
            "PDF Documents (*.pdf);;"
            "Presentations (*.ppt *.pptx);;"
            "Word Documents (*.doc *.docx);;"
            "Images (*.png *.jpg *.jpeg *.webp *.gif);;"
            "Text Files (*.txt *.md *.py *.json);;"
            "Video Files (*.mp4 *.mkv *.avi *.mov);;"
            "All Files (*)"
        )
        selected_paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Study Files", "", file_filter
        )

        if selected_paths:
            for path_str in selected_paths:
                # Check if already added
                if not any(doc.file_path == path_str for doc in self.uploaded_files):
                    doc = FileService.create_document_item(path_str)
                    if doc:
                        self.uploaded_files.append(doc)
            self._refresh_file_list()

    def _remove_file(self, file_path_str: str):
        self.uploaded_files = [doc for doc in self.uploaded_files if doc.file_path != file_path_str]
        self._refresh_file_list()

    def _refresh_file_list(self):
        # Clear current layout widgets
        while self.files_layout.count() > 0:
            item = self.files_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        if not self.uploaded_files:
            self.empty_label = QLabel("No files attached yet.\nSupported formats: PDF, PPT/PPTX, DOC/DOCX, Images, Text, Video.")
            self.empty_label.setAlignment(Qt.AlignCenter)
            self.empty_label.setStyleSheet("color: #718096; font-size: 13px; padding: 30px;")
            self.files_layout.addWidget(self.empty_label)
            self.files_layout.addStretch()
        else:
            for doc in self.uploaded_files:
                item_widget = FileItemWidget(doc)
                item_widget.remove_clicked.connect(self._remove_file)
                self.files_layout.addWidget(item_widget)
            self.files_layout.addStretch()

    def _on_start_clicked(self):
        self.start_session_requested.emit(
            self.duration_seconds,
            self.uploaded_files,
            self.blocked_apps_widget.items,
            self.blocked_domains_widget.items,
        )

    def _toggle_theme(self):
        self.theme_manager.toggle_theme()

    def _on_theme_changed(self, new_theme: str):
        self._update_theme_btn_text()

    def _update_theme_btn_text(self):
        curr = self.theme_manager.current_theme
        if curr == "dark":
            self.theme_btn.setText("☀️ Light Mode")
        else:
            self.theme_btn.setText("🌙 Dark Mode")
