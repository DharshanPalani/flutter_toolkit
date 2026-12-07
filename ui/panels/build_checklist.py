"""The step-by-step build checklist shown while a project is starting up."""

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ui.theme import set_widget_stylesheet

_STYLE = """
    QLabel#checklistLabel {
        color: #62645D;
        font-size: 12px;
    }
    QLabel#checklistMarker {
        color: #8A8983;
        font-size: 13px;
        font-weight: 700;
    }
    QProgressBar#checklistActivity {
        background-color: #E5E7EB;
        border: none;
        border-radius: 2px;
        min-height: 4px;
        max-height: 4px;
    }
    QProgressBar#checklistActivity::chunk {
        background-color: #2563EB;
        border-radius: 2px;
    }
"""

_BASE_STEPS = {
    "checking_device": ("device", "Checking for Android emulator"),
    "selecting_emulator": ("selection", "Selecting Android emulator"),
    "starting_emulator": ("emulator", "Starting Android emulator"),
    "waiting_for_device": ("boot", "Waiting for Android emulator to start"),
    "resolving_dependencies": ("dependencies", "Resolving dependencies"),
    "building": ("build", "Building app with Gradle"),
    "installing": ("install", "Installing app on emulator"),
    "launching": ("launch", "Launching app on emulator"),
}

_ANDROID_STEPS = {
    "building": ("build", "Building the APK with Gradle"),
    "reloading": ("reload", "Reloading the app on the emulator"),
    "stopping": ("stop", "Stopping run session"),
}

_FLUTTER_STEPS = {
    "checking_flutter": ("flutter", "Preparing Flutter app"),
    "reloading": ("reload", "Applying hot reload"),
    "restarting": ("restart", "Restarting app"),
    "stopping": ("stop", "Stopping Flutter run session"),
}


def checklist_steps(project_type: str) -> dict[str, tuple[str, str]]:
    """Map run phases to ``(row_key, row_label)`` for ``project_type``."""
    steps = dict(_BASE_STEPS)
    steps.update(_ANDROID_STEPS if project_type == "android" else _FLUTTER_STEPS)
    return steps


class BuildChecklistPanel(QWidget):
    """Accumulates one row per build phase and marks it done or failed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("buildChecklist")
        set_widget_stylesheet(self, _STYLE)

        self._project_type = "flutter"
        self._rows: dict[str, tuple[QLabel, QLabel, QProgressBar]] = {}
        self._current: str | None = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 2, 0, 0)
        self._layout.setSpacing(5)
        self.hide()

    @property
    def project_type(self) -> str:
        return self._project_type

    @property
    def rows(self) -> dict[str, tuple[QLabel, QLabel, QProgressBar]]:
        return dict(self._rows)

    @property
    def row_count(self) -> int:
        return self._layout.count()

    def set_project_type(self, project_type: str) -> None:
        if project_type == self._project_type:
            return
        self._project_type = project_type
        self.reset()

    def reset(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()
        self._current = None
        self.hide()

    def update_for_phase(self, phase: str) -> None:
        steps = checklist_steps(self._project_type)

        if phase == "reloading" and self._project_type == "android":
            # Reloading re-runs build, install and launch from scratch.
            self.reset()
        if phase in ("idle", "checking_device"):
            self.reset()
        if phase == "running":
            self._set_row_state(self._current, "complete")
            self._current = None
            return
        if phase in ("failed", "cancelled", "stopped"):
            state = "failed" if phase == "failed" else "cancelled"
            self._set_row_state(self._current, state)
            self._current = None
            return

        step = steps.get(phase)
        if step is None:
            return
        key, label = step
        if key != self._current:
            self._set_row_state(self._current, "complete")
            self._add_row(key, label)
            self._current = key
        self._set_row_state(key, "active")
        self.show()

    def _add_row(self, key: str, label: str) -> None:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        marker = QLabel("·")
        marker.setObjectName("checklistMarker")
        marker.setFixedWidth(14)
        row_layout.addWidget(marker)

        text = QLabel(label)
        text.setObjectName("checklistLabel")
        row_layout.addWidget(text, 1)

        activity = QProgressBar()
        activity.setObjectName("checklistActivity")
        activity.setRange(0, 0)
        activity.setTextVisible(False)
        activity.setFixedWidth(38)
        activity.hide()
        row_layout.addWidget(activity)

        self._layout.addWidget(row)
        self._rows[key] = (marker, text, activity)

    def _set_row_state(self, key: str | None, state: str) -> None:
        if key is None or key not in self._rows:
            return
        marker, text, activity = self._rows[key]
        activity.setVisible(state == "active")
        if state == "complete":
            marker.setText("✓")
            set_widget_stylesheet(marker, "color: #15803D; font-weight: 700;")
            set_widget_stylesheet(text, "color: #15803D;")
        elif state == "failed":
            marker.setText("!")
            set_widget_stylesheet(marker, "color: #A33A32; font-weight: 700;")
            set_widget_stylesheet(text, "color: #A33A32;")
        elif state == "cancelled":
            marker.setText("–")
            set_widget_stylesheet(marker, "color: #8A8983;")
            set_widget_stylesheet(text, "color: #8A8983;")
        else:
            marker.setText("●")
            set_widget_stylesheet(marker, "color: #2563EB;")
            set_widget_stylesheet(text, "color: #343434;")
