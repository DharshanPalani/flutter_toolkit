"""A small, lazy project explorer used by the built-in editor."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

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

_PATH_ROLE = Qt.ItemDataRole.UserRole
_IS_DIR_ROLE = Qt.ItemDataRole.UserRole + 1
_LOADED_ROLE = Qt.ItemDataRole.UserRole + 2


class ProjectFileTree(QTreeWidget):
    """Lists a project's files; directories are scanned only when expanded."""

    file_open_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("projectTree")
        self.setHeaderHidden(True)
        self.setIndentation(13)
        self.setUniformRowHeights(True)
        self.setAnimated(True)
        self.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self._root: Path | None = None
        self.itemExpanded.connect(self._on_item_expanded)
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

    def _make_item(self, path: Path) -> QTreeWidgetItem:
        label = path.name if path.name else str(path)
        if path.is_dir():
            label = f"{label}/"
        item = QTreeWidgetItem([label])
        item.setData(0, _PATH_ROLE, str(path))
        item.setData(0, _IS_DIR_ROLE, path.is_dir())
        item.setToolTip(0, str(path))
        return item

    @staticmethod
    def _add_placeholder(item: QTreeWidgetItem) -> None:
        placeholder = QTreeWidgetItem(["Loading..."])
        placeholder.setData(0, _PATH_ROLE, None)
        item.addChild(placeholder)

    def _populate_item(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _LOADED_ROLE):
            return
        item.takeChildren()
        item.setData(0, _LOADED_ROLE, True)
        path_text = item.data(0, _PATH_ROLE)
        if not path_text:
            return
        for entry in self._scan(Path(path_text)):
            child = self._make_item(entry)
            item.addChild(child)
            if entry.is_dir():
                self._add_placeholder(child)

    # Slots

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _IS_DIR_ROLE):
            self._populate_item(item)

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        path_text = item.data(0, _PATH_ROLE)
        if not path_text:
            return
        if item.data(0, _IS_DIR_ROLE):
            item.setExpanded(not item.isExpanded())
            return
        self.file_open_requested.emit(path_text)
