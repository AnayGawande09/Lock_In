"""
Focus Session Screen (Focus Workspace) for LockIn.
Faithfully recreates the Google Stitch Focus Workspace design in pure native PySide6.

Layout Architecture:
- TOP: Session Control Bar HUD (End Session button, LockIn Focus branding, Live Timer HUD with Focusing pill,
       Pause/Resume, Reset, Mascot companion status, and Dark/Light mode toggle).
- 3-COLUMN WORKSPACE (via QSplitter):
  1. LEFT COLUMN: Study Resources (file count, Add button, active resource highlighting, viewing indicator,
                  native file drag & drop area, dynamic elapsed progress ring card).
  2. CENTER COLUMN: Document Viewer (unified top action toolbar with page pager and zoom controls, native PDF rendering,
                    formatted Markdown/Text viewer, image preview, footer annotation sync bar) +
                    Bottom Session Tasks Card (completed progress badge, progress bar, add task dock, checklist items).
  3. RIGHT COLUMN: LockIn AI Copilot (mascot avatar, status, clear/collapse actions, quick prompt suggestion chips,
                   user & AI chat bubbles, clipboard copy button, input dock, async GeminiWorker integration).
- MODAL: End Session Confirmation Dialog ("Conclude Current Session?" with dynamic time/task stats, Keep Working, Save & Exit).
"""

import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QScrollArea, QSplitter, QProgressBar, QDialog,
    QFileDialog, QTextBrowser, QApplication, QMessageBox
)
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QTimer
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QBrush

from src.models.document_model import DocumentItem
from src.models.timer_model import TimerModel, TimerState
from src.models.todo_model import Task
from src.services.block_service import BlockService
from src.services.file_service import FileService
from src.services.ai_service import GeminiWorker
from src.services.lock_service import WindowsLockService
from src.services.office_convert_service import OfficeConvertWorker
from src.services.storage_service import StorageService
from src.services.quiz_service import DocumentContextProvider
from src.services.quiz_manager import QuizManager
from src.styles.theme_manager import ThemeManager
from src.utils.helpers import format_hh_mm_ss
from src.views.components.pdf_viewer import PdfViewerWidget
from src.views.components.mascot import StaticMascotWidget
from src.config import get_current_user_name

EARLY_EXIT_TITLE = "Early Exit Unavailable"
EARLY_EXIT_MESSAGE = (
    "Hardware/OTP authentication will be available in a future version.\n\n"
    "This focus session cannot be ended early — it will unlock automatically "
    "when the countdown reaches zero."
)


