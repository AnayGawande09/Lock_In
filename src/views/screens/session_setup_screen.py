"""
Session Setup Screen for LockIn (Stitch UI Redesign).
Matches Google Stitch Stage 02: Pre-Flight Setup design specifications:
- Persistent Stitch header with theme toggle & mascot profile
- Breadcrumb navigation bar with 'Back to Overview' and protocol badges
- Stage 02 header with 'Strict Workspace' & 'Distraction Firewall' chips
- Selected Duration card with HUD clock preview & live calibration
- Study Materials section with drag & drop dropzone and 'Browse Library' action
- 'Ready for Launch' uploaded file cards with type badges, preview modal & delete actions
- Bottom Launch card with 'Start Focus Session 🚀' primary action
"""

import os
from pathlib import Path
from typing import List, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QFileDialog, QScrollArea, QGridLayout, QDialog, QTextBrowser,
    QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QPixmap, QDesktopServices, QColor
from src.styles.theme_manager import ThemeManager
from src.services.file_service import FileService
from src.services.storage_service import StorageService
from src.models.document_model import DocumentItem
from src.views.components.block_list_widget import BlockListWidget
from src.views.screens.dashboard_screen import StitchHeaderWidget


class FilePreviewDialog(QDialog):
    """
    In-app modal preview dialog for inspecting attached study materials before launch.
    Supports formatted Markdown, plain text, code, images, and system launch for PDFs/videos.
    """
    def __init__(self, doc_item: DocumentItem, parent=None):
        super().__init__(parent)
        self.doc_item = doc_item
        self.setObjectName("previewDialog")
        self.setWindowTitle(f"Preview - {doc_item.name}")
        self.resize(680, 520)
        self.setMinimumSize(480, 360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Header: File Name + Type Badge + Size
        hdr = QHBoxLayout()
        icon_str = FileService.get_file_icon(doc_item.file_type)
        ico = QLabel(icon_str)
        ico.setStyleSheet("font-size: 20px; background-color: transparent;")
        hdr.addWidget(ico)

        name_lbl = QLabel(doc_item.name)
        name_lbl.setStyleSheet("font-size: 16px; font-weight: 700;")
        hdr.addWidget(name_lbl, stretch=1)

        size_str = FileService.format_file_size(doc_item.file_size_bytes)
        meta_lbl = QLabel(f"{doc_item.file_type.upper()} • {size_str}")
        meta_lbl.setObjectName("fileTypeBadgePill")
        hdr.addWidget(meta_lbl)
        layout.addLayout(hdr)

        # Body Viewer Container
        body_frame = QFrame()
        body_frame.setObjectName("stitchFileCard")
        body_layout = QVBoxLayout(body_frame)
        body_layout.setContentsMargins(12, 12, 12, 12)

        content_type, content_data = FileService.read_document_content(doc_item.file_path)

        if content_type == "image":
            img_lbl = QLabel()
            img_lbl.setAlignment(Qt.AlignCenter)
            pix = QPixmap(content_data)
            if not pix.isNull():
                scaled = pix.scaled(620, 380, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                img_lbl.setPixmap(scaled)
            else:
                img_lbl.setText("Unable to render image preview.")
            body_layout.addWidget(img_lbl)
        else:
            text_browser = QTextBrowser()
            text_browser.setStyleSheet("background-color: transparent; border: none; font-size: 13px; line-height: 1.5;")
            if content_type == "markdown":
                text_browser.setMarkdown(content_data)
            else:
                text_browser.setPlainText(content_data)
            body_layout.addWidget(text_browser)

        layout.addWidget(body_frame, stretch=1)

        # Footer Actions: Open in System App & Close
        ftr = QHBoxLayout()
        open_sys_btn = QPushButton("↗️  Open with Default System App")
        open_sys_btn.setObjectName("uploadFilesActionBtn")
        open_sys_btn.setCursor(Qt.PointingHandCursor)
        open_sys_btn.clicked.connect(self._open_in_system_app)
        ftr.addWidget(open_sys_btn)

        ftr.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setObjectName("setupBreadcrumbBtn")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        ftr.addWidget(close_btn)

        layout.addLayout(ftr)

    def _open_in_system_app(self):
        file_path = Path(self.doc_item.file_path)
        if file_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(file_path)))


