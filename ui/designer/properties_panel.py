"""The designer's right sidebar: properties of the selected element.

There is nothing to select yet, so the panel shows its empty state. The body is
a plain container with room beneath the empty state, which is where the editable
property rows will be added.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ui.theme import set_widget_stylesheet


class PropertiesPanel(QWidget):
    """Right sidebar showing the properties of the selected view."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerProperties")
        set_widget_stylesheet(self, """
            QWidget#designerProperties {
                background-color: #F8F8F8;
                border-left: 1px solid #E5E5E5;
            }
            QWidget#designerPropertiesHeader,
            QWidget#designerPropertiesBody {
                background-color: transparent;
            }
            QLabel#designerHeading {
                color: #8C8C8C;
                font-size: 10px;
                font-weight: 600;
            }
            QLabel#designerEmptyTitle {
                color: #616161;
                font-size: 12px;
            }
            QLabel#designerEmptyHint {
                color: #8C8C8C;
                font-size: 11px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("designerPropertiesHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 10, 12, 6)
        header_layout.setSpacing(6)
        heading = QLabel("PROPERTIES")
        heading.setObjectName("designerHeading")
        header_layout.addWidget(heading, 1)
        layout.addWidget(header)

        self.body = QWidget()
        self.body.setObjectName("designerPropertiesBody")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(14, 8, 14, 12)
        body_layout.setSpacing(4)

        self.empty_state = QWidget()
        self.empty_state.setObjectName("designerPropertiesEmpty")
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setSpacing(4)
        self.empty_title = QLabel("No element selected")
        self.empty_title.setObjectName("designerEmptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_hint = QLabel(
            "Select a view in the preview to edit its properties."
        )
        self.empty_hint.setObjectName("designerEmptyHint")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        empty_layout.addWidget(self.empty_hint)

        body_layout.addStretch(1)
        body_layout.addWidget(self.empty_state)
        body_layout.addStretch(1)
        layout.addWidget(self.body, 1)

    # State

    def empty_message(self) -> str:
        """Return the text the empty state currently shows."""
        return self.empty_title.text()

    def is_empty(self) -> bool:
        """True while no element is selected (always, in this stage)."""
        return not self.empty_state.isHidden()
