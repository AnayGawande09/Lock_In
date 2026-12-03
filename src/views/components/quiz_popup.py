"""
LockIn Context-Aware Pop-Up Quiz Modal UI.
Matches the existing LockIn Stitch modal design language (SetTimerDialog / EndSessionDialog)
and supports both Dark and Light themes cleanly.
"""

from typing import List, Optional

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.models.quiz_model import QuizQuestion, QuizResult, QuizSessionStats
from src.styles.theme_manager import ThemeManager

_OPTION_LETTERS = ["A", "B", "C", "D"]


class _WrappingOptionLabel(QLabel):
    """Word-wrapped QLabel that reports accurate wrapped sizeHint for a bounded width."""

    def __init__(self, text: str, expected_width: int = 368, parent=None):
        super().__init__(text, parent)
        self._expected_width = expected_width
        self.setObjectName("quizOptionText")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumWidth(80)

    def set_expected_width(self, width: int):
        if width > 80 and width != self._expected_width:
            self._expected_width = width
            self.updateGeometry()

    def _measure_height(self, target_w: int) -> int:
        w = max(80, target_w)
        rect = self.fontMetrics().boundingRect(
            QRect(0, 0, w, 10000),
            Qt.TextWordWrap | Qt.AlignLeft,
            self.text(),
        )
        return max(22, rect.height() + 2)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._measure_height(width)

    def minimumSizeHint(self) -> QSize:
        w = self.width() if (self.isVisible() and self.width() > 80) else self._expected_width
        return QSize(80, self._measure_height(w))

    def sizeHint(self) -> QSize:
        w = self.width() if (self.isVisible() and self.width() > 80) else self._expected_width
        return QSize(w, self._measure_height(w))


