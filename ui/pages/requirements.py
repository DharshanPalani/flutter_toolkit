from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame
)
from PySide6.QtCore import Signal

from ui.components.header import create_header, create_footer
from ui.theme import set_widget_stylesheet


class RequirementsPage(QWidget):

    back_clicked = Signal()
    check_clicked = Signal()

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 22)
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
        self.checklist.setSpacing(7)

        self.check_items = {}

        checks = [
            "Operating System",
            "System Architecture",
            "Disk Space",
            "Internet Connection",
            "Installation Directory",
            "PowerShell",
            "Java JDK",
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

        self.notice_label = QLabel("")
        self.notice_label.setWordWrap(True)
        self.notice_label.setStyleSheet(
            "color: #B45309; font-size: 11px;"
        )
        self.notice_label.setVisible(False)
        layout.addWidget(self.notice_label)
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
            if item.get("message"):
                status.setToolTip(item["message"])

            if passed:
                status.setText("✓ Passed")
                set_widget_stylesheet(
                    status,
                    "color: #16A34A; font-size: 11px;"
                )
            else:
                status.setText("✕ Failed")
                set_widget_stylesheet(
                    status,
                    "color: #DC2626; font-size: 11px;"
                )

    def set_notice(self, message: str = ""):
        self.notice_label.setText(message)
        self.notice_label.setVisible(bool(message))

    def reset(self):
        for status in self.check_items.values():
            status.setText("Waiting")
            status.setToolTip("")
            set_widget_stylesheet(
                status,
                "color: #A3A3A3; font-size: 11px;",
            )
        self.set_notice("")
        self.check_button.setText("Run Checks")
        self.check_button.setEnabled(True)