class StitchFileCardWidget(QFrame):
    """
    Individual Study Material Card matching Stitch 'Ready for Launch' design:
    - Type-specific colored icon box (PDF crimson, Word blue, Video cyan, Image purple, Text slate)
    - File title (truncated with full tooltip) + type badge pill
    - File size • Ready status indicator
    - In-app preview button (👁️) and removal button (🗑️)
    """
    remove_clicked = Signal(str)  # (file_path)
    preview_clicked = Signal(object)  # (doc_item)

    def __init__(self, doc_item: DocumentItem, parent=None):
        super().__init__(parent)
        self.doc_item = doc_item
        self.setObjectName("stitchFileCard")
        self.setFixedHeight(72)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignVCenter)

        # 1. Type-Specific Colored Icon Box
        self.icon_box = QFrame()
        self.icon_box.setFixedSize(44, 44)
        ib_layout = QHBoxLayout(self.icon_box)
        ib_layout.setContentsMargins(0, 0, 0, 0)
        ib_layout.setAlignment(Qt.AlignCenter)

        file_type = doc_item.file_type.upper()
        icon_str = FileService.get_file_icon(doc_item.file_type)

        # Themed container colors matching Stitch specs
        if file_type == "PDF":
            self.icon_box.setStyleSheet("background-color: #3d1a1d; border: 1px solid #690005; border-radius: 10px;")
            ico_color = "#ffb4ab"
        elif file_type in ("DOCX", "WORD", "DOCUMENT"):
            self.icon_box.setStyleSheet("background-color: #202b78; border: 1px solid #2f3aa3; border-radius: 10px;")
            ico_color = "#bdc2ff"
        elif file_type == "VIDEO":
            self.icon_box.setStyleSheet("background-color: #00363d; border: 1px solid #004f58; border-radius: 10px;")
            ico_color = "#70f5ff"
        elif file_type == "IMAGE":
            self.icon_box.setStyleSheet("background-color: #381e72; border: 1px solid #5a00c6; border-radius: 10px;")
            ico_color = "#d2bbff"
        else:
            self.icon_box.setStyleSheet("background-color: #292a2e; border: 1px solid #343439; border-radius: 10px;")
            ico_color = "#c0c1ff"

        ico_lbl = QLabel(icon_str)
        ico_lbl.setStyleSheet(f"font-size: 20px; color: {ico_color}; background-color: transparent;")
        ib_layout.addWidget(ico_lbl)
        layout.addWidget(self.icon_box)

        # 2. File Metadata (Name, Badge, Size, Ready)
        meta_col = QVBoxLayout()
        meta_col.setSpacing(2)
        meta_col.setAlignment(Qt.AlignVCenter)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)

        # Truncate long display names gracefully
        display_name = doc_item.name
        if len(display_name) > 30:
            display_name = display_name[:27] + "..."

        name_lbl = QLabel(display_name)
        name_lbl.setObjectName("fileCardName")
        name_lbl.setToolTip(doc_item.name)
        name_row.addWidget(name_lbl)

        badge_lbl = QLabel(file_type)
        badge_lbl.setObjectName("fileTypeBadgePill")
        name_row.addWidget(badge_lbl)
        name_row.addStretch()
        meta_col.addLayout(name_row)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)
        size_str = FileService.format_file_size(doc_item.file_size_bytes)
        size_lbl = QLabel(size_str)
        size_lbl.setObjectName("fileCardMeta")
        sub_row.addWidget(size_lbl)

        dot = QLabel("•")
        dot.setStyleSheet("color: #464554; font-size: 10px; background-color: transparent;")
        sub_row.addWidget(dot)

        ready_lbl = QLabel("✓ Ready")
        ready_lbl.setObjectName("fileCardReady")
        sub_row.addWidget(ready_lbl)
        sub_row.addStretch()
        meta_col.addLayout(sub_row)

        layout.addLayout(meta_col, stretch=1)

        # 3. Action Buttons (Preview & Delete)
        actions_row = QHBoxLayout()
        actions_row.setSpacing(6)

        self.btn_preview = QPushButton("👁️")
        self.btn_preview.setObjectName("fileActionBtn")
        self.btn_preview.setToolTip("Preview File")
        self.btn_preview.setCursor(Qt.PointingHandCursor)
        self.btn_preview.clicked.connect(lambda: self.preview_clicked.emit(self.doc_item))
        actions_row.addWidget(self.btn_preview)

        self.btn_delete = QPushButton("🗑️")
        self.btn_delete.setObjectName("fileDeleteBtn")
        self.btn_delete.setToolTip("Remove File")
        self.btn_delete.setCursor(Qt.PointingHandCursor)
        self.btn_delete.clicked.connect(lambda: self.remove_clicked.emit(self.doc_item.file_path))
        actions_row.addWidget(self.btn_delete)

        layout.addLayout(actions_row)


