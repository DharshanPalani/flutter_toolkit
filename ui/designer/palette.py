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
}

_DESIGNER_DARK = {
    "canvas_bg": "#141416",
    "device_frame": "#3A3A40",
    "device_screen": "#1B1B1F",
    "device_text": "#8A8A91",
    "device_nav": "#4A4A50",
    "component_glyph": "#9A9AA2",
}


def designer_colors(dark: bool) -> dict[str, str]:
    """Return the editor palette extended with the designer-only entries."""
    colors = dict(editor_colors(dark))
    colors.update(_DESIGNER_DARK if dark else _DESIGNER_LIGHT)
    return colors


def designer_color(dark: bool, key: str) -> QColor:
    """Return one palette entry as a :class:`QColor` for ``QPainter``."""
    return QColor(designer_colors(dark)[key])
