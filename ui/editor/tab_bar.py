"""The editor tab strip.

Qt's stock tab bar draws bordered, rounded tabs with a permanent close button,
which is the single most "generated looking" part of an editor. This bar paints
its own tabs instead: one flat row of compact tabs, no per-tab borders, a
minimal close glyph that only appears on hover or on the active tab, and a small
dot for unsaved changes.
"""

from PySide6.QtCore import QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QTabBar

from ui.editor.palette import editor_colors
from ui.theme import DARK_THEME, current_theme

TAB_HEIGHT = 30
MIN_TAB_WIDTH = 96
MAX_TAB_WIDTH = 220
LEFT_PADDING = 10
RIGHT_PADDING = 8
GLYPH_SIZE = 18
HOVER_SLOP = 2


class EditorTabBar(QTabBar):
    """A quietly styled tab bar with hover-driven close buttons."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("editorTabBar")
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setMovable(True)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        font = self.font()
        font.setPixelSize(12)
        self.setFont(font)

        self._dark = current_theme() == DARK_THEME
        self._hover_index = -1
        self._hover_close = False

    # Theme and state

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def set_dirty(self, index: int, dirty: bool) -> None:
        """Remember whether the tab shows unsaved changes (draws a dot)."""
        if index < 0:
            return
        self.setTabData(index, bool(dirty))
        self.update()

    def is_dirty(self, index: int) -> bool:
        if index < 0:
            return False
        return bool(self.tabData(index))

    # Geometry

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), TAB_HEIGHT)

    def tabSizeHint(self, index: int) -> QSize:
        metrics = QFontMetrics(self.font())
        width = metrics.horizontalAdvance(self.tabText(index))
        width += LEFT_PADDING + GLYPH_SIZE + RIGHT_PADDING
        return QSize(max(MIN_TAB_WIDTH, min(MAX_TAB_WIDTH, width)), TAB_HEIGHT)

    def _glyph_rect(self, tab_rect: QRect) -> QRect:
        return QRect(
            tab_rect.right() - RIGHT_PADDING - GLYPH_SIZE + 1,
            tab_rect.top() + (tab_rect.height() - GLYPH_SIZE) // 2,
            GLYPH_SIZE,
            GLYPH_SIZE,
        )

    def _over_glyph(self, index: int, position) -> bool:
        if index < 0:
            return False
        return self._glyph_rect(self.tabRect(index)).adjusted(
            -HOVER_SLOP, -HOVER_SLOP, HOVER_SLOP, HOVER_SLOP
        ).contains(position)

    # Painting

    def paintEvent(self, _event) -> None:
        colors = editor_colors(self._dark)
        painter = QPainter(self)
        bar = self.rect()
        painter.fillRect(bar, QColor(colors["sidebar_bg"]))
        metrics = QFontMetrics(self.font())

        for index in range(self.count()):
            if not self.isTabVisible(index):
                continue
            rect = self.tabRect(index)
            if rect.isNull():
                continue
            active = index == self.currentIndex()
            hovered = index == self._hover_index
            if active:
                background = colors["editor_bg"]
            elif hovered:
                background = colors["hover_bg"]
            else:
                background = colors["sidebar_bg"]
            painter.fillRect(rect, QColor(background))

            text_left = rect.left() + LEFT_PADDING
            glyph_rect = self._glyph_rect(rect)
            text_width = max(0, glyph_rect.left() - LEFT_PADDING - text_left)
            label = metrics.elidedText(
                self.tabText(index),
                Qt.TextElideMode.ElideMiddle,
                text_width,
            )
            painter.setPen(
                QColor(colors["text"] if active else colors["text_muted"])
            )
            painter.drawText(
                QRect(text_left, rect.top(), text_width, rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )

            if hovered and self._hover_close:
                self._paint_close(painter, glyph_rect, QColor(colors["text"]))
            elif self.is_dirty(index):
                self._paint_dot(painter, glyph_rect, QColor(colors["accent"]))
            elif active:
                self._paint_close(
                    painter, glyph_rect, QColor(colors["text_muted"])
                )

            if not active:
                painter.fillRect(
                    QRect(
                        rect.right(),
                        rect.top() + 8,
                        1,
                        max(0, rect.height() - 9),
                    ),
                    QColor(colors["border"]),
                )

        painter.fillRect(
            QRect(0, bar.height() - 1, bar.width(), 1),
            QColor(colors["border"]),
        )
        active_rect = self.tabRect(self.currentIndex())
        if not active_rect.isNull():
            painter.fillRect(
                QRect(active_rect.left(), bar.height() - 1, active_rect.width(), 1),
                QColor(colors["editor_bg"]),
            )
        painter.end()

    @staticmethod
    def _paint_close(painter: QPainter, rect: QRect, color: QColor) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color, 1.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        center = QPointF(rect.center())
        offset = 3.0
        painter.drawLine(
            QPointF(center.x() - offset, center.y() - offset),
            QPointF(center.x() + offset, center.y() + offset),
        )
        painter.drawLine(
            QPointF(center.x() + offset, center.y() - offset),
            QPointF(center.x() - offset, center.y() + offset),
        )
        painter.restore()

    @staticmethod
    def _paint_dot(painter: QPainter, rect: QRect, color: QColor) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(rect.center()), 2.5, 2.5)
        painter.restore()

    # Interaction

    def mouseMoveEvent(self, event) -> None:
        position = event.position().toPoint()
        index = self.tabAt(position)
        over_close = self._over_glyph(index, position)
        if (index, over_close) != (self._hover_index, self._hover_close):
            self._hover_index = index
            self._hover_close = over_close
            self.update()
        if over_close:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hover_index != -1:
            self._hover_index = -1
            self._hover_close = False
            self.update()
        self.unsetCursor()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        position = event.position().toPoint()
        index = self.tabAt(position)
        if index >= 0 and event.button() == Qt.MouseButton.MiddleButton:
            self.tabCloseRequested.emit(index)
            event.accept()
            return
        if (
            index >= 0
            and event.button() == Qt.MouseButton.LeftButton
            and self._over_glyph(index, position)
        ):
            self.tabCloseRequested.emit(index)
            event.accept()
            return
        super().mousePressEvent(event)

