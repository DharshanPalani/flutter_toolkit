"""A small, lazy project explorer used by the built-in editor.

Directories are scanned only when they are expanded, and chains of directories
that hold a single subdirectory are collapsed into one row
(``src/main/java/com/example/app``) the way desktop IDEs do it. Collapsing is a
display concern only: the row keeps the deepest real path, so expanding it lists
the real children and opening a file always uses its real location.
"""

from pathlib import Path

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QTreeWidget,
    QTreeWidgetItem,
)

from ui.editor.explorer_delegate import (
    IS_DIR_ROLE,
    LOADED_ROLE,
    PATH_ROLE,
    PLACEHOLDER_ROLE,
    ExplorerItemDelegate,
)
from ui.editor.file_icons import icon_for_path
from ui.theme import DARK_THEME, current_theme

SKIPPED_DIRECTORIES = frozenset(
    {
        ".dart_tool",
        ".git",
        ".gradle",
        ".idea",
        ".vscode",
        "__pycache__",
        "build",
        "node_modules",
    }
)

# A guard so a symlink cycle can never keep the compaction loop running.
MAX_COMPACT_DEPTH = 32
ROW_FONT_SIZE = 12


class ProjectFileTree(QTreeWidget):
    """Lists a project's files; directories are scanned only when expanded."""

    file_open_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("projectTree")
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setAnimated(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self.setIconSize(QSize(16, 16))
        font = self.font()
        font.setPixelSize(ROW_FONT_SIZE)
        self.setFont(font)

        self._dark = current_theme() == DARK_THEME
        self._delegate = ExplorerItemDelegate(self)
        self._delegate.set_dark(self._dark)
        self.setItemDelegate(self._delegate)

        self._root: Path | None = None
        self.itemExpanded.connect(self._on_item_expanded)
        self.itemCollapsed.connect(self._on_item_collapsed)
        self.itemClicked.connect(self._on_item_clicked)

    @property
    def root(self) -> Path | None:
        return self._root

    def set_root(self, root: str | Path | None) -> None:
        """Point the tree at ``root``; ``None`` clears it."""
        self.clear()
        if root is None:
            self._root = None
            return
        root_path = Path(root)
        if not root_path.is_dir():
            self._root = None
            return
        self._root = root_path
        for entry in self._scan(root_path):
            item = self._make_item(entry)
            self.addTopLevelItem(item)
            if entry.is_dir():
                self._add_placeholder(item)

    def refresh(self) -> None:
        if self._root is not None:
            self.set_root(self._root)

    def refresh_theme(self, dark: bool) -> None:
        """Repaint the rows and swap the icon palette for ``dark``."""
        self._dark = dark
        self._delegate.set_dark(dark)
        for item in self._walk_items():
            path_text = item.data(0, PATH_ROLE)
            if not path_text:
                continue
            is_dir = bool(item.data(0, IS_DIR_ROLE))
            item.setIcon(
                0,
                icon_for_path(
                    path_text,
                    is_dir=is_dir,
                    expanded=item.isExpanded(),
                    dark=dark,
                ),
            )
        self.viewport().update()

    # Population

    @staticmethod
    def _scan(directory: Path) -> list[Path]:
        entries: list[Path] = []
        try:
            for entry in directory.iterdir():
                if entry.is_dir() and entry.name in SKIPPED_DIRECTORIES:
                    continue
                entries.append(entry)
        except OSError:
            return []
        entries.sort(
            key=lambda entry: (
                not entry.is_dir(),
                entry.name.lower(),
            )
        )
        return entries

    def _compacted_directory(self, directory: Path) -> tuple[str, Path]:
        """Collapse single-child directories into ``a/b/c`` plus its real path."""
        label = directory.name or str(directory)
        current = directory
        for _ in range(MAX_COMPACT_DEPTH):
            entries = self._scan(current)
            if len(entries) != 1 or not entries[0].is_dir():
                break
            child = entries[0]
            if not self._scan(child):
                break
            label = f"{label}/{child.name}"
            current = child
        return label, current

    def _make_item(self, path: Path) -> QTreeWidgetItem:
        is_dir = path.is_dir()
        if is_dir:
            label, target = self._compacted_directory(path)
        else:
            label, target = path.name or str(path), path
        item = QTreeWidgetItem([label])
        item.setData(0, PATH_ROLE, str(target))
        item.setData(0, IS_DIR_ROLE, is_dir)
        item.setIcon(0, icon_for_path(path, is_dir=is_dir, dark=self._dark))
        item.setToolTip(0, str(target))
        return item

    @staticmethod
    def _add_placeholder(item: QTreeWidgetItem) -> None:
        placeholder = QTreeWidgetItem(["Loading..."])
        placeholder.setData(0, PATH_ROLE, None)
        placeholder.setData(0, IS_DIR_ROLE, False)
        placeholder.setData(0, PLACEHOLDER_ROLE, True)
        item.addChild(placeholder)

    def _populate_item(self, item: QTreeWidgetItem) -> None:
        if item.data(0, LOADED_ROLE):
            return
        item.takeChildren()
        item.setData(0, LOADED_ROLE, True)
        path_text = item.data(0, PATH_ROLE)
        if not path_text:
            return
        for entry in self._scan(Path(path_text)):
            child = self._make_item(entry)
            item.addChild(child)
            if entry.is_dir():
                self._add_placeholder(child)

    def _walk_items(self):
        stack = [self.topLevelItem(index) for index in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            yield item
            stack.extend(item.child(index) for index in range(item.childCount()))

    # Slots

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        if not item.data(0, IS_DIR_ROLE):
            return
        self._populate_item(item)
        self._set_item_icon(item, expanded=True)

    def _on_item_collapsed(self, item: QTreeWidgetItem) -> None:
        if item.data(0, IS_DIR_ROLE):
            self._set_item_icon(item, expanded=False)

    def _set_item_icon(self, item: QTreeWidgetItem, expanded: bool) -> None:
        path_text = item.data(0, PATH_ROLE)
        if not path_text:
            return
        item.setIcon(
            0,
            icon_for_path(
                path_text,
                is_dir=True,
                expanded=expanded,
                dark=self._dark,
            ),
        )

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if item.data(0, PLACEHOLDER_ROLE):
            return
        path_text = item.data(0, PATH_ROLE)
        if not path_text:
            return
        if item.data(0, IS_DIR_ROLE):
            item.setExpanded(not item.isExpanded())
            return
        self.file_open_requested.emit(path_text)
