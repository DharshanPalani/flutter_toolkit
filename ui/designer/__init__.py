"""Visual designer for Android layout XML files.

The designer is an editing mode, not a separate window: it is mounted inside the
editor tab of the layout file it belongs to, next to the code editor.

* :mod:`ui.designer.components` – the catalogue of Android views on offer.
* :mod:`ui.designer.layout_designer` – the three-pane view and its header.
* :mod:`ui.designer.component_palette` – the left sidebar.
* :mod:`ui.designer.preview` – the centred device preview.
* :mod:`ui.designer.properties_panel` – the right sidebar.
* :mod:`ui.designer.palette` – colours the designer paints itself with.
"""

from ui.designer.component_palette import ComponentPalette
from ui.designer.components import COMPONENTS, ComponentSpec
from ui.designer.layout_designer import LayoutDesigner
from ui.designer.preview import DevicePreview
from ui.designer.properties_panel import PropertiesPanel

__all__ = [
    "COMPONENTS",
    "ComponentPalette",
    "ComponentSpec",
    "DevicePreview",
    "LayoutDesigner",
    "PropertiesPanel",
]