class QuizOptionCard(QFrame):
    """Selectable multiple-choice option card matching LockIn preset card styling."""

    clicked = Signal(int)

    _LEFT_MARGIN = 12
    _TOP_MARGIN = 10
    _RIGHT_MARGIN = 14
    _BOTTOM_MARGIN = 10
    _SPACING = 10
    _RADIO_W = 16
    _LETTER_W = 22

    def __init__(self, index: int, text: str, expected_card_width: int = 460, parent=None):
        super().__init__(parent)
        self.index = index
        self._locked = False
        self._state = "default"  # default | selected | correct | wrong
        self._expected_card_width = expected_card_width

        self.setObjectName("quizOptionCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            self._LEFT_MARGIN,
            self._TOP_MARGIN,
            self._RIGHT_MARGIN,
            self._BOTTOM_MARGIN,
        )
        layout.setSpacing(self._SPACING)

        # Radio circle indicator (○ / ●)
        self.radio_lbl = QLabel("○")
        self.radio_lbl.setObjectName("quizOptionRadio")
        self.radio_lbl.setFixedSize(self._RADIO_W, 22)
        self.radio_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.radio_lbl, 0, Qt.AlignTop)

        # Letter pill (A / B / C / D)
        letter = _OPTION_LETTERS[index] if index < len(_OPTION_LETTERS) else str(index + 1)
        self.letter_lbl = QLabel(letter)
        self.letter_lbl.setObjectName("quizOptionLetter")
        self.letter_lbl.setFixedSize(self._LETTER_W, 22)
        self.letter_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.letter_lbl, 0, Qt.AlignTop)

        # Option text (wraps cleanly across multiple lines without horizontal clipping)
        expected_text_w = self._text_width_for_card(expected_card_width)
        self.text_lbl = _WrappingOptionLabel(text, expected_width=expected_text_w, parent=self)
        layout.addWidget(self.text_lbl, 1)

    @classmethod
    def _text_width_for_card(cls, card_width: int) -> int:
        overhead = (
            cls._LEFT_MARGIN
            + cls._RIGHT_MARGIN
            + cls._RADIO_W
            + cls._LETTER_W
            + (2 * cls._SPACING)
            + 4  # frame border safety
        )
        return max(120, card_width - overhead)

    def set_expected_width(self, card_width: int):
        if card_width > 120:
            self._expected_card_width = card_width
            self.text_lbl.set_expected_width(self._text_width_for_card(card_width))
            self.updateGeometry()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        text_w = self._text_width_for_card(width)
        text_h = self.text_lbl.heightForWidth(text_w)
        return max(22, text_h) + self._TOP_MARGIN + self._BOTTOM_MARGIN + 2

    def minimumSizeHint(self) -> QSize:
        w = self.width() if (self.isVisible() and self.width() > 120) else self._expected_card_width
        return QSize(160, self.heightForWidth(w))

    def sizeHint(self) -> QSize:
        w = self.width() if (self.isVisible() and self.width() > 120) else self._expected_card_width
        return QSize(w, self.heightForWidth(w))

    def set_state(self, state: str):
        self._state = state
        if state == "selected":
            self.setObjectName("quizOptionCardSelected")
            self.radio_lbl.setText("●")
            self.letter_lbl.setObjectName("quizOptionLetterSelected")
        elif state == "correct":
            self.setObjectName("quizOptionCardCorrect")
            self.radio_lbl.setText("✓")
            self.letter_lbl.setObjectName("quizOptionLetterCorrect")
        elif state == "wrong":
            self.setObjectName("quizOptionCardWrong")
            self.radio_lbl.setText("✕")
            self.letter_lbl.setObjectName("quizOptionLetterWrong")
        else:
            self.setObjectName("quizOptionCard")
            self.radio_lbl.setText("○")
            self.letter_lbl.setObjectName("quizOptionLetter")

        for w in (self, self.radio_lbl, self.letter_lbl, self.text_lbl):
            w.style().unpolish(w)
            w.style().polish(w)

    def set_locked(self, locked: bool):
        self._locked = locked
        self.setCursor(Qt.ArrowCursor if locked else Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        if not self._locked and event.button() == Qt.LeftButton:
            self.clicked.emit(self.index)
        super().mousePressEvent(event)


class QuizPopup(QDialog):
    """
    Compact, theme-aware LockIn Quiz modal displayed during active focus sessions.
    """

    answer_submitted = Signal(object)  # QuizResult
    quiz_skipped = Signal()

    _DIALOG_WIDTH = 540

    def __init__(
        self,
        question: QuizQuestion,
        stats: QuizSessionStats,
        validator,
        parent=None,
    ):
        super().__init__(parent)
        self.question = question
        self.stats = stats
        self.validator = validator

        self.selected_index: Optional[int] = None
        self.submitted = False
        self.option_cards: List[QuizOptionCard] = []
        self._drag_pos = None

        self.setWindowTitle("LockIn Quiz")
        self.setModal(True)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(self._DIALOG_WIDTH)

        self._init_ui()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(16, 16, 16, 16)

        self.card = QFrame()
        self.card.setObjectName("quizDialogCard")

        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(42)
        shadow.setColor(QColor(0, 0, 0, 160))
        shadow.setOffset(0, 16)
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # -----------------------------------------------------------------
        # 1. Header
        # -----------------------------------------------------------------
        self.header = QFrame()
        self.header.setObjectName("dialogHeader")
        hdr_layout = QHBoxLayout(self.header)
        hdr_layout.setContentsMargins(20, 16, 20, 10)
        hdr_layout.setSpacing(12)

        is_dark = ThemeManager.instance().current_theme == "dark"
        hdr_icon_box = QFrame()
        icon_bg = "#292a2e" if is_dark else "#edf2f7"
        hdr_icon_box.setStyleSheet(
            f"background-color: {icon_bg}; border-radius: 8px; "
            "min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px;"
        )
        hib_layout = QHBoxLayout(hdr_icon_box)
        hib_layout.setContentsMargins(0, 0, 0, 0)
        hib_layout.setAlignment(Qt.AlignCenter)
        h_ico = QLabel("🧠")
        h_ico.setStyleSheet("font-size: 16px; background-color: transparent;")
        hib_layout.addWidget(h_ico)
        hdr_layout.addWidget(hdr_icon_box)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)

        title_lbl = QLabel("LockIn Quiz")
        title_lbl.setObjectName("dialogHeaderTitle")
        title_col.addWidget(title_lbl)

        sub_lbl = QLabel("Quick check on what you've been studying")
        sub_lbl.setObjectName("dialogHeaderSub")
        title_col.addWidget(sub_lbl)
        hdr_layout.addLayout(title_col, stretch=1)

        # Session score pill
        self.score_pill = QLabel(self._format_score_pill(self.stats.correct_count, self.stats.total_asked))
        self.score_pill.setObjectName("quizScorePill")
        hdr_layout.addWidget(self.score_pill)

        # Close button
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("dialogCloseBtn")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.clicked.connect(self._on_close_clicked)
        hdr_layout.addWidget(self.close_btn)

        card_layout.addWidget(self.header)

        # -----------------------------------------------------------------
        # 2. Scrollable Body: Context Badge, Question, 4 Options, Feedback
        # -----------------------------------------------------------------
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("quizBodyScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.scroll_area.setStyleSheet("QScrollArea#quizBodyScroll { background: transparent; border: none; }")

        self.body_widget = QWidget()
        self.body_widget.setObjectName("quizBodyWidget")
        self.body_widget.setStyleSheet("QWidget#quizBodyWidget { background: transparent; }")
        self.body_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.body_layout = QVBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(20, 8, 20, 14)
        self.body_layout.setSpacing(12)
        self.body_layout.setAlignment(Qt.AlignTop)

        # Grounded Document Context Tag
        self.ctx_lbl: Optional[QLabel] = None
        if self.question.source_doc_name:
            loc = f" • {self.question.source_location}" if self.question.source_location else ""
            self.ctx_lbl = QLabel(f"📄 {self.question.source_doc_name}{loc}")
            self.ctx_lbl.setObjectName("quizSourceBadge")
            self.ctx_lbl.setWordWrap(True)
            self.ctx_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            self.body_layout.addWidget(self.ctx_lbl)

        # Question Text
        self.question_lbl = QLabel(self.question.question)
        self.question_lbl.setObjectName("quizQuestionLabel")
        self.question_lbl.setWordWrap(True)
        self.question_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.body_layout.addWidget(self.question_lbl)

        # 4 Multiple-Choice Options
        expected_card_w = self._DIALOG_WIDTH - 34 - 40 - 14
        options_col = QVBoxLayout()
        options_col.setSpacing(8)
        for idx, opt_text in enumerate(self.question.options[:4]):
            opt_card = QuizOptionCard(
                idx,
                opt_text,
                expected_card_width=expected_card_w,
                parent=self.body_widget,
            )
            opt_card.clicked.connect(self._on_option_selected)
            self.option_cards.append(opt_card)
            options_col.addWidget(opt_card)

        self.body_layout.addLayout(options_col)

        # Feedback Container (Hidden until Submit Answer)
        self.feedback_frame = QFrame()
        self.feedback_frame.setObjectName("quizFeedbackSuccess")
        self.feedback_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        fb_layout = QVBoxLayout(self.feedback_frame)
        fb_layout.setContentsMargins(12, 10, 12, 10)
        fb_layout.setSpacing(5)

        fb_top = QHBoxLayout()
        fb_top.setSpacing(8)
        self.feedback_title = QLabel("")
        self.feedback_title.setObjectName("quizFeedbackTitle")
        fb_top.addWidget(self.feedback_title, stretch=1)

        self.feedback_stats = QLabel("")
        self.feedback_stats.setObjectName("quizFeedbackStats")
        fb_top.addWidget(self.feedback_stats)
        fb_layout.addLayout(fb_top)

        self.feedback_correct_ans = QLabel("")
        self.feedback_correct_ans.setObjectName("quizFeedbackAnswer")
        self.feedback_correct_ans.setWordWrap(True)
        self.feedback_correct_ans.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.feedback_correct_ans.hide()
        fb_layout.addWidget(self.feedback_correct_ans)

        self.feedback_explanation = QLabel("")
        self.feedback_explanation.setObjectName("quizFeedbackBody")
        self.feedback_explanation.setWordWrap(True)
        self.feedback_explanation.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        fb_layout.addWidget(self.feedback_explanation)

        self.feedback_frame.hide()
        self.body_layout.addWidget(self.feedback_frame)
        self.body_layout.addStretch(1)

        self.scroll_area.setWidget(self.body_widget)
        card_layout.addWidget(self.scroll_area, stretch=1)

        # -----------------------------------------------------------------
        # 3. Footer Actions
        # -----------------------------------------------------------------
        self.footer = QFrame()
        self.footer.setObjectName("dialogFooter")
        ftr_layout = QHBoxLayout(self.footer)
        ftr_layout.setContentsMargins(20, 12, 20, 12)
        ftr_layout.setSpacing(10)

        self.skip_btn = QPushButton("Skip")
        self.skip_btn.setObjectName("dialogCancelBtn")
        self.skip_btn.setCursor(Qt.PointingHandCursor)
        self.skip_btn.clicked.connect(self._on_skip_clicked)
        ftr_layout.addWidget(self.skip_btn)

        ftr_layout.addStretch()

        self.submit_btn = QPushButton("Submit Answer")
        self.submit_btn.setObjectName("dialogConfirmBtn")
        self.submit_btn.setCursor(Qt.PointingHandCursor)
        self.submit_btn.setEnabled(False)
        self.submit_btn.clicked.connect(self._on_submit_or_continue)
        ftr_layout.addWidget(self.submit_btn)

        card_layout.addWidget(self.footer)
        root_layout.addWidget(self.card)

        # Ensure stylesheets/fonts are polished before initial sizing
        self.ensurePolished()
        self.body_widget.ensurePolished()
        self._sync_layout_heights()

    @staticmethod
    def _measure_wrapped_label_height(lbl: QLabel, avail_width: int, padding_h: int = 0) -> int:
        lbl.ensurePolished()
        w = max(80, avail_width - padding_h)
        rect = lbl.fontMetrics().boundingRect(
            QRect(0, 0, w, 10000),
            Qt.TextWordWrap | Qt.AlignLeft,
            lbl.text(),
        )
        return rect.height() + padding_h + 2

    def _sync_layout_heights(self):
        """
        Computes exact wrapped heights for the fixed dialog width so option cards expand
        cleanly for multi-line text and the body scrolls vertically only when content exceeds
        the dialog's maximum height.
        """
        screen = self.screen() or QApplication.primaryScreen()
        max_dialog_h = int(screen.availableGeometry().height() * 0.86) if screen else 720
        max_dialog_h = max(480, min(760, max_dialog_h))

        header_h = max(62, self.header.sizeHint().height())
        footer_h = max(62, self.footer.sizeHint().height())
        chrome_h = 32 + header_h + footer_h
        max_scroll_h = max(240, max_dialog_h - chrome_h)

        # First measure assuming no vertical scrollbar; if it overflows max_scroll_h,
        # re-measure reserving space for the vertical scrollbar so text never clips.
        base_vp_w = max(320, self._DIALOG_WIDTH - 34)

        def _compute_needed(vp_w: int) -> int:
            body_inner_w = max(200, vp_w - 40)
            total = 8 + 14  # body top + bottom margins
            visible_blocks = 0

            if self.ctx_lbl is not None:
                self.ctx_lbl.ensurePolished()
                ctx_h = max(28, self._measure_wrapped_label_height(self.ctx_lbl, body_inner_w, padding_h=12))
                self.ctx_lbl.setFixedHeight(ctx_h)
                total += ctx_h
                visible_blocks += 1

            self.question_lbl.ensurePolished()
            q_h = max(22, self._measure_wrapped_label_height(self.question_lbl, body_inner_w))
            self.question_lbl.setFixedHeight(q_h)
            total += q_h
            visible_blocks += 1

            for idx, card in enumerate(self.option_cards):
                card.ensurePolished()
                card.text_lbl.ensurePolished()
                card.set_expected_width(body_inner_w)
                total += card.heightForWidth(body_inner_w)
                if idx > 0:
                    total += 8  # options_col spacing
            visible_blocks += 1

            if self.feedback_frame.isVisible():
                fb_inner_w = max(180, body_inner_w - 24)
                fb_h = 20 + max(20, self.feedback_title.sizeHint().height())
                if self.feedback_correct_ans.isVisible():
                    ans_h = self._measure_wrapped_label_height(self.feedback_correct_ans, fb_inner_w)
                    self.feedback_correct_ans.setFixedHeight(ans_h)
                    fb_h += 5 + ans_h
                exp_h = self._measure_wrapped_label_height(self.feedback_explanation, fb_inner_w)
                self.feedback_explanation.setFixedHeight(exp_h)
                fb_h += 5 + exp_h + 4
                total += fb_h
                visible_blocks += 1

            if visible_blocks > 1:
                total += (visible_blocks - 1) * 12  # body_layout spacing
            return total

        needed_h = _compute_needed(base_vp_w)
        if needed_h > max_scroll_h:
            sb_w = max(12, self.scroll_area.verticalScrollBar().sizeHint().width())
            needed_h = _compute_needed(base_vp_w - sb_w)

        target_scroll_h = min(needed_h, max_scroll_h)
        self.scroll_area.setMinimumHeight(target_scroll_h)
        self.scroll_area.setMaximumHeight(max_scroll_h)
        self.body_layout.activate()
        self.adjustSize()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_layout_heights()

    @staticmethod
    def _format_score_pill(correct: int, total: int) -> str:
        if total == 0:
            return "Score: 0/0"
        return f"Score: {correct}/{total}"

    def _on_option_selected(self, index: int):
        if self.submitted:
            return
        self.selected_index = index
        for idx, card in enumerate(self.option_cards):
            card.set_state("selected" if idx == index else "default")
        self.submit_btn.setEnabled(True)

    def _on_submit_or_continue(self):
        if not self.submitted:
            self._submit_answer()
        else:
            self.accept()

    def _submit_answer(self):
        if self.selected_index is None or self.submitted:
            return

        self.submitted = True
        result: QuizResult = self.validator.validate(self.question, self.selected_index)

        for idx, card in enumerate(self.option_cards):
            card.set_locked(True)
            if idx == result.correct_index:
                card.set_state("correct")
            elif idx == self.selected_index and not result.is_correct:
                card.set_state("wrong")
            else:
                card.set_state("default")

        # Update feedback banner
        if result.is_correct:
            self.feedback_frame.setObjectName("quizFeedbackSuccess")
            self.feedback_title.setText("✓  Correct")
            self.feedback_correct_ans.hide()
        else:
            self.feedback_frame.setObjectName("quizFeedbackError")
            self.feedback_title.setText("Not quite")
            letter = (
                _OPTION_LETTERS[result.correct_index]
                if 0 <= result.correct_index < len(_OPTION_LETTERS)
                else ""
            )
            prefix = f"{letter}. " if letter else ""
            self.feedback_correct_ans.setText(f"Correct answer: {prefix}{result.correct_option}")
            self.feedback_correct_ans.show()

        self.feedback_explanation.setText(result.explanation)

        # Compute post-submit score preview (QuizManager signal updates stats immediately on emit)
        self.answer_submitted.emit(result)
        self.score_pill.setText(
            self._format_score_pill(self.stats.correct_count, self.stats.total_asked)
        )
        self.feedback_stats.setText(
            f"Correct: {self.stats.correct_count}  •  Incorrect: {self.stats.incorrect_count}"
        )

        self.feedback_frame.style().unpolish(self.feedback_frame)
        self.feedback_frame.style().polish(self.feedback_frame)
        self.feedback_frame.show()

        self.skip_btn.hide()
        self.submit_btn.setText("Continue Studying")
        self.submit_btn.setEnabled(True)
        self._sync_layout_heights()

    def _on_skip_clicked(self):
        if not self.submitted:
            self.quiz_skipped.emit()
        self.reject()

    def _on_close_clicked(self):
        if not self.submitted:
            self.quiz_skipped.emit()
            self.reject()
        else:
            self.accept()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key_Escape:
            self._on_close_clicked()
            return
        if not self.submitted and event.key() in (Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4):
            idx = event.key() - Qt.Key_1
            if idx < len(self.option_cards):
                self._on_option_selected(idx)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.submit_btn.isEnabled():
            self._on_submit_or_continue()
            return
        super().keyPressEvent(event)

    # Allow dragging the frameless card by its header
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().y() <= 68:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)
