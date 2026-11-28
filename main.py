import sys

from PySide6.QtWidgets import QApplication
from ui.window import MainWindow


app = QApplication(sys.argv)

app.setStyle("Fusion")

app.setStyleSheet("""
    QWidget {
        background-color: #FFFFFF;
        font-family: "Segoe UI";
    }

    QPushButton {
        background-color: #2563EB;
        color: white;
        border: none;
        border-radius: 6px;
        font-size: 13px;
        font-weight: bold;
    }

    QPushButton:hover {
        background-color: #1D4ED8;
    }

    QPushButton:pressed {
        background-color: #1E40AF;
    }

    QPushButton:disabled {
        background-color: #93B4F5;
        color: white;
    }

    QPushButton#secondaryButton {
        background-color: #F3F4F6;
        color: #404040;
    }

    QPushButton#secondaryButton:hover {
        background-color: #E5E7EB;
    }

    QLineEdit {
        background-color: #FFFFFF;
        border: 1px solid #D4D4D4;
        border-radius: 6px;
        padding: 0px 11px;
        color: #262626;
        font-size: 13px;
        selection-background-color: #2563EB;
    }

    QLineEdit:focus {
        border: 1px solid #2563EB;
    }

    QProgressBar {
        background-color: #F3F4F6;
        border: none;
        border-radius: 5px;
        height: 9px;
        text-align: center;
    }

    QProgressBar::chunk {
        background-color: #2563EB;
        border-radius: 5px;
    }
""")

window = MainWindow()
window.show()

sys.exit(app.exec())
