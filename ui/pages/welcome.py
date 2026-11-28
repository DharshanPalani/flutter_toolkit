
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton
)
from PySide6.QtCore import Signal

from ui.components.header import create_header, create_footer


class WelcomePage(QWidget):

    install_clicked = Signal()

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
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

        install_button = QPushButton("Install Flutter")
        install_button.setFixedHeight(44)

        install_button.clicked.connect(
            self.install_clicked.emit
        )

        layout.addWidget(install_button)
        layout.addSpacing(8)
        layout.addWidget(create_footer())
