"""Small, focused widgets that describe a project's build and run state.

Each panel owns exactly one concern so the windows can be re-arranged (a
floating console today, a docked sidebar tomorrow) without touching the rest of
the application.
"""

from ui.panels.build_checklist import BuildChecklistPanel
from ui.panels.execution_status import ExecutionStatusPanel
from ui.panels.output_console import OutputConsolePanel
from ui.panels.run_controls import RunControlsPanel

__all__ = [
    "BuildChecklistPanel",
    "ExecutionStatusPanel",
    "OutputConsolePanel",
    "RunControlsPanel",
]
