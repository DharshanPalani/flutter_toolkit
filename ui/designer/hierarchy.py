"""The designer's hierarchy view: every view and where it sits.

The palette answers "what can I add", the properties panel answers "what does the
selected view look like", and this small tree answers the third question a visual
editor has to answer: "what is inside what". It is a thin view over
:class:`~ui.designer.element.LayoutTree` - it builds one row per element, keeps
the expansion the developer chose across refreshes, and reports the two things a
tree can say: this row was selected, and this row was dragged onto that one.

It never edits the tree. A row dragged onto another row emits ``move_requested``
with the source, the target container and the index, and the designer decides
whether the move is legal and what it does to the layout XML.

The view is deliberately compact - two tight columns, no header, no buttons - so
it can share the left sidebar with the palette without crowding the preview.
"""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.palette import designer_colors
from ui.theme import DARK_THEME, current_theme, set_widget_stylesheet

ELEMENT_ROLE = Qt.ItemDataRole.UserRole

ROW_HEIGHT = 20
INDENT = 12

_STYLE = """
    QWidget#designerHierarchy,
    QWidget#designerHierarchyHeader {
        background-color: transparent;
    }
    QLabel#designerHeading {
        color: #8C8C8C;
        font-size: 10px;
        font-weight: 600;
    }
    QTreeWidget#designerHierarchyTree {
        background-color: transparent;
        border: none;
        outline: none;
        font-size: 11px;
    }
    QTreeWidget#designerHierarchyTree::item {
        min-height: 18px;
        color: #616161;
    }
    QTreeWidget#designerHierarchyTree::item:selected {
        background-color: #E4EAF3;
        color: #242424;
    }
    QTreeWidget#designerHierarchyTree::item:hover {
        background-color: #ECECEC;
    }
"""


class HierarchyTree(QTreeWidget):
    """The tree itself: it turns a drop into a request instead of a move."""

    move_requested = Signal(str, str, int)

    def dropEvent(self, event) -> None:
        """Report where a dragged row landed; the designer performs the move.

        Qt would happily re-parent the row itself, which would change the view
        without changing the layout. Refusing that and asking the designer is
        what keeps the tree and the element tree the same thing.
        """
        element_id = self.dragged_element_id()
        target = self.drop_target(event.position().toPoint())
        if element_id is None or target is None:
            event.ignore()
            return
        parent_id, index = target
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.move_requested.emit(element_id, parent_id, index)

    def dragged_element_id(self) -> str | None:
        """The identifier of the row being dragged, if there is one."""
        item = self.currentItem()
        if item is None:
            return None
        return _element_id(item)

    def drop_target(self, position, where=None) -> tuple[str, int] | None:
        """The container and index a drop at ``position`` asks for."""
        if where is None:
            where = self.dropIndicatorPosition()
        return self.target_for(self.itemAt(position), where)

    def target_for(self, item, where) -> tuple[str, int] | None:
        """The container and index a drop on ``item`` asks for.

        ``where`` is the drop indicator Qt would show - into the row, above it,
        below it or onto the empty area under the last row. It is a parameter so
        the rule can be exercised without a real drag in progress.
        """
        if item is None:
            root = self.topLevelItem(0)
            if (
                root is None
                or where != QAbstractItemView.DropIndicatorPosition.OnViewport
            ):
                return None
            return _element_id(root), root.childCount()
        element_id = _element_id(item)
        parent = item.parent()
        if where == QAbstractItemView.DropIndicatorPosition.OnItem:
            return element_id, item.childCount()
        if parent is None:
            # Dropping next to the root layout is a request to reorder the root,
            # which the designer answers with "the root cannot be moved".
            return element_id, 0
        index = parent.indexOfChild(item)
        if where == QAbstractItemView.DropIndicatorPosition.BelowItem:
            index += 1
        return _element_id(parent), index


def _element_id(item: QTreeWidgetItem) -> str:
    """The element an item stands for."""
    return str(item.data(0, ELEMENT_ROLE))


