"""
Welcome Screen & Timer Selection Modal for LockIn (Stitch UI Redesign).
Matches the LockIn Stitch design specifications with rich dark glassmorphism,
ambient glow canvas, quick preset duration pills, and high-fidelity assets.
"""

from pathlib import Path
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QDialog, QSpinBox, QFormLayout, QGroupBox, QGraphicsDropShadowEffect
)
from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import (
    QPainter, QColor, QBrush, QPen, QRadialGradient,
    QPainterPath, QPixmap, QFont
)
from src.styles.theme_manager import ThemeManager
from src.config import get_current_user_name
from src.services.storage_service import StorageService

# Resolve assets directory relative to project root
ASSETS_DIR = Path(__file__).resolve().parents[3] / "assets"


class PresetCardWidget(QFrame):
    """
    Individual Preset Duration Card (e.g. 30 Min Sprint, 1 Hour Deep Work, 2 Hours Marathon).
    Features active state styling, tag badges, icon container, and checkmark.
    """
    clicked = Signal(int, str)  # (seconds, title_label)

    def __init__(self, preset_id: str, title: str, subtitle: str, tag: str,
                 duration_seconds: int, icon_str: str, parent=None):
        super().__init__(parent)
        self.preset_id = preset_id
        self.title_str = title
        self.subtitle_str = subtitle
        self.default_tag = tag
        self.duration_seconds = duration_seconds
        self.icon_str = icon_str
        self.is_selected = False

        self.setObjectName("presetCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(138)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        # Top row: Icon box on left, Stretch, Badge on right
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        self.icon_box = QFrame()
        self.icon_box.setObjectName("presetIconBox")
        self.icon_box.setFixedSize(32, 32)
        icon_layout = QHBoxLayout(self.icon_box)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setAlignment(Qt.AlignCenter)
        self.icon_label = QLabel(self.icon_str)
        self.icon_label.setStyleSheet("font-size: 15px; background-color: transparent;")
        icon_layout.addWidget(self.icon_label)
        top_row.addWidget(self.icon_box)

        top_row.addStretch()

        self.badge_label = QLabel(self.default_tag)
        self.badge_label.setObjectName("presetBadge")
        self.badge_label.setAlignment(Qt.AlignCenter)
        top_row.addWidget(self.badge_label)

        layout.addLayout(top_row)
        layout.addStretch()

        # Bottom: Title & Subtitle
        self.title_label = QLabel(self.title_str)
        self.title_label.setObjectName("presetCardTitle")
        self.title_label.setStyleSheet("background-color: transparent;")
        layout.addWidget(self.title_label)

        self.sub_label = QLabel(self.subtitle_str)
        self.sub_label.setObjectName("presetCardSub")
        self.sub_label.setWordWrap(True)
        self.sub_label.setStyleSheet("background-color: transparent;")
        layout.addWidget(self.sub_label)

    def set_selected(self, selected: bool):
        self.is_selected = selected
        if selected:
            self.setObjectName("presetCardSelected")
            self.icon_box.setObjectName("presetIconBoxSelected")
            self.badge_label.setObjectName("presetBadgeSelected")
            self.badge_label.setText("✓ SELECTED")
            self.sub_label.setObjectName("presetCardSubSelected")
        else:
            self.setObjectName("presetCard")
            self.icon_box.setObjectName("presetIconBox")
            self.badge_label.setObjectName("presetBadge")
            self.badge_label.setText(self.default_tag)
            self.sub_label.setObjectName("presetCardSub")

        # Re-polish styles
        for widget in [self, self.icon_box, self.badge_label, self.sub_label]:
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.duration_seconds, self.title_str)


