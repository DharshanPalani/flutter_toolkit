"""The layout designer view: palette, device preview and properties in one tab.

:class:`LayoutDesigner` is the Design mode of an Android layout XML file. It is
hosted by :class:`ui.editor.tab.FileEditorTab` in the same stack as the code
editor, so opening, closing, saving and tab switching keep working exactly as
before; only the content area of the tab changes.

The designer owns the things the stage is about: the element tree
(:mod:`ui.designer.element`), the selection, the edits made in the properties
panel and the wiring between the panes. It creates views when the palette asks for
one, places views that were dragged in, moves and duplicates the selection,
applies resizes, feeds the properties panel, applies what the panel reports -
values and renames - and deletes the selection. Every one of those changes is
recorded by :mod:`ui.designer.history`, so undo and redo work on the layout rather
than on the generated text. It never paints anything itself: that is the preview's
renderer.

XML is read and written by :mod:`ui.designer.android_xml`: :meth:`load_xml` fills
the tree from the text of the file behind the tab and :meth:`to_xml` writes the
tree back out, which is how the Design and Code modes of one tab show the same
layout. A file the designer cannot read entirely is reported in a banner instead
of being rewritten, so its unsupported views are never lost.
"""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui.designer.android_xml import (
    PROPERTY_ATTRIBUTES,
    LayoutXmlError,
    generate_layout_xml,
    parse_layout_xml,
)
from ui.designer.component_palette import ComponentPalette
from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.history import DesignHistory
from ui.designer.preview import DevicePreview
from ui.designer.properties import (
    KIND_DIMENSION,
    format_dimension,
    normalise_dimension,
    property_spec,
)
from ui.designer.properties_panel import PropertiesPanel
from ui.editor.file_types import editor_modes_for_path
from ui.editor.mode_switch import ModeSwitch
from ui.theme import set_widget_stylesheet

PALETTE_WIDTH = 190
PROPERTIES_WIDTH = 230

# ``_after_change`` keeps the selection unless the caller says otherwise.
_KEEP_SELECTION: object = object()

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
    QComboBox#designerDeviceCombo {
        background-color: #FFFFFF;
        border: 1px solid #E5E5E5;
        border-radius: 4px;
        color: #616161;
        font-size: 11px;
        min-height: 17px;
        padding: 1px 6px;
    }
    QComboBox#designerDeviceCombo:focus {
        border: 1px solid #2563EB;
    }
    QLabel#designerXmlBanner {
        background-color: #FDECEA;
        color: #A33A32;
        border-bottom: 1px solid #E5E5E5;
        padding: 6px 14px;
        font-size: 11px;
    }
    QSplitter::handle {
        background-color: #E5E5E5;
    }