# =========================================================================
# 1. CIRCULAR PROGRESS RING WIDGET (Left Sidebar Footer)
# =========================================================================
class CircularProgressRingWidget(QWidget):
    """
    Mini circular progress ring for the sidebar session elapsed footer.
    """
    def __init__(self, size=32, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.progress_ratio = 0.0  # 0.0 -> 1.0 (elapsed ratio)

    def set_progress(self, ratio: float):
        self.progress_ratio = max(0.0, min(1.0, ratio))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        margin = 3.5
        rect = QRectF(margin, margin, w - 2 * margin, h - 2 * margin)

        is_dark = ThemeManager.instance().current_theme == "dark"

        # Background track
        track_color = QColor("#343439" if is_dark else "#e2e8f0")
        painter.setPen(QPen(track_color, 3.5, Qt.SolidLine, Qt.RoundCap))
        painter.drawEllipse(rect)

        # Progress arc (starts at 12 o'clock = 90 degrees, goes clockwise = negative span)
        if self.progress_ratio > 0.0:
            arc_color = QColor("#8083ff" if is_dark else "#4f46e5")
            painter.setPen(QPen(arc_color, 3.5, Qt.SolidLine, Qt.RoundCap))
            span_angle = -int(self.progress_ratio * 360 * 16)
            painter.drawArc(rect, 90 * 16, span_angle)

        painter.end()


# =========================================================================
# 2. END SESSION CONFIRMATION DIALOG
# =========================================================================
class EndSessionDialog(QDialog):
    """
    Modal confirmation dialog displayed when user clicks 'End Session'.
    Calculates completed minutes and task progress dynamically.
    """
    def __init__(self, elapsed_seconds: int, completed_tasks: int, total_tasks: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Conclude Current Session?")
        self.setModal(True)
        self.setFixedWidth(460)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)

        is_dark = ThemeManager.instance().current_theme == "dark"

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(12, 12, 12, 12)

        self.card = QFrame()
        self.card.setObjectName("endSessionDialogCard")
        bg_col = "#1a1b20" if is_dark else "#ffffff"
        border_col = "#292a2e" if is_dark else "#cbd5e1"
        self.card.setStyleSheet(f"QFrame#endSessionDialogCard {{ background-color: {bg_col}; border: 1px solid {border_col}; border-radius: 16px; }}")

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(24, 24, 24, 24)
        card_layout.setSpacing(16)
        root_layout.addWidget(self.card)

        # Header with Alert Icon
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        hdr.setAlignment(Qt.AlignVCenter)

        icon_lbl = QLabel("⏸️")
        icon_lbl.setStyleSheet("font-size: 22px; background-color: transparent;")
        hdr.addWidget(icon_lbl)

        title_lbl = QLabel("Conclude Current Session?")
        title_lbl.setObjectName("endSessionTitle")
        title_col = "#ffb4ab" if is_dark else "#b91c1c"
        title_lbl.setStyleSheet(f"color: {title_col}; font-family: 'Geist', 'Inter', sans-serif; font-size: 18px; font-weight: 700; background-color: transparent;")
        hdr.addWidget(title_lbl)
        hdr.addStretch()
        card_layout.addLayout(hdr)

        # Body description with dynamic session metrics
        elapsed_mins = max(1, elapsed_seconds // 60) if elapsed_seconds > 0 else 0
        task_str = f"{completed_tasks} out of {total_tasks} focus tasks" if total_tasks > 0 else "0 focus tasks"
        desc_text = (
            f"You have completed {elapsed_mins} minutes and {task_str}. "
            "Ending now will record this session in your daily metrics."
        )
        body_lbl = QLabel(desc_text)
        body_lbl.setObjectName("endSessionBody")
        body_lbl.setWordWrap(True)
        text_col = "#c7c4d7" if is_dark else "#334155"
        body_lbl.setStyleSheet(f"color: {text_col}; font-family: 'Inter', sans-serif; font-size: 13px; line-height: 1.5; background-color: transparent;")
        card_layout.addWidget(body_lbl)

        # Footer Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)
        btn_layout.addStretch()

        self.cancel_btn = QPushButton("Keep Working")
        self.cancel_btn.setObjectName("endSessionCancelBtn")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_bg = "#1f1f24" if is_dark else "#f1f5f9"
        cancel_txt = "#e3e2e8" if is_dark else "#0f172a"
        cancel_brd = "#343439" if is_dark else "#cbd5e1"
        self.cancel_btn.setStyleSheet(
            f"QPushButton {{ background-color: {cancel_bg}; color: {cancel_txt}; border: 1px solid {cancel_brd}; border-radius: 8px; font-size: 13px; font-weight: 600; padding: 8px 18px; }}"
            f"QPushButton:hover {{ background-color: {'#292a2e' if is_dark else '#e2e8f0'}; }}"
        )
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        self.confirm_btn = QPushButton("Save && Exit")
        self.confirm_btn.setObjectName("endSessionConfirmBtn")
        self.confirm_btn.setCursor(Qt.PointingHandCursor)
        confirm_bg = "#93000a" if is_dark else "#b91c1c"
        confirm_txt = "#ffdad6" if is_dark else "#ffffff"
        self.confirm_btn.setStyleSheet(
            f"QPushButton {{ background-color: {confirm_bg}; color: {confirm_txt}; border: 1px solid {confirm_bg}; border-radius: 8px; font-size: 13px; font-weight: 700; padding: 8px 18px; }}"
            f"QPushButton:hover {{ background-color: {'#ba1a1a' if is_dark else '#991b1b'}; }}"
        )
        self.confirm_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.confirm_btn)

        card_layout.addLayout(btn_layout)


# =========================================================================
# 3. TOP SESSION CONTROL BAR HUD
# =========================================================================
class FocusTopHudWidget(QFrame):
    """
    Top session control bar featuring End Session action, LockIn Focus branding,
    center live timer HUD with status pill, pause/resume, reset controls,
    and companion mascot status widget.
    """
    end_session_clicked = Signal()
    pause_resume_clicked = Signal()
    reset_clicked = Signal()
    theme_toggle_clicked = Signal()
    ai_toggle_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("focusTopHud")
        self.init_ui()

    def init_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 6, 20, 6)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignVCenter)

        # -----------------------------------------------------------------
        # Left: End Session Button & Branding
        # -----------------------------------------------------------------
        self.end_btn = QPushButton("← End Session")
        self.end_btn.setObjectName("focusEndSessionBtn")
        self.end_btn.setCursor(Qt.PointingHandCursor)
        self.end_btn.clicked.connect(self.end_session_clicked.emit)
        layout.addWidget(self.end_btn)

        brand_box = QHBoxLayout()
        brand_box.setSpacing(8)
        brand_box.setAlignment(Qt.AlignVCenter)

        lock_icon = QLabel("🔒")
        lock_icon.setStyleSheet("font-size: 16px; background-color: transparent;")
        brand_box.addWidget(lock_icon)

        brand_title = QLabel("LockIn Focus")
        brand_title.setObjectName("focusBrandTitle")
        brand_box.addWidget(brand_title)
        layout.addLayout(brand_box)

        layout.addStretch()

        # -----------------------------------------------------------------
        # Center: Prominent Live Timer HUD
        # -----------------------------------------------------------------
        timer_box = QFrame()
        timer_box.setObjectName("focusTimerHud")
        tb_layout = QHBoxLayout(timer_box)
        tb_layout.setContentsMargins(14, 4, 14, 4)
        tb_layout.setSpacing(12)
        tb_layout.setAlignment(Qt.AlignVCenter)

        # Focusing status pill
        self.status_pill = QLabel("● FOCUSING")
        self.status_pill.setObjectName("focusStatusPill")
        self.status_pill.setAlignment(Qt.AlignCenter)
        tb_layout.addWidget(self.status_pill)

        # Countdown display
        self.countdown_label = QLabel("00:00:00")
        self.countdown_label.setObjectName("focusTimerCountdown")
        self.countdown_label.setAlignment(Qt.AlignCenter)
        tb_layout.addWidget(self.countdown_label)

        # Pause / Resume Button
        self.pause_resume_btn = QPushButton("⏸")
        self.pause_resume_btn.setObjectName("focusHudIconBtn")
        self.pause_resume_btn.setToolTip("Pause / Resume Session")
        self.pause_resume_btn.setCursor(Qt.PointingHandCursor)
        self.pause_resume_btn.clicked.connect(self.pause_resume_clicked.emit)
        tb_layout.addWidget(self.pause_resume_btn)

        # Reset Timer Button
        self.reset_btn = QPushButton("🔄")
        self.reset_btn.setObjectName("focusHudIconBtn")
        self.reset_btn.setToolTip("Reset Timer to Initial Duration")
        self.reset_btn.setCursor(Qt.PointingHandCursor)
        self.reset_btn.clicked.connect(self.reset_clicked.emit)
        tb_layout.addWidget(self.reset_btn)

        layout.addWidget(timer_box)
        layout.addStretch()

        # -----------------------------------------------------------------
        # Right: Companion Widget, AI Toggle, & Theme Switch
        # -----------------------------------------------------------------
        companion_box = QFrame()
        companion_box.setObjectName("focusCompanionCard")
        cb_layout = QHBoxLayout(companion_box)
        cb_layout.setContentsMargins(8, 4, 10, 4)
        cb_layout.setSpacing(8)
        cb_layout.setAlignment(Qt.AlignVCenter)

        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(26, 26)
        self.update_avatar()
        cb_layout.addWidget(self.avatar_label)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        self.user_name_lbl = QLabel(get_current_user_name())
        self.user_name_lbl.setObjectName("focusCompanionName")
        text_col.addWidget(self.user_name_lbl)

        self.companion_status_lbl = QLabel("Locked In")
        self.companion_status_lbl.setObjectName("focusCompanionStatus")
        text_col.addWidget(self.companion_status_lbl)

        cb_layout.addLayout(text_col)
        layout.addWidget(companion_box)

        # AI Copilot toggle button
        self.ai_btn = QPushButton("🤖")
        self.ai_btn.setObjectName("focusHudIconBtn")
        self.ai_btn.setToolTip("Toggle AI Copilot Panel")
        self.ai_btn.setCursor(Qt.PointingHandCursor)
        self.ai_btn.clicked.connect(self.ai_toggle_clicked.emit)
        layout.addWidget(self.ai_btn)

        # Theme toggle button
        self.theme_btn = QPushButton("☀️")
        self.theme_btn.setObjectName("focusHudIconBtn")
        self.theme_btn.setToolTip("Toggle Theme (Dark / Light)")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.clicked.connect(self.theme_toggle_clicked.emit)
        layout.addWidget(self.theme_btn)

    def update_avatar(self):
        is_dark = ThemeManager.instance().current_theme == "dark"
        pix = StaticMascotWidget.get_avatar_pixmap(size=26, is_dark=is_dark)
        self.avatar_label.setPixmap(pix)

    def set_time_text(self, text: str):
        self.countdown_label.setText(text)

    def set_running_state(self, is_running: bool):
        if is_running:
            self.status_pill.setText("● FOCUSING")
            self.status_pill.setObjectName("focusStatusPill")
            self.pause_resume_btn.setText("⏸")
            self.pause_resume_btn.setToolTip("Pause Session")
            self.companion_status_lbl.setText("Locked In")
        else:
            self.status_pill.setText("⏸ PAUSED")
            self.status_pill.setObjectName("focusStatusPillPaused")
            self.pause_resume_btn.setText("▶")
            self.pause_resume_btn.setToolTip("Resume Session")
            self.companion_status_lbl.setText("Paused")

        # Force re-styling of status pill
        self.status_pill.style().unpolish(self.status_pill)
        self.status_pill.style().polish(self.status_pill)

    def update_theme_icon(self, is_dark: bool):
        self.theme_btn.setText("☀️" if is_dark else "🌙")
        self.update_avatar()