class CustomDurationWidget(QFrame):
    """
    Custom Precision Duration Stepper section (Hours & Minutes) with 5-minute steps.
    """
    custom_applied = Signal(int, str)  # (seconds, formatted_label)

    def __init__(self, initial_hours=0, initial_mins=45, parent=None):
        super().__init__(parent)
        self.setObjectName("customPrecisionContainer")
        self.hours = initial_hours
        self.mins = initial_mins

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        # Header: TUNE icon + CUSTOM PRECISION + STEP = 5 MIN
        top_row = QHBoxLayout()
        left_top = QHBoxLayout()
        left_top.setSpacing(6)
        tune_icon = QLabel("🎛️")
        tune_icon.setStyleSheet("font-size: 13px; background-color: transparent;")
        left_top.addWidget(tune_icon)

        title = QLabel("CUSTOM PRECISION")
        title.setObjectName("sectionHeaderLabel")
        title.setStyleSheet("color: #e3e2e8; font-weight: 700;")
        left_top.addWidget(title)
        top_row.addLayout(left_top)

        top_row.addStretch()

        step_hint = QLabel("STEP = 5 MIN")
        step_hint.setObjectName("sectionHeaderLabel")
        top_row.addWidget(step_hint)
        layout.addLayout(top_row)

        # Dual Steppers (Hours & Minutes)
        steppers_layout = QHBoxLayout()
        steppers_layout.setSpacing(12)

        # 1. Hours Column
        hrs_col = QVBoxLayout()
        hrs_col.setSpacing(4)
        hrs_hdr = QHBoxLayout()
        hrs_label = QLabel("Hours")
        hrs_label.setStyleSheet("color: #c7c4d7; font-size: 12px; font-weight: 500;")
        hrs_sub = QLabel("0 - 8 h")
        hrs_sub.setStyleSheet("color: #908fa0; font-size: 11px;")
        hrs_hdr.addWidget(hrs_label)
        hrs_hdr.addStretch()
        hrs_hdr.addWidget(hrs_sub)
        hrs_col.addLayout(hrs_hdr)

        hrs_box = QFrame()
        hrs_box.setObjectName("stepperBox")
        hrs_box_layout = QHBoxLayout(hrs_box)
        hrs_box_layout.setContentsMargins(4, 2, 4, 2)
        hrs_box_layout.setSpacing(8)

        self.btn_hrs_dec = QPushButton("−")
        self.btn_hrs_dec.setObjectName("stepperBtn")
        self.btn_hrs_dec.setCursor(Qt.PointingHandCursor)
        self.btn_hrs_dec.clicked.connect(self._dec_hours)

        self.val_hrs = QLabel(str(self.hours))
        self.val_hrs.setObjectName("stepperVal")
        self.val_hrs.setAlignment(Qt.AlignCenter)

        self.btn_hrs_inc = QPushButton("+")
        self.btn_hrs_inc.setObjectName("stepperBtn")
        self.btn_hrs_inc.setCursor(Qt.PointingHandCursor)
        self.btn_hrs_inc.clicked.connect(self._inc_hours)

        hrs_box_layout.addWidget(self.btn_hrs_dec)
        hrs_box_layout.addWidget(self.val_hrs, stretch=1)
        hrs_box_layout.addWidget(self.btn_hrs_inc)
        hrs_col.addWidget(hrs_box)
        steppers_layout.addLayout(hrs_col)

        # 2. Minutes Column
        mins_col = QVBoxLayout()
        mins_col.setSpacing(4)
        mins_hdr = QHBoxLayout()
        mins_label = QLabel("Minutes")
        mins_label.setStyleSheet("color: #c7c4d7; font-size: 12px; font-weight: 500;")
        mins_sub = QLabel("0 - 55 m")
        mins_sub.setStyleSheet("color: #908fa0; font-size: 11px;")
        mins_hdr.addWidget(mins_label)
        mins_hdr.addStretch()
        mins_hdr.addWidget(mins_sub)
        mins_col.addLayout(mins_hdr)

        mins_box = QFrame()
        mins_box.setObjectName("stepperBox")
        mins_box_layout = QHBoxLayout(mins_box)
        mins_box_layout.setContentsMargins(4, 2, 4, 2)
        mins_box_layout.setSpacing(8)

        self.btn_mins_dec = QPushButton("−")
        self.btn_mins_dec.setObjectName("stepperBtn")
        self.btn_mins_dec.setCursor(Qt.PointingHandCursor)
        self.btn_mins_dec.clicked.connect(self._dec_mins)

        self.val_mins = QLabel(f"{self.mins:02d}")
        self.val_mins.setObjectName("stepperVal")
        self.val_mins.setAlignment(Qt.AlignCenter)

        self.btn_mins_inc = QPushButton("+")
        self.btn_mins_inc.setObjectName("stepperBtn")
        self.btn_mins_inc.setCursor(Qt.PointingHandCursor)
        self.btn_mins_inc.clicked.connect(self._inc_mins)

        mins_box_layout.addWidget(self.btn_mins_dec)
        mins_box_layout.addWidget(self.val_mins, stretch=1)
        mins_box_layout.addWidget(self.btn_mins_inc)
        mins_col.addWidget(mins_box)
        steppers_layout.addLayout(mins_col)

        layout.addLayout(steppers_layout)

        # Apply Custom Duration Button
        self.apply_btn = QPushButton()
        self.apply_btn.setObjectName("applyCustomBtn")
        self.apply_btn.setCursor(Qt.PointingHandCursor)
        self.apply_btn.clicked.connect(self._on_apply_clicked)
        layout.addWidget(self.apply_btn)

        self._update_display()

    def _dec_hours(self):
        if self.hours > 0:
            self.hours -= 1
            self._update_display()

    def _inc_hours(self):
        if self.hours < 8:
            self.hours += 1
            self._update_display()

    def _dec_mins(self):
        if self.mins >= 5:
            self.mins -= 5
        elif self.hours > 0:
            self.hours -= 1
            self.mins = 55
        self._update_display()

    def _inc_mins(self):
        if self.mins <= 50:
            self.mins += 5
        elif self.hours < 8:
            self.hours += 1
            self.mins = 0
        self._update_display()

    def _get_summary_text(self) -> str:
        if self.hours > 0 and self.mins > 0:
            return f"{self.hours}h {self.mins}m"
        elif self.hours > 0:
            return f"{self.hours}h"
        else:
            return f"{self.mins}m"

    def _update_display(self):
        self.val_hrs.setText(str(self.hours))
        self.val_mins.setText(f"{self.mins:02d}")
        summary = self._get_summary_text()
        self.apply_btn.setText(f"💾  Apply Custom Duration ({summary})")

    def _on_apply_clicked(self):
        total_seconds = (self.hours * 3600) + (self.mins * 60)
        if total_seconds <= 0:
            self.mins = 15
            self._update_display()
            total_seconds = 15 * 60
        label = self._get_summary_text()
        self.custom_applied.emit(total_seconds, label)


