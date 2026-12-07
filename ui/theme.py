import re

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget


LIGHT_THEME = "light"
DARK_THEME = "dark"
_current_theme = LIGHT_THEME

_DARK_BACKGROUNDS = {
    "#FFFFFF": "#1F1F23",
    "#F9FAFB": "#27272A",
    "#F8FAFC": "#202024",
    "#F8F8F8": "#181818",
    "#F3F4F6": "#2A2A30",
    "#EFF6FF": "#202B3C",
    "#EAF2FF": "#24364F",
    "#E8F1FF": "#27384E",
    "#E4EAF3": "#2A3240",
    "#ECECEC": "#242428",
    "#DBEAFE": "#2D4260",
    "#E5E7EB": "#3F3F46",
    "#C8C8C8": "#4A4A50",
    "#B0B0B0": "#5A5A62",
}
_DARK_TEXT = {
    "#171717": "#E4E4E7",
    "#202124": "#E4E4E7",
    "#242424": "#E4E4E7",
    "#252525": "#E4E4E7",
    "#262626": "#E4E4E7",
    "#282828": "#E4E4E7",
    "#343434": "#D4D4D8",
    "#404040": "#D4D4D8",
    "#525252": "#D4D4D8",
    "#62645D": "#A1A1AA",
    "#737373": "#A1A1AA",
    "#777777": "#A1A1AA",
    "#77756F": "#A1A1AA",
    "#8A8983": "#A1A1AA",
    "#A3A3A3": "#A1A1AA",
    "#616161": "#A1A1AA",
    "#8C8C8C": "#71717A",
    "#E5E7EB": "#3F3F46",
    "#2563EB": "#60A5FA",
    "#1D4ED8": "#93C5FD",
    "#16A34A": "#4ADE80",
    "#15803D": "#4ADE80",
    "#DC2626": "#F87171",
    "#A33A32": "#F87171",
    "#B45309": "#FBBF24",
}
_DARK_BORDERS = {
    "#DBEAFE": "#3F4B5D",
    "#BFDBFE": "#3D4D66",
    "#D4D4D4": "#52525B",
    "#D1D5DB": "#52525B",
    "#E5E5E5": "#2E2E32",
    "#E5E7EB": "#3F3F46",
    "#F3F4F6": "#3F3F46",
    "#9CA3AF": "#71717A",
}
_STYLE_COLOR = re.compile(
    r"(background-color|selection-background-color|color|border(?:-[\w-]+)?)"
    r"(\s*:\s*)([^;]+)(;)",
    re.IGNORECASE,
)
_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


def current_theme() -> str:
    """Return the theme that was last applied with :func:`apply_theme`."""
    return _current_theme


def load_theme() -> str:
    """Return the saved appearance, defaulting to the dark workspace theme."""
    from PySide6.QtCore import QSettings

    value = QSettings("DharshanPalani", "FlutterToolkit").value(
        "appearance/theme",
        DARK_THEME,
        type=str,
    )
    return value if value in (LIGHT_THEME, DARK_THEME) else DARK_THEME


def save_theme(theme: str) -> None:
    if theme not in (LIGHT_THEME, DARK_THEME):
        raise ValueError(f"Unsupported theme: {theme}")
    from PySide6.QtCore import QSettings

    QSettings("DharshanPalani", "FlutterToolkit").setValue(
        "appearance/theme",
        theme,
    )


def set_widget_stylesheet(widget: QWidget, stylesheet: str) -> None:
    widget.setProperty("_flutterToolkitLightStyle", stylesheet)
    themed_stylesheet = (
        dark_stylesheet(stylesheet)
        if _current_theme == DARK_THEME
        else stylesheet
    )
    widget.setProperty("_flutterToolkitAppliedStyle", themed_stylesheet)
    widget.setStyleSheet(themed_stylesheet)


def apply_theme(
    app: QApplication,
    theme: str,
    root: QWidget | None = None,
) -> None:
    if theme not in (LIGHT_THEME, DARK_THEME):
        raise ValueError(f"Unsupported theme: {theme}")

    global _current_theme
    _current_theme = theme
    app.setPalette(_palette_for(theme))
    app.setStyleSheet(_stylesheet_for(theme))

    roots = [root] if root is not None else app.topLevelWidgets()
    for widget in roots:
        _apply_widget_theme(widget, theme)


def dark_stylesheet(stylesheet: str) -> str:
    def replace_declaration(match):
        property_name = match.group(1).lower()
        value = match.group(3)

        if property_name in ("background-color", "selection-background-color"):
            colors = _DARK_BACKGROUNDS
        elif property_name == "color":
            colors = _DARK_TEXT
        elif property_name.startswith("border"):
            colors = _DARK_BORDERS

        value = _HEX_COLOR.sub(
            lambda color: colors.get(color.group(0).upper(), color.group(0)),
            value,
        )
        return f"{match.group(1)}{match.group(2)}{value}{match.group(4)}"

    return _STYLE_COLOR.sub(replace_declaration, stylesheet)


def _apply_widget_theme(widget: QWidget, theme: str) -> None:
    current_stylesheet = widget.styleSheet()
    source_stylesheet = widget.property("_flutterToolkitLightStyle")
    applied_stylesheet = widget.property("_flutterToolkitAppliedStyle")

    if source_stylesheet is None or current_stylesheet != applied_stylesheet:
        source_stylesheet = current_stylesheet
        widget.setProperty("_flutterToolkitLightStyle", source_stylesheet)

    themed_stylesheet = (
        dark_stylesheet(source_stylesheet)
        if theme == DARK_THEME
        else source_stylesheet
    )
    if current_stylesheet != themed_stylesheet:
        widget.setStyleSheet(themed_stylesheet)
    widget.setProperty("_flutterToolkitAppliedStyle", themed_stylesheet)

    for child in widget.children():
        if isinstance(child, QWidget):
            _apply_widget_theme(child, theme)


