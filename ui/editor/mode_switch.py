"""The Design / Code switch shared by the editor toolbar and the designer.

Qt has no segmented control, and a pair of checkable ``QPushButton``s never looks
like one, so the switch is painted: a quiet track with the selected segment
lifted out of it. It is deliberately dumb - it reports the mode the user picked
and accepts a mode to display - so the editor tab stays the single owner of the
mode state.
"""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui.editor.file_types import EditorMode
from ui.editor.palette import editor_colors
from ui.theme import DARK_THEME, current_theme

HEIGHT = 24
TRACK_RADIUS = 4.0
SEGMENT_RADIUS = 3.0
INSET = 2.0
SEGMENT_PADDING = 14
MIN_SEGMENT_WIDTH = 54


class ModeSwitch(QWidget):
    """A compact Design | Code segmented control."""

    mode_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("modeSwitch")
        self._dark = current_theme() == DARK_THEME
        self._modes: tuple[EditorMode, ...] = ()
        self._mode_id = ""
        self._segment_width = MIN_SEGMENT_WIDTH
        self._hover_index = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(HEIGHT)
        font = self.font()
        font.setPixelSize(11)
        self.setFont(font)

    # State

    def set_modes(self, modes) -> None:
        """Adopt the modes a file supports and recompute the segment width."""
        modes = tuple(modes)
        if modes == self._modes:
            return
        self._modes = modes
        self._segment_width = self._measure_segment_width()
        self.setFixedWidth(self._track_size().width())
        self.update()

    def set_mode(self, mode_id: str) -> None:
        """Show ``mode_id`` as selected without announcing a user action."""
        if mode_id == self._mode_id:
            return
        if not any(mode.id == mode_id for mode in self._modes):
            return
        self._mode_id = mode_id
        self.update()

    @property
    def mode_id(self) -> str:
        return self._mode_id

    @property
    def modes(self) -> tuple[EditorMode, ...]:
        return self._modes

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    # Geometry

    def _measure_segment_width(self) -> int:
        metrics = QFontMetrics(self.font())
        widest = max(
            (metrics.horizontalAdvance(mode.label) for mode in self._modes),
            default=0,
        )
        return max(MIN_SEGMENT_WIDTH, widest + 2 * SEGMENT_PADDING)

    def _track_size(self) -> QSize:
        count = max(1, len(self._modes))
        return QSize(int(2 * INSET + count * self._segment_width), HEIGHT)

    def sizeHint(self) -> QSize:
        return self._track_size()

    def _segment_rect(self, index: int) -> QRectF:
        return QRectF(
            INSET + index * self._segment_width,
            INSET,
            self._segment_width,
            self.height() - 2 * INSET,
        )

    def _index_at(self, x: float) -> int:
        if not self._modes:
            return -1
        index = int((x - INSET) // self._segment_width)
        if 0 <= index < len(self._modes):
            return index
        return -1

    # Painting

    def paintEvent(self, _event) -> None:
        colors = editor_colors(self._dark)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        track = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(colors["border"]), 1.0))
        painter.setBrush(QColor(colors["hover_bg"]))
        painter.drawRoundedRect(track, TRACK_RADIUS, TRACK_RADIUS)

        for index, mode in enumerate(self._modes):
            rect = self._segment_rect(index)
            selected = mode.id == self._mode_id
            hovered = index == self._hover_index
            if selected:
                painter.setPen(QPen(QColor(colors["border"]), 1.0))
                painter.setBrush(QColor(colors["editor_bg"]))
                painter.drawRoundedRect(rect, SEGMENT_RADIUS, SEGMENT_RADIUS)
            font = QFont(self.font())
            font.setWeight(
                QFont.Weight.DemiBold if selected else QFont.Weight.Normal
            )
            painter.setFont(font)
            if selected:
                color = colors["text"]
            elif hovered:
                color = colors["text_muted"]
            else:
                color = colors["text_dim"]
            painter.setPen(QColor(color))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, mode.label)
        painter.end()

    # Interaction

    def mouseMoveEvent(self, event) -> None:
        index = self._index_at(event.position().x())
        if index != self._hover_index:
            self._hover_index = index
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hover_index != -1:
            self._hover_index = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activate_index(self._index_at(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def activate_index(self, index: int) -> bool:
        """Select the segment at ``index``; ``False`` when nothing changed."""
        if not 0 <= index < len(self._modes):
            return False
        mode_id = self._modes[index].id
        if mode_id == self._mode_id:
            return False
        self._mode_id = mode_id
        self.update()
        self.mode_changed.emit(mode_id)
        return True