"""


class LayoutDesigner(QWidget):
    """The Design mode of one Android layout XML file."""

    mode_requested = Signal(str)
    # Emitted after every edit that changes the layout, so the tab can rewrite
    # the code behind it.
    layout_changed = Signal()
    # ``message, success`` for the status bar, e.g. why a drop was refused.
    notice_requested = Signal(str, bool)

    def __init__(self, path: str | Path, dark: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("layoutDesigner")
        set_widget_stylesheet(self, _DESIGNER_STYLE)

        self.path = Path(path)
        self.modes = editor_modes_for_path(self.path)
        self._dark = dark
        self.tree = LayoutTree()
        self._selected_id: str | None = None
        self._xml_error: str | None = None
        self.history = DesignHistory(self.tree)
        # The preview exists before the header because the header's device
        # selector is filled from it.
        self.preview = DevicePreview()
        self.preview.set_tree(self.tree)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        layout.addWidget(self._build_xml_banner())

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("designerSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        self.palette = ComponentPalette()
        self.palette.setMinimumWidth(150)
        self.hierarchy = self.palette.hierarchy
        self.hierarchy.set_tree(self.tree)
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
        self.preview.component_dropped.connect(self._on_component_dropped)
        self.preview.element_dropped.connect(self._on_element_dropped)
        self.preview.resize_requested.connect(self.resize_element)
        self.hierarchy.element_selected.connect(self.select_element)
        self.hierarchy.move_requested.connect(self.move_element)
        self.properties.delete_requested.connect(self.delete_selected)
        self.properties.duplicate_requested.connect(self.duplicate_selected)
        self.properties.property_changed.connect(self._on_property_changed)
        self.properties.id_changed.connect(self._on_id_changed)
        self._delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self)
        self._duplicate_shortcut = QShortcut(QKeySequence("Ctrl+D"), self)
        self._undo_shortcut = QShortcut(QKeySequence("Ctrl+Z"), self)
        self._redo_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        for shortcut in (
            self._delete_shortcut,
            self._duplicate_shortcut,
            self._undo_shortcut,
            self._redo_shortcut,
        ):
            # Only while the designer has focus: the Code mode has its own undo,
            # and its shortcuts must never be taken over by this one.
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._delete_shortcut.activated.connect(self.delete_selected)
        self._duplicate_shortcut.activated.connect(self.duplicate_selected)
        self._undo_shortcut.activated.connect(self.undo)
        self._redo_shortcut.activated.connect(self.redo)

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

        # The screen size is a property of looking at the layout, never of the
        # layout itself, so it lives here rather than in the element tree.
        self.device_combo = QComboBox()
        self.device_combo.setObjectName("designerDeviceCombo")
        self.device_combo.addItems(self.preview.device_labels())
        self.device_combo.setCurrentIndex(self.preview.device_index)
        self.device_combo.setToolTip("Preview screen size")
        self.device_combo.currentIndexChanged.connect(self._on_device_changed)
        header_layout.addWidget(self.device_combo)

        self.mode_switch = ModeSwitch()
        self.mode_switch.set_modes(self.modes)
        self.mode_switch.mode_changed.connect(self.mode_requested)
        self.mode_switch.setVisible(len(self.modes) > 1)
        header_layout.addWidget(self.mode_switch)
        return header

    def _build_xml_banner(self) -> QLabel:
        """The strip that explains why a layout cannot be designed."""
        self.xml_banner = QLabel()
        self.xml_banner.setObjectName("designerXmlBanner")
        self.xml_banner.setWordWrap(True)
        self.xml_banner.setVisible(False)
        return self.xml_banner

    # Layout XML

    @property
    def xml_error(self) -> str | None:
        """Why the layout could not be read, or ``None`` when it could."""
        return self._xml_error

    def show_xml_error(self, message: str | None) -> None:
        """Show ``message`` above the panes; ``None`` hides the banner."""
        self._xml_error = message
        self.xml_banner.setText(message or "")
        self.xml_banner.setVisible(bool(message))

    def show_tree(self, tree: LayoutTree) -> None:
        """Display ``tree`` and drop the selection it does not contain."""
        self.tree = tree
        self.preview.set_tree(tree)
        self.hierarchy.set_tree(tree)
        self._selected_id = None
        self._refresh_selection()

    def load_xml(self, text: str) -> str | None:
        """Replace the layout with the views of ``text``; report a failure.

        Returns ``None`` when the text was understood and the sentence shown in
        the banner otherwise. A failure leaves :meth:`to_xml` refusing to write,
        which is what keeps an unreadable file from being overwritten.
        """
        try:
            tree = parse_layout_xml(text)
        except LayoutXmlError as error:
            self.show_xml_error(str(error))
            return str(error)
        self.show_xml_error(None)
        self.show_tree(tree)
        # The file that was just read is the new starting point; undoing past it
        # would restore a layout the file never contained.
        self.history.reset(tree)
        return None

    def to_xml(self) -> str | None:
        """The layout as Android XML, or ``None`` while the file is unreadable."""
        if self._xml_error is not None:
            return None
        return generate_layout_xml(self.tree)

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
        index: int | None = None,
    ) -> LayoutElement | None:
        """Add ``component`` to the layout and select it.

        ``parent`` and ``index`` are what a drop provides - the container under
        the pointer and the place among its children - while a click in the
        palette passes neither and gets a view at the end of the root layout.
        Unknown components are ignored rather than raising, so a stale palette
        entry can never close the tab.
        """
        try:
            element = self.tree.add(component, parent, index)
        except ValueError:
            return None
        self._after_change(element.element_id)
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
        self._after_change(None)
        return True

    def duplicate_selected(self) -> LayoutElement | None:
        """Copy the selection, with everything inside it, right after itself."""
        element = self.selected_element
        if element is None or element.is_root:
            self._notify("Select a view to duplicate.", False)
            return None
        clone = self.tree.duplicate(element.element_id)
        if clone is None:
            return None
        self._after_change(clone.element_id)
        return clone

    def move_element(
        self,
        element_id: str,
        parent_id: str,
        index: int | None = None,
    ) -> bool:
        """Move a view under ``parent_id`` at ``index``, keeping everything else.

        Refusals are reported to whoever connected :attr:`notice_requested`,
        because a drag that silently does nothing reads like a broken designer.
        """
        parent = self.tree.find(parent_id)
        if parent is None:
            self._notify("That layout is no longer in the file.", False)
            return False
        error = self.tree.can_move(element_id, parent)
        if error is not None:
            self._notify(error, False)
            return False
        before = (self.tree.find(element_id).parent, self.tree.index_of(element_id))
        if self.tree.move(element_id, parent, index) is not None:
            return False
        after = (self.tree.find(element_id).parent, self.tree.index_of(element_id))
        if before == after:
            # Dropping a view back where it came from is not an edit, so it must
            # not become an undo step that appears to do nothing.
            return True
        self._after_change(element_id)
        return True

    def resize_element(self, element_id: str, width_dp: int, height_dp: int) -> bool:
        """Give a view an explicit width and height, in whole dp.

        Android cannot express a view narrower than a pixel, so the size is
        clamped here instead of being written as a zero or negative dimension.
        """
        element = self.tree.find(element_id)
        if element is None:
            return False
        width = format_dimension(max(1.0, float(width_dp)))
        height = format_dimension(max(1.0, float(height_dp)))
        if element.property("width") == width and element.property("height") == height:
            return False
        for key, value in (("width", width), ("height", height)):
            element.set_property(key, value)
            attribute = PROPERTY_ATTRIBUTES.get(key)
            if attribute is not None:
                # A value the panel could not read would otherwise be written to
                # the same attribute this resize just set.
                element.remove_extra(f"android:{attribute}")
        self._after_change()
        return True

    # History

    def can_undo(self) -> bool:
        """True when an operation can still be undone."""
        return self.history.can_undo()

    def can_redo(self) -> bool:
        """True when an undone operation can still be replayed."""
        return self.history.can_redo()

    def undo(self) -> bool:
        """Put the layout back the way it was before the last operation."""
        tree = self.history.undo()
        if tree is None:
            return False
        self._show_history_tree(tree)
        return True

    def redo(self) -> bool:
        """Replay the operation :meth:`undo` took back."""
        tree = self.history.redo()
        if tree is None:
            return False
        self._show_history_tree(tree)
        return True

    def _show_history_tree(self, tree: LayoutTree) -> None:
        """Show ``tree`` after an undo or redo, keeping the selection if it lasts."""
        selected = self._selected_id
        self.show_tree(tree)
        self.select_element(selected)
        self.layout_changed.emit()

    def _record(self) -> None:
        """Remember the layout that the change just made replaced."""
        self.history.record(self.tree)

    def _after_change(self, selected: object = _KEEP_SELECTION) -> None:
        """Record a finished edit, refresh every pane and rewrite the code."""
        self._record()
        if selected is not _KEEP_SELECTION:
            self._selected_id = selected
        # The hierarchy is told what is about to be selected, so it neither loses
        # the row nor reopens a container that was collapsed on purpose.
        self.hierarchy.refresh(select=self._selected_id)
        self.preview.update()
        self._refresh_selection()
        self.layout_changed.emit()

    def _notify(self, message: str, success: bool = True) -> None:
        """Report what just happened to the status bar, if anyone listens."""
        self.notice_requested.emit(message, success)

    # Wiring

    def _on_component_dropped(
        self,
        component: str,
        parent_id: str,
        index: int,
    ) -> None:
        """Place a component that was dragged out of the palette."""
        parent = self.tree.find(parent_id)
        if parent is None:
            return
        if self.add_component(component, parent, index) is None:
            self._notify(f"{component} cannot be placed in that layout.", False)

    def _on_element_dropped(
        self,
        element_id: str,
        parent_id: str,
        index: int,
    ) -> None:
        """Move a view that was dragged around the preview."""
        self.move_element(element_id, parent_id, index)

    def _on_device_changed(self, index: int) -> None:
        """Show the screen size the header selector was switched to."""
        self.preview.set_device(index)

    def set_device(self, device: int | str) -> bool:
        """Show another preview screen size, as the header selector does."""
        if not self.preview.set_device(device):
            return False
        with QSignalBlocker(self.device_combo):
            self.device_combo.setCurrentIndex(self.preview.device_index)
        return True

    # Editing

    def edit_property(self, key: str, value: object) -> bool:
        """Store one edited property and repaint the preview.

        Dimensions are normalised on the way in, so the tree always carries the
        text Android expects (``120dp``) rather than whatever was typed. An
        unknown property, or nothing selected, is ignored.

        A file value the panel could not read is preserved as an extra attribute
        until the property is edited here; the two would otherwise be written to
        the same attribute, so the preserved text is dropped at that point.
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
        previous = element.property(key)
        element.set_property(key, value)
        attribute = PROPERTY_ATTRIBUTES.get(key)
        removed = False
        if attribute is not None:
            removed = element.remove_extra(f"android:{attribute}")
        if removed or previous != value:
            self._record()
        self.preview.update()
        self.layout_changed.emit()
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
        # An id the panel could not use, kept verbatim while it was there, is
        # replaced by the new one the developer just asked for.
        element.remove_extra("android:id")
        self._record()
        if element.element_id != self._selected_id:
            self._selected_id = element.element_id
            self.preview.update()
        self.hierarchy.refresh(select=self._selected_id)
        self._refresh_selection()
        self.layout_changed.emit()
        return None

    def _on_property_changed(self, key: str, value: object) -> None:
        self.edit_property(key, value)

    def _on_id_changed(self, new_id: str) -> None:
        self.properties.set_id_error(self.rename_selected(new_id))

    def _refresh_selection(self) -> None:
        """Push the current selection to the preview, the tree and the panel."""
        element = self.selected_element
        if element is None:
            self._selected_id = None
        self.preview.set_selected(self._selected_id)
        self.hierarchy.set_selected(self._selected_id)
        self._delete_shortcut.setEnabled(element is not None and not element.is_root)
        self._duplicate_shortcut.setEnabled(element is not None and not element.is_root)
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