def _palette_for(theme: str) -> QPalette:
    palette = QPalette()
    if theme == DARK_THEME:
        colors = {
            QPalette.ColorRole.Window: "#18181B",
            QPalette.ColorRole.WindowText: "#E4E4E7",
            QPalette.ColorRole.Base: "#18181B",
            QPalette.ColorRole.AlternateBase: "#27272A",
            QPalette.ColorRole.Text: "#E4E4E7",
            QPalette.ColorRole.Button: "#27272A",
            QPalette.ColorRole.ButtonText: "#E4E4E7",
            QPalette.ColorRole.ToolTipBase: "#27272A",
            QPalette.ColorRole.ToolTipText: "#F4F4F5",
            QPalette.ColorRole.Highlight: "#2563EB",
            QPalette.ColorRole.HighlightedText: "#FFFFFF",
        }
    else:
        colors = {
            QPalette.ColorRole.Window: "#FFFFFF",
            QPalette.ColorRole.WindowText: "#171717",
            QPalette.ColorRole.Base: "#FFFFFF",
            QPalette.ColorRole.AlternateBase: "#F9FAFB",
            QPalette.ColorRole.Text: "#171717",
            QPalette.ColorRole.Button: "#F3F4F6",
            QPalette.ColorRole.ButtonText: "#171717",
            QPalette.ColorRole.ToolTipBase: "#171717",
            QPalette.ColorRole.ToolTipText: "#FFFFFF",
            QPalette.ColorRole.Highlight: "#2563EB",
            QPalette.ColorRole.HighlightedText: "#FFFFFF",
        }
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    return palette


def _stylesheet_for(theme: str) -> str:
    if theme == DARK_THEME:
        return """
            QWidget {
                background-color: #18181B;
                color: #E4E4E7;
                font-family: "Segoe UI";
            }
            QMessageBox {
                background-color: #202024;
                color: #E4E4E7;
            }
            QMessageBox QLabel {
                background-color: transparent;
                color: #E4E4E7;
                font-size: 13px;
            }
            QMessageBox QPushButton {
                min-width: 78px;
                min-height: 32px;
                padding: 4px 14px;
            }
            QToolTip {
                background-color: #27272A;
                color: #F4F4F5;
                border: 1px solid #52525B;
                padding: 4px 8px;
                font-size: 11px;
            }
            QPushButton {
                background-color: #2563EB;
                color: white;
                border: none;
                border-radius: 6px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1D4ED8; }
            QPushButton:pressed { background-color: #1E40AF; }
            QPushButton:disabled {
                background-color: #526C9E;
                color: white;
            }
            QPushButton#secondaryButton {
                background-color: #2A2A30;
                color: #D4D4D8;
            }
            QPushButton#secondaryButton:hover { background-color: #3F3F46; }
            QLineEdit {
                background-color: #202024;
                border: 1px solid #52525B;
                border-radius: 6px;
                padding: 0px 11px;
                color: #E4E4E7;
                font-size: 13px;
                selection-background-color: #2563EB;
            }
            QLineEdit:focus { border: 1px solid #2563EB; }
            QProgressBar {
                background-color: #2A2A30;
                border: none;
                border-radius: 5px;
                height: 9px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #2563EB;
                border-radius: 5px;
            }
            QComboBox {
                background-color: #202024;
                color: #E4E4E7;
                border: 1px solid #52525B;
                border-radius: 5px;
                padding: 7px 10px;
            }
            QComboBox QAbstractItemView {
                background-color: #202024;
                color: #E4E4E7;
                selection-background-color: #2D4260;
            }
        """

    return """
        QWidget {
            background-color: #FFFFFF;
            color: #171717;
            font-family: "Segoe UI";
        }
        QMessageBox {
            background-color: #FFFFFF;
            color: #171717;
        }
        QMessageBox QLabel {
            background-color: transparent;
            color: #171717;
            font-size: 13px;
        }
        QMessageBox QPushButton {
            min-width: 78px;
            min-height: 32px;
            padding: 4px 14px;
        }
        QToolTip {
            background-color: #171717;
            color: #FFFFFF;
            border: 1px solid #404040;
            padding: 4px 8px;
            font-size: 11px;
        }
        QPushButton {
            background-color: #2563EB;
            color: white;
            border: none;
            border-radius: 6px;
            font-size: 13px;
            font-weight: bold;
        }
        QPushButton:hover { background-color: #1D4ED8; }
        QPushButton:pressed { background-color: #1E40AF; }
        QPushButton:disabled {
            background-color: #93B4F5;
            color: white;
        }
        QPushButton#secondaryButton {
            background-color: #F3F4F6;
            color: #404040;
        }
        QPushButton#secondaryButton:hover { background-color: #E5E7EB; }
        QLineEdit {
            background-color: #FFFFFF;
            border: 1px solid #D4D4D4;
            border-radius: 6px;
            padding: 0px 11px;
            color: #262626;
            font-size: 13px;
            selection-background-color: #2563EB;
        }
        QLineEdit:focus { border: 1px solid #2563EB; }
        QProgressBar {
            background-color: #F3F4F6;
            border: none;
            border-radius: 5px;
            height: 9px;
            text-align: center;
        }
        QProgressBar::chunk {
            background-color: #2563EB;
            border-radius: 5px;
        }
        QComboBox {
            background-color: #FFFFFF;
            color: #171717;
            border: 1px solid #D4D4D4;
            border-radius: 5px;
            padding: 7px 10px;
        }
    """
