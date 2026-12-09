"""The designer's left sidebar: the palette of Android views and the hierarchy.

The rows are painted by a dedicated delegate so they match the project
explorer's flat rows - full-width hover, a single accent marker and one elided
label - instead of Qt's rounded item highlight.

Clicking a row asks for one more of that view; dragging one carries the component
to wherever it is dropped, which is how a view is placed precisely instead of at
the end of the root layout. Below the palette sits the compact hierarchy view, so
the sidebar answers both "what can I add" and "what is inside what" without
taking room from the preview.
"""

from PySide6.QtCore import QMimeData, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ui.designer.components import (
    COMPONENTS,
    GLYPH_BUTTON,
    GLYPH_FRAME,
    GLYPH_IMAGE,
    GLYPH_INPUT,
    GLYPH_LINEAR,
    GLYPH_SCROLL,
    GLYPH_TEXT,
)
from ui.designer.dnd import component_mime
from ui.designer.hierarchy import HierarchyView
from ui.designer.palette import designer_colors
from ui.theme import DARK_THEME, current_theme, set_widget_stylesheet

GLYPH_ROLE = Qt.ItemDataRole.UserRole
COMPONENT_ID_ROLE = Qt.ItemDataRole.UserRole + 1

ROW_HEIGHT = 26
GLYPH_SIZE = 16
LEFT_PADDING = 12
GLYPH_GAP = 9
RIGHT_PADDING = 10
ACCENT_WIDTH = 2


