import sys

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from ui.window import MainWindow


app = QApplication(sys.argv)

app.setStyle("Fusion")

light_palette = app.palette()
light_palette.setColor(QPalette.ColorRole.Window, QColor("#FFFFFF"))
light_palette.setColor(QPalette.ColorRole.WindowText, QColor("#171717"))
light_palette.setColor(QPalette.ColorRole.Base, QColor("#FFFFFF"))
light_palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#F9FAFB"))
light_palette.setColor(QPalette.ColorRole.Text, QColor("#171717"))
light_palette.setColor(QPalette.ColorRole.Button, QColor("#F3F4F6"))
light_palette.setColor(QPalette.ColorRole.ButtonText, QColor("#171717"))
light_palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#171717"))
light_palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#FFFFFF"))
app.setPalette(light_palette)

app.setStyleSheet("""
    QWidget {
        background-color: #FFFFFF;
        color: #171717;
        font-family: "Segoe UI";
    }

    QMessageBox {
        background-color: #FFFFFF;
        color: #171717;
    }

    QMessageBox QLabel {
        background-color: transparent;
        color: #171717;
        font-size: 13px;
    }

    QMessageBox QPushButton {
        min-width: 78px;
        min-height: 32px;
        padding: 4px 14px;
    }

    QToolTip {
        background-color: #171717;
        color: #FFFFFF;
        border: 1px solid #404040;
        padding: 4px 8px;
        font-size: 11px;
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
