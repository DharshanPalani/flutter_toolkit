"""The layout designer view: palette, device preview and properties in one tab.

:class:`LayoutDesigner` is the Design mode of an Android layout XML file. It is
hosted by :class:`ui.editor.tab.FileEditorTab` in the same stack as the code
editor, so opening, closing, saving and tab switching keep working exactly as
before; only the content area of the tab changes.

The designer owns the four things the stage is about: the element tree
(:mod:`ui.designer.element`), the selection, the edits made in the properties panel
and the wiring between the panes. It creates views when the palette asks for one,
resolves a click in the preview to an element, feeds the properties panel, applies
what the panel reports - values and renames - and deletes the selection, including
from the Delete key. It never paints anything itself: that is the preview's
renderer.

XML is still untouched, so nothing here reads or writes the file behind the tab.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui.designer.component_palette import ComponentPalette
from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.preview import DevicePreview
from ui.designer.properties import KIND_DIMENSION, normalise_dimension, property_spec
from ui.designer.properties_panel import PropertiesPanel
from ui.editor.file_types import editor_modes_for_path
from ui.editor.mode_switch import ModeSwitch
from ui.theme import set_widget_stylesheet

PALETTE_WIDTH = 190
PROPERTIES_WIDTH = 230

_DESIGNER_STYLE = """
    QWidget#layoutDesigner {
        background-color: #FFFFFF;
    }
    QWidget#designerHeader {
        background-color: #F8F8F8;
        border-bottom: 1px solid #E5E5E5;
    }
    QLabel#designerFileName {
        color: #242424;
        font-size: 12px;
        font-weight: 600;
    }
    QSplitter::handle {
        background-color: #E5E5E5;
    }
"""


class LayoutDesigner(QWidget):
    """The Design mode of one Android layout XML file."""

    mode_requested = Signal(str)

    def __init__(self, path: str | Path, dark: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("layoutDesigner")
        set_widget_stylesheet(self, _DESIGNER_STYLE)

        self.path = Path(path)
        self.modes = editor_modes_for_path(self.path)
        self._dark = dark
        self.tree = LayoutTree()
        self._selected_id: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("designerSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        self.palette = ComponentPalette()
        self.palette.setMinimumWidth(150)
        self.preview = DevicePreview()
        self.preview.set_tree(self.tree)
        self.properties = PropertiesPanel()
        self.properties.setMinimumWidth(170)
        self.splitter.addWidget(self.palette)
        self.splitter.addWidget(self.preview)
        self.splitter.addWidget(self.properties)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([PALETTE_WIDTH, 720, PROPERTIES_WIDTH])
        layout.addWidget(self.splitter, 1)

        self.palette.component_activated.connect(self.add_component)
        self.preview.selection_requested.connect(self.select_element)
        self.preview.delete_requested.connect(self.delete_selected)
        self.properties.delete_requested.connect(self.delete_selected)
        self.properties.property_changed.connect(self._on_property_changed)
        self.properties.id_changed.connect(self._on_id_changed)
        self._delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self)
        self._delete_shortcut.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )
        self._delete_shortcut.activated.connect(self.delete_selected)

        self._refresh_selection()
        self.set_mode(self.modes[0].id)


    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("designerHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 5, 10, 5)
        header_layout.setSpacing(10)

        self.file_label = QLabel(self.file_name)
        self.file_label.setObjectName("designerFileName")
        self.file_label.setToolTip(str(self.path))
        header_layout.addWidget(self.file_label)
        header_layout.addStretch(1)

        self.mode_switch = ModeSwitch()
        self.mode_switch.set_modes(self.modes)
        self.mode_switch.mode_changed.connect(self.mode_requested)
        self.mode_switch.setVisible(len(self.modes) > 1)
        header_layout.addWidget(self.mode_switch)
        return header

    # Layout content

    @property
    def selected_id(self) -> str | None:
        """The identifier of the selected element, if any."""
        return self._selected_id

    @property
    def selected_element(self) -> LayoutElement | None:
        """The element the properties panel is describing, if any."""
        return self.tree.find(self._selected_id)

    def element_ids(self) -> list[str]:
        """Every identifier in the layout, the root first."""
        return [element.element_id for element in self.tree.elements()]

    def add_component(
        self,
        component: str,
        parent: LayoutElement | None = None,
    ) -> LayoutElement | None:
        """Add ``component`` to the layout and select it.

        New views land in the root layout, which is what this stage asks for;
        inserting into a specific container is a later refinement. Unknown
        components are ignored rather than raising, so a stale palette entry can
        never close the tab.
        """
        try:
            element = self.tree.add(component, parent)
        except ValueError:
            return None
        self.preview.update()
        self.select_element(element.element_id)
        return element

    def select_element(self, element_id: str | None) -> None:
        """Select ``element_id``; ``None`` or an unknown id clears the selection."""
        element = self.tree.find(element_id)
        self._selected_id = element.element_id if element is not None else None
        self._refresh_selection()

    def delete_selected(self) -> bool:
        """Delete the selected view; the root layout is never removed."""
        element = self.selected_element
        if element is None or element.is_root:
            return False
        if not self.tree.remove(element.element_id):
            return False
        self._selected_id = None
        self._refresh_selection()
        return True

    # Editing

    def edit_property(self, key: str, value: object) -> bool:
        """Store one edited property and repaint the preview.

        Dimensions are normalised on the way in, so the tree always carries the
        text Android expects (``120dp``) rather than whatever was typed. An
        unknown property, or nothing selected, is ignored.
        """
        element = self.selected_element
        if element is None:
            return False
        spec = property_spec(element.component, key)
        if spec is None:
            return False
        if spec.kind == KIND_DIMENSION:
            value = normalise_dimension(value)
            if value is None:
                return False
        element.set_property(key, value)
        self.preview.update()
        return True

    def rename_selected(self, new_id: str) -> str | None:
        """Give the selection a new identifier; returns why it was refused.

        A rename has to move the selection with the element, otherwise the
        preview would keep outlining a name that no longer exists.
        """
        element = self.selected_element
        if element is None:
            return "Select a view first."
        error = self.tree.rename(element.element_id, new_id)
        if error is not None:
            return error
        if element.element_id != self._selected_id:
            self._selected_id = element.element_id
            self.preview.update()
            self._refresh_selection()
        return None

    def _on_property_changed(self, key: str, value: object) -> None:
        self.edit_property(key, value)

    def _on_id_changed(self, new_id: str) -> None:
        self.properties.set_id_error(self.rename_selected(new_id))

    def _refresh_selection(self) -> None:
        """Push the current selection to the preview and the properties panel."""
        element = self.selected_element
        self.preview.set_selected(self._selected_id)
        self._delete_shortcut.setEnabled(element is not None and not element.is_root)
        if element is None:
            self.properties.clear()
            return
        parent = element.parent
        self.properties.show_element(
            element,
            parent.component if parent is not None else None,
            deletable=not element.is_root,
        )

    # Identity and mode

    @property
    def file_name(self) -> str:
        return self.path.name

    @property
    def mode_id(self) -> str:
        return self.mode_switch.mode_id

    def set_mode(self, mode_id: str) -> None:
        """Show ``mode_id`` on the header switch without announcing a click."""
        self.mode_switch.set_mode(mode_id)

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.palette.refresh_theme(dark)
        self.preview.refresh_theme(dark)
        self.mode_switch.refresh_theme(dark)