class ComponentDelegate(QStyledItemDelegate):
    """Paints palette rows as a flat list of views."""

    def __init__(self, view, parent=None):
        super().__init__(parent if parent is not None else view)
        self._view = view
        self._dark = current_theme() == DARK_THEME

    def set_dark(self, dark: bool) -> None:
        self._dark = dark

    def sizeHint(self, option, index=None) -> QSize:  # noqa: N802
        return QSize(0, ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:
        colors = designer_colors(self._dark)
        rect = option.rect
        row = QRect(0, rect.y(), self._view.viewport().width(), rect.height())
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        painter.save()
        painter.setClipRect(rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if selected:
            painter.fillRect(row, QColor(colors["selection_bg"]))
        elif hovered:
            painter.fillRect(row, QColor(colors["hover_bg"]))

        glyph = str(index.data(GLYPH_ROLE) or GLYPH_TEXT)
        glyph_rect = QRect(
            row.left() + LEFT_PADDING,
            row.top() + (row.height() - GLYPH_SIZE) // 2,
            GLYPH_SIZE,
            GLYPH_SIZE,
        )
        _paint_glyph(
            painter,
            glyph_rect,
            glyph,
            QColor(colors["accent"] if selected else colors["component_glyph"]),
        )

        left = glyph_rect.right() + GLYPH_GAP + 1
        available = max(0, row.right() - left - RIGHT_PADDING)
        painter.setPen(
            QColor(colors["text"] if selected else colors["text_muted"])
        )
        painter.setFont(option.font)
        painter.drawText(
            QRect(left, row.top(), available, row.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            painter.fontMetrics().elidedText(
                str(index.data(Qt.ItemDataRole.DisplayRole) or ""),
                Qt.TextElideMode.ElideRight,
                available,
            ),
        )

        if selected:
            painter.fillRect(
                QRect(row.left(), row.top(), ACCENT_WIDTH, row.height()),
                QColor(colors["accent"]),
            )
        painter.restore()


def _paint_glyph(
    painter: QPainter,
    rect: QRect,
    glyph: str,
    color: QColor,
) -> None:
    """Draw the 16x16 outline icon for one component kind."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color, 1.1)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    area = QRectF(rect).adjusted(1.5, 1.5, -1.5, -1.5)
    if glyph in (GLYPH_TEXT, GLYPH_INPUT):
        font = QFont("Segoe UI")
        font.setPixelSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            QRectF(area.left(), area.top() - 0.5, area.width(), area.height()),
            Qt.AlignmentFlag.AlignCenter,
            "T",
        )
        if glyph == GLYPH_INPUT:
            painter.drawLine(
                QPointF(area.left() + 1.0, area.bottom()),
                QPointF(area.right() - 1.0, area.bottom()),
            )
    elif glyph == GLYPH_BUTTON:
        painter.drawRoundedRect(area, 3.5, 3.5)
    elif glyph == GLYPH_IMAGE:
        painter.drawRoundedRect(area, 1.5, 1.5)
        painter.drawLine(
            QPointF(area.left() + 1.5, area.bottom() - 1.5),
            QPointF(area.left() + 5.5, area.top() + 5.0),
        )
        painter.drawLine(
            QPointF(area.left() + 5.5, area.top() + 5.0),
            QPointF(area.right() - 1.5, area.bottom() - 1.5),
        )
    elif glyph == GLYPH_LINEAR:
        painter.drawRoundedRect(area, 1.5, 1.5)
        for offset in (1 / 3, 2 / 3):
            x = area.left() + area.width() * offset
            painter.drawLine(
                QPointF(x, area.top()), QPointF(x, area.bottom())
            )
    elif glyph == GLYPH_FRAME:
        painter.drawRoundedRect(area, 1.5, 1.5)
        painter.drawRoundedRect(
            area.adjusted(3.0, 3.0, -3.0, -3.0), 1.0, 1.0
        )
    elif glyph == GLYPH_SCROLL:
        painter.drawRoundedRect(area, 1.5, 1.5)
        x = area.right() - 3.0
        painter.drawLine(
            QPointF(x, area.top() + 3.0), QPointF(x, area.bottom() - 3.0)
        )
    else:
        painter.drawRoundedRect(area, 1.5, 1.5)
    painter.restore()


class ComponentList(QListWidget):
    """The palette's rows, which can also be dragged onto the preview.

    Qt needs a QListWidget to tell it what to put in a drag; overriding
    :meth:`mimeData` is all it takes, and the drop side does not have to know the
    palette exists.
    """

    def mimeTypes(self) -> list[str]:  # noqa: N802
        return ["text/plain", *super().mimeTypes()]

    def mimeData(self, items) -> QMimeData:  # noqa: N802
        """The drag for the rows being dragged; only the first one matters."""
        mime = QMimeData()
        for item in items:
            component_id = item.data(COMPONENT_ID_ROLE)
            if component_id:
                mime = component_mime(str(component_id))
                break
        return mime


class ComponentPalette(QWidget):
    """Left sidebar listing the Android views that can be placed on a layout."""

    component_activated = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerPalette")
        set_widget_stylesheet(self, """
            QWidget#designerPalette {
                background-color: #F8F8F8;
                border-right: 1px solid #E5E5E5;
            }
            QWidget#designerPaletteHeader {
                background-color: transparent;
            }
            QLabel#designerHeading {
                color: #8C8C8C;
                font-size: 10px;
                font-weight: 600;
            }
            QListWidget#designerComponentList {
                background-color: transparent;
                border: none;
                outline: none;
            }
            QSplitter#designerSidebarSplitter::handle {
                background-color: #E5E5E5;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("designerPaletteHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 10, 12, 6)
        header_layout.setSpacing(6)
        heading = QLabel("COMPONENTS")
        heading.setObjectName("designerHeading")
        header_layout.addWidget(heading, 1)
        layout.addWidget(header)

        self.list = ComponentList()
        self.list.setObjectName("designerComponentList")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setMouseTracking(True)
        self.list.setDragEnabled(True)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.list.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.list.setMinimumHeight(90)
        self._delegate = ComponentDelegate(self.list)
        self.list.setItemDelegate(self._delegate)
        self._populate()
        self.list.itemClicked.connect(self._on_item_clicked)

        # The hierarchy shares the sidebar with the palette: a splitter keeps the
        # proportions adjustable without adding a fourth column to the designer.
        self.hierarchy = HierarchyView()
        self.hierarchy.setMinimumHeight(70)
        self.sidebar = QSplitter(Qt.Orientation.Vertical)
        self.sidebar.setObjectName("designerSidebarSplitter")
        self.sidebar.setChildrenCollapsible(False)
        self.sidebar.setHandleWidth(1)
        self.sidebar.addWidget(self.list)
        self.sidebar.addWidget(self.hierarchy)
        self.sidebar.setStretchFactor(0, 3)
        self.sidebar.setStretchFactor(1, 2)
        self.sidebar.setSizes([300, 220])
        layout.addWidget(self.sidebar, 1)

    def _populate(self) -> None:
        for spec in COMPONENTS:
            item = QListWidgetItem(spec.label)
            item.setData(GLYPH_ROLE, spec.glyph)
            item.setData(COMPONENT_ID_ROLE, spec.id)
            item.setData(Qt.ItemDataRole.ToolTipRole, spec.summary)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.list.addItem(item)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        component_id = item.data(COMPONENT_ID_ROLE)
        if component_id:
            self.component_activated.emit(str(component_id))

    # Content and state

    def component_names(self) -> list[str]:
        """Return the labels shown in the list, in palette order."""
        return [self.list.item(row).text() for row in range(self.list.count())]

    def component_id(self, row: int) -> str | None:
        """Return the Android class name stored on ``row``."""
        item = self.list.item(row)
        if item is None:
            return None
        return item.data(COMPONENT_ID_ROLE)

    def selected_component(self) -> str | None:
        item = self.list.currentItem()
        if item is None:
            return None
        return item.data(COMPONENT_ID_ROLE)

    def refresh_theme(self, dark: bool) -> None:
        self._delegate.set_dark(dark)
        self.list.viewport().update()
        self.hierarchy.refresh_theme(dark)

