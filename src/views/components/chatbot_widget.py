"""
Compact AI Chatbot UI Widget for LockIn.
Integrates with Gemini API backend via asynchronous QThread worker.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QScrollArea
)
from PySide6.QtCore import Qt, Signal
from src.services.ai_service import GeminiWorker


class ChatMessageBubble(QFrame):
    """
    Styled message bubble widget for User and AI responses.
    """
    def __init__(self, text: str, sender: str = "ai", is_error: bool = False, parent=None):
        super().__init__(parent)
        self.sender = sender

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)

        if is_error:
            self.label.setStyleSheet("background-color: #450A0A; color: #FCA5A5; border-radius: 10px; padding: 9px 13px; font-size: 13px;")
            layout.addWidget(self.label)
            layout.addStretch()
        elif sender == "user":
            self.label.setObjectName("userChatBubble")
            layout.addStretch()
            layout.addWidget(self.label)
        else:
            self.label.setObjectName("aiChatBubble")
            layout.addWidget(self.label)
            layout.addStretch()

    def set_text(self, text: str):
        self.label.setText(text)


class ChatbotWidget(QFrame):
    """
    Compact Chatbot UI Panel featuring history area, input field, Send button, Clear button,
    and async OpenAI API integration.
    """
    close_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aiPanelFrame")
        self.setFixedWidth(280)
        self.worker = None

        self.doc_context = ""
        self.task_context = ""

        self.init_ui()

    def set_contexts(self, doc_context: str = "", task_context: str = ""):
        self.doc_context = doc_context
        self.task_context = task_context

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # --- Header (Title, Clear Button & Close Button) ---
        header_layout = QHBoxLayout()
        title_label = QLabel("🤖 AI Assistant")
        title_label.setStyleSheet("font-weight: 700; font-size: 14px;")
        header_layout.addWidget(title_label)

        header_layout.addStretch()

        # Clear Button
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setObjectName("themeToggleBtn")
        self.clear_btn.setStyleSheet("font-size: 11px; padding: 4px 8px;")
        self.clear_btn.setToolTip("Clear conversation history")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_chat)
        header_layout.addWidget(self.clear_btn)

        # Close Panel Button
        close_btn = QPushButton("✕")
        close_btn.setObjectName("removeFileBtn")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.close_requested.emit)
        header_layout.addWidget(close_btn)

        main_layout.addLayout(header_layout)

        # --- Chat History Scroll Area ---
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.messages_layout = QVBoxLayout(self.scroll_content)
        self.messages_layout.setContentsMargins(0, 0, 0, 0)
        self.messages_layout.setSpacing(8)
        self.messages_layout.addStretch()

        self.scroll_area.setWidget(self.scroll_content)
        main_layout.addWidget(self.scroll_area, stretch=1)

        # --- Text Input Bar & Send Button ---
        input_layout = QHBoxLayout()
        input_layout.setSpacing(6)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Ask AI assistant...")
        self.input_field.returnPressed.connect(self.send_message)
        input_layout.addWidget(self.input_field, stretch=1)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("setTimerBtn")
        self.send_btn.setStyleSheet("padding: 8px 14px; font-size: 13px;")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        input_layout.addWidget(self.send_btn)

        main_layout.addLayout(input_layout)

        # Initial welcome message
        self.add_message("Chatbot is ready. Ask me anything about your study materials!", sender="ai")

    def send_message(self):
        text = self.input_field.text().strip()
        if not text:
            return

        # 1. Append user message
        self.add_message(text, sender="user")
        self.input_field.clear()

        # 2. Append "Thinking..." status bubble
        self.current_ai_bubble = ChatMessageBubble("Thinking...", sender="ai")
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, self.current_ai_bubble)
        self.current_ai_text = ""
        self._scroll_to_bottom()

        # 3. Launch async Gemini QThread worker
        self.worker = GeminiWorker(text, self.doc_context, self.task_context)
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
        if self.current_ai_bubble:
            self.current_ai_bubble.set_text(error_msg)
        else:
            self.add_message(error_msg, sender="ai", is_error=True)
        self._scroll_to_bottom()

    def add_message(self, text: str, sender: str = "ai", is_error: bool = False):
        bubble = ChatMessageBubble(text, sender=sender, is_error=is_error)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, bubble)
        self._scroll_to_bottom()

    def clear_chat(self):
        # Stop worker if active
        if self.worker and self.worker.isRunning():
            self.worker.terminate()

        # Clear all message widgets
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        # Re-add initial ready message
        self.add_message("Chatbot is ready.", sender="ai")

    def _scroll_to_bottom(self):
        scrollbar = self.scroll_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
