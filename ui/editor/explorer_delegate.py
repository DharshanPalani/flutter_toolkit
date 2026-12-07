"""Row painting for the project explorer.

``QTreeWidget``'s stock delegate draws a rounded highlight that hugs the text,
which reads nothing like a desktop file tree. This delegate paints one flat row
per entry instead: full-width hover and selection, a two pixel accent marker, a
chevron for directories, the file icon and a single elided label.

The item data roles live here as well so the tree and the painter always agree
on where a role stores its path.
"""

from PySide6.QtCore import QModelIndex, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from ui.editor.palette import editor_colors

PATH_ROLE = Qt.ItemDataRole.UserRole
IS_DIR_ROLE = Qt.ItemDataRole.UserRole + 1
LOADED_ROLE = Qt.ItemDataRole.UserRole + 2
PLACEHOLDER_ROLE = Qt.ItemDataRole.UserRole + 3

ROW_HEIGHT = 23
INDENT = 12
CHEVRON_WIDTH = 14
ICON_WIDTH = 16
ICON_GAP = 6
LEFT_PADDING = 6
RIGHT_PADDING = 8
ACCENT_WIDTH = 2


class ExplorerItemDelegate(QStyledItemDelegate):
    """Paints explorer rows the way a desktop file tree does."""

    def __init__(self, view, parent=None):
        super().__init__(parent if parent is not None else view)
        self._view = view
        self._dark = False

    def set_dark(self, dark: bool) -> None:
        """Switch palettes; the view is repainted by the caller."""
        self._dark = dark

    def sizeHint(self, option, index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(0, ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        colors = editor_colors(self._dark)
        rect = option.rect
        width = self._view.viewport().width()
        row = QRect(0, rect.y(), width, rect.height())
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        painter.save()
        painter.setClipRect(rect)
        if selected:
            painter.fillRect(row, QColor(colors["selection_bg"]))
        elif hovered:
            painter.fillRect(row, QColor(colors["hover_bg"]))

        is_dir = bool(index.data(IS_DIR_ROLE))
        placeholder = bool(index.data(PLACEHOLDER_ROLE))

        left = LEFT_PADDING + self._depth(index) * INDENT
        if is_dir and not placeholder:
            self._paint_chevron(
                painter,
                QRect(left, rect.y(), CHEVRON_WIDTH, rect.height()),
                self._view.isExpanded(index),
                QColor(colors["text_muted"]),
            )
        left += CHEVRON_WIDTH

        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon):
            icon.paint(
                painter,
                QRect(
                    left,
                    rect.y() + (rect.height() - ICON_WIDTH) // 2,
                    ICON_WIDTH,
                    ICON_WIDTH,
                ),
            )
        left += ICON_WIDTH + ICON_GAP

        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        available = max(0, width - left - RIGHT_PADDING)
        painter.setPen(
            QColor(colors["text_dim"] if placeholder else colors["text"])
        )
        painter.setFont(option.font)
        elided = painter.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, available
        )
        painter.drawText(
            QRect(left, rect.y(), available, rect.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided,
        )

        if selected:
            painter.fillRect(
                QRect(0, rect.y(), ACCENT_WIDTH, rect.height()),
                QColor(colors["accent"]),
            )
        painter.restore()

    @staticmethod
    def _depth(index: QModelIndex) -> int:
        depth = 0
        parent = index.parent()
        while parent.isValid():
            depth += 1
            parent = parent.parent()
        return depth

    @staticmethod
    def _paint_chevron(
        painter: QPainter,
        rect: QRect,
        expanded: bool,
        color: QColor,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color, 1.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        center = rect.center()
        half = 2.5
        if expanded:
            path = QPainterPath(QPointF(center.x() - half, center.y() - 1.5))
            path.lineTo(center.x(), center.y() + 1.5)
            path.lineTo(center.x() + half, center.y() - 1.5)
        else:
            path = QPainterPath(QPointF(center.x() - 1.5, center.y() - half))
            path.lineTo(center.x() + 1.5, center.y())
            path.lineTo(center.x() - 1.5, center.y() + half)
        painter.drawPath(path)
        painter.restore()
