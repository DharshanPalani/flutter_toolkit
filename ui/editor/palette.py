"""Colour palette shared by the editor widgets that paint themselves.

Most of the editor chrome is styled with Qt style sheets, which are written in
light-theme hex values and converted by :func:`ui.theme.dark_stylesheet`. The
explorer rows, the tab strip and the file icons are drawn with ``QPainter``
instead, so they need the light and dark values side by side.

Keeping both palettes in one module means the explorer, the tabs and the icons
can never drift apart.
"""

from PySide6.QtGui import QColor

# The accent is used for focus, the selected-row marker and unsaved dots. It is
# deliberately the only saturated colour in the workspace.
LIGHT = {
    "editor_bg": "#FFFFFF",
    "sidebar_bg": "#F8F8F8",
    "hover_bg": "#ECECEC",
    "selection_bg": "#E4EAF3",
    "border": "#E5E5E5",
    "text": "#242424",
    "text_muted": "#616161",
    "text_dim": "#8C8C8C",
    "accent": "#2563EB",
    "icon_folder": "#8C9BAA",
    "icon_java": "#C77B3C",
    "icon_xml": "#8B7BB8",
    "icon_gradle": "#4C9A8F",
    "icon_property": "#8C8C8C",
    "icon_file": "#8C8C8C",
}

DARK = {
    "editor_bg": "#1F1F23",
    "sidebar_bg": "#181818",
    "hover_bg": "#242428",
    "selection_bg": "#2A3240",
    "border": "#2E2E32",
    "text": "#E4E4E7",
    "text_muted": "#A1A1AA",
    "text_dim": "#71717A",
    "accent": "#60A5FA",
    "icon_folder": "#9BAAB8",
    "icon_java": "#D9915A",
    "icon_xml": "#A79AD0",
    "icon_gradle": "#63B8AB",
    "icon_property": "#8A8A91",
    "icon_file": "#8A8A91",
}


def editor_colors(dark: bool) -> dict[str, str]:
    """Return the hex colour table for the requested appearance."""
    return DARK if dark else LIGHT


def editor_color(dark: bool, key: str) -> QColor:
    """Return one palette entry as a :class:`QColor` for ``QPainter``."""
    return QColor(editor_colors(dark)[key])
