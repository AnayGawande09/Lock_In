"""
Focus Session Screen for LockIn.
Layout:
- LEFT: Resource/file sidebar
- CENTER: Large document viewer area (supports native PDF viewing, Text/Markdown, Images) + Bottom Todo List Widget
- TOP-RIGHT: Countdown timer in header
- RIGHT: Collapsible AI Chatbot UI panel
"""

from typing import List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QListWidget, QListWidgetItem, QTextBrowser, QFileDialog, QSplitter,
    QMessageBox
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from src.styles.theme_manager import ThemeManager
from src.models.document_model import DocumentItem
from src.models.timer_model import TimerModel, TimerState
from src.services.block_service import BlockService
from src.services.file_service import FileService
from src.services.lock_service import WindowsLockService
from src.services.office_convert_service import OfficeConvertWorker
from src.services.storage_service import StorageService
from src.utils.helpers import format_hh_mm_ss
from src.views.components.pdf_viewer import PdfViewerWidget
from src.views.components.todo_widget import TodoListWidget
from src.views.components.chatbot_widget import ChatbotWidget

EARLY_EXIT_TITLE = "Early Exit Unavailable"
EARLY_EXIT_MESSAGE = (
    "Hardware/OTP authentication will be available in a future version.\n\n"
    "This focus session cannot be ended early — it will unlock automatically "
    "when the countdown reaches zero."
)


