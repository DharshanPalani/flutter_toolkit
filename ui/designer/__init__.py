"""Visual designer for Android layout XML files.

The designer is an editing mode, not a separate window: it is mounted inside the
editor tab of the layout file it belongs to, next to the code editor.

* :mod:`ui.designer.components` – the catalogue of Android views on offer.
* :mod:`ui.designer.properties` – the editable properties each view offers.
* :mod:`ui.designer.element` – the element tree: what the layout contains.
* :mod:`ui.designer.renderer` – geometry and paint for those elements.
* :mod:`ui.designer.layout_designer` – the three-pane view and its header.
* :mod:`ui.designer.component_palette` – the left sidebar.
* :mod:`ui.designer.preview` – the centred device preview.
* :mod:`ui.designer.properties_panel` – the right sidebar.
* :mod:`ui.designer.palette` – colours the designer paints itself with.
"""

from ui.designer.component_palette import ComponentPalette
from ui.designer.components import COMPONENTS, ComponentSpec, component_by_id
from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.layout_designer import LayoutDesigner
from ui.designer.preview import DevicePreview
from ui.designer.properties import PropertySpec, default_properties, properties_for
from ui.designer.properties_panel import PropertiesPanel
from ui.designer.renderer import ElementFrame, build_frames, paint_frames

__all__ = [
    "COMPONENTS",
    "ComponentPalette",
    "ComponentSpec",
    "DevicePreview",
    "ElementFrame",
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
