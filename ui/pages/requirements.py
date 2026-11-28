from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame
)
from PySide6.QtCore import Signal

from ui.components.header import create_header, create_footer


class RequirementsPage(QWidget):

    back_clicked = Signal()
    check_clicked = Signal()

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        layout.addLayout(create_header())

        layout.addSpacing(8)

        step = QLabel("STEP 2 OF 3")
        step.setStyleSheet("""
            color: #2563EB;
            font-size: 10px;
            font-weight: bold;
            letter-spacing: 1px;
        """)

        title = QLabel("Checking your system.")
        title.setStyleSheet("""
            font-size: 23px;
            font-weight: bold;
            color: #171717;
        """)

        description = QLabel(
            "We'll make sure your computer is ready "
            "before installing the required tools."
        )
        description.setWordWrap(True)
        description.setStyleSheet(
            "color: #737373; font-size: 12px;"
        )

        layout.addWidget(step)
        layout.addWidget(title)
        layout.addWidget(description)

        layout.addSpacing(8)

        # Checklist container
        self.checklist = QVBoxLayout()
        self.checklist.setSpacing(8)

        self.check_items = {}

        checks = [
            "Operating System",
            "System Architecture",
            "Disk Space",
            "Internet Connection",
            "Installation Directory",
            "PowerShell"
        ]

        for name in checks:
            row = QHBoxLayout()

            label = QLabel(name)
            label.setStyleSheet(
                "color: #404040; font-size: 12px;"
            )

            status = QLabel("Waiting")
            status.setStyleSheet(
                "color: #A3A3A3; font-size: 11px;"
            )
            status.setAlignment(Qt.AlignmentFlag.AlignRight)

            row.addWidget(label)
            row.addStretch()
            row.addWidget(status)

            self.checklist.addLayout(row)
            self.check_items[name] = status

        layout.addLayout(self.checklist)
        layout.addStretch()

        # Navigation
        bottom = QHBoxLayout()

        back = QPushButton("Back")
        back.setObjectName("secondaryButton")
        back.setFixedSize(80, 40)
        back.clicked.connect(self.back_clicked.emit)

        self.check_button = QPushButton("Run Checks")
        self.check_button.setFixedSize(120, 40)
        self.check_button.clicked.connect(
            self.check_clicked.emit
        )

        bottom.addWidget(back)
        bottom.addStretch()
        bottom.addWidget(self.check_button)

        layout.addLayout(bottom)
        layout.addSpacing(8)
        layout.addWidget(create_footer())

    def update_results(self, results):
        for item in results:
            name = item["name"]
            passed = item["passed"]

            if name not in self.check_items:
                continue

            status = self.check_items[name]

            if passed:
                status.setText("✓ Passed")
                status.setStyleSheet(
                    "color: #16A34A; font-size: 11px;"
                )
            else:
                status.setText("✕ Failed")
                status.setStyleSheet(
                    "color: #DC2626; font-size: 11px;"
                )

    def reset(self):
        for status in self.check_items.values():
            status.setText("Waiting")
            status.setStyleSheet("color: #A3A3A3; font-size: 11px;")
        self.check_button.setText("Run Checks")
        self.check_button.setEnabled(True)
