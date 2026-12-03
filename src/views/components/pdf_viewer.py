"""
PDF Viewer Component for LockIn Focus Session.
Provides native PDF rendering, page navigation (Prev/Next, Page X of Y), and zoom controls (In/Out).
"""

from pathlib import Path
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
)
from PySide6.QtCore import Qt, QPointF, Signal
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView


class PdfViewerWidget(QWidget):
    """
    Distraction-free PDF Viewer widget with page navigation and zoom controls.
    """
    page_changed = Signal(int, int)  # (current_page_1_indexed, total_pages)
    zoom_changed = Signal(int)       # (zoom_percentage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_zoom = 1.0
        self.current_page = 0
        self.total_pages = 0

        self.pdf_document = QPdfDocument(self)
        self.pdf_document.statusChanged.connect(self._on_document_status_changed)

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # --- Minimal PDF Control Toolbar ---
        self.toolbar = QFrame()
        self.toolbar.setObjectName("fileItemFrame")
        tb_layout = QHBoxLayout(self.toolbar)
        tb_layout.setContentsMargins(10, 6, 10, 6)
        tb_layout.setSpacing(10)

        # Page Navigation: Prev Button
        self.prev_btn = QPushButton("◀ Prev")
        self.prev_btn.setObjectName("themeToggleBtn")
        self.prev_btn.setCursor(Qt.PointingHandCursor)
        self.prev_btn.clicked.connect(self.prev_page)
        tb_layout.addWidget(self.prev_btn)

        # Page Indicator Label ("Page 1 of 10")
        self.page_label = QLabel("Page 0 of 0")
        self.page_label.setStyleSheet("font-weight: 600; font-size: 13px;")
        tb_layout.addWidget(self.page_label)

        # Page Navigation: Next Button
        self.next_btn = QPushButton("Next ▶")
        self.next_btn.setObjectName("themeToggleBtn")
        self.next_btn.setCursor(Qt.PointingHandCursor)
        self.next_btn.clicked.connect(self.next_page)
        tb_layout.addWidget(self.next_btn)

        tb_layout.addStretch()

        # Zoom Out Button
        self.zoom_out_btn = QPushButton("🔍 -")
        self.zoom_out_btn.setObjectName("themeToggleBtn")
        self.zoom_out_btn.setToolTip("Zoom Out")
        self.zoom_out_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_out_btn.clicked.connect(self.zoom_out)
        tb_layout.addWidget(self.zoom_out_btn)

        # Zoom Percentage Label ("100%")
        self.zoom_label = QLabel("100%")
        self.zoom_label.setStyleSheet("font-size: 12px; color: #A6ADC8;")
        tb_layout.addWidget(self.zoom_label)

        # Zoom In Button
        self.zoom_in_btn = QPushButton("🔍 +")
        self.zoom_in_btn.setObjectName("themeToggleBtn")
        self.zoom_in_btn.setToolTip("Zoom In")
        self.zoom_in_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_in_btn.clicked.connect(self.zoom_in)
        tb_layout.addWidget(self.zoom_in_btn)

        # Reset Zoom Button
        self.reset_zoom_btn = QPushButton("Reset Zoom")
        self.reset_zoom_btn.setObjectName("themeToggleBtn")
        self.reset_zoom_btn.setCursor(Qt.PointingHandCursor)
        self.reset_zoom_btn.clicked.connect(self.reset_zoom)
        tb_layout.addWidget(self.reset_zoom_btn)

        layout.addWidget(self.toolbar)

        # --- QPdfView Container ---
        self.pdf_view = QPdfView(self)
        self.pdf_view.setDocument(self.pdf_document)
        self.pdf_view.setPageMode(QPdfView.PageMode.SinglePage)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
        self.pdf_view.setZoomFactor(1.0)
        self.pdf_view.setStyleSheet("border: none; background-color: transparent;")

        # Page navigator signals
        self.page_navigator = self.pdf_view.pageNavigator()
        self.page_navigator.currentPageChanged.connect(self._on_page_changed)

        layout.addWidget(self.pdf_view, stretch=1)

    def load_pdf(self, file_path_str: str) -> bool:
        """Loads a PDF file into the document viewer."""
        path = Path(file_path_str)
        if not path.exists():
            return False

        error = self.pdf_document.load(str(path))
        if error == QPdfDocument.Error.None_:
            self.total_pages = self.pdf_document.pageCount()
            self.current_page = 0
            self.current_zoom = 1.0
            self.pdf_view.setZoomFactor(self.current_zoom)
            self._update_controls()
            return True
        else:
            print(f"Error loading PDF: {error}")
            return False

    def _on_document_status_changed(self, status):
        if status == QPdfDocument.Status.Ready:
            self.total_pages = self.pdf_document.pageCount()
            self.current_page = 0
            self._update_controls()

    def _on_page_changed(self, page_index: int):
        self.current_page = page_index
        self._update_controls()

    def prev_page(self):
        if self.current_page > 0:
            self.page_navigator.jump(self.current_page - 1, QPointF(), self.current_zoom)

    def next_page(self):
        if self.current_page < self.total_pages - 1:
            self.page_navigator.jump(self.current_page + 1, QPointF(), self.current_zoom)

    def zoom_in(self):
        if self.current_zoom < 3.0:
            self.current_zoom += 0.15
            self.pdf_view.setZoomFactor(self.current_zoom)
            self.zoom_label.setText(f"{int(self.current_zoom * 100)}%")

    def zoom_out(self):
        if self.current_zoom > 0.4:
            self.current_zoom -= 0.15
            self.pdf_view.setZoomFactor(self.current_zoom)
            self.zoom_label.setText(f"{int(self.current_zoom * 100)}%")

    def reset_zoom(self):
        self.current_zoom = 1.0
        self.pdf_view.setZoomFactor(self.current_zoom)
        self.zoom_label.setText("100%")

    def set_toolbar_visible(self, visible: bool):
        """Toggle internal toolbar visibility when controlled by external workspace HUD."""
        self.toolbar.setVisible(visible)

    def get_page_text(self, page_index: int) -> str:
        """Return extracted text for a 0-indexed PDF page, or empty string if unavailable."""
        if (
            self.pdf_document.status() != QPdfDocument.Status.Ready
            or page_index < 0
            or page_index >= self.total_pages
        ):
            return ""
        selection = self.pdf_document.getAllText(page_index)
        return (selection.text() or "").strip() if selection.isValid() else ""

    def get_context_pages(self, radius: int = 2) -> tuple[int, int, list[tuple[int, str]]]:
        """
        Return (start_page_1idx, end_page_1idx, [(page_1idx, text), ...]) centered on current_page.
        """
        if self.total_pages <= 0 or self.pdf_document.status() != QPdfDocument.Status.Ready:
            return (0, 0, [])
        start_idx = max(0, self.current_page - radius)
        end_idx = min(self.total_pages - 1, self.current_page + radius)
        pages = [
            (idx + 1, self.get_page_text(idx))
            for idx in range(start_idx, end_idx + 1)
        ]
        return (start_idx + 1, end_idx + 1, pages)

    def _update_controls(self):
        display_page = self.current_page + 1 if self.total_pages > 0 else 0
        self.page_label.setText(f"Page {display_page} of {self.total_pages}")

        self.prev_btn.setEnabled(self.current_page > 0)
        self.next_btn.setEnabled(self.current_page < self.total_pages - 1)
        zoom_pct = int(self.current_zoom * 100)
        self.zoom_label.setText(f"{zoom_pct}%")

        self.page_changed.emit(display_page, self.total_pages)
        self.zoom_changed.emit(zoom_pct)
