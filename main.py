import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from app_config import get_logo_path
from ui.window import MainWindow
from ui.theme import apply_theme, load_theme


app = QApplication(sys.argv)
app.setWindowIcon(QIcon(str(get_logo_path())))
app.setOrganizationName("DharshanPalani")
app.setApplicationName("FlutterToolkit")
app.setStyle("Fusion")
theme = load_theme()
apply_theme(app, theme)

window = MainWindow()
apply_theme(app, theme, window)
window.show()

sys.exit(app.exec())
