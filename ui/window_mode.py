"""Sizing rules for the two shells of the app: the setup wizard and the editor.

The wizard pages are designed around a compact 900x560 window, while a code
editor needs room to breathe.  Keeping the numbers in one module means a future
redesign only has to touch this file instead of every page.
"""

from PySide6.QtCore import QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

WIZARD_MODE = "wizard"
EDITOR_MODE = "editor"

WIZARD_SIZE = QSize(900, 560)
EDITOR_MINIMUM_SIZE = QSize(1024, 640)
EDITOR_PREFERRED_SIZE = QSize(1440, 900)

# The editor window deliberately leaves a small margin around the screen edges
# so the native window frame and the task bar stay reachable.
_SCREEN_COVERAGE = 0.92


def minimum_size_for(mode: str) -> QSize:
    """Return the smallest useful window size for ``mode``."""
    return EDITOR_MINIMUM_SIZE if mode == EDITOR_MODE else WIZARD_SIZE


def available_size_for(window: QWidget) -> QSize:
    """Return the part of the current screen the window may occupy."""
    screen = window.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return EDITOR_PREFERRED_SIZE
    geometry = screen.availableGeometry()
    return QSize(
        int(geometry.width() * _SCREEN_COVERAGE),
        int(geometry.height() * _SCREEN_COVERAGE),
    )


def preferred_size_for(mode: str, available: QSize | None = None) -> QSize:
    """Return the size ``mode`` would like to be, clamped to ``available``."""
    if mode != EDITOR_MODE:
        return WIZARD_SIZE
    limit = available or EDITOR_PREFERRED_SIZE
    return QSize(
        max(
            EDITOR_MINIMUM_SIZE.width(),
            min(EDITOR_PREFERRED_SIZE.width(), limit.width()),
        ),
        max(
            EDITOR_MINIMUM_SIZE.height(),
            min(EDITOR_PREFERRED_SIZE.height(), limit.height()),
        ),
    )


def apply_window_mode(window: QWidget, mode: str) -> None:
    """Fit ``window`` to ``mode``: grow it when needed, never shrink it."""
    window.setMinimumSize(minimum_size_for(mode))
    if window.isMaximized() or window.isFullScreen():
        return
    target = preferred_size_for(mode, available_size_for(window))
    current = window.size()
    width = max(current.width(), target.width())
    height = max(current.height(), target.height())
    if (width, height) != (current.width(), current.height()):
        window.resize(width, height)
        _keep_on_screen(window, QSize(width, height))


def _keep_on_screen(window: QWidget, size: QSize) -> None:
    """Nudge ``window`` so a grown window does not hang off the screen."""
    screen = window.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return
    area = screen.availableGeometry()
    geometry = window.geometry()
    x = min(
        max(geometry.x(), area.x()),
        max(area.x(), area.right() - size.width() + 1),
    )
    y = min(
        max(geometry.y(), area.y()),
        max(area.y(), area.bottom() - size.height() + 1),
    )
    if (x, y) != (geometry.x(), geometry.y()):
        window.move(x, y)
