"""The live run phase banner: message, colour and elapsed time."""

from PySide6.QtCore import QElapsedTimer, QTimer, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ui.theme import set_widget_stylesheet

_STYLE = """
    QLabel#runStatus {
        color: #62645D;
        font-size: 13px;
    }
    QLabel#runElapsed {
        color: #8A8983;
        font-size: 11px;
    }
"""

# Phases that describe work in progress; the elapsed clock runs while any of
# them is active.
ACTIVE_PHASES = frozenset(
    {
        "checking_device",
        "selecting_emulator",
        "starting_emulator",
        "waiting_for_device",
        "checking_flutter",
        "resolving_dependencies",
        "building",
        "installing",
        "launching",
        "reloading",
        "restarting",
        "stopping",
    }
)

FINISHED_PHASES = frozenset({"failed", "cancelled", "stopped"})

_PHASE_COLORS = {
    "failed": "#A33A32",
    "running": "#15803D",
    "reloading": "#2563EB",
    "restarting": "#2563EB",
}
_DEFAULT_COLOR = "#62645D"


def phase_color(phase: str) -> str:
    """Return the text colour that communicates ``phase`` at a glance."""
    return _PHASE_COLORS.get(phase, _DEFAULT_COLOR)


class ExecutionStatusPanel(QWidget):
    """A one-line status message plus the elapsed time of the current run."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("executionStatus")
        set_widget_stylesheet(self, _STYLE)

        self._phase = "idle"
        self._execution_active = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)

        self.status_label = QLabel("Ready to run")
        self.status_label.setObjectName("runStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label, 1)

        self.elapsed_label = QLabel("")
        self.elapsed_label.setObjectName("runElapsed")
        layout.addWidget(self.elapsed_label, 0, Qt.AlignmentFlag.AlignRight)

        self._elapsed = QElapsedTimer()
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._refresh_elapsed_label)

    @property
    def phase(self) -> str:
        return self._phase

    @property
    def active(self) -> bool:
        return self._execution_active

    @property
    def elapsed_text(self) -> str:
        return self.elapsed_label.text()

    def set_phase(self, phase: str, message: str) -> None:
        self._phase = phase
        self._track_elapsed(phase)
        set_widget_stylesheet(
            self.status_label, f"color: {phase_color(phase)};"
        )
        self.status_label.setText(message)

    def set_message(self, message: str, success: bool = True) -> None:
        """Show a plain status message without a build phase."""
        self.set_phase("idle" if success else "failed", message)

    def reset(self) -> None:
        self.set_phase("idle", "Ready to run")

    def _track_elapsed(self, phase: str) -> None:
        if phase in ACTIVE_PHASES:
            if not self._execution_active:
                self._elapsed.start()
                self._elapsed_timer.start()
                self._execution_active = True
            self._refresh_elapsed_label()
            return

        if self._execution_active:
            elapsed = self._elapsed.elapsed() // 1000
            self._elapsed_timer.stop()
            self._execution_active = False
            if phase in FINISHED_PHASES:
                self.elapsed_label.setText(
                    f"Finished in {elapsed // 60:02d}:{elapsed % 60:02d}"
                )
            else:
                self.elapsed_label.clear()
        elif phase == "idle":
            self.elapsed_label.clear()

    def _refresh_elapsed_label(self) -> None:
        elapsed = self._elapsed.elapsed() // 1000
        self.elapsed_label.setText(
            f"{elapsed // 60:02d}:{elapsed % 60:02d} elapsed"
        )
