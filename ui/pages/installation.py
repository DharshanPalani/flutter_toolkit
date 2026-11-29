
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QProgressBar, QScrollArea, QFrame
)

from ui.components.header import create_header, create_footer
from ui.theme import set_widget_stylesheet


class InstallationPage(QWidget):

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 22)
        layout.setSpacing(12)

        layout.addLayout(create_header())
        layout.addSpacing(12)

        title = QLabel("Setting things up.")
        title.setStyleSheet("""
            font-size: 24px;
            font-weight: bold;
            color: #171717;
        """)

        description = QLabel(
            "Your system is ready. Install the Flutter and Android "
            "development environment below."
        )
        description.setWordWrap(True)
        description.setStyleSheet(
            "color: #737373; font-size: 12px;"
        )

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(14)

        stage_row = QHBoxLayout()
        self.stage_label = QLabel("Waiting to begin...")
        self.stage_label.setStyleSheet(
            "font-size: 13px; font-weight: bold; color: #171717;"
        )

        self.percent_label = QLabel("0%")
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.percent_label.setStyleSheet(
            "font-size: 12px; font-weight: bold; color: #2563EB;"
        )

        stage_row.addWidget(self.stage_label, 1)
        stage_row.addWidget(self.percent_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)

        self.operation_label = QLabel("")
        self.operation_label.setWordWrap(True)
        self.operation_label.setStyleSheet(
            "font-size: 12px; color: #525252;"
        )

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "font-size: 12px; color: #737373;"
        )

        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 2, 4, 2)
        self.results_layout.setSpacing(4)
        self.results_container.setVisible(False)

        self.results_scroll = QScrollArea()
        self.results_scroll.setWidgetResizable(True)
        self.results_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.results_scroll.setMaximumHeight(115)
        self.results_scroll.setWidget(self.results_container)
        self.results_scroll.setVisible(False)

        self.start_button = QPushButton("Start Installation")
        self.start_button.setFixedHeight(38)
        self.start_button.setStyleSheet("""
            QPushButton {
                background-color: #2563EB;
                color: white;
                border: none;
                border-radius: 6px;
                font-weight: bold;
            }
            QPushButton:disabled {
                background-color: #93B4F5;
            }
        """)

        layout.addLayout(stage_row)
        layout.addWidget(self.progress)
        layout.addWidget(self.operation_label)
        layout.addWidget(self.results_scroll)
        layout.addWidget(self.status_label)
        layout.addWidget(self.start_button)

        layout.addStretch()
        layout.addWidget(create_footer())

    def update_progress(self, stage, percentage, operation=""):
        self.stage_label.setText(stage)
        self.progress.setValue(percentage)
        self.percent_label.setText(f"{percentage}%")
        if operation:
            self.operation_label.setText(operation)

    def set_status(self, message, success=True):
        color = "#16A34A" if success else "#DC2626"
        set_widget_stylesheet(
            self.status_label,
            f"font-size: 12px; color: {color};"
        )
        self.status_label.setText(message)

    def clear_verification_results(self):
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            elif item.layout():
                sub = item.layout()
                while sub.count():
                    child = sub.takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
        self.results_container.setVisible(False)
        self.results_scroll.setVisible(False)

    def show_verification_results(self, results):
        self.clear_verification_results()
        if not results:
            return

        for item in results:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)

            name_label = QLabel(item["name"])
            set_widget_stylesheet(
                name_label,
                "color: #404040; font-size: 11px;",
            )

            if item.get("optional"):
                badge_text = "— Optional"
                badge_color = "#737373"
            elif item["passed"]:
                badge_text = "✓ Passed"
                badge_color = "#16A34A"
            else:
                badge_text = "✕ Failed"
                badge_color = "#DC2626"

            status_badge = QLabel(badge_text)
            status_badge.setAlignment(Qt.AlignmentFlag.AlignRight)
            set_widget_stylesheet(
                status_badge,
                f"color: {badge_color}; font-size: 11px;",
            )
            if item.get("message"):
                status_badge.setToolTip(item["message"])

            row.addWidget(name_label)
            row.addStretch()
            row.addWidget(status_badge)
            self.results_layout.addLayout(row)

        self.results_scroll.setVisible(True)
        self.results_container.setVisible(True)
