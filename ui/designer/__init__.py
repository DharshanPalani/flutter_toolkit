"""Visual designer for Android layout XML files.

The designer is an editing mode, not a separate window: it is mounted inside the
editor tab of the layout file it belongs to, next to the code editor.

* :mod:`ui.designer.components` - the catalogue of Android views on offer.
* :mod:`ui.designer.properties` - the editable properties each view offers.
* :mod:`ui.designer.element` - the element tree: what the layout contains.
* :mod:`ui.designer.renderer` - geometry and paint for those elements.
* :mod:`ui.designer.layout_designer` - the three-pane view and its header.
* :mod:`ui.designer.component_palette` - the left sidebar.
* :mod:`ui.designer.hierarchy` - the compact tree of the layout in that sidebar.
* :mod:`ui.designer.preview` - the centred device preview and its gestures.
* :mod:`ui.designer.properties_panel` - the right sidebar.
* :mod:`ui.designer.history` - the undo and redo stack of the design.
* :mod:`ui.designer.dnd` - the drag-and-drop vocabulary of the designer.
* :mod:`ui.designer.android_xml` - reading and writing the layout file.
* :mod:`ui.designer.palette` - colours the designer paints itself with.
"""

from ui.designer.component_palette import ComponentPalette
from ui.designer.components import COMPONENTS, ComponentSpec, component_by_id
from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.hierarchy import HierarchyView
from ui.designer.history import DesignHistory
from ui.designer.layout_designer import LayoutDesigner
from ui.designer.preview import DevicePreview
from ui.designer.properties import PropertySpec, default_properties, properties_for
from ui.designer.properties_panel import PropertiesPanel
from ui.designer.renderer import ElementFrame, build_frames, paint_frames

__all__ = [
    "COMPONENTS",
    "ComponentPalette",
    "ComponentSpec",
    "DesignHistory",
    "DevicePreview",
    "ElementFrame",
    "HierarchyView",
    "LayoutDesigner",
    "LayoutElement",
    "LayoutTree",
    "PropertiesPanel",
    "PropertySpec",
    "build_frames",
    "component_by_id",
    "default_properties",
    "paint_frames",
    "properties_for",
]