class FileDropZoneWidget(QFrame):
    """
    Drag and drop study materials upload container matching Stitch specifications.
    Provides native drag-over visual feedback and click-to-browse interaction.
    """
    files_added = Signal(list)  # list of path strings
    browse_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fileDropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignCenter)

        # Cloud Upload Icon Box
        self.icon_box = QFrame()
        self.icon_box.setObjectName("dropCloudIconBox")
        ib_layout = QHBoxLayout(self.icon_box)
        ib_layout.setContentsMargins(0, 0, 0, 0)
        ib_layout.setAlignment(Qt.AlignCenter)
        ico = QLabel("☁️")
        ico.setStyleSheet("font-size: 24px; background-color: transparent;")
        ib_layout.addWidget(ico)
        layout.addWidget(self.icon_box, alignment=Qt.AlignCenter)

        # Primary Prompt Headline
        self.title_lbl = QLabel(
            "Drag and drop study files here, or <span style='color: #c0c1ff; text-decoration: underline;'>click to browse</span>"
        )
        self.title_lbl.setObjectName("dropZoneTitle")
        self.title_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.title_lbl, alignment=Qt.AlignCenter)

        # Format & Size Subtitle
        sub_lbl = QLabel(
            "Supported: PDF, PPTX, DOCX, Markdown, Video (Up to 100MB).\n"
            "Files will open seamlessly in your distraction-free workspace tabs."
        )
        sub_lbl.setObjectName("dropZoneSub")
        sub_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(sub_lbl, alignment=Qt.AlignCenter)

        # Upload Action Button
        self.upload_btn = QPushButton("📄  Upload Files")
        self.upload_btn.setObjectName("uploadFilesActionBtn")
        self.upload_btn.setCursor(Qt.PointingHandCursor)
        self.upload_btn.clicked.connect(self.browse_requested.emit)
        layout.addWidget(self.upload_btn, alignment=Qt.AlignCenter)

    # Native Drag & Drop Handlers
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            self.setObjectName("fileDropZoneActive")
            self.style().unpolish(self)
            self.style().polish(self)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.setObjectName("fileDropZone")
        self.style().unpolish(self)
        self.style().polish(self)
        event.accept()

    def dropEvent(self, event):
        self.setObjectName("fileDropZone")
        self.style().unpolish(self)
        self.style().polish(self)

        urls = event.mimeData().urls()
        paths = []
        for u in urls:
            if u.isLocalFile():
                p = u.toLocalFile()
                if os.path.isfile(p):
                    paths.append(p)

        if paths:
            self.files_added.emit(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # Emit browse if user didn't click directly on the upload button
            child = self.childAt(event.pos())
            if child != self.upload_btn and child != getattr(self.upload_btn, "childAt", lambda *a: None)(event.pos()):
                self.browse_requested.emit()
        super().mousePressEvent(event)


class SelectedDurationBannerWidget(QFrame):
    """
    Calibrated Duration Card with HUD Clock Preview and status indicators.
    Dynamically reflects actual focus seconds passed from the Welcome Screen.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("selectedDurationCard")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignVCenter)

        # 1. Left: Progress Gauge Icon + Text Info
        left_box = QHBoxLayout()
        left_box.setSpacing(14)
        left_box.setAlignment(Qt.AlignVCenter)

        gauge_box = QFrame()
        gauge_box.setObjectName("durationGaugeBox")
        gb_layout = QHBoxLayout(gauge_box)
        gb_layout.setContentsMargins(0, 0, 0, 0)
        gb_layout.setAlignment(Qt.AlignCenter)
        g_ico = QLabel("⏱️")
        g_ico.setStyleSheet("font-size: 24px; background-color: transparent;")
        gb_layout.addWidget(g_ico)
        left_box.addWidget(gauge_box)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        text_col.setAlignment(Qt.AlignVCenter)

        tag_row = QHBoxLayout()
        tag_row.setSpacing(6)
        tag_title = QLabel("SELECTED DURATION")
        tag_title.setObjectName("durationTagLabel")
        tag_row.addWidget(tag_title)

        dot = QLabel("•")
        dot.setStyleSheet("color: #d2bbff; font-size: 10px; background-color: transparent;")
        tag_row.addWidget(dot)

        self.tag_badge = QLabel("Single Sprint")
        self.tag_badge.setObjectName("durationTagBadge")
        tag_row.addWidget(self.tag_badge)
        tag_row.addStretch()
        text_col.addLayout(tag_row)

        self.headline_lbl = QLabel("1 Hour (60:00)")
        self.headline_lbl.setObjectName("durationHeadline")
        text_col.addWidget(self.headline_lbl)

        self.recharge_lbl = QLabel("Recommended recharge break: 10 mins post-session")
        self.recharge_lbl.setObjectName("durationRechargeLabel")
        text_col.addWidget(self.recharge_lbl)

        left_box.addLayout(text_col)
        layout.addLayout(left_box, stretch=1)

        # 2. Right: HUD Clock Preview Box & Status Indicators
        right_box = QHBoxLayout()
        right_box.setSpacing(14)
        right_box.setAlignment(Qt.AlignVCenter)

        # HUD Clock Preview
        hud_box = QFrame()
        hud_box.setObjectName("hudClockBox")
        hb_layout = QVBoxLayout(hud_box)
        hb_layout.setContentsMargins(14, 8, 14, 8)
        hb_layout.setSpacing(2)
        hb_layout.setAlignment(Qt.AlignCenter)

        hud_tag = QLabel("HUD CLOCK PREVIEW")
        hud_tag.setObjectName("hudClockTag")
        hud_tag.setAlignment(Qt.AlignCenter)
        hb_layout.addWidget(hud_tag)

        self.hud_display = QLabel("01:00:00")
        self.hud_display.setObjectName("hudClockDisplay")
        self.hud_display.setAlignment(Qt.AlignCenter)
        hb_layout.addWidget(self.hud_display)
        right_box.addWidget(hud_box)

        # Status indicators column
        status_col = QVBoxLayout()
        status_col.setSpacing(6)
        status_col.setAlignment(Qt.AlignVCenter)

        muted_pill = QLabel("🚫  Notifications Muted")
        muted_pill.setObjectName("statusPillItem")
        status_col.addWidget(muted_pill)

        minimized_pill = QLabel("🖥️  Unlisted Apps Minimized")
        minimized_pill.setObjectName("statusPillSecondary")
        status_col.addWidget(minimized_pill)

        right_box.addLayout(status_col)
        layout.addLayout(right_box)

    def update_duration(self, seconds: int):
        hrs = seconds // 3600
        mins = (seconds % 3600) // 60
        secs = seconds % 60
        self.hud_display.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")

        total_mins = seconds // 60

        if seconds == 1800:
            self.tag_badge.setText("Single Sprint")
            self.headline_lbl.setText("30 Min (30:00)")
            self.recharge_lbl.setText("Recommended recharge break: 5 mins post-session")
        elif seconds == 3600:
            self.tag_badge.setText("Deep Work")
            self.headline_lbl.setText("1 Hour (60:00)")
            self.recharge_lbl.setText("Recommended recharge break: 10 mins post-session")
        elif seconds == 7200:
            self.tag_badge.setText("Marathon Flow")
            self.headline_lbl.setText("2 Hours (120:00)")
            self.recharge_lbl.setText("Recommended recharge break: 15 mins post-session")
        else:
            self.tag_badge.setText("Custom Protocol")
            if hrs > 0 and mins > 0:
                self.headline_lbl.setText(f"{hrs}h {mins}m ({total_mins:02d}:00)")
            elif hrs > 0:
                self.headline_lbl.setText(f"{hrs} {'Hour' if hrs == 1 else 'Hours'} ({total_mins:02d}:00)")
            else:
                self.headline_lbl.setText(f"{mins} Mins ({total_mins:02d}:00)")
            self.recharge_lbl.setText("Recommended recharge break: 10 mins post-session")


class LaunchSessionBannerWidget(QFrame):
    """
    Bottom Launch card with Autonomous Lock Mode indicator and primary Start Focus Session CTA.
    """
    start_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("launchSessionCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignCenter)

        # Status Pre-engaged tag
        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        status_row.setAlignment(Qt.AlignCenter)

        shield_ico = QLabel("🛡️")
        shield_ico.setStyleSheet("font-size: 14px; background-color: transparent;")
        status_row.addWidget(shield_ico)

        badge_text = QLabel("Autonomous Lock Mode Pre-Engaged")
        badge_text.setObjectName("launchTelemetryBadge")
        status_row.addWidget(badge_text)
        layout.addLayout(status_row)

        # Primary Launch Button
        self.start_btn = QPushButton("Start Focus Session  🚀")
        self.start_btn.setObjectName("startFocusSessionBtn")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self.start_clicked.emit)
        layout.addWidget(self.start_btn, alignment=Qt.AlignCenter)

        # Explanation Subtitle
        sub_lbl = QLabel(
            "LockIn will minimize background apps, enforce ambient dark shielding, and block notifications during the session."
        )
        sub_lbl.setObjectName("launchFooterSub")
        sub_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(sub_lbl, alignment=Qt.AlignCenter)


class SessionSetupScreen(QWidget):
    """
    Complete Session Setup Page displayed after focus duration selection.
    Faithfully replicates the Google Stitch Pre-Flight Setup design in native PySide6.
    """
    back_requested = Signal()
    # (duration_seconds, list_of_DocumentItems, blocked_apps, blocked_domains)
    start_session_requested = Signal(int, list, list, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration_seconds = 3600  # Default 1 Hour (matches Stitch default)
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
        """Called by MainWindow when navigating from Welcome / Duration modal."""
        self.duration_seconds = seconds
        self.duration_card.update_duration(seconds)

    def add_files(self, file_paths: list):
        """Public helper to attach a list of file paths."""
        self._add_file_paths(file_paths)

    def get_attached_files(self) -> List[DocumentItem]:
        """Return the current list of attached DocumentItem objects."""
        return list(self.uploaded_files)

    def clear_files(self):
        """Clear all currently attached files."""
        self.uploaded_files.clear()
        self._refresh_file_list()

    def init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Persistent Header Bar
        self.header = StitchHeaderWidget(self)
        root_layout.addWidget(self.header)

        # 2. Main Scrollable Container (responsive across screen sizes)
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("sessionSetupScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        self.scroll_content = QWidget()
        scroll_layout = QVBoxLayout(self.scroll_content)
        scroll_layout.setContentsMargins(32, 20, 32, 28)
        scroll_layout.setSpacing(18)
        scroll_layout.setAlignment(Qt.AlignTop)

        # Max width wrapper for clean desktop centering
        center_container = QWidget()
        center_container.setMaximumWidth(980)
        center_layout = QVBoxLayout(center_container)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(18)

        # --- A. Breadcrumb & Status Bar ---
        breadcrumb_bar = QHBoxLayout()
        breadcrumb_bar.setSpacing(10)
        breadcrumb_bar.setAlignment(Qt.AlignVCenter)

        self.back_btn = QPushButton("←  Back to Overview")
        self.back_btn.setObjectName("setupBreadcrumbBtn")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.clicked.connect(self.back_requested.emit)
        breadcrumb_bar.addWidget(self.back_btn)

        sep = QLabel("/")
        sep.setStyleSheet("color: #464554; font-size: 14px; background-color: transparent;")
        breadcrumb_bar.addWidget(sep)

        protocol_badge = QLabel("●  Sprint Protocol #104")
        protocol_badge.setObjectName("setupBreadcrumbBadge")
        breadcrumb_bar.addWidget(protocol_badge)

        breadcrumb_bar.addStretch()

        isolated_badge = QLabel("🛡️  Isolated Environment Active")
        isolated_badge.setObjectName("isolatedEnvBadge")
        breadcrumb_bar.addWidget(isolated_badge)

        center_layout.addLayout(breadcrumb_bar)

        # --- B. Stage 02 Headline & Status Chips ---
        stage_row = QHBoxLayout()
        stage_row.setSpacing(16)
        stage_row.setAlignment(Qt.AlignBottom)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)

        overline = QLabel("STAGE 02 • PRE-FLIGHT SETUP")
        overline.setObjectName("setupStageOverline")
        title_col.addWidget(overline)

        title = QLabel("Session Setup")
        title.setObjectName("setupStageTitle")
        title_col.addWidget(title)

        sub = QLabel("Configure materials and start your deep focus block with zero digital friction.")
        sub.setObjectName("setupStageSub")
        title_col.addWidget(sub)
        stage_row.addLayout(title_col, stretch=1)

        # Chips Container
        chips_box = QFrame()
        chips_box.setObjectName("setupStatusChipsBox")
        chips_layout = QHBoxLayout(chips_box)
        chips_layout.setContentsMargins(4, 4, 4, 4)
        chips_layout.setSpacing(6)

        chip_strict = QLabel("🔒  Strict Workspace")
        chip_strict.setObjectName("setupStatusChipActive")
        chips_layout.addWidget(chip_strict)

        chip_firewall = QLabel("🔕  Distraction Firewall")
        chip_firewall.setObjectName("setupStatusChip")
        chips_layout.addWidget(chip_firewall)

        stage_row.addWidget(chips_box)
        center_layout.addLayout(stage_row)

        # --- C. Selected Duration Hero Card ---
        self.duration_card = SelectedDurationBannerWidget(self)
        self.duration_card.update_duration(self.duration_seconds)
        center_layout.addWidget(self.duration_card)

        # --- D. Study Materials Section ---
        mat_hdr = QHBoxLayout()
        mat_hdr.setSpacing(10)
        mat_hdr.setAlignment(Qt.AlignVCenter)

        mat_title = QLabel("Study Materials")
        mat_title.setObjectName("studyMaterialsTitle")
        mat_hdr.addWidget(mat_title)

        self.files_count_badge = QLabel("0 files attached")
        self.files_count_badge.setObjectName("filesAttachedBadge")
        mat_hdr.addWidget(self.files_count_badge)

        mat_hdr.addStretch()

        self.browse_btn = QPushButton("📁  Browse Library")
        self.browse_btn.setObjectName("browseLibraryBtn")
        self.browse_btn.setCursor(Qt.PointingHandCursor)
        self.browse_btn.clicked.connect(self._open_file_dialog)
        mat_hdr.addWidget(self.browse_btn)

        center_layout.addLayout(mat_hdr)

        # Drag & Drop Zone
        self.drop_zone = FileDropZoneWidget(self)
        self.drop_zone.files_added.connect(self._add_file_paths)
        self.drop_zone.browse_requested.connect(self._open_file_dialog)
        center_layout.addWidget(self.drop_zone)

        # 'Ready for Launch' File Cards Grid
        self.ready_hdr = QLabel("READY FOR LAUNCH")
        self.ready_hdr.setObjectName("readyForLaunchHeader")
        center_layout.addWidget(self.ready_hdr)

        self.files_grid_widget = QWidget()
        self.files_grid_layout = QGridLayout(self.files_grid_widget)
        self.files_grid_layout.setContentsMargins(0, 0, 0, 0)
        self.files_grid_layout.setSpacing(12)
        center_layout.addWidget(self.files_grid_widget)

        # --- E. Block Lists (manual selection only — no predefined lists) ---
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

        center_layout.addLayout(block_lists_layout)

        self.block_hint_label = QLabel(
            "Website blocking requires running LockIn as Administrator."
        )
        self.block_hint_label.setObjectName("fileCardMeta")
        self.block_hint_label.setAlignment(Qt.AlignCenter)
        center_layout.addWidget(self.block_hint_label)

        # --- F. Bottom Launch Action Banner ---
        self.launch_banner = LaunchSessionBannerWidget(self)
        self.launch_banner.start_clicked.connect(self._on_start_clicked)
        center_layout.addWidget(self.launch_banner)

        # Center in scroll content
        scroll_layout.addWidget(center_container, alignment=Qt.AlignHCenter)
        self.scroll_area.setWidget(self.scroll_content)
        root_layout.addWidget(self.scroll_area)

        self._refresh_file_list()

    def _open_file_dialog(self):
        file_filter = (
            "All Supported Files (*.pdf *.ppt *.pptx *.doc *.docx *.png *.jpg *.jpeg *.webp *.gif *.txt *.md *.py *.json *.mp4 *.mkv *.avi *.mov);;"
            "PDF Documents (*.pdf);;"
            "Word Documents (*.doc *.docx);;"
            "Presentations (*.ppt *.pptx);;"
            "Images (*.png *.jpg *.jpeg *.webp *.gif);;"
            "Text & Markdown (*.txt *.md *.py *.json);;"
            "Video Files (*.mp4 *.mkv *.avi *.mov);;"
            "All Files (*)"
        )
        selected_paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Study Files", "", file_filter
        )
        if selected_paths:
            self._add_file_paths(selected_paths)

    def _add_file_paths(self, file_paths: list):
        added_any = False
        for path_str in file_paths:
            p_clean = os.path.normpath(path_str)
            if not any(os.path.normpath(doc.file_path) == p_clean for doc in self.uploaded_files):
                doc = FileService.create_document_item(p_clean)
                if doc:
                    self.uploaded_files.append(doc)
                    added_any = True
        if added_any:
            self._refresh_file_list()

    def _remove_file(self, file_path_str: str):
        p_clean = os.path.normpath(file_path_str)
        self.uploaded_files = [doc for doc in self.uploaded_files if os.path.normpath(doc.file_path) != p_clean]
        self._refresh_file_list()

    def _preview_file(self, doc_item: DocumentItem):
        dialog = FilePreviewDialog(doc_item, self)
        dialog.exec()

    def _refresh_file_list(self):
        # Clear existing grid
        while self.files_grid_layout.count() > 0:
            item = self.files_grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        count = len(self.uploaded_files)
        self.files_count_badge.setText(f"{count} {'file' if count == 1 else 'files'} attached")

        if not self.uploaded_files:
            self.ready_hdr.setVisible(False)
            empty_card = QFrame()
            empty_card.setObjectName("fileEmptyCard")
            ec_layout = QHBoxLayout(empty_card)
            ec_layout.setContentsMargins(16, 14, 16, 14)
            ec_layout.setAlignment(Qt.AlignCenter)
            lbl = QLabel("No study materials attached yet. Drop files above or click Browse Library to prepare your workspace.")
            lbl.setStyleSheet("color: #908fa0; font-size: 12px; background-color: transparent;")
            lbl.setAlignment(Qt.AlignCenter)
            ec_layout.addWidget(lbl)
            self.files_grid_layout.addWidget(empty_card, 0, 0, 1, 2)
        else:
            self.ready_hdr.setVisible(True)
            for idx, doc in enumerate(self.uploaded_files):
                card = StitchFileCardWidget(doc, self)
                card.remove_clicked.connect(self._remove_file)
                card.preview_clicked.connect(self._preview_file)
                row = idx // 2
                col = idx % 2
                self.files_grid_layout.addWidget(card, row, col)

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
        self.header.update_theme_buttons()
