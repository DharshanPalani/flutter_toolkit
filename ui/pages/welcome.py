
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton
)
from PySide6.QtCore import Qt, Signal

from ui.components.header import create_header, create_footer


class WelcomePage(QWidget):

    install_clicked = Signal()

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 22)
        layout.setSpacing(14)

        layout.addLayout(create_header())

        title = QLabel("Get started with Flutter.")
        title.setStyleSheet("""
            font-size: 25px;
            font-weight: bold;
            color: #202124;
        """)

        description = QLabel(
            "Set up your Android and Flutter development "
            "environment in a few simple steps."
        )
        description.setWordWrap(True)
        description.setStyleSheet("""
            color: #777777;
            font-size: 13px;
        """)

        layout.addSpacing(18)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addStretch()

        self.install_button = QPushButton("Install Flutter")
        self.install_button.setFixedSize(220, 44)

        self.install_button.clicked.connect(
            self.install_clicked.emit
        )

        self.ready_label = QLabel("Your Flutter development environment is ready.")
        self.ready_label.setWordWrap(True)
        self.ready_label.setStyleSheet(
            "color: #16A34A; font-size: 13px; font-weight: bold;"
        )
        self.ready_label.hide()

        layout.addWidget(
            self.install_button,
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        layout.addWidget(self.ready_label)
        layout.addSpacing(8)
        layout.addWidget(create_footer())

    def set_installation_complete(self, complete):
        self.install_button.setVisible(not complete)
        self.ready_label.setVisible(complete)