class HierarchyView(QWidget):
    """A compact tree of the layout, used to select and to move views."""

    element_selected = Signal(str)
    move_requested = Signal(str, str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerHierarchy")
        set_widget_stylesheet(self, _STYLE)
        self._dark = current_theme() == DARK_THEME
        self._tree: LayoutTree | None = None
        self._items: dict[str, QTreeWidgetItem] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("designerHierarchyHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 8, 12, 4)
        header_layout.setSpacing(6)
        heading = QLabel("HIERARCHY")
        heading.setObjectName("designerHeading")
        header_layout.addWidget(heading, 1)
        layout.addWidget(header)

        self.tree = HierarchyTree()
        self.tree.setObjectName("designerHierarchyTree")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(INDENT)
        self.tree.setUniformRowHeights(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setDragEnabled(True)
        self.tree.setAcceptDrops(True)
        self.tree.setDropIndicatorShown(True)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tree.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.tree.move_requested.connect(self.move_requested.emit)
        layout.addWidget(self.tree, 1)

    # Content

    def set_tree(self, tree: LayoutTree | None) -> None:
        """Show the views of ``tree``."""
        self._tree = tree
        self.refresh()

    def refresh(self, select: object = None) -> None:
        """Rebuild the rows, keeping what was collapsed and what was selected.

        ``select`` is the row that will be selected when the refresh is over - the
        designer knows it before the tree widget does, because the selection
        lives in :class:`~ui.designer.layout_designer.LayoutDesigner`. ``None``
        means "the row that is selected now".
        """
        collapsed = self.collapsed_ids()
        selected = self.selected_element() if select is None else select
        with QSignalBlocker(self.tree):
            self.tree.clear()
            self._items = {}
            if self._tree is not None:
                self._build(self._tree.root, None)
        self.set_selected(selected if selected in self._items else None)
        self._restore_collapsed(collapsed)
        self._apply_colors()

    def _restore_collapsed(self, collapsed: list[str]) -> None:
        """Close the rows that were closed, except above the selection.

        Selecting a view inside a container has to reveal it, so the ancestors of
        the selected row stay open; everything the developer collapsed by hand
        elsewhere stays collapsed.
        """
        keep_open: set[str] = set()
        item = self._items.get(self.selected_element() or "")
        while item is not None:
            keep_open.add(_element_id(item))
            item = item.parent()
        for element_id in collapsed:
            if element_id in keep_open:
                continue
            row = self._items.get(element_id)
            if row is not None:
                row.setExpanded(False)

    def _build(
        self,
        element: LayoutElement,
        parent_item: QTreeWidgetItem | None,
    ) -> QTreeWidgetItem:
        """Add one row for ``element`` and recurse into its children."""
        item = (
            QTreeWidgetItem(self.tree)
            if parent_item is None
            else QTreeWidgetItem(parent_item)
        )
        item.setData(0, ELEMENT_ROLE, element.element_id)
        item.setText(0, element.element_id)
        item.setText(1, element.component)
        item.setTextAlignment(
            1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        item.setToolTip(0, f"{element.element_id} · {element.component}")
        item.setToolTip(1, element.component)
        item.setExpanded(True)
        self._items[element.element_id] = item
        for child in element.children:
            self._build(child, item)
        return item

    def _apply_colors(self) -> None:
        """Dim the component column, which is only supporting information."""
        color = QColor(designer_colors(self._dark)["text_dim"])
        for item in self._items.values():
            item.setForeground(1, color)

    def refresh_theme(self, dark: bool) -> None:
        """Repaint the rows for the current theme."""
        self._dark = dark
        self._apply_colors()

    # Selection

    def selected_element(self) -> str | None:
        """The identifier of the selected row, if any."""
        item = self.tree.currentItem()
        return None if item is None else _element_id(item)

    def set_selected(self, element_id: str | None) -> None:
        """Select ``element_id`` without reporting it as a user selection."""
        item = self._items.get(element_id or "")
        with QSignalBlocker(self.tree):
            if item is None:
                self.tree.setCurrentItem(None)
                return
            ancestor = item.parent()
            while ancestor is not None:
                ancestor.setExpanded(True)
                ancestor = ancestor.parent()
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    def _on_selection_changed(self) -> None:
        element_id = self.selected_element()
        if element_id is not None:
            self.element_selected.emit(element_id)

    # Structure

    def element_ids(self) -> list[str]:
        """Every identifier the tree shows, the root first."""
        return list(self._items)

    def row_count(self) -> int:
        """How many rows the tree currently shows."""
        return len(self._items)

    def is_expanded(self, element_id: str) -> bool:
        """True when the row of ``element_id`` has its children open."""
        item = self._items.get(element_id)
        return item is not None and item.isExpanded()

    def set_expanded(self, element_id: str, expanded: bool) -> bool:
        """Open or close one nested layout; ``False`` for an unknown row."""
        item = self._items.get(element_id)
        if item is None:
            return False
        item.setExpanded(bool(expanded))
        return True

    def expand_all(self) -> None:
        self.tree.expandAll()

    def collapse_all(self) -> None:
        """Close every nested layout, leaving the root's own children visible."""
        self.tree.collapseAll()
        root = self.tree.topLevelItem(0)
        if root is not None:
            root.setExpanded(True)

    def collapsed_ids(self) -> list[str]:
        """The identifiers of the rows that are currently closed."""
        return [
            element_id
            for element_id, item in self._items.items()
            if item.childCount() and not item.isExpanded()
        ]