class FlowTelemetryWidget(QFrame):
    """
    Displays Flow Telemetry • Lock-In Forecast banner calculating daily goal percentage.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("telemetryContainer")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignVCenter)

        icon_box = QFrame()
        icon_box.setStyleSheet("background-color: #292a2e; border-radius: 10px; min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px;")
        ib_layout = QHBoxLayout(icon_box)
        ib_layout.setContentsMargins(0, 0, 0, 0)
        ib_layout.setAlignment(Qt.AlignCenter)
        ico = QLabel("🎯")
        ico.setStyleSheet("font-size: 18px; background-color: transparent;")
        ib_layout.addWidget(ico)
        layout.addWidget(icon_box)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)

        header_row = QHBoxLayout()
        header_row.setSpacing(6)
        title_label = QLabel("FLOW TELEMETRY")
        title_label.setObjectName("telemetryHeaderLabel")
        title_label.setStyleSheet("background-color: transparent;")
        header_row.addWidget(title_label)

        dot = QLabel("•")
        dot.setStyleSheet("color: #908fa0; font-size: 11px; background-color: transparent;")
        header_row.addWidget(dot)

        sub_label = QLabel("LOCK-IN FORECAST")
        sub_label.setObjectName("sectionHeaderLabel")
        sub_label.setStyleSheet("color: #908fa0; font-size: 10px; background-color: transparent;")
        header_row.addWidget(sub_label)
        header_row.addStretch()
        text_layout.addLayout(header_row)

        self.body_label = QLabel()
        self.body_label.setObjectName("telemetryBodyLabel")
        self.body_label.setStyleSheet("background-color: transparent;")
        text_layout.addWidget(self.body_label)

        layout.addLayout(text_layout, stretch=1)
        self.update_forecast(3600)

    def update_forecast(self, seconds: int):
        # Calculate percentage of daily 5-hour target (5 * 3600 = 18000s)
        pct = max(5, min(100, int((seconds / 18000.0) * 100)))
        self.body_label.setText(
            f"Completing this session will secure <span style='color: #e3e2e8; font-weight: 700;'>{pct}%</span> of your daily 5-hour target."
        )


class SetTimerDialog(QDialog):
    """
    LockIn Duration Selector Standalone Modal (Stitch UI Redesign).
    Matches the Stitch duration selector design with Target Presets (30m, 1h, 2h),
    Custom Precision steppers, Flow Telemetry, and dynamic Confirm action.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Focus Duration")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(580)

        self.selected_seconds = 3600  # Default 1 Hour (matching Stitch default)
        self.selected_label = "1 Hour"
        self._drag_pos = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(16, 16, 16, 16)

        # Main Card Frame
        self.card = QFrame()
        self.card.setObjectName("durationDialogCard")

        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(42)
        shadow.setColor(QColor(0, 0, 0, 160))
        shadow.setOffset(0, 16)
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # 1. Header Bar
        header = QFrame()
        header.setObjectName("dialogHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 18, 20, 10)
        header_layout.setSpacing(12)

        # Header Icon Box
        hdr_icon_box = QFrame()
        hdr_icon_box.setStyleSheet("background-color: #292a2e; border-radius: 8px; min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px;")
        hib_layout = QHBoxLayout(hdr_icon_box)
        hib_layout.setContentsMargins(0, 0, 0, 0)
        hib_layout.setAlignment(Qt.AlignCenter)
        h_ico = QLabel("⏱️")
        h_ico.setStyleSheet("font-size: 16px; background-color: transparent;")
        hib_layout.addWidget(h_ico)
        header_layout.addWidget(hdr_icon_box)

        # Header Text
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.dialog_title = QLabel("Select Focus Duration")
        self.dialog_title.setObjectName("dialogHeaderTitle")
        title_col.addWidget(self.dialog_title)

        self.dialog_sub = QLabel("Calibrate your flow sanctuary")
        self.dialog_sub.setObjectName("dialogHeaderSub")
        title_col.addWidget(self.dialog_sub)
        header_layout.addLayout(title_col, stretch=1)

        # Close Button (✕)
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("dialogCloseBtn")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.clicked.connect(self.reject)
        header_layout.addWidget(self.close_btn)

        card_layout.addWidget(header)

        # 2. Main Scrollable/Container Body
        body_widget = QWidget()
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(20, 6, 20, 14)
        body_layout.setSpacing(12)

        # A. Target Presets Section
        presets_sec = QVBoxLayout()
        presets_sec.setSpacing(6)

        presets_hdr = QHBoxLayout()
        p_hdr_lbl = QLabel("TARGET PRESETS")
        p_hdr_lbl.setObjectName("sectionHeaderLabel")
        presets_hdr.addWidget(p_hdr_lbl)

        presets_hdr.addStretch()

        rec_lbl = QLabel("⚡ Recommended")
        rec_lbl.setObjectName("recommendedTag")
        presets_hdr.addWidget(rec_lbl)
        presets_sec.addLayout(presets_hdr)

        # Presets Row (3 Cards: 30m, 1h, 2h)
        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)

        self.preset_cards = []

        card_30m = PresetCardWidget(
            preset_id="30m", title="30 Min", subtitle="Quick velocity blitz",
            tag="SPRINT", duration_seconds=30 * 60, icon_str="⏱️", parent=self
        )
        card_30m.clicked.connect(self._on_preset_selected)
        cards_row.addWidget(card_30m, stretch=1)
        self.preset_cards.append(card_30m)

        card_1h = PresetCardWidget(
            preset_id="60m", title="1 Hour", subtitle="Deep continuous work",
            tag="DEEP WORK", duration_seconds=60 * 60, icon_str="⌛", parent=self
        )
        card_1h.clicked.connect(self._on_preset_selected)
        cards_row.addWidget(card_1h, stretch=1)
        self.preset_cards.append(card_1h)

        card_2h = PresetCardWidget(
            preset_id="120m", title="2 Hours", subtitle="Absolute immersion",
            tag="MARATHON", duration_seconds=120 * 60, icon_str="🧘", parent=self
        )
        card_2h.clicked.connect(self._on_preset_selected)
        cards_row.addWidget(card_2h, stretch=1)
        self.preset_cards.append(card_2h)

        presets_sec.addLayout(cards_row)
        body_layout.addLayout(presets_sec)

        # B. Custom Precision Steppers Section
        self.custom_widget = CustomDurationWidget(initial_hours=0, initial_mins=45, parent=self)
        self.custom_widget.custom_applied.connect(self._on_custom_applied)
        body_layout.addWidget(self.custom_widget)

        # C. Flow Telemetry Forecast Section
        self.telemetry_widget = FlowTelemetryWidget(self)
        body_layout.addWidget(self.telemetry_widget)

        card_layout.addWidget(body_widget)

        # 3. Footer Bar
        footer = QFrame()
        footer.setObjectName("dialogFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(20, 12, 20, 14)
        footer_layout.setSpacing(12)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("dialogCancelBtn")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        footer_layout.addWidget(self.cancel_btn)

        footer_layout.addStretch()

        self.confirm_btn = QPushButton("🔒  Confirm Duration (1 Hour)")
        self.confirm_btn.setObjectName("dialogConfirmBtn")
        self.confirm_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_btn.clicked.connect(self._confirm_and_accept)
        footer_layout.addWidget(self.confirm_btn)

        card_layout.addWidget(footer)
        root_layout.addWidget(self.card)

        # Set default selection to 1 Hour (matching Stitch active card)
        self._on_preset_selected(3600, "1 Hour")

    def _on_preset_selected(self, seconds: int, title: str):
        self.selected_seconds = seconds
        self.selected_label = title

        # Update card highlights
        for card in self.preset_cards:
            card.set_selected(card.duration_seconds == seconds)

        self.telemetry_widget.update_forecast(seconds)
        self.confirm_btn.setText(f"🔒  Confirm Duration ({self.selected_label})")

    def _on_custom_applied(self, seconds: int, label_str: str):
        self.selected_seconds = seconds
        self.selected_label = label_str

        # Deselect all preset cards
        for card in self.preset_cards:
            card.set_selected(False)

        self.telemetry_widget.update_forecast(seconds)
        self.confirm_btn.setText(f"🔒  Confirm Duration ({self.selected_label})")

    def _confirm_and_accept(self):
        self.accept()

    def _select_and_accept(self, seconds: int):
        """Preserved for backward compatibility."""
        self.selected_seconds = seconds
        self.accept()

    def _accept_custom(self):
        """Preserved for backward compatibility."""
        self.selected_seconds = (self.custom_widget.hours * 3600) + (self.custom_widget.mins * 60)
        self.accept()

    # Dragging Support
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.reject()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._confirm_and_accept()
        else:
            super().keyPressEvent(event)



class CircularAvatarWidget(QWidget):
    """
    Renders the circular Mascot Avatar with an outer glowing ring and online badge,
    matching the Stitch mascot avatar presentation.
    """
    def __init__(self, size=104, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.avatar_size = size
        self.setFixedSize(size + 24, size + 24)  # Room for glow & badge
        self.pixmap = None
        self._load_avatar()

    def _load_avatar(self):
        mascot_path = ASSETS_DIR / "mascot.png"
        if mascot_path.exists():
            self.pixmap = QPixmap(str(mascot_path))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = self.avatar_size / 2.0

        # 1. Soft Outer Glowing Ring
        glow_grad = QRadialGradient(cx, cy, r + 12)
        glow_grad.setColorAt(0.0, QColor(128, 131, 255, 110))
        glow_grad.setColorAt(0.6, QColor(164, 118, 255, 55))
        glow_grad.setColorAt(1.0, QColor(47, 58, 163, 0))
        painter.setBrush(QBrush(glow_grad))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(cx, cy), r + 10, r + 10)

        # 2. Outer Border Frame
        painter.setBrush(QColor("#343439"))
        painter.drawEllipse(QPointF(cx, cy), r + 3, r + 3)

        # 3. Mascot Image Clipped to Ellipse
        if self.pixmap and not self.pixmap.isNull():
            path = QPainterPath()
            path.addEllipse(QPointF(cx, cy), r, r)
            painter.save()
            painter.setClipPath(path)
            scaled = self.pixmap.scaled(
                int(self.avatar_size), int(self.avatar_size),
                Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            painter.drawPixmap(int(cx - r), int(cy - r), scaled)
            painter.restore()
        else:
            painter.setBrush(QColor("#8083ff"))
            painter.drawEllipse(QPointF(cx, cy), r, r)

        # 4. Status Indicator Badge (Bottom-Right)
        badge_x = cx + r * 0.70
        badge_y = cy + r * 0.70

        # Outer ring
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#1a1b20"))
        painter.drawEllipse(QPointF(badge_x, badge_y), 8, 8)

        # Inner vibrant indicator dot
        painter.setBrush(QColor("#8083ff"))
        painter.drawEllipse(QPointF(badge_x, badge_y), 5, 5)

        painter.end()


class StitchHeaderWidget(QFrame):
    """
    Top Navigation & Status Bar matching the Stitch LockIn design:
    - Brand Logo & Title & FOCUS OS badge
    - 'Ready to Lock In' status pill
    - Dark/Light Theme Mode switch
    - 'Distractions Blocked' pill
    - User Profile Avatar
    """
    theme_toggled = Signal()
    settings_requested = Signal()

    def __init__(self, parent=None, show_settings: bool = False):
        super().__init__(parent)
        self.setObjectName("stitchHeader")
        self.setFixedHeight(60)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 0)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignVCenter)

        # --- Left: Logo & Brand ---
        left_layout = QHBoxLayout()
        left_layout.setSpacing(12)
        left_layout.setAlignment(Qt.AlignVCenter)

        # Brand Logo Image
        self.logo_label = QLabel()
        self.logo_label.setStyleSheet("background-color: transparent;")
        logo_path = ASSETS_DIR / "logo.png"
        if logo_path.exists():
            pix = QPixmap(str(logo_path))
            scaled_pix = pix.scaledToHeight(30, Qt.SmoothTransformation)
            self.logo_label.setPixmap(scaled_pix)
        else:
            self.logo_label.setText("🔒")
            self.logo_label.setStyleSheet("font-size: 22px; background-color: transparent;")
        left_layout.addWidget(self.logo_label)

        # Brand Text
        brand_title = QLabel("LockIn")
        brand_title.setObjectName("headerLogoText")
        left_layout.addWidget(brand_title)

        # FOCUS OS Badge
        badge_label = QLabel("FOCUS OS")
        badge_label.setObjectName("headerBadge")
        left_layout.addWidget(badge_label)

        # Ready to Lock In Status Pill
        status_pill = QFrame()
        status_pill.setObjectName("statusPill")
        pill_layout = QHBoxLayout(status_pill)
        pill_layout.setContentsMargins(10, 4, 12, 4)
        pill_layout.setSpacing(6)
        pill_layout.setAlignment(Qt.AlignVCenter)

        dot = QLabel("●")
        dot.setStyleSheet("color: #a476ff; font-size: 9px; background-color: transparent;")
        pill_layout.addWidget(dot)

        status_text = QLabel("Ready to Lock In")
        status_text.setStyleSheet("color: #c7c4d7; font-size: 11px; font-weight: 500; background-color: transparent;")
        pill_layout.addWidget(status_text)

        left_layout.addWidget(status_pill)
        layout.addLayout(left_layout)

        layout.addStretch()

        # --- Right: Controls & Profile ---
        right_layout = QHBoxLayout()
        right_layout.setSpacing(12)
        right_layout.setAlignment(Qt.AlignVCenter)

        # Theme Switcher Pill Container
        theme_container = QFrame()
        theme_container.setObjectName("themeContainer")
        theme_layout = QHBoxLayout(theme_container)
        theme_layout.setContentsMargins(3, 2, 3, 2)
        theme_layout.setSpacing(4)
        theme_layout.setAlignment(Qt.AlignVCenter)

        self.btn_dark = QPushButton("🌙")
        self.btn_dark.setToolTip("Dark Sanctuary Mode")
        self.btn_dark.setCursor(Qt.PointingHandCursor)
        self.btn_dark.clicked.connect(lambda: self._set_theme("dark"))

        self.btn_light = QPushButton("☀️")
        self.btn_light.setToolTip("Light Balance Mode")
        self.btn_light.setCursor(Qt.PointingHandCursor)
        self.btn_light.clicked.connect(lambda: self._set_theme("light"))

        theme_layout.addWidget(self.btn_dark)
        theme_layout.addWidget(self.btn_light)
        right_layout.addWidget(theme_container)

        self.update_theme_buttons()

        # Divider
        divider = QFrame()
        divider.setFrameShape(QFrame.VLine)
        divider.setFixedHeight(16)
        divider.setStyleSheet("color: #292a2e; background-color: #292a2e;")
        right_layout.addWidget(divider)

        # Settings Button (only on screens that can navigate to Settings)
        if show_settings:
            self.settings_btn = QPushButton("⚙️  Settings")
            self.settings_btn.setObjectName("headerBlockedBtn")
            self.settings_btn.setCursor(Qt.PointingHandCursor)
            self.settings_btn.clicked.connect(self.settings_requested.emit)
            right_layout.addWidget(self.settings_btn)

        # Distractions Blocked Pill
        blocked_btn = QPushButton("🛡️  Distractions Blocked")
        blocked_btn.setObjectName("headerBlockedBtn")
        blocked_btn.setCursor(Qt.PointingHandCursor)
        right_layout.addWidget(blocked_btn)

        # Profile Mascot Avatar (32x32)
        profile_label = QLabel()
        profile_label.setFixedSize(32, 32)
        profile_label.setStyleSheet("background-color: transparent;")
        mascot_path = ASSETS_DIR / "mascot.png"
        if mascot_path.exists():
            pm = QPixmap(str(mascot_path))
            rounded = QPixmap(32, 32)
            rounded.fill(Qt.transparent)
            p = QPainter(rounded)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p_path = QPainterPath()
            p_path.addEllipse(0, 0, 32, 32)
            p.setClipPath(p_path)
            p.drawPixmap(0, 0, 32, 32, pm.scaled(32, 32, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            # 1px border ring
            p.setClipping(False)
            p.setPen(QPen(QColor("#464554"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(1, 1, 30, 30)
            p.end()
            profile_label.setPixmap(rounded)
        else:
            profile_label.setText("👤")
            profile_label.setStyleSheet("font-size: 16px; background-color: transparent;")
        right_layout.addWidget(profile_label)

        layout.addLayout(right_layout)

    def _set_theme(self, theme_name: str):
        ThemeManager.instance().set_theme(theme_name)
        self.update_theme_buttons()
        self.theme_toggled.emit()

    def update_theme_buttons(self):
        curr = ThemeManager.instance().current_theme
        if curr == "dark":
            self.btn_dark.setObjectName("themeSubBtnActive")
            self.btn_light.setObjectName("themeSubBtn")
        else:
            self.btn_dark.setObjectName("themeSubBtn")
            self.btn_light.setObjectName("themeSubBtnActive")
        self.btn_dark.style().unpolish(self.btn_dark)
        self.btn_dark.style().polish(self.btn_dark)
        self.btn_light.style().unpolish(self.btn_light)
        self.btn_light.style().polish(self.btn_light)


class WelcomeBackgroundWidget(QWidget):
    """
    Renders ambient radial glows and dot grid canvas background matching the Stitch SVG pattern.
    """
    def __init__(self, parent=None):
        super().__init__(parent)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        is_dark = ThemeManager.instance().current_theme == "dark"

        base_color = QColor("#121317") if is_dark else QColor("#f4f5f9")
        painter.fillRect(0, 0, w, h, base_color)

        if is_dark:
            # 1. Subtle Dot Grid Pattern
            painter.setPen(Qt.NoPen)
            dot_color = QColor(192, 193, 255, 10)
            painter.setBrush(QBrush(dot_color))
            spacing = 32
            for x in range(16, w, spacing):
                for y in range(16, h, spacing):
                    painter.drawEllipse(QPointF(x, y), 1.5, 1.5)

            # 2. Center Ambient Glow (primary-container #8083ff)
            center_glow = QRadialGradient(w * 0.5, h * 0.5, 320)
            center_glow.setColorAt(0.0, QColor(128, 131, 255, 26))
            center_glow.setColorAt(0.6, QColor(128, 131, 255, 10))
            center_glow.setColorAt(1.0, QColor(128, 131, 255, 0))
            painter.setBrush(QBrush(center_glow))
            painter.drawEllipse(QPointF(w * 0.5, h * 0.5), 320, 320)

            # 3. Top-Right Ambient Glow (tertiary-container #a476ff)
            tr_glow = QRadialGradient(w * 0.75, h * 0.2, 240)
            tr_glow.setColorAt(0.0, QColor(164, 118, 255, 22))
            tr_glow.setColorAt(1.0, QColor(164, 118, 255, 0))
            painter.setBrush(QBrush(tr_glow))
            painter.drawEllipse(QPointF(w * 0.75, h * 0.2), 240, 240)

            # 4. Bottom-Left Ambient Glow (secondary-container #2f3aa3)
            bl_glow = QRadialGradient(w * 0.35, h * 0.85, 260)
            bl_glow.setColorAt(0.0, QColor(47, 58, 163, 28))
            bl_glow.setColorAt(1.0, QColor(47, 58, 163, 0))
            painter.setBrush(QBrush(bl_glow))
            painter.drawEllipse(QPointF(w * 0.35, h * 0.85), 260, 260)
        else:
            # Light mode ambient glows
            painter.setPen(Qt.NoPen)
            center_glow = QRadialGradient(w * 0.5, h * 0.5, 320)
            center_glow.setColorAt(0.0, QColor(192, 193, 255, 40))
            center_glow.setColorAt(1.0, QColor(244, 245, 249, 0))
            painter.setBrush(QBrush(center_glow))
            painter.drawEllipse(QPointF(w * 0.5, h * 0.5), 320, 320)

        painter.end()


class WelcomeScreen(QWidget):
    """
    LockIn Welcome Screen (Stitch UI Redesign).
    Provides standalone hero card with mascot avatar, quick preset pills (25m, 45m, 60m, 90m),
    countdown display, 'Set Timer' action, and session stats.
    """
    timer_selected = Signal(int)  # Emits selected duration in seconds
    settings_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.seconds_set = 0
        self.theme_manager = ThemeManager.instance()
        self.theme_manager.theme_changed.connect(self._on_theme_changed)

        self.preset_buttons = {}
        self.active_preset_sec = 0

        self.init_ui()

    def init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Fixed Stitch Header
        self.header = StitchHeaderWidget(self, show_settings=True)
        self.header.theme_toggled.connect(self.update)
        self.header.settings_requested.connect(self.settings_requested.emit)
        root_layout.addWidget(self.header)

        # 2. Main Background & Centered Content Canvas
        self.bg_widget = WelcomeBackgroundWidget(self)
        canvas_layout = QVBoxLayout(self.bg_widget)
        canvas_layout.setContentsMargins(20, 16, 20, 24)

        canvas_layout.addStretch(1)

        # --- Center Hero Card ---
        hero_container = QHBoxLayout()
        hero_container.addStretch()

        self.hero_card = QFrame()
        self.hero_card.setObjectName("welcomeCardStitch")
        self.hero_card.setFixedWidth(450)

        shadow = QGraphicsDropShadowEffect(self.hero_card)
        shadow.setBlurRadius(36)
        shadow.setColor(QColor(0, 0, 0, 80))
        shadow.setOffset(0, 8)
        self.hero_card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.hero_card)
        card_layout.setContentsMargins(32, 26, 32, 26)
        card_layout.setSpacing(14)
        card_layout.setAlignment(Qt.AlignCenter)

        # A. Mascot Avatar with glowing ring
        self.avatar_widget = CircularAvatarWidget(size=100, parent=self.hero_card)
        card_layout.addWidget(self.avatar_widget, alignment=Qt.AlignCenter)

        # B. Greeting & Deep Flow OS Badge Section
        greeting_layout = QVBoxLayout()
        greeting_layout.setSpacing(4)
        greeting_layout.setAlignment(Qt.AlignCenter)

        os_badge_row = QHBoxLayout()
        os_badge_row.setSpacing(8)
        os_badge_row.setAlignment(Qt.AlignCenter)

        badge_deep_flow = QLabel("DEEP FLOW OS")
        badge_deep_flow.setObjectName("deepFlowBadge")
        os_badge_row.addWidget(badge_deep_flow)

        badge_dot = QLabel("•")
        badge_dot.setStyleSheet("color: #464554; font-size: 14px; background-color: transparent;")
        os_badge_row.addWidget(badge_dot)

        version_label = QLabel("v2.4")
        version_label.setObjectName("deepFlowVersion")
        os_badge_row.addWidget(version_label)

        greeting_layout.addLayout(os_badge_row)

        user_name = get_current_user_name()
        self.headline = QLabel(f"Welcome, {user_name}")
        self.headline.setObjectName("stitchHeadline")
        self.headline.setAlignment(Qt.AlignCenter)
        greeting_layout.addWidget(self.headline)

        self.subtitle = QLabel("Ready to eliminate distractions and lock in?")
        self.subtitle.setObjectName("stitchSubtitle")
        self.subtitle.setAlignment(Qt.AlignCenter)
        greeting_layout.addWidget(self.subtitle)

        card_layout.addLayout(greeting_layout)

        # C. Target Duration Countdown Container
        timer_box = QFrame()
        timer_box.setObjectName("stitchTimerContainer")
        timer_box.setMinimumHeight(148)
        timer_box_layout = QVBoxLayout(timer_box)
        timer_box_layout.setContentsMargins(18, 12, 18, 14)
        timer_box_layout.setSpacing(8)

        timer_top_row = QHBoxLayout()
        timer_left = QHBoxLayout()
        timer_left.setSpacing(6)
        timer_icon = QLabel("⏱️")
        timer_icon.setStyleSheet("font-size: 13px; background-color: transparent;")
        timer_left.addWidget(timer_icon)
        
        target_label = QLabel("TARGET DURATION")
        target_label.setObjectName("targetDurationLabel")
        timer_left.addWidget(target_label)
        timer_top_row.addLayout(timer_left)

        timer_top_row.addStretch()

        timer_right = QHBoxLayout()
        timer_right.setSpacing(6)
        ready_dot = QLabel("●")
        ready_dot.setStyleSheet("color: #a476ff; font-size: 9px; background-color: transparent;")
        timer_right.addWidget(ready_dot)

        ready_label = QLabel("READY")
        ready_label.setObjectName("readyStatusLabel")
        timer_right.addWidget(ready_label)
        timer_top_row.addLayout(timer_right)

        timer_box_layout.addLayout(timer_top_row)

        # Large Digital Countdown Display
        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("stitchCountdownDisplay")
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setFixedHeight(50)
        self.timer_label.setCursor(Qt.PointingHandCursor)
        self.timer_label.setToolTip("Click to customize duration")
        self.timer_label.mousePressEvent = lambda e: self._open_set_timer_dialog()
        timer_box_layout.addWidget(self.timer_label)

        # Quick Preset Pills Row (25m, 45m, 60m, 90m, Custom...)
        presets_row = QHBoxLayout()
        presets_row.setSpacing(7)
        presets_row.setAlignment(Qt.AlignCenter)

        presets_data = [
            ("25m", 25 * 60),
            ("45m", 45 * 60),
            ("60m", 60 * 60),
            ("90m", 90 * 60),
        ]

        for label, secs in presets_data:
            pill = QPushButton(label)
            pill.setObjectName("presetPill")
            pill.setFixedHeight(28)
            pill.setMinimumWidth(54)
            pill.setCursor(Qt.PointingHandCursor)
            pill.clicked.connect(lambda checked=False, s=secs, p=pill: self._on_preset_clicked(s, p))
            self.preset_buttons[secs] = pill
            presets_row.addWidget(pill)

        custom_pill = QPushButton("Custom...")
        custom_pill.setObjectName("presetPill")
        custom_pill.setFixedHeight(28)
        custom_pill.setMinimumWidth(64)
        custom_pill.setCursor(Qt.PointingHandCursor)
        custom_pill.clicked.connect(self._open_set_timer_dialog)
        presets_row.addWidget(custom_pill)

        timer_box_layout.addLayout(presets_row)
        card_layout.addWidget(timer_box)

        # D. "Set Timer" Primary CTA Action Button
        self.set_timer_btn = QPushButton("⏱️  Set Timer")
        self.set_timer_btn.setObjectName("stitchSetTimerBtn")
        self.set_timer_btn.setCursor(Qt.PointingHandCursor)
        self.set_timer_btn.setFixedHeight(46)
        self.set_timer_btn.clicked.connect(self._on_set_timer_clicked)
        card_layout.addWidget(self.set_timer_btn)

        # E. Focus Streak Pill
        streak_box = QFrame()
        streak_box.setObjectName("streakBox")
        streak_layout = QHBoxLayout(streak_box)
        streak_layout.setContentsMargins(12, 6, 12, 6)
        streak_layout.setSpacing(8)
        streak_layout.setAlignment(Qt.AlignCenter)

        streak_icon = QLabel("⚡")
        streak_icon.setStyleSheet("font-size: 13px; color: #d2bbff; background-color: transparent;")
        streak_layout.addWidget(streak_icon)

        self.streak_label = streak_label = QLabel("0-day focus streak")
        streak_label.setObjectName("streakText")
        streak_layout.addWidget(streak_label)

        sep_dot = QLabel("•")
        sep_dot.setStyleSheet("color: #464554; font-size: 11px; background-color: transparent;")
        streak_layout.addWidget(sep_dot)

        self.week_label = week_label = QLabel("0h 0m total focus")
        week_label.setObjectName("streakHighlight")
        streak_layout.addWidget(week_label)

        card_layout.addWidget(streak_box)

        hero_container.addWidget(self.hero_card)
        hero_container.addStretch()
        canvas_layout.addLayout(hero_container)

        # 3. Bottom Badges Row ("Notifications Muted" & "Binaural Audio Ready")
        bottom_badges = QHBoxLayout()
        bottom_badges.setSpacing(14)
        bottom_badges.setAlignment(Qt.AlignCenter)
        bottom_badges.setContentsMargins(0, 10, 0, 0)

        notif_item = QHBoxLayout()
        notif_item.setSpacing(6)
        notif_icon = QLabel("🚫")
        notif_icon.setStyleSheet("font-size: 12px; background-color: transparent;")
        notif_text = QLabel("Notifications Muted")
        notif_text.setObjectName("bottomBadgeText")
        notif_item.addWidget(notif_icon)
        notif_item.addWidget(notif_text)
        bottom_badges.addLayout(notif_item)

        bot_dot = QLabel("•")
        bot_dot.setStyleSheet("color: #464554; font-size: 12px; background-color: transparent;")
        bottom_badges.addWidget(bot_dot)

        audio_item = QHBoxLayout()
        audio_item.setSpacing(6)
        audio_icon = QLabel("🎧")
        audio_icon.setStyleSheet("font-size: 12px; background-color: transparent;")
        audio_text = QLabel("Binaural Audio Ready")
        audio_text.setObjectName("bottomBadgeText")
        audio_item.addWidget(audio_icon)
        audio_item.addWidget(audio_text)
        bottom_badges.addLayout(audio_item)

        canvas_layout.addLayout(bottom_badges)
        canvas_layout.addStretch(1)

        root_layout.addWidget(self.bg_widget)

        self.refresh_stats()

    def refresh_stats(self):
        """Re-reads session history stats from the DB. Call whenever this
        screen becomes visible, since a session may have just completed."""
        stats = StorageService.get_session_stats()
        hrs = stats.total_focus_seconds // 3600
        mins = (stats.total_focus_seconds % 3600) // 60
        self.streak_label.setText(f"{stats.current_streak_days}-day focus streak")
        self.week_label.setText(f"{hrs}h {mins}m total focus")

    def _on_preset_clicked(self, seconds: int, button: QPushButton):
        """Handler for clicking quick duration preset pills."""
        self.seconds_set = seconds
        self.active_preset_sec = seconds

        # Update button styling
        for s, btn in self.preset_buttons.items():
            if btn == button:
                btn.setObjectName("presetPillActive")
            else:
                btn.setObjectName("presetPill")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        # Format and display time (HH:MM:SS)
        hrs = seconds // 3600
        mins = (seconds % 3600) // 60
        secs = seconds % 60
        self.timer_label.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")

        # Update CTA button text
        mins_label = seconds // 60
        self.set_timer_btn.setText(f"🚀  Start Focus ({mins_label}m)")

    def _on_set_timer_clicked(self):
        """
        Called when 'Set Timer' button is clicked.
        If a duration is already selected via presets, emits timer_selected to start session.
        If no preset is selected, opens the SetTimerDialog.
        """
        if self.seconds_set > 0:
            self.timer_selected.emit(self.seconds_set)
        else:
            self._open_set_timer_dialog()

    def _open_set_timer_dialog(self):
        """
        Opens duration selection dialog. Preserves original functionality.
        """
        dialog = SetTimerDialog(self)
        if dialog.exec() == QDialog.Accepted:
            self.seconds_set = dialog.selected_seconds
            self.active_preset_sec = self.seconds_set

            # Update preset pills highlight if matching
            for s, btn in self.preset_buttons.items():
                if s == self.seconds_set:
                    btn.setObjectName("presetPillActive")
                else:
                    btn.setObjectName("presetPill")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

            hrs = self.seconds_set // 3600
            mins = (self.seconds_set % 3600) // 60
            secs = self.seconds_set % 60
            self.timer_label.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")

            # Emit signal to navigate to Session Setup page
            self.timer_selected.emit(self.seconds_set)

    def _toggle_theme(self):
        self.theme_manager.toggle_theme()

    def _on_theme_changed(self, new_theme: str):
        self.header.update_theme_buttons()
        self.bg_widget.update()
        self.avatar_widget.update()

    def _update_theme_btn_text(self):
        # Kept for backward compatibility
        self.header.update_theme_buttons()
