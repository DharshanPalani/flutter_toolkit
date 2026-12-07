"""The layout designer view: palette, device preview and properties in one tab.

:class:`LayoutDesigner` is the Design mode of an Android layout XML file. It is
hosted by :class:`ui.editor.tab.FileEditorTab` in the same stack as the code
editor, so opening, closing, saving and tab switching keep working exactly as
before; only the content area of the tab changes.

This stage builds the interface and nothing else: the palette lists the views,
the preview draws an empty Android screen and the properties panel shows its
empty state. Selection, drag and drop and XML generation arrive later.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui.designer.component_palette import ComponentPalette
from ui.designer.preview import DevicePreview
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
