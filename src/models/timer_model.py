"""
Timer Data Model for managing focus session countdown states and signals.
Completely separated from UI view widgets.
"""

from datetime import datetime, timedelta
from enum import Enum
from typing import Optional
from PySide6.QtCore import QObject, QTimer, Signal


class TimerState(Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"


class TimerModel(QObject):
    """
    Non-blocking countdown engine. Remaining time is always derived from
    (end_time - now()) rather than decremented per tick, so the displayed
    time cannot drift from wall-clock time even if ticks are delayed.
    Emits Qt Signals to update UI views without blocking the main UI thread.
    """
    tick = Signal(int, float)             # (remaining_seconds, progress_ratio: 0.0 -> 1.0)
    state_changed = Signal(str)           # "IDLE", "RUNNING", "PAUSED"
    session_completed = Signal(int)       # (initial_duration_seconds)

    def __init__(self, initial_seconds: int = 1800):
        super().__init__()
        self._total_seconds = initial_seconds
        self._remaining_seconds = initial_seconds
        self._end_time: Optional[datetime] = None
        self._state = TimerState.IDLE

        # Non-blocking event-driven QTimer, used only to poll the wall clock
        self._qtimer = QTimer(self)
        self._qtimer.setInterval(1000)    # 1 second interval
        self._qtimer.timeout.connect(self._on_qtimer_timeout)

    @property
    def total_seconds(self) -> int:
        return self._total_seconds

    @property
    def remaining_seconds(self) -> int:
        return self._remaining_seconds

    @property
    def state(self) -> TimerState:
        return self._state

    def set_duration(self, seconds: int):
        """Sets new total duration and resets remaining seconds."""
        self.stop()
        self._total_seconds = max(0, seconds)
        self._remaining_seconds = self._total_seconds
        self.tick.emit(self._remaining_seconds, 1.0)

    def start(self):
        """Starts or resumes countdown from the current wall-clock time."""
        if self._remaining_seconds <= 0:
            self._remaining_seconds = self._total_seconds

        if self._remaining_seconds > 0:
            self._end_time = datetime.now() + timedelta(seconds=self._remaining_seconds)
            self._state = TimerState.RUNNING
            self._qtimer.start()
            self.state_changed.emit(self._state.value)

    def pause(self):
        """Pauses countdown, freezing remaining time at its current wall-clock value."""
        if self._state == TimerState.RUNNING:
            self._qtimer.stop()
            self._remaining_seconds = self._compute_remaining()
            self._end_time = None
            self._state = TimerState.PAUSED
            self.state_changed.emit(self._state.value)

    def toggle(self):
        """Toggles between Running and Paused state."""
        if self._state == TimerState.RUNNING:
            self.pause()
        else:
            self.start()

    def reset(self):
        """Resets countdown to initial duration."""
        self.stop()
        self._remaining_seconds = self._total_seconds
        self.tick.emit(self._remaining_seconds, 1.0)

    def stop(self):
        """Stops countdown."""
        self._qtimer.stop()
        self._end_time = None
        self._state = TimerState.IDLE
        self.state_changed.emit(self._state.value)

    def _compute_remaining(self) -> int:
        """Derives remaining seconds from the target end_time, never from a counter."""
        if self._end_time is None:
            return self._remaining_seconds
        delta = (self._end_time - datetime.now()).total_seconds()
        return max(0, round(delta))

    def _on_qtimer_timeout(self):
        remaining = self._compute_remaining()
        if remaining != self._remaining_seconds:
            self._remaining_seconds = remaining
            progress = (self._remaining_seconds / float(self._total_seconds)) if self._total_seconds > 0 else 0.0
            self.tick.emit(self._remaining_seconds, progress)

        if remaining <= 0:
            self.stop()
            self.session_completed.emit(self._total_seconds)