class FocusSessionScreen(QWidget):
    """
    Focus Session Screen widget.
    Integrates native PDF viewer, compact TodoListWidget, and ChatbotWidget.
    """
    end_session_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.uploaded_files: List[DocumentItem] = []
        self.active_document: DocumentItem = None
        self._office_convert_worker = None
        self._current_session_id = None

        # OS-level focus lock (topmost + taskbar hide + keyboard hook)
        self._lock_service = WindowsLockService.instance()
        self._locked_active = False
        self._prev_window_flags = None

        # App/website blocking (manual selection only)
        self._block_service = BlockService.instance()
        self._block_service.hosts_edit_failed.connect(self._on_hosts_edit_failed)
        self._pending_blocked_apps: List[str] = []
        self._pending_blocked_domains: List[str] = []

        # Decoupled Timer Model
        self.timer_model = TimerModel()
        self.timer_model.tick.connect(self._on_timer_tick)
        self.timer_model.state_changed.connect(self._on_timer_state_changed)
        self.timer_model.session_completed.connect(self._on_session_completed)

        self.theme_manager = ThemeManager.instance()
        self.theme_manager.theme_changed.connect(self._on_theme_changed)

        self.init_ui()

    def start_session(self, duration_seconds: int, files: List[DocumentItem],
                       blocked_apps: List[str] = None, blocked_domains: List[str] = None):
        """Initialize session with selected duration, uploaded files, and block lists."""
        self.uploaded_files = list(files)
        self._pending_blocked_apps = list(blocked_apps or [])
        self._pending_blocked_domains = list(blocked_domains or [])
        self._populate_file_sidebar()

        # Auto-select first file if available
        if self.uploaded_files:
            self._select_file_by_index(0)
        else:
            self._show_empty_viewer_placeholder()

        # Engage OS-level restrictions before the countdown starts, so there
        # is no window where the session is "started" but not yet locked.
        self._engage_lock()

        self._current_session_id = StorageService.start_session_record(duration_seconds)

        # Set duration and start timer asynchronously
        self.timer_model.set_duration(duration_seconds)
        self.timer_model.start()

    # =========================================================================
    # OS-LEVEL FOCUS LOCK (topmost + taskbar hide + keyboard hook)
    # =========================================================================
    def _engage_lock(self):
        """Activate OS-level restrictions and make the app window inescapable
        via ordinary window chrome (topmost, frameless, fullscreen)."""
        self._lock_service.engage_lock()
        self._block_service.engage_blocking(self._pending_blocked_apps, self._pending_blocked_domains)
        win = self.window()
        if win is not None:
            self._prev_window_flags = win.windowFlags()
            win.setWindowFlags(
                self._prev_window_flags | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint
            )
            win.showFullScreen()
        self._locked_active = True

    def _release_lock(self):
        """Roll back every restriction _engage_lock() activated. Idempotent."""
        self._lock_service.release_lock()
        self._block_service.release_blocking()
        win = self.window()
        if win is not None and self._prev_window_flags is not None:
            win.setWindowFlags(self._prev_window_flags)
            win.showNormal()
            win.show()
            self._prev_window_flags = None
        self._locked_active = False

    def _on_hosts_edit_failed(self, message: str):
        self.chatbot_widget.add_message(f"⚠️ {message}", sender="ai", is_error=True)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 12, 16, 16)
        main_layout.setSpacing(12)

        # =========================================================================
        # 1. TOP HEADER BAR (End Session, Logo, TOP-RIGHT COUNTDOWN TIMER)
        # =========================================================================
        top_bar = QHBoxLayout()

        self.end_btn = QPushButton("← End Session")
        self.end_btn.setObjectName("themeToggleBtn")
        self.end_btn.setCursor(Qt.PointingHandCursor)
        self.end_btn.clicked.connect(self._on_end_session)
        top_bar.addWidget(self.end_btn)

        top_bar.addSpacing(12)

        logo_container = QHBoxLayout()
        logo_container.setSpacing(6)
        logo_icon = QLabel("🔒")
        logo_icon.setStyleSheet("font-size: 20px;")
        logo_container.addWidget(logo_icon)

        app_title = QLabel("LockIn Focus")
        app_title.setObjectName("appNameLabel")
        app_title.setStyleSheet("font-size: 18px; font-weight: 800;")
        logo_container.addWidget(app_title)
        top_bar.addLayout(logo_container)

        top_bar.addStretch()

        # --- TOP-RIGHT COUNTDOWN TIMER WIDGET (HH:MM:SS) ---
        timer_box = QFrame()
        timer_box.setObjectName("timerBox")
        timer_box_layout = QHBoxLayout(timer_box)
        timer_box_layout.setContentsMargins(12, 4, 12, 4)
        timer_box_layout.setSpacing(10)

        timer_icon = QLabel("⏱️")
        timer_box_layout.addWidget(timer_icon)

        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("timerDisplay")
        timer_box_layout.addWidget(self.timer_label)

        self.play_pause_btn = QPushButton("▶️ Start")
        self.play_pause_btn.setObjectName("themeToggleBtn")
        self.play_pause_btn.setCursor(Qt.PointingHandCursor)
        self.play_pause_btn.clicked.connect(self.timer_model.toggle)
        timer_box_layout.addWidget(self.play_pause_btn)

        self.reset_timer_btn = QPushButton("🔄")
        self.reset_timer_btn.setObjectName("themeToggleBtn")
        self.reset_timer_btn.setToolTip("Reset Timer")
        self.reset_timer_btn.setCursor(Qt.PointingHandCursor)
        self.reset_timer_btn.clicked.connect(self.timer_model.reset)
        timer_box_layout.addWidget(self.reset_timer_btn)

        top_bar.addWidget(timer_box)
        top_bar.addSpacing(12)

        # AI Panel Toggle Button
        self.ai_toggle_btn = QPushButton("🤖 AI Companion")
        self.ai_toggle_btn.setObjectName("themeToggleBtn")
        self.ai_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.ai_toggle_btn.clicked.connect(self._toggle_ai_panel)
        top_bar.addWidget(self.ai_toggle_btn)

        # Theme Toggle Button
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeToggleBtn")
        self._update_theme_btn_text()
        self.theme_btn.clicked.connect(self._toggle_theme)
        top_bar.addWidget(self.theme_btn)

        main_layout.addLayout(top_bar)

        # =========================================================================
        # 2. MAIN HORIZONTAL SPLITTER LAYOUT (LEFT, CENTER, RIGHT)
        # =========================================================================
        self.splitter = QSplitter(Qt.Horizontal)

        # LEFT: Resource / File Sidebar Container
        self.sidebar_frame = QFrame()
        self.sidebar_frame.setObjectName("sidebarFrame")
        sidebar_layout = QVBoxLayout(self.sidebar_frame)
        sidebar_layout.setContentsMargins(12, 12, 12, 12)
        sidebar_layout.setSpacing(10)

        sb_header = QHBoxLayout()
        sb_title = QLabel("Study Resources")
        sb_title.setStyleSheet("font-weight: 700; font-size: 14px;")
        sb_header.addWidget(sb_title)
        sb_header.addStretch()

        self.add_file_btn = QPushButton("➕")
        self.add_file_btn.setObjectName("themeToggleBtn")
        self.add_file_btn.setToolTip("Add resource file")
        self.add_file_btn.setCursor(Qt.PointingHandCursor)
        self.add_file_btn.clicked.connect(self._open_add_file_dialog)
        sb_header.addWidget(self.add_file_btn)
        sidebar_layout.addLayout(sb_header)

        self.file_list_widget = QListWidget()
        self.file_list_widget.itemClicked.connect(self._on_sidebar_file_clicked)
        sidebar_layout.addWidget(self.file_list_widget)

        self.splitter.addWidget(self.sidebar_frame)

        # CENTER AREA: Document Viewer (Majority of Screen) + Bottom Todo List Widget
        center_container = QWidget()
        center_layout = QVBoxLayout(center_container)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(12)

        # Center Top: Document Viewer Frame
        self.viewer_frame = QFrame()
        self.viewer_frame.setObjectName("viewerFrame")
        viewer_layout = QVBoxLayout(self.viewer_frame)
        viewer_layout.setContentsMargins(16, 12, 16, 12)
        viewer_layout.setSpacing(8)

        self.doc_header_layout = QHBoxLayout()
        self.doc_title_label = QLabel("No Document Selected")
        self.doc_title_label.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.doc_header_layout.addWidget(self.doc_title_label)
        self.doc_header_layout.addStretch()

        self.doc_badge_label = QLabel("")
        self.doc_badge_label.setStyleSheet("font-size: 12px; color: #89B4FA; font-weight: 600;")
        self.doc_header_layout.addWidget(self.doc_badge_label)
        viewer_layout.addLayout(self.doc_header_layout)

        # Text Browser for Formatted Reading (.txt, .md)
        self.doc_text_browser = QTextBrowser()
        self.doc_text_browser.setOpenExternalLinks(True)
        viewer_layout.addWidget(self.doc_text_browser, stretch=1)

        # Native PDF Viewer Widget (.pdf)
        self.pdf_viewer = PdfViewerWidget(self)
        self.pdf_viewer.hide()
        viewer_layout.addWidget(self.pdf_viewer, stretch=1)

        # Image Viewer Label (.png, .jpg)
        self.doc_image_label = QLabel()
        self.doc_image_label.setAlignment(Qt.AlignCenter)
        self.doc_image_label.hide()
        viewer_layout.addWidget(self.doc_image_label, stretch=1)

        center_layout.addWidget(self.viewer_frame, stretch=3)

        # Center Bottom: Compact Todo List Widget
        self.todo_widget = TodoListWidget(self)
        self.todo_widget.setFixedHeight(170)
        self.todo_widget.set_tasks(StorageService.load_todos())
        self.todo_widget.tasks_changed.connect(self._on_tasks_changed)
        center_layout.addWidget(self.todo_widget, stretch=1)

        self.splitter.addWidget(center_container)

        # RIGHT: Compact AI Chatbot Panel Widget
        self.chatbot_widget = ChatbotWidget(self)
        self.chatbot_widget.close_requested.connect(self._toggle_ai_panel)
        self.splitter.addWidget(self.chatbot_widget)

        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 1)

        main_layout.addWidget(self.splitter)

    # =========================================================================
    # TIMER MODEL SIGNALS & SLOTS
    # =========================================================================
    def _on_timer_tick(self, remaining_seconds: int, progress: float):
        formatted_time = format_hh_mm_ss(remaining_seconds)
        self.timer_label.setText(formatted_time)

    def _on_timer_state_changed(self, state_value: str):
        if state_value == TimerState.RUNNING.value:
            self.play_pause_btn.setText("⏸️ Pause")
        else:
            self.play_pause_btn.setText("▶️ Start")

    def _on_session_completed(self, duration_seconds: int):
        # Normal completion: unlock immediately, regardless of when the user
        # chooses to click "End Session" and navigate away.
        self._release_lock()
        if self._current_session_id is not None:
            StorageService.complete_session_record(self._current_session_id)
            self._current_session_id = None
        self.timer_label.setText("00:00:00")
        self.play_pause_btn.setText("▶️ Start")
        self.doc_title_label.setText("🎉 Focus Session Completed!")
        self.chatbot_widget.add_message("🎉 **Congratulations!** You completed your focus session! Take a well-deserved break!", sender="ai")

    # =========================================================================
    # SIDEBAR & DOCUMENT VIEWER LOGIC (PDF, TEXT, IMAGE)
    # =========================================================================
    def _populate_file_sidebar(self):
        self.file_list_widget.clear()
        for doc in self.uploaded_files:
            icon_str = FileService.get_file_icon(doc.file_type)
            item = QListWidgetItem(f"{icon_str}  {doc.name}")
            item.setData(Qt.UserRole, doc)
            self.file_list_widget.addItem(item)

    def _on_sidebar_file_clicked(self, item: QListWidgetItem):
        doc: DocumentItem = item.data(Qt.UserRole)
        if doc:
            self._load_document_into_viewer(doc)

    def _select_file_by_index(self, index: int):
        if 0 <= index < self.file_list_widget.count():
            item = self.file_list_widget.item(index)
            self.file_list_widget.setCurrentItem(item)
            self._on_sidebar_file_clicked(item)

    def _load_document_into_viewer(self, doc: DocumentItem):
        self.active_document = doc
        self.doc_title_label.setText(doc.name)
        self.doc_badge_label.setText(f"{doc.file_type.upper()} • {FileService.format_file_size(doc.file_size_bytes)}")

        file_type = doc.file_type.upper()

        if file_type == "PDF":
            self.doc_text_browser.hide()
            self.doc_image_label.hide()
            self.pdf_viewer.show()
            loaded = self.pdf_viewer.load_pdf(doc.file_path)
            if not loaded:
                self.pdf_viewer.hide()
                self.doc_text_browser.setPlainText(f"Could not load PDF document: {doc.name}\nFile location: {doc.file_path}")
                self.doc_text_browser.show()
            self._update_ai_doc_context(doc, doc.file_path)

        elif file_type == "IMAGE":
            self.pdf_viewer.hide()
            self.doc_text_browser.hide()
            pix = QPixmap(doc.file_path)
            if not pix.isNull():
                self.doc_image_label.setPixmap(pix.scaled(600, 500, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.doc_image_label.setText("Image Preview Unavailable")
            self.doc_image_label.show()
            self.chatbot_widget.set_contexts(
                doc_context=f"[The user is currently viewing an image named '{doc.name}'. "
                            f"Its visual content is not available as text.]",
                task_context=self._build_task_context(),
            )

        elif file_type in ("PRESENTATION", "DOCUMENT"):
            self._load_office_document(doc)

        else:
            self.pdf_viewer.hide()
            self.doc_image_label.hide()
            content_type, content_data = FileService.read_document_content(doc.file_path)
            if content_type == "markdown":
                self.doc_text_browser.setMarkdown(content_data)
            else:
                self.doc_text_browser.setPlainText(content_data)
            self.doc_text_browser.show()
            self._update_ai_doc_context(doc, doc.file_path)

    def _load_office_document(self, doc: DocumentItem):
        """
        PPT/PPTX/DOC/DOCX go through LibreOffice headless conversion to PDF
        (off the UI thread) and are then rendered in the same PDF viewer
        used for native PDFs.
        """
        self.doc_image_label.hide()
        self.pdf_viewer.hide()
        self.doc_text_browser.setMarkdown(f"### ⏳ Converting *{doc.name}*…\n\nThis can take a few seconds.")
        self.doc_text_browser.show()

        # A new instance is created per document; results from a superseded
        # worker are ignored by the active-document check in the handlers below.
        self._office_convert_worker = OfficeConvertWorker(doc.file_path)
        self._office_convert_worker.converted.connect(self._on_office_convert_finished)
        self._office_convert_worker.failed.connect(self._on_office_convert_failed)
        self._office_convert_worker.start()

    def _on_office_convert_finished(self, source_path: str, pdf_path: str):
        # Ignore a result for a document the user has already navigated away from.
        if not self.active_document or self.active_document.file_path != source_path:
            return
        self.doc_text_browser.hide()
        self.pdf_viewer.show()
        loaded = self.pdf_viewer.load_pdf(pdf_path)
        if not loaded:
            self.pdf_viewer.hide()
            self.doc_text_browser.setPlainText(f"Converted to PDF but could not render: {source_path}")
            self.doc_text_browser.show()
        # Extract text from the converted PDF (not the original .docx/.pptx
        # bytes) so the AI companion can see the document's actual content.
        self._update_ai_doc_context(self.active_document, pdf_path)

    def _on_office_convert_failed(self, source_path: str, error_message: str):
        if not self.active_document or self.active_document.file_path != source_path:
            return
        self.pdf_viewer.hide()
        self.doc_text_browser.setMarkdown(f"### ⚠️ Couldn't open this document\n\n{error_message}")
        self.doc_text_browser.show()
        self.chatbot_widget.set_contexts(
            doc_context=f"[The user tried to open '{self.active_document.name}' but it could not be "
                        f"converted, so its content is not available.]",
            task_context=self._build_task_context(),
        )

    # =========================================================================
    # AI CONTEXT (active document text + todo list, fed to the chatbot)
    # =========================================================================
    def _update_ai_doc_context(self, doc: DocumentItem, extraction_path: str):
        """Extracts readable text from the given path (a native PDF/text file,
        or a converted PDF for Office documents) and pushes it to the chatbot
        as context, alongside the current todo list."""
        content_type, content_data = FileService.read_document_content(extraction_path)
        if content_type == "image":
            doc_context = f"[Currently viewing: {doc.name} (image content, not extractable as text)]"
        else:
            doc_context = f"[Active Document: {doc.name}]\n{content_data}"
        self.chatbot_widget.set_contexts(doc_context=doc_context, task_context=self._build_task_context())

    def _build_task_context(self) -> str:
        if not self.todo_widget.tasks:
            return ""
        lines = [
            f"{'[x]' if t.is_completed else '[ ]'} {t.title}"
            for t in self.todo_widget.tasks
        ]
        return "Current focus checklist:\n" + "\n".join(lines)

    def _show_empty_viewer_placeholder(self):
        self.doc_title_label.setText("No Document Selected")
        self.doc_badge_label.setText("")
        self.pdf_viewer.hide()
        self.doc_image_label.hide()
        self.doc_text_browser.setMarkdown(
            "### 📚 Welcome to Your Focus Workspace\n\n"
            "Select any study material from the **Study Resources** list on the left to start reading.\n\n"
            "*Click `➕` in the left sidebar to add more study notes, PDFs, presentations, or images.*"
        )
        self.doc_text_browser.show()

    def _open_add_file_dialog(self):
        file_filter = (
            "All Supported Files (*.pdf *.ppt *.pptx *.doc *.docx *.png *.jpg *.jpeg *.webp *.gif *.txt *.md *.py *.json *.mp4 *.mkv *.avi *.mov);;"
            "PDF Documents (*.pdf);;"
            "All Files (*)"
        )
        selected_paths, _ = QFileDialog.getOpenFileNames(
            self, "Add Study Files", "", file_filter
        )
        if selected_paths:
            for path_str in selected_paths:
                if not any(doc.file_path == path_str for doc in self.uploaded_files):
                    doc = FileService.create_document_item(path_str)
                    if doc:
                        self.uploaded_files.append(doc)
            self._populate_file_sidebar()

    # =========================================================================
    # TODO LIST PERSISTENCE
    # =========================================================================
    def _on_tasks_changed(self):
        StorageService.replace_all_todos(self.todo_widget.tasks)
        self.chatbot_widget.set_contexts(
            doc_context=self.chatbot_widget.doc_context,
            task_context=self._build_task_context(),
        )

    # =========================================================================
    # AI CHATBOT CONTROLS
    # =========================================================================
    def _toggle_ai_panel(self):
        if self.chatbot_widget.isVisible():
            self.chatbot_widget.hide()
        else:
            self.chatbot_widget.show()

    # =========================================================================
    # THEME & NAVIGATION CONTROLS
    # =========================================================================
    def _on_end_session(self):
        if self._locked_active:
            QMessageBox.warning(self, EARLY_EXIT_TITLE, EARLY_EXIT_MESSAGE)
            return
        self.timer_model.stop()
        self._release_lock()
        self.end_session_requested.emit()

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
