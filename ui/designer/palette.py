"""Colours the layout designer paints itself with.

The designer chrome uses the shared editor palette so both surfaces never drift
apart. Only the parts that exist just in the designer - the canvas behind the
device and the device itself - are described here, once, for both themes.
"""

from PySide6.QtGui import QColor

from ui.editor.palette import editor_colors

_DESIGNER_LIGHT = {
    "canvas_bg": "#F1F1F3",
    "device_frame": "#26262A",
    "device_screen": "#FFFFFF",
    "device_text": "#6B6B72",
    "device_nav": "#C9C9CE",
    "component_glyph": "#7A7A82",
    # The views drawn on the device screen. They mimic the stock Material widgets
    # of a plain Android application, so they are greys plus one accent, never
    # saturated decoration.
    "component_text": "#212121",
    "component_hint": "#9E9E9E",
    "control_fill": "#F5F5F7",
    "control_border": "#C7C7CE",
    "button_fill": "#E7E7EC",
    "button_border": "#C7C7CE",
    "button_text": "#212121",
    "button_disabled_fill": "#F2F2F5",
    "button_disabled_text": "#A8A8B0",
    "image_fill": "#F0F0F3",
    "image_border": "#C7C7CE",
    "image_glyph": "#B4B4BC",
    "container_fill": "#FAFAFB",
    "container_border": "#DBDBE1",
    "container_label": "#A8A8B0",
}

_DESIGNER_DARK = {
    "canvas_bg": "#141416",
    "device_frame": "#3A3A40",
    "device_screen": "#1B1B1F",
    "device_text": "#8A8A91",
    "device_nav": "#4A4A50",
    "component_glyph": "#9A9AA2",
    "component_text": "#E4E4E7",
    "component_hint": "#8A8A91",
    "control_fill": "#2A2A30",
    "control_border": "#4A4A50",
    "button_fill": "#33333A",
    "button_border": "#4A4A50",
    "button_text": "#E4E4E7",
    "button_disabled_fill": "#26262B",
    "button_disabled_text": "#6B6B72",
    "image_fill": "#232327",
    "image_border": "#4A4A50",
    "image_glyph": "#6B6B72",
    "container_fill": "#202024",
    "container_border": "#3A3A40",
    "container_label": "#6B6B72",
}


def designer_colors(dark: bool) -> dict[str, str]:
    """Return the editor palette extended with the designer-only entries."""
    colors = dict(editor_colors(dark))
    colors.update(_DESIGNER_DARK if dark else _DESIGNER_LIGHT)
    return colors


def designer_color(dark: bool, key: str) -> QColor:
    """Return one palette entry as a :class:`QColor` for ``QPainter``."""
    return QColor(designer_colors(dark)[key])