# =========================================================================
# 4. LEFT COLUMN: STUDY RESOURCES SIDEBAR
# =========================================================================
class ResourceCardWidget(QFrame):
    """
    Single study resource card displaying format icon, title, page/size status,
    and active selection highlight with accent border.
    """
    clicked = Signal(object)  # (DocumentItem)

    def __init__(self, doc: DocumentItem, is_active: bool = False, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.is_active = is_active
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("focusResourceCardActive" if is_active else "focusResourceCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        # Top row: Icon + Filename + Active Eye
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        top_row.setAlignment(Qt.AlignVCenter)

        icon_str = FileService.get_file_icon(doc.file_type)
        icon_lbl = QLabel(icon_str)
        icon_lbl.setStyleSheet("font-size: 14px; background-color: transparent;")
        top_row.addWidget(icon_lbl)

        name_lbl = QLabel(doc.name)
        name_lbl.setObjectName("focusResourceCardTitle")
        name_lbl.setToolTip(doc.file_path)
        top_row.addWidget(name_lbl, stretch=1)

        if is_active:
            eye_lbl = QLabel("👁️")
            eye_lbl.setStyleSheet("font-size: 12px; background-color: transparent;")
            top_row.addWidget(eye_lbl)

        layout.addLayout(top_row)

        # Bottom row: Format & Size + Status
        bot_row = QHBoxLayout()
        bot_row.setSpacing(4)
        bot_row.setAlignment(Qt.AlignVCenter)

        size_str = FileService.format_file_size(doc.file_size_bytes)
        meta_lbl = QLabel(f"{doc.file_type} • {size_str}")
        meta_lbl.setObjectName("focusResourceCardMeta")
        bot_row.addWidget(meta_lbl)
        bot_row.addStretch()

        status_lbl = QLabel("Active" if is_active else "Ready")
        status_lbl.setObjectName("focusResourceCardMeta")
        if is_active:
            status_lbl.setStyleSheet("color: #8083ff; font-weight: 700; background-color: transparent;")
        bot_row.addWidget(status_lbl)

        layout.addLayout(bot_row)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.doc)
        super().mousePressEvent(event)


class StudyResourcesSidebarWidget(QFrame):
    """
    Left column container displaying attached study materials, active document state,
    native drag & drop upload slate, and session elapsed progress ring.
    """
    file_selected = Signal(object)  # (DocumentItem)
    add_files_requested = Signal()
    files_dropped = Signal(list)     # (list_of_path_strings)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("focusSidebarCard")
        self.setFixedWidth(260)
        self.uploaded_files: List[DocumentItem] = []
        self.active_doc_id: Optional[str] = None
        self.setAcceptDrops(True)

        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # -----------------------------------------------------------------
        # Header: Title + Count Badge + Add Button
        # -----------------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(8)
        header.setAlignment(Qt.AlignVCenter)

        title = QLabel("Study Resources")
        title.setObjectName("focusSidebarHeaderTitle")
        header.addWidget(title)

        self.count_badge = QLabel("0")
        self.count_badge.setObjectName("focusResourceBadge")
        header.addWidget(self.count_badge)

        header.addStretch()

        self.add_btn = QPushButton("+")
        self.add_btn.setObjectName("focusSidebarAddBtn")
        self.add_btn.setToolTip("Add resource file")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self.add_files_requested.emit)
        header.addWidget(self.add_btn)

        main_layout.addLayout(header)

        # -----------------------------------------------------------------
        # Scrollable Resources List
        # -----------------------------------------------------------------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.list_layout = QVBoxLayout(self.scroll_content)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(6)
        self.list_layout.addStretch()

        self.scroll.setWidget(self.scroll_content)
        main_layout.addWidget(self.scroll, stretch=1)

        # -----------------------------------------------------------------
        # Native Drag & Drop Slate
        # -----------------------------------------------------------------
        self.drop_slate = QFrame()
        self.drop_slate.setObjectName("focusDropSlate")
        self.drop_slate.setCursor(Qt.PointingHandCursor)
        ds_layout = QVBoxLayout(self.drop_slate)
        ds_layout.setContentsMargins(10, 12, 10, 12)
        ds_layout.setSpacing(3)
        ds_layout.setAlignment(Qt.AlignCenter)

        cloud_icon = QLabel("☁️")
        cloud_icon.setStyleSheet("font-size: 18px; background-color: transparent;")
        cloud_icon.setAlignment(Qt.AlignCenter)
        ds_layout.addWidget(cloud_icon)

        drop_title = QLabel("Drop syllabus or PDF")
        drop_title.setObjectName("focusDropSlateTitle")
        drop_title.setAlignment(Qt.AlignCenter)
        ds_layout.addWidget(drop_title)

        drop_sub = QLabel("Auto-indexes for AI chat")
        drop_sub.setObjectName("focusDropSlateSub")
        drop_sub.setAlignment(Qt.AlignCenter)
        ds_layout.addWidget(drop_sub)

        self.drop_slate.mousePressEvent = lambda e: self.add_files_requested.emit()
        main_layout.addWidget(self.drop_slate)

        # -----------------------------------------------------------------
        # Footer: Elapsed Progress Ring & Session Duration
        # -----------------------------------------------------------------
        progress_card = QFrame()
        progress_card.setObjectName("focusProgressCard")
        pc_layout = QHBoxLayout(progress_card)
        pc_layout.setContentsMargins(10, 8, 10, 8)
        pc_layout.setSpacing(10)
        pc_layout.setAlignment(Qt.AlignVCenter)

        self.progress_ring = CircularProgressRingWidget(size=32)
        pc_layout.addWidget(self.progress_ring)

        prog_text_col = QVBoxLayout()
        prog_text_col.setContentsMargins(0, 0, 0, 0)
        prog_text_col.setSpacing(2)

        self.elapsed_title = QLabel("0% Elapsed")
        self.elapsed_title.setObjectName("focusProgressTitle")
        prog_text_col.addWidget(self.elapsed_title)

        self.elapsed_sub = QLabel("00m of 00m session")
        self.elapsed_sub.setObjectName("focusProgressSub")
        prog_text_col.addWidget(self.elapsed_sub)

        pc_layout.addLayout(prog_text_col, stretch=1)

        hourglass_icon = QLabel("⏳")
        hourglass_icon.setStyleSheet("font-size: 14px; background-color: transparent;")
        pc_layout.addWidget(hourglass_icon)

        main_layout.addWidget(progress_card)

    def set_files(self, files: List[DocumentItem], active_doc: Optional[DocumentItem] = None):
        self.uploaded_files = list(files)
        if active_doc:
            self.active_doc_id = active_doc.id
        elif self.uploaded_files and not self.active_doc_id:
            self.active_doc_id = self.uploaded_files[0].id

        self.count_badge.setText(str(len(self.uploaded_files)))
        self._refresh_list()

    def set_active_document(self, doc: DocumentItem):
        self.active_doc_id = doc.id if doc else None
        self._refresh_list()

    def _refresh_list(self):
        # Clear existing cards and spacers
        while self.list_layout.count() > 0:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for doc in self.uploaded_files:
            is_active = (doc.id == self.active_doc_id)
            card = ResourceCardWidget(doc, is_active=is_active)
            card.clicked.connect(self.file_selected.emit)
            self.list_layout.addWidget(card)

        self.list_layout.addStretch()

    def update_progress(self, elapsed_seconds: int, total_seconds: int):
        if total_seconds > 0:
            ratio = max(0.0, min(1.0, elapsed_seconds / float(total_seconds)))
            pct = int(ratio * 100)
            self.progress_ring.set_progress(ratio)
            self.elapsed_title.setText(f"{pct}% Elapsed")

            elapsed_m = elapsed_seconds // 60
            total_m = total_seconds // 60
            self.elapsed_sub.setText(f"{elapsed_m:02d}m of {total_m:02d}m session")
        else:
            self.progress_ring.set_progress(0.0)
            self.elapsed_title.setText("0% Elapsed")
            self.elapsed_sub.setText("00m session")

    # Native OS Drag & Drop Events
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        file_paths = []
        for u in urls:
            local_path = u.toLocalFile()
            if os.path.isfile(local_path):
                file_paths.append(local_path)

        if file_paths:
            self.files_dropped.emit(file_paths)
            event.acceptProposedAction()
        else:
            event.ignore()


