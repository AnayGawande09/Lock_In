"""
LockIn Application Entry Point.
Launches the PySide6 Desktop Application with Welcome Screen.
"""

import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from src.views.main_window import MainWindow


def main():
    # Enable High DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("LockIn")
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
