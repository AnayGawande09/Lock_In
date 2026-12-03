"""
QuizManager: Orchestrates periodic, non-intrusive context-aware quizzes
during active LockIn focus sessions.
"""

import logging
import time
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

from src import config
from src.models.quiz_model import QuizQuestion, QuizSessionStats
from src.models.timer_model import TimerState
from src.services.quiz_service import (
    AnswerValidator,
    DocumentContextProvider,
    QuizGenerationWorker,
    get_quiz_logger,
)
from src.views.components.quiz_popup import QuizPopup

logger = get_quiz_logger("lockin.quiz.manager")


class QuizManager(QObject):
    """
    Manages quiz timing, UI idle/safety checks, context collection,
    history deduplication, balanced question type mix, session scoring, and popup presentation.
    """

    stats_updated = Signal(object)  # QuizSessionStats

    # ~30% RECALL, ~40% CONCEPTUAL, ~30% APPLICATION across cycles
    _TYPE_ROTATION = (
        "RECALL",
        "CONCEPTUAL",
        "APPLICATION",
        "CONCEPTUAL",
        "RECALL",
        "APPLICATION",
        "CONCEPTUAL",
        "RECALL",
        "APPLICATION",
        "CONCEPTUAL",
    )

    def __init__(
        self,
        parent_widget,
        context_provider: DocumentContextProvider,
        get_timer_state: Callable[[], TimerState],
        is_session_visible: Callable[[], bool],
        is_ai_busy: Optional[Callable[[], bool]] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent or parent_widget)
        self._parent_widget = parent_widget
        self._context_provider = context_provider
        self._get_timer_state = get_timer_state
        self._is_session_visible = is_session_visible
        self._is_ai_busy = is_ai_busy

        self.stats = QuizSessionStats()
        self._session_active = False
        self._next_quiz_elapsed = config.QUIZ_INITIAL_DELAY_SECONDS
        self._last_elapsed = 0
        self._quiz_cycle_count = 0
        self._quiz_pending = False
        self._is_generating = False
        self._is_popup_open = False
        self._last_input_activity_ts = 0.0
        self._worker: Optional[QuizGenerationWorker] = None
        self._active_popup: Optional[QuizPopup] = None

        # Poll timer used ONLY when deferring a due quiz until user input settles
        self._defer_timer = QTimer(self)
        self._defer_timer.setInterval(config.QUIZ_IDLE_POLL_MS)
        self._defer_timer.timeout.connect(self._on_defer_poll)

    def watch_input_widget(self, widget: QObject):
        """Attach an event filter to track active typing without blocking inputs."""
        if widget is not None:
            widget.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.KeyPress, QEvent.InputMethod):
            self._last_input_activity_ts = time.monotonic()
        return super().eventFilter(watched, event)

    def start_session(self):
        """Resets quiz state and schedules the first periodic check."""
        self.stop_session()
        self.stats.reset()
        self._session_active = True
        self._last_elapsed = 0
        self._quiz_cycle_count = 0
        self._quiz_pending = False
        self._next_quiz_elapsed = max(1, int(config.QUIZ_INITIAL_DELAY_SECONDS))
        self.stats_updated.emit(self.stats)
        logger.info(
            "Quiz timer started (first quiz at %ds, interval %ds).",
            self._next_quiz_elapsed,
            int(config.QUIZ_INTERVAL_SECONDS),
        )

    def stop_session(self):
        """Stops pending/active quiz work when leaving the focus session."""
        self._session_active = False
        self._quiz_pending = False
        self._defer_timer.stop()
        if self._active_popup is not None:
            try:
                self._active_popup.close()
            except Exception:
                pass
            self._active_popup = None
        self._is_popup_open = False
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()

    def on_timer_tick(self, elapsed_seconds: int):
        """Called by FocusSessionScreen on existing TimerModel ticks."""
        self._last_elapsed = max(0, elapsed_seconds)
        if not config.QUIZ_ENABLED or not self._session_active:
            return
        if self._is_generating or self._is_popup_open or self._quiz_pending:
            return
        if self._get_timer_state() != TimerState.RUNNING:
            return
        if not self._is_session_visible():
            return

        if elapsed_seconds >= self._next_quiz_elapsed:
            logger.info("Quiz triggered at %ds elapsed study time.", elapsed_seconds)
            self._quiz_pending = True
            self._try_start_quiz()

    def is_safe_to_interrupt(self) -> bool:
        """
        Ensures the quiz does not cover active typing, open dialogs,
        mouse drags, or non-session screens.
        """
        if not self._session_active or not self._is_session_visible():
            return False
        if self._get_timer_state() != TimerState.RUNNING:
            return False
        if QApplication.activeModalWidget() is not None:
            return False
        if QApplication.activePopupWidget() is not None:
            return False
        if QApplication.mouseButtons() != Qt.NoButton:
            return False
        if self._is_ai_busy and self._is_ai_busy():
            return False

        # Defer if user recently typed (within 5 seconds)
        if (time.monotonic() - self._last_input_activity_ts) < 5.0:
            return False

        # Defer if user currently has focus inside an input widget with unsent text
        focus_widget = QApplication.focusWidget()
        if isinstance(focus_widget, QLineEdit) and focus_widget.text().strip():
            return False
        if isinstance(focus_widget, (QTextEdit, QPlainTextEdit)) and not focus_widget.isReadOnly():
            return False

        return True

    def _on_defer_poll(self):
        if not self._session_active or not self._quiz_pending:
            self._defer_timer.stop()
            return
        self._try_start_quiz()

    def _try_start_quiz(self):
        if not self.is_safe_to_interrupt():
            logger.info("Quiz deferred until active UI interaction finishes.")
            if not self._defer_timer.isActive():
                self._defer_timer.start()
            return

        self._defer_timer.stop()

        try:
            doc_context = self._context_provider.get_context(
                chunk_offset_hint=self._quiz_cycle_count
            )
        except Exception as e:
            logger.warning("Failed to extract document context for quiz: %s", e)
            doc_context = None

        if doc_context is None:
            logger.info("Skipping quiz cycle: no usable document context available.")
            self._schedule_next_cycle()
            return

        logger.info(
            "Document context collected: '%s' (%s, %d chars).",
            doc_context.document_name,
            doc_context.location_label,
            len(doc_context.text),
        )

        target_type = self._next_target_type()
        self._is_generating = True
        self._quiz_pending = False
        self._worker = QuizGenerationWorker(
            doc_context=doc_context,
            previous_questions=self.stats.asked_questions,
            target_type=target_type,
            tested_concepts=self.stats.tested_concepts,
            parent=self,
        )
        self._worker.quiz_ready.connect(self._on_quiz_ready)
        self._worker.quiz_skipped.connect(self._on_quiz_skipped)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _next_target_type(self) -> str:
        idx = self._quiz_cycle_count % len(self._TYPE_ROTATION)
        return self._TYPE_ROTATION[idx]

    def _on_worker_finished(self):
        self._is_generating = False

    def _on_quiz_skipped(self, reason: str):
        logger.info("Quiz cycle skipped: %s", reason)
        self._schedule_next_cycle()

    def _on_quiz_ready(self, question: QuizQuestion):
        if not self._session_active or not self._is_session_visible():
            return
        if self._get_timer_state() != TimerState.RUNNING:
            return

        # Re-check safety right before displaying modal (in case user started typing while LLM ran)
        if not self.is_safe_to_interrupt():
            QTimer.singleShot(
                config.QUIZ_IDLE_POLL_MS,
                lambda q=question: self._present_when_safe(q),
            )
            return

        self._show_popup(question)

    def _present_when_safe(self, question: QuizQuestion, attempts: int = 0):
        if not self._session_active or not self._is_session_visible():
            return
        if self._get_timer_state() != TimerState.RUNNING:
            return
        if self.is_safe_to_interrupt() or attempts >= 15:
            if QApplication.activeModalWidget() is None:
                self._show_popup(question)
                return
        QTimer.singleShot(
            config.QUIZ_IDLE_POLL_MS,
            lambda q=question, a=attempts + 1: self._present_when_safe(q, a),
        )

    def _show_popup(self, question: QuizQuestion):
        if self._is_popup_open:
            return

        self._is_popup_open = True
        self._quiz_cycle_count += 1
        previous_focus = QApplication.focusWidget()

        try:
            logger.info("Showing quiz popup.")
            popup = QuizPopup(
                question=question,
                stats=self.stats,
                validator=AnswerValidator,
                parent=self._parent_widget,
            )
            self._active_popup = popup
            popup.answer_submitted.connect(
                lambda result, q=question: self._on_answer_submitted(
                    result.is_correct, q
                )
            )
            popup.quiz_skipped.connect(
                lambda q=question: self._on_user_skipped(q)
            )
            popup.exec()
        except Exception as e:
            logger.warning("Failed to display QuizPopup: %s", e)
        finally:
            self._active_popup = None
            self._is_popup_open = False
            self._schedule_next_cycle()
            if previous_focus is not None:
                try:
                    previous_focus.setFocus()
                except Exception:
                    pass

    def _on_answer_submitted(self, is_correct: bool, question: QuizQuestion):
        self.stats.record_answer(
            is_correct=is_correct,
            question_text=question.question,
            max_history=config.QUIZ_MAX_HISTORY,
            question_type=question.question_type,
            concept_key=question.concept_key,
        )
        self.stats_updated.emit(self.stats)

    def _on_user_skipped(self, question: QuizQuestion):
        self.stats.record_skip(
            question_text=question.question,
            max_history=config.QUIZ_MAX_HISTORY,
            question_type=question.question_type,
            concept_key=question.concept_key,
        )
        self.stats_updated.emit(self.stats)

    def _schedule_next_cycle(self):
        self._quiz_pending = False
        interval = max(1, int(config.QUIZ_INTERVAL_SECONDS))
        self._next_quiz_elapsed = self._last_elapsed + interval