# =========================================================================
# 5. CENTER COLUMN: DOCUMENT VIEWER WORKSPACE
# =========================================================================
class DocumentWorkspaceWidget(QFrame):
    """
    Center column document viewer with unified top action toolbar (page pager, zoom controls,
    fullscreen mode), support for native PDF, formatted Markdown/Text, and Image rendering.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("focusDocViewerCard")
        self.active_doc: Optional[DocumentItem] = None
        self.is_fullscreen = False

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # -----------------------------------------------------------------
        # Document Action Toolbar
        # -----------------------------------------------------------------
        self.toolbar = QFrame()
        self.toolbar.setObjectName("focusDocToolbar")
        tb_layout = QHBoxLayout(self.toolbar)
        tb_layout.setContentsMargins(14, 6, 14, 6)
        tb_layout.setSpacing(10)
        tb_layout.setAlignment(Qt.AlignVCenter)

        # Document icon + title
        doc_icon = QLabel("📖")
        doc_icon.setStyleSheet("font-size: 16px; background-color: transparent;")
        tb_layout.addWidget(doc_icon)

        self.doc_title_lbl = QLabel("No Document Selected")
        self.doc_title_lbl.setObjectName("focusDocTitle")
        tb_layout.addWidget(self.doc_title_lbl, stretch=1)

        # Controls HUD (Pager & Zoom)
        self.controls_hud = QHBoxLayout()
        self.controls_hud.setSpacing(8)
        self.controls_hud.setAlignment(Qt.AlignVCenter)

        # Page Pager Box
        self.pager_box = QFrame()
        self.pager_box.setObjectName("focusDocHudBox")
        pb_layout = QHBoxLayout(self.pager_box)
        pb_layout.setContentsMargins(4, 2, 4, 2)
        pb_layout.setSpacing(4)
        pb_layout.setAlignment(Qt.AlignVCenter)

        self.prev_page_btn = QPushButton("◀")
        self.prev_page_btn.setObjectName("focusDocHudBtn")
        self.prev_page_btn.setCursor(Qt.PointingHandCursor)
        pb_layout.addWidget(self.prev_page_btn)

        self.pager_label = QLabel("1 / 1")
        self.pager_label.setObjectName("focusDocPagerLabel")
        pb_layout.addWidget(self.pager_label)

        self.next_page_btn = QPushButton("▶")
        self.next_page_btn.setObjectName("focusDocHudBtn")
        self.next_page_btn.setCursor(Qt.PointingHandCursor)
        pb_layout.addWidget(self.next_page_btn)

        self.controls_hud.addWidget(self.pager_box)

        # Zoom Controls Box
        self.zoom_box = QFrame()
        self.zoom_box.setObjectName("focusDocHudBox")
        zb_layout = QHBoxLayout(self.zoom_box)
        zb_layout.setContentsMargins(4, 2, 4, 2)
        zb_layout.setSpacing(4)
        zb_layout.setAlignment(Qt.AlignVCenter)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setObjectName("focusDocHudBtn")
        self.zoom_out_btn.setCursor(Qt.PointingHandCursor)
        zb_layout.addWidget(self.zoom_out_btn)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("focusDocZoomLabel")
        zb_layout.addWidget(self.zoom_label)

        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setObjectName("focusDocHudBtn")
        self.zoom_in_btn.setCursor(Qt.PointingHandCursor)
        zb_layout.addWidget(self.zoom_in_btn)

        self.controls_hud.addWidget(self.zoom_box)

        # Fullscreen Toggle Button
        self.fullscreen_btn = QPushButton("⛶")
        self.fullscreen_btn.setObjectName("focusDocHudBtn")
        self.fullscreen_btn.setToolTip("Toggle Full Reading Focus Mode")
        self.fullscreen_btn.setCursor(Qt.PointingHandCursor)
        self.controls_hud.addWidget(self.fullscreen_btn)

        tb_layout.addLayout(self.controls_hud)
        layout.addWidget(self.toolbar)

        # -----------------------------------------------------------------
        # Document Viewports
        # -----------------------------------------------------------------
        # 1. Native PDF Viewer Widget
        self.pdf_viewer = PdfViewerWidget(self)
        self.pdf_viewer.set_toolbar_visible(False)  # Driven by unified toolbar
        self.pdf_viewer.page_changed.connect(self._on_pdf_page_changed)
        self.pdf_viewer.zoom_changed.connect(self._on_pdf_zoom_changed)
        self.prev_page_btn.clicked.connect(self.pdf_viewer.prev_page)
        self.next_page_btn.clicked.connect(self.pdf_viewer.next_page)
        self.zoom_out_btn.clicked.connect(self.pdf_viewer.zoom_out)
        self.zoom_in_btn.clicked.connect(self.pdf_viewer.zoom_in)
        self.pdf_viewer.hide()
        layout.addWidget(self.pdf_viewer, stretch=1)

        # 2. Markdown & Formatted Text Browser
        self.text_browser = QTextBrowser(self)
        self.text_browser.setObjectName("focusDocReadingSlate")
        self.text_browser.setOpenExternalLinks(True)
        self.text_browser.hide()
        layout.addWidget(self.text_browser, stretch=1)

        # 3. Image Viewer Label
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setObjectName("focusDocReadingSlate")
        self.image_label.hide()
        layout.addWidget(self.image_label, stretch=1)

        # 4. Empty State Placeholder
        self.empty_placeholder = QTextBrowser(self)
        self.empty_placeholder.setObjectName("focusDocReadingSlate")
        self.empty_placeholder.setOpenExternalLinks(True)
        self._show_empty_placeholder()
        layout.addWidget(self.empty_placeholder, stretch=1)

        # -----------------------------------------------------------------
        # Document Footer Annotation / Copilot Sync Bar
        # -----------------------------------------------------------------
        self.footer_bar = QFrame()
        self.footer_bar.setObjectName("focusDocFooterBar")
        fb_layout = QHBoxLayout(self.footer_bar)
        fb_layout.setContentsMargins(14, 6, 14, 6)
        fb_layout.setSpacing(8)
        fb_layout.setAlignment(Qt.AlignVCenter)

        note_icon = QLabel("📝")
        note_icon.setStyleSheet("font-size: 13px; background-color: transparent;")
        fb_layout.addWidget(note_icon)

        self.footer_note = QLabel("Study materials active and indexed for LockIn AI Copilot.")
        self.footer_note.setObjectName("focusDocFooterNote")
        fb_layout.addWidget(self.footer_note, stretch=1)

        highlight_btn = QPushButton("Add Note")
        highlight_btn.setObjectName("focusAiHeaderBtn")
        highlight_btn.setCursor(Qt.PointingHandCursor)
        fb_layout.addWidget(highlight_btn)

        layout.addWidget(self.footer_bar)

    def load_document(self, doc: Optional[DocumentItem]):
        if not doc:
            self._show_empty_placeholder()
            return

        self.active_doc = doc
        self.doc_title_lbl.setText(doc.name)
        self.doc_title_lbl.setToolTip(doc.file_path)

        file_type = doc.file_type.upper()

        if file_type == "PDF":
            self.text_browser.hide()
            self.image_label.hide()
            self.empty_placeholder.hide()
            self.pdf_viewer.show()
            self.pager_box.show()
            self.zoom_box.show()

            loaded = self.pdf_viewer.load_pdf(doc.file_path)
            if not loaded:
                self.pdf_viewer.hide()
                self.text_browser.setPlainText(f"Could not render PDF document: {doc.name}\nPath: {doc.file_path}")
                self.text_browser.show()
                self.pager_box.hide()

        elif file_type == "IMAGE":
            self.pdf_viewer.hide()
            self.text_browser.hide()
            self.empty_placeholder.hide()
            self.pager_box.hide()
            self.zoom_box.hide()

            pix = QPixmap(doc.file_path)
            if not pix.isNull():
                self.image_label.setPixmap(pix.scaled(720, 540, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.image_label.setText("Image Preview Unavailable")
            self.image_label.show()

        else:
            self.pdf_viewer.hide()
            self.image_label.hide()
            self.empty_placeholder.hide()
            self.pager_box.hide()
            self.zoom_box.hide()

            content_type, content_data = FileService.read_document_content(doc.file_path)
            if content_type == "markdown":
                self.text_browser.setMarkdown(content_data)
            else:
                self.text_browser.setPlainText(content_data)
            self.text_browser.show()

    def show_message_markdown(self, doc: DocumentItem, markdown: str):
        """Show a status/error message in place of the document body."""
        self.active_doc = doc
        self.doc_title_lbl.setText(doc.name)
        self.doc_title_lbl.setToolTip(doc.file_path)
        self.pdf_viewer.hide()
        self.image_label.hide()
        self.empty_placeholder.hide()
        self.pager_box.hide()
        self.zoom_box.hide()
        self.text_browser.setMarkdown(markdown)
        self.text_browser.show()

    def show_converted_pdf(self, pdf_path: str, source_path: str) -> bool:
        """Render a PDF converted from an Office document in the PDF viewer."""
        self.text_browser.hide()
        self.image_label.hide()
        self.empty_placeholder.hide()
        self.pdf_viewer.show()
        self.pager_box.show()
        self.zoom_box.show()
        loaded = self.pdf_viewer.load_pdf(pdf_path)
        if not loaded:
            self.pdf_viewer.hide()
            self.pager_box.hide()
            self.text_browser.setPlainText(f"Converted to PDF but could not render: {source_path}")
            self.text_browser.show()
        return loaded

    def _show_empty_placeholder(self):
        self.active_doc = None
        self.doc_title_lbl.setText("No Document Selected")
        self.pager_box.hide()
        self.zoom_box.hide()
        self.pdf_viewer.hide()
        self.text_browser.hide()
        self.image_label.hide()
        self.empty_placeholder.show()
        self.empty_placeholder.setMarkdown(
            "## 📚 Focus Workspace\n\n"
            "Select any study resource on the left or drop files into the sidebar to start reading.\n\n"
            "- **PDF Documents**: Read with native zoom & page flip.\n"
            "- **Notes & Markdown**: Clean distraction-free typography.\n"
            "- **AI Copilot**: Ask questions about your materials anytime on the right panel.\n"
        )

    def _on_pdf_page_changed(self, current_page: int, total_pages: int):
        self.pager_label.setText(f"{current_page} / {total_pages}")
        self.prev_page_btn.setEnabled(current_page > 1)
        self.next_page_btn.setEnabled(current_page < total_pages)

    def _on_pdf_zoom_changed(self, zoom_pct: int):
        self.zoom_label.setText(f"{zoom_pct}%")


# =========================================================================
# 6. CENTER COLUMN: SESSION TASKS CARD
# =========================================================================
class StitchTaskRowWidget(QFrame):
    """
    Single task checklist row with custom checkbox, strikethrough styling on completion,
    status pill ('Done', 'In Progress', 'Next'), and delete action.
    """
    status_changed = Signal(str, bool)  # (task_id, is_completed)
    delete_clicked = Signal(str)        # (task_id)

    def __init__(self, task: Task, index: int, parent=None):
        super().__init__(parent)
        self.task = task
        self.setObjectName("focusTaskRow")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignVCenter)

        # Checkbox
        self.check_btn = QPushButton("✓" if task.is_completed else "")
        self.check_btn.setFixedSize(18, 18)
        self.check_btn.setCursor(Qt.PointingHandCursor)
        self._style_check_btn(task.is_completed)
        self.check_btn.clicked.connect(self._toggle)
        layout.addWidget(self.check_btn)

        # Task Title Label
        self.title_lbl = QLabel(task.title)
        self.title_lbl.setObjectName("focusTaskTitleDone" if task.is_completed else "focusTaskTitle")
        self.title_lbl.setWordWrap(True)
        layout.addWidget(self.title_lbl, stretch=1)

        # Status Tag Pill
        self.status_tag = QLabel()
        if task.is_completed:
            self.status_tag.setText("Done")
            self.status_tag.setObjectName("focusTaskStatusDone")
        elif index == 0:
            self.status_tag.setText("In Progress")
            self.status_tag.setObjectName("focusTaskStatusProgress")
        else:
            self.status_tag.setText("Next")
            self.status_tag.setObjectName("focusTaskStatusNext")
        layout.addWidget(self.status_tag)

        # Delete Action
        del_btn = QPushButton("✕")
        del_btn.setObjectName("removeFileBtn")
        del_btn.setToolTip("Delete task")
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.clicked.connect(lambda: self.delete_clicked.emit(self.task.id))
        layout.addWidget(del_btn)

    def _style_check_btn(self, is_completed: bool):
        is_dark = ThemeManager.instance().current_theme == "dark"
        if is_completed:
            bg = "#8083ff" if is_dark else "#4f46e5"
            fg = "#0d0096" if is_dark else "#ffffff"
            self.check_btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {fg}; border: 1.5px solid {bg}; border-radius: 4px; font-weight: bold; font-size: 11px; }} "
            )
        else:
            border_col = "#464554" if is_dark else "#cbd5e1"
            bg_col = "#0d0e12" if is_dark else "#ffffff"
            self.check_btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg_col}; color: transparent; border: 1.5px solid {border_col}; border-radius: 4px; }} "
                f"QPushButton:hover {{ border-color: {'#8083ff' if is_dark else '#4f46e5'}; }}"
            )

    def _toggle(self):
        new_state = not self.task.is_completed
        self.task.is_completed = new_state
        self._style_check_btn(new_state)
        self.check_btn.setText("✓" if new_state else "")
        self.title_lbl.setObjectName("focusTaskTitleDone" if new_state else "focusTaskTitle")
        self.title_lbl.style().unpolish(self.title_lbl)
        self.title_lbl.style().polish(self.title_lbl)

        if new_state:
            self.status_tag.setText("Done")
            self.status_tag.setObjectName("focusTaskStatusDone")
        else:
            self.status_tag.setText("In Progress")
            self.status_tag.setObjectName("focusTaskStatusProgress")
        self.status_tag.style().unpolish(self.status_tag)
        self.status_tag.style().polish(self.status_tag)

        self.status_changed.emit(self.task.id, new_state)


class SessionTasksWidget(QFrame):
    """
    Bottom section of center column managing focus goals and milestones.
    Displays completion progress bar, input row, and checklist.
    """
    tasks_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("focusTasksCard")
        self.tasks: List[Task] = []
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        # -----------------------------------------------------------------
        # Header: Icon + Title + Progress Badge + Progress Bar
        # -----------------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(10)
        header.setAlignment(Qt.AlignVCenter)

        icon_lbl = QLabel("☑️")
        icon_lbl.setStyleSheet("font-size: 16px; background-color: transparent;")
        header.addWidget(icon_lbl)

        title = QLabel("Session Tasks")
        title.setObjectName("focusTasksTitle")
        header.addWidget(title)

        header.addStretch()

        self.progress_badge = QLabel("0/0 Completed (0%)")
        self.progress_badge.setObjectName("focusTasksProgressBadge")
        header.addWidget(self.progress_badge)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedWidth(120)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setStyleSheet(
            "QProgressBar { background-color: #292a2e; border: none; border-radius: 3px; } "
            "QProgressBar::chunk { background-color: #8083ff; border-radius: 3px; }"
        )
        header.addWidget(self.progress_bar)

        layout.addLayout(header)

        # -----------------------------------------------------------------
        # Task Input Row
        # -----------------------------------------------------------------
        input_box = QFrame()
        input_box.setObjectName("focusTaskInputBox")
        ib_layout = QHBoxLayout(input_box)
        ib_layout.setContentsMargins(8, 2, 8, 2)
        ib_layout.setSpacing(6)
        ib_layout.setAlignment(Qt.AlignVCenter)

        add_icon = QLabel("➕")
        add_icon.setStyleSheet("font-size: 13px; color: #908fa0; background-color: transparent;")
        ib_layout.addWidget(add_icon)

        self.input_field = QLineEdit()
        self.input_field.setObjectName("focusTaskInputField")
        self.input_field.setPlaceholderText("Add a focus milestone or task...")
        self.input_field.returnPressed.connect(self._on_add_task)
        ib_layout.addWidget(self.input_field, stretch=1)

        self.add_btn = QPushButton("Add")
        self.add_btn.setObjectName("focusTaskAddBtn")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self._on_add_task)
        ib_layout.addWidget(self.add_btn)

        layout.addWidget(input_box)

        # -----------------------------------------------------------------
        # Scrollable Task List
        # -----------------------------------------------------------------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.list_layout = QVBoxLayout(self.scroll_content)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(4)

        self.scroll.setWidget(self.scroll_content)
        layout.addWidget(self.scroll, stretch=1)

        self._refresh_list()

    def set_tasks(self, tasks: List[Task]):
        self.tasks = list(tasks)
        self._refresh_list()

    def add_task(self, title_text: str) -> Optional[Task]:
        clean = title_text.strip()
        if not clean:
            return None
        new_task = Task(title=clean)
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
        self._refresh_list()
        self.tasks_changed.emit()

    def _on_add_task(self):
        text = self.input_field.text()
        if self.add_task(text):
            self.input_field.clear()

    def _refresh_list(self):
        # Clear all items
        while self.list_layout.count() > 0:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not self.tasks:
            empty_lbl = QLabel("No milestones added yet. Add a focus task above to track your goals.")
            empty_lbl.setStyleSheet("color: #908fa0; font-size: 12px; font-style: italic; background-color: transparent;")
            empty_lbl.setAlignment(Qt.AlignCenter)
            self.list_layout.addWidget(empty_lbl)
        else:
            for idx, task in enumerate(self.tasks):
                row = StitchTaskRowWidget(task, index=idx)
                row.status_changed.connect(self.toggle_task)
                row.delete_clicked.connect(self.delete_task)
                self.list_layout.addWidget(row)

        self.list_layout.addStretch()
        self._update_progress_stats()

    def _update_progress_stats(self):
        total = len(self.tasks)
        completed = sum(1 for t in self.tasks if t.is_completed)
        pct = int((completed / total * 100)) if total > 0 else 0
        self.progress_badge.setText(f"{completed}/{total} Completed ({pct}%)")
        self.progress_bar.setValue(pct)


# =========================================================================
# 7. RIGHT COLUMN: LOCKIN AI COPILOT
# =========================================================================
class StitchChatBubble(QFrame):
    """
    Message bubble for User (purple, right-aligned) and AI Copilot (dark card, left-aligned,
    with mascot avatar and copy button).
    """
    def __init__(self, text: str, sender: str = "ai", is_error: bool = False, parent=None):
        super().__init__(parent)
        self.text = text
        self.sender = sender
        self.is_error = is_error

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        is_dark = ThemeManager.instance().current_theme == "dark"

        if sender == "user":
            layout.addStretch()
            user_card = QFrame()
            user_card.setObjectName("focusUserChatBubble")
            bg_col = "#8083ff" if is_dark else "#4f46e5"
            fg_col = "#0d0096" if is_dark else "#ffffff"
            user_card.setStyleSheet(
                f"QFrame#focusUserChatBubble {{ background-color: {bg_col}; border-radius: 12px; border-bottom-right-radius: 2px; }}"
            )
            uc_layout = QVBoxLayout(user_card)
            uc_layout.setContentsMargins(10, 8, 10, 8)

            user_bubble = QLabel(text)
            user_bubble.setWordWrap(True)
            user_bubble.setTextInteractionFlags(Qt.TextSelectableByMouse)
            user_bubble.setStyleSheet(f"color: {fg_col}; font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 500; background: transparent;")
            uc_layout.addWidget(user_bubble)
            layout.addWidget(user_card)
        else:
            # AI Avatar
            avatar = QLabel()
            avatar.setFixedSize(20, 20)
            avatar.setPixmap(StaticMascotWidget.get_avatar_pixmap(size=20, is_dark=is_dark))
            layout.addWidget(avatar, alignment=Qt.AlignTop)

            ai_card = QFrame()
            ai_card.setObjectName("focusAiChatBubble")
            ac_layout = QVBoxLayout(ai_card)
            ac_layout.setContentsMargins(10, 8, 10, 8)
            ac_layout.setSpacing(4)

            self.msg_lbl = QLabel(text)
            self.msg_lbl.setWordWrap(True)
            self.msg_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.msg_lbl.setStyleSheet("background-color: transparent;")
            ac_layout.addWidget(self.msg_lbl)

            if not is_error:
                copy_row = QHBoxLayout()
                copy_row.addStretch()
                copy_btn = QPushButton("📋 Copy")
                copy_btn.setObjectName("focusAiCopyBtn")
                copy_btn.setCursor(Qt.PointingHandCursor)
                copy_btn.clicked.connect(self._copy_to_clipboard)
                copy_row.addWidget(copy_btn)
                ac_layout.addLayout(copy_row)

            layout.addWidget(ai_card, stretch=1)

    def set_text(self, new_text: str):
        self.text = new_text
        if hasattr(self, "msg_lbl"):
            self.msg_lbl.setText(new_text)

    def _copy_to_clipboard(self):
        cb = QApplication.clipboard()
        if cb:
            cb.setText(self.text)


class LockInAiCopilotWidget(QFrame):
    """
    Right column AI Copilot container with mascot avatar, quick prompt suggestion chips,
    chat history, and streaming Gemini worker backend.
    """
    close_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("focusAiPanelCard")
        self.setFixedWidth(280)
        self.worker = None

        self.doc_context = ""
        self.task_context = ""

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # -----------------------------------------------------------------
        # Header: Avatar + Title + Clear & Close Actions
        # -----------------------------------------------------------------
        header = QFrame()
        header.setObjectName("focusAiHeader")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(12, 6, 12, 6)
        h_layout.setSpacing(8)
        h_layout.setAlignment(Qt.AlignVCenter)

        self.avatar_lbl = QLabel()
        self.avatar_lbl.setFixedSize(22, 22)
        self.update_avatar()
        h_layout.addWidget(self.avatar_lbl)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)

        title = QLabel("LockIn AI Copilot")
        title.setObjectName("focusAiTitle")
        title_col.addWidget(title)

        status = QLabel("Ready to help")
        status.setObjectName("focusAiSubtitle")
        title_col.addWidget(status)
        h_layout.addLayout(title_col, stretch=1)

        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("focusAiHeaderBtn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self.clear_chat)
        h_layout.addWidget(clear_btn)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("focusAiHeaderBtn")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.close_requested.emit)
        h_layout.addWidget(close_btn)

        layout.addWidget(header)

        # -----------------------------------------------------------------
        # Quick Prompt Suggestion Chips
        # -----------------------------------------------------------------
        chips_bar = QWidget()
        cb_layout = QHBoxLayout(chips_bar)
        cb_layout.setContentsMargins(8, 8, 8, 4)
        cb_layout.setSpacing(4)

        for prompt_text, full_prompt in [
            ("Explain", "Explain the key concepts in this material"),
            ("Summarize", "Summarize the active study material"),
            ("Quiz Me", "Quiz me on this topic with 3 questions")
        ]:
            chip = QPushButton(prompt_text)
            chip.setObjectName("focusAiQuickChip")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _, fp=full_prompt: self._on_chip_clicked(fp))
            cb_layout.addWidget(chip)

        layout.addWidget(chips_bar)

        # -----------------------------------------------------------------
        # Chat Messages History Scroll Area
        # -----------------------------------------------------------------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.messages_layout = QVBoxLayout(self.scroll_content)
        self.messages_layout.setContentsMargins(10, 6, 10, 6)
        self.messages_layout.setSpacing(10)
        self.messages_layout.addStretch()

        self.scroll.setWidget(self.scroll_content)
        layout.addWidget(self.scroll, stretch=1)

        # -----------------------------------------------------------------
        # Chat Input Dock
        # -----------------------------------------------------------------
        input_dock = QFrame()
        input_dock.setObjectName("focusAiInputDock")
        id_layout = QHBoxLayout(input_dock)
        id_layout.setContentsMargins(8, 6, 8, 6)
        id_layout.setSpacing(6)
        id_layout.setAlignment(Qt.AlignVCenter)

        self.input_field = QLineEdit()
        self.input_field.setObjectName("focusAiInputField")
        self.input_field.setPlaceholderText("Ask AI assistant...")
        self.input_field.returnPressed.connect(self.send_message)
        id_layout.addWidget(self.input_field, stretch=1)

        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("focusAiSendBtn")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        id_layout.addWidget(self.send_btn)

        layout.addWidget(input_dock)

        # Initial Mascot Greeting
        user_name = get_current_user_name()
        self.add_message(
            f"Hi {user_name}! I'm monitoring your focus session. Ask any questions about your study materials!",
            sender="ai"
        )

    def update_avatar(self):
        is_dark = ThemeManager.instance().current_theme == "dark"
        pix = StaticMascotWidget.get_avatar_pixmap(size=22, is_dark=is_dark)
        self.avatar_lbl.setPixmap(pix)

    def set_contexts(self, doc_context: str = "", task_context: str = ""):
        self.doc_context = doc_context
        self.task_context = task_context

    def _on_chip_clicked(self, prompt_text: str):
        self.input_field.setText(prompt_text)
        self.input_field.setFocus()

    def send_message(self):
        query = self.input_field.text().strip()
        if not query:
            return

        self.add_message(query, sender="user")
        self.input_field.clear()

        # Add thinking placeholder
        self.current_ai_bubble = StitchChatBubble("Thinking...", sender="ai")
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, self.current_ai_bubble)
        self.current_ai_text = ""
        self._scroll_to_bottom()

        # Launch async Gemini worker
        self.worker = GeminiWorker(query, self.doc_context, self.task_context)
        self.worker.chunk_received.connect(self._on_ai_chunk)
        self.worker.response_finished.connect(self._on_ai_finished)
        self.worker.error_occurred.connect(self._on_ai_error)
        self.worker.start()

    def _on_ai_chunk(self, chunk: str):
        if self.current_ai_text == "":
            self.current_ai_text = chunk
        else:
            self.current_ai_text += chunk
        self.current_ai_bubble.set_text(self.current_ai_text)
        self._scroll_to_bottom()

    def _on_ai_finished(self, full_text: str):
        if full_text:
            self.current_ai_bubble.set_text(full_text)
        self._scroll_to_bottom()

    def _on_ai_error(self, error_msg: str):
        if hasattr(self, "current_ai_bubble") and self.current_ai_bubble:
            self.current_ai_bubble.set_text(error_msg)
        else:
            self.add_message(error_msg, sender="ai", is_error=True)
        self._scroll_to_bottom()

    def add_message(self, text: str, sender: str = "ai", is_error: bool = False):
        bubble = StitchChatBubble(text, sender=sender, is_error=is_error)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, bubble)
        self._scroll_to_bottom()

    def clear_chat(self):
        if self.worker and self.worker.isRunning():
            self.worker.terminate()

        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        self.add_message("Chat history cleared. I'm ready for your next study question!", sender="ai")

    def _scroll_to_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())


# =========================================================================
# 8. COMPLETE FOCUS SESSION SCREEN (Focus Workspace)
# =========================================================================
class FocusSessionScreen(QWidget):
    """
    Complete Focus Session Screen widget for LockIn.
    Orchestrates the Top HUD, 3-column workspace layout (Study Resources, Document Viewer,
    Session Tasks, AI Copilot), live timer countdown, and End Session modal dialog.
    """
    end_session_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.uploaded_files: List[DocumentItem] = []
        self.active_document: Optional[DocumentItem] = None
        self.initial_duration_seconds = 3600
        self.elapsed_seconds = 0
        self._office_convert_worker = None
        self._current_session_id = None

        # OS-level focus lock (topmost + taskbar hide + keyboard hook)
        self._lock_service = WindowsLockService.instance()
        self._locked_active = False
        self._prev_window_flags = None
        self._lock_service.set_unlock_callback(self._on_backdoor_unlock)

        # App/website blocking (manual selection only)
        self._block_service = BlockService.instance()
        self._block_service.hosts_edit_failed.connect(self._on_hosts_edit_failed)
        self._pending_blocked_apps: List[str] = []
        self._pending_blocked_domains: List[str] = []

        # Decoupled Non-blocking Timer Engine
        self.timer_model = TimerModel()
        self.timer_model.tick.connect(self._on_timer_tick)
        self.timer_model.state_changed.connect(self._on_timer_state_changed)
        self.timer_model.session_completed.connect(self._on_session_completed)

        self.theme_manager = ThemeManager.instance()
        self.theme_manager.theme_changed.connect(self._on_theme_changed)

        self.init_ui()

        # Context-Aware Pop-Up Quiz Manager (reuses existing TimerModel & Document viewer)
        context_provider = DocumentContextProvider(
            get_active_document=lambda: self.active_document,
            get_uploaded_files=lambda: self.uploaded_files,
            get_pdf_viewer=lambda: self.doc_workspace.pdf_viewer,
            get_text_scroll_ratio=self._get_doc_scroll_ratio,
        )
        self.quiz_manager = QuizManager(
            parent_widget=self,
            context_provider=context_provider,
            get_timer_state=lambda: self.timer_model.state,
            is_session_visible=self.isVisible,
            is_ai_busy=lambda: bool(
                self.ai_copilot_widget.worker and self.ai_copilot_widget.worker.isRunning()
            ),
            parent=self,
        )
        self.quiz_manager.watch_input_widget(self.ai_copilot_widget.input_field)
        self.quiz_manager.watch_input_widget(self.tasks_widget.input_field)

    def _get_doc_scroll_ratio(self) -> float:
        tb = self.doc_workspace.text_browser
        if not tb.isVisible():
            return 0.0
        bar = tb.verticalScrollBar()
        maximum = bar.maximum()
        return (bar.value() / float(maximum)) if maximum > 0 else 0.0

    def start_session(self, duration_seconds: int, files: List[DocumentItem],
                      blocked_apps: List[str] = None, blocked_domains: List[str] = None):
        """Initialize session with selected duration, uploaded files, and block lists."""
        self.initial_duration_seconds = duration_seconds
        self.elapsed_seconds = 0
        self.uploaded_files = list(files)
        self._pending_blocked_apps = list(blocked_apps or [])
        self._pending_blocked_domains = list(blocked_domains or [])

        # Populate sidebar resources
        self.sidebar_widget.set_files(self.uploaded_files)

        # Select first file if available
        if self.uploaded_files:
            self._load_document(self.uploaded_files[0])
        else:
            self.active_document = None
            self.doc_workspace.load_document(None) if hasattr(self.doc_workspace, "load_document") else None
            self.doc_workspace._show_empty_placeholder()

        # Update initial progress display
        self.sidebar_widget.update_progress(0, duration_seconds)

        # Engage OS-level restrictions before the countdown starts, so there
        # is no window where the session is "started" but not yet locked.
        self._engage_lock()

        self._current_session_id = StorageService.start_session_record(duration_seconds)

        # Start timer countdown asynchronously
        self.timer_model.set_duration(duration_seconds)
        self.timer_model.start()
        self.quiz_manager.start_session()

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

    def _on_backdoor_unlock(self):
        """Shift x4 escape hatch. Deferred so the keyboard hook returns immediately."""
        if self._locked_active:
            QTimer.singleShot(0, self._backdoor_end_session)

    def _backdoor_end_session(self):
        if not self._locked_active:
            return
        self.quiz_manager.stop_session()
        self.timer_model.stop()
        self._release_lock()
        # Not marked completed: the session stays recorded as interrupted.
        self._current_session_id = None
        self.end_session_requested.emit()

    def _on_hosts_edit_failed(self, message: str):
        self.ai_copilot_widget.add_message(f"⚠️ {message}", sender="ai", is_error=True)

    def init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # -----------------------------------------------------------------
        # 1. TOP SESSION CONTROL BAR HUD
        # -----------------------------------------------------------------
        self.top_hud = FocusTopHudWidget(self)
        self.top_hud.end_session_clicked.connect(self._on_end_session_clicked)
        self.top_hud.pause_resume_clicked.connect(self.timer_model.toggle)
        self.top_hud.reset_clicked.connect(self._on_reset_timer)
        self.top_hud.theme_toggle_clicked.connect(self._toggle_theme)
        self.top_hud.ai_toggle_clicked.connect(self._toggle_ai_panel)
        root_layout.addWidget(self.top_hud)

        # -----------------------------------------------------------------
        # 2. 3-COLUMN WORKSPACE CANVAS (Splitter)
        # -----------------------------------------------------------------
        self.workspace_container = QWidget()
        ws_layout = QVBoxLayout(self.workspace_container)
        ws_layout.setContentsMargins(16, 12, 16, 16)
        ws_layout.setSpacing(12)

        self.splitter = QSplitter(Qt.Horizontal)

        # Column 1: Left Sidebar — Study Resources
        self.sidebar_widget = StudyResourcesSidebarWidget(self)
        self.sidebar_widget.file_selected.connect(self._load_document)
        self.sidebar_widget.add_files_requested.connect(self._open_add_file_dialog)
        self.sidebar_widget.files_dropped.connect(self._on_files_dropped)
        self.splitter.addWidget(self.sidebar_widget)

        # Column 2: Center Main Workspace (Document Viewer + Tasks)
        center_container = QWidget()
        center_layout = QVBoxLayout(center_container)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(12)

        # Document Viewer
        self.doc_workspace = DocumentWorkspaceWidget(self)
        center_layout.addWidget(self.doc_workspace, stretch=3)

        # Session Tasks
        self.tasks_widget = SessionTasksWidget(self)
        self.tasks_widget.setFixedHeight(185)
        self.tasks_widget.set_tasks(StorageService.load_todos())
        self.tasks_widget.tasks_changed.connect(self._on_tasks_changed)
        center_layout.addWidget(self.tasks_widget, stretch=1)

        self.splitter.addWidget(center_container)

        # Column 3: Right Sidebar — LockIn AI Copilot
        self.ai_copilot_widget = LockInAiCopilotWidget(self)
        self.ai_copilot_widget.close_requested.connect(self._toggle_ai_panel)
        self.splitter.addWidget(self.ai_copilot_widget)

        # Set default splitter proportions (approx 260px, flex, 280px)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 4)
        self.splitter.setStretchFactor(2, 0)

        ws_layout.addWidget(self.splitter)
        root_layout.addWidget(self.workspace_container, stretch=1)

        # Backward compatibility aliases for existing tests/callers
        self.pdf_viewer = self.doc_workspace.pdf_viewer
        self.todo_widget = self.tasks_widget
        self.chatbot_widget = self.ai_copilot_widget

    # =========================================================================
    # TIMER ENGINE SIGNALS & SLOTS
    # =========================================================================
    def _on_timer_tick(self, remaining_seconds: int, progress: float):
        formatted_time = format_hh_mm_ss(remaining_seconds)
        self.top_hud.set_time_text(formatted_time)

        self.elapsed_seconds = max(0, self.initial_duration_seconds - remaining_seconds)
        self.sidebar_widget.update_progress(self.elapsed_seconds, self.initial_duration_seconds)
        self.quiz_manager.on_timer_tick(self.elapsed_seconds)

    def _on_timer_state_changed(self, state_value: str):
        is_running = (state_value == TimerState.RUNNING.value)
        self.top_hud.set_running_state(is_running)

    def _on_reset_timer(self):
        self.timer_model.reset()
        self.elapsed_seconds = 0
        self.sidebar_widget.update_progress(0, self.initial_duration_seconds)
        self.quiz_manager.start_session()

    def _on_session_completed(self, initial_duration: int):
        # Normal completion: unlock immediately, regardless of when the user
        # chooses to click "End Session" and navigate away.
        self._release_lock()
        if self._current_session_id is not None:
            StorageService.complete_session_record(self._current_session_id)
            self._current_session_id = None
        self.quiz_manager.stop_session()
        self.top_hud.set_time_text("00:00:00")
        self.top_hud.set_running_state(False)
        user_name = get_current_user_name()
        self.ai_copilot_widget.add_message(
            f"🎉 **Congratulations {user_name}!** You completed your focus session! Take a well-deserved break!",
            sender="ai"
        )

    # =========================================================================
    # DOCUMENT SELECTION & LOADING
    # =========================================================================
    def _load_document(self, doc: DocumentItem):
        self.active_document = doc
        self.sidebar_widget.set_active_document(doc)

        file_type = doc.file_type.upper()
        if file_type in ("PRESENTATION", "DOCUMENT"):
            self._load_office_document(doc)
        elif file_type == "IMAGE":
            self.doc_workspace.load_document(doc)
            self.ai_copilot_widget.set_contexts(
                doc_context=f"[The user is currently viewing an image named '{doc.name}'. "
                            f"Its visual content is not available as text.]",
                task_context=self._build_task_context(),
            )
        else:
            self.doc_workspace.load_document(doc)
            self._update_ai_doc_context(doc, doc.file_path)

    def _load_office_document(self, doc: DocumentItem):
        """
        PPT/PPTX/DOC/DOCX go through LibreOffice headless conversion to PDF
        (off the UI thread) and are then rendered in the same PDF viewer
        used for native PDFs.
        """
        self.doc_workspace.show_message_markdown(
            doc, f"### ⏳ Converting *{doc.name}*…\n\nThis can take a few seconds."
        )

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
        self.doc_workspace.show_converted_pdf(pdf_path, source_path)
        # Extract text from the converted PDF (not the original .docx/.pptx
        # bytes) so the AI companion can see the document's actual content.
        self._update_ai_doc_context(self.active_document, pdf_path)

    def _on_office_convert_failed(self, source_path: str, error_message: str):
        if not self.active_document or self.active_document.file_path != source_path:
            return
        self.doc_workspace.show_message_markdown(
            self.active_document, f"### ⚠️ Couldn't open this document\n\n{error_message}"
        )
        self.ai_copilot_widget.set_contexts(
            doc_context=f"[The user tried to open '{self.active_document.name}' but it could not be "
                        f"converted, so its content is not available.]",
            task_context=self._build_task_context(),
        )

    # =========================================================================
    # AI CONTEXT (active document text + todo list, fed to the copilot)
    # =========================================================================
    def _update_ai_doc_context(self, doc: DocumentItem, extraction_path: str):
        """Extracts readable text from the given path (a native PDF/text file,
        or a converted PDF for Office documents) and pushes it to the copilot
        as context, alongside the current todo list."""
        content_type, content_data = FileService.read_document_content(extraction_path)
        if content_type == "image":
            doc_context = f"[Currently viewing: {doc.name} (image content, not extractable as text)]"
        else:
            doc_context = f"[Active Document: {doc.name}]\n{content_data}"
        self.ai_copilot_widget.set_contexts(doc_context=doc_context, task_context=self._build_task_context())

    def _build_task_context(self) -> str:
        if not self.tasks_widget.tasks:
            return ""
        lines = [
            f"{'[x]' if t.is_completed else '[ ]'} {t.title}"
            for t in self.tasks_widget.tasks
        ]
        return "Current focus checklist:\n" + "\n".join(lines)

    def _on_tasks_changed(self):
        StorageService.replace_all_todos(self.tasks_widget.tasks)
        self.ai_copilot_widget.set_contexts(
            doc_context=self.ai_copilot_widget.doc_context,
            task_context=self._build_task_context(),
        )

    # =========================================================================
    # ADDING FILES (Dialog & Native Drag & Drop)
    # =========================================================================
    def _open_add_file_dialog(self):
        file_filter = (
            "All Supported Files (*.pdf *.ppt *.pptx *.doc *.docx *.png *.jpg *.jpeg *.webp *.gif *.txt *.md *.py *.json *.mp4 *.mkv *.avi *.mov);;"
            "PDF Documents (*.pdf);;"
            "Word Documents (*.doc *.docx);;"
            "All Files (*)"
        )
        selected_paths, _ = QFileDialog.getOpenFileNames(
            self, "Add Study Files", "", file_filter
        )
        if selected_paths:
            self._add_file_paths(selected_paths)

    def _on_files_dropped(self, file_paths: list):
        self._add_file_paths(file_paths)

    def _add_file_paths(self, file_paths: list):
        added_any = False
        first_added = None
        for p in file_paths:
            p_clean = os.path.normpath(p)
            if not any(os.path.normpath(d.file_path) == p_clean for d in self.uploaded_files):
                doc = FileService.create_document_item(p_clean)
                if doc:
                    self.uploaded_files.append(doc)
                    added_any = True
                    if not first_added:
                        first_added = doc

        if added_any:
            self.sidebar_widget.set_files(self.uploaded_files, active_doc=self.active_document or first_added)
            if not self.active_document and first_added:
                self._load_document(first_added)

    # =========================================================================
    # AI COPILOT COLLAPSE / EXPAND
    # =========================================================================
    def _toggle_ai_panel(self):
        if self.ai_copilot_widget.isVisible():
            self.ai_copilot_widget.hide()
        else:
            self.ai_copilot_widget.show()

    # =========================================================================
    # END SESSION MODAL & NAVIGATION
    # =========================================================================
    def _on_end_session_clicked(self):
        if self._locked_active:
            QMessageBox.warning(self, EARLY_EXIT_TITLE, EARLY_EXIT_MESSAGE)
            return

        # Pause timer while confirmation dialog is presented
        was_running = (self.timer_model.state == TimerState.RUNNING)
        if was_running:
            self.timer_model.pause()

        completed_tasks = sum(1 for t in self.tasks_widget.tasks if t.is_completed)
        total_tasks = len(self.tasks_widget.tasks)

        dialog = EndSessionDialog(
            elapsed_seconds=self.elapsed_seconds,
            completed_tasks=completed_tasks,
            total_tasks=total_tasks,
            parent=self
        )

        result = dialog.exec()
        if result == QDialog.Accepted:
            self.quiz_manager.stop_session()
            self.timer_model.stop()
            self._release_lock()
            self.end_session_requested.emit()
        else:
            # User clicked "Keep Working" -> resume timer if it was active
            if was_running:
                self.timer_model.start()

    # =========================================================================
    # THEME TOGGLING
    # =========================================================================
    def _toggle_theme(self):
        self.theme_manager.toggle_theme()

    def _on_theme_changed(self, new_theme: str):
        is_dark = (new_theme == "dark")
        self.top_hud.update_theme_icon(is_dark)
        self.ai_copilot_widget.update_avatar()
        self.sidebar_widget.progress_ring.update()
