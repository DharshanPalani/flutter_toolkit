"""A read-only log pane used for Flutter and Gradle output."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import set_widget_stylesheet

_STYLE = """
    QLabel#outputHeading {
        color: #77756F;
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1px;
    }
    QPushButton#outputClearButton {
        background-color: transparent;
        color: #77756F;
        border: none;
        font-size: 11px;
        padding: 2px 6px;
    }
    QPushButton#outputClearButton:hover {
        color: #2563EB;
    }
    QPlainTextEdit#outputLog {
        background-color: #F8FAFC;
        border: 1px solid #DBEAFE;
        border-radius: 4px;
        color: #343434;
        font-family: Consolas;
        font-size: 11px;
    }
"""

_PLACEHOLDERS = {
    "android": "Gradle build output will appear here.",
    "flutter": "Flutter command output will appear here.",
}


class OutputConsolePanel(QWidget):
    """Scrolls build output, with a small heading and a clear action."""

    def __init__(self, parent=None, title: str = "OUTPUT"):
        super().__init__(parent)
        self.setObjectName("outputConsole")
        set_widget_stylesheet(self, _STYLE)

        self._project_type = "flutter"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        self.heading_label = QLabel(title)
        self.heading_label.setObjectName("outputHeading")
        header.addWidget(self.heading_label, 1)

        self.clear_button = QPushButton("Clear")
        self.clear_button.setObjectName("outputClearButton")
        self.clear_button.setToolTip("Clear the output log.")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self.clear)
        header.addWidget(self.clear_button)
        layout.addLayout(header)

        self.output = QPlainTextEdit()
        self.output.setObjectName("outputLog")
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(250)
        self.output.setMinimumHeight(140)
        self.output.setPlaceholderText(_PLACEHOLDERS["flutter"])
        layout.addWidget(self.output, 1)

    @property
    def project_type(self) -> str:
        return self._project_type

    @property
    def text(self) -> str:
        return self.output.toPlainText()

    def set_project_type(self, project_type: str) -> None:
        self._project_type = project_type
        self.output.setPlaceholderText(
            _PLACEHOLDERS.get(project_type, _PLACEHOLDERS["flutter"])
        )

    def append(self, text: str) -> None:
        if not text:
            return
        self.output.insertPlainText(text)
        self.output.ensureCursorVisible()

    def clear(self) -> None:
        self.output.clear()
