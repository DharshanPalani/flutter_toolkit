"""Vector icons for the project explorer.

The explorer needs one consistent icon family, so the icons are painted at
runtime instead of shipping a folder full of bitmaps: every icon shares the same
16x16 grid, stroke weight and palette, which keeps the tree visually calm.
"""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

from ui.editor.palette import editor_colors

ICON_SIZE = 16
_SCALE = 2  # painted at 32px so high-DPI screens stay crisp

_GRADLE_NAMES = frozenset(
    {
        "build.gradle",
        "build.gradle.kts",
        "settings.gradle",
        "settings.gradle.kts",
        "gradle.properties",
        "gradlew",
        "gradlew.bat",
    }
)
_PROPERTY_SUFFIXES = frozenset({".properties", ".cfg", ".ini"})
_JAVA_SUFFIXES = frozenset({".java", ".kt", ".kts"})

# The letter inside a document icon; plain text files get a bare page instead.
_LETTERS = {
    "java": "J",
    "xml": "X",
    "gradle": "G",
    "property": "P",
    "file": "",
}


def icon_kind(path: str | Path) -> str:
    """Return the icon family for ``path`` (never ``folder``)."""
    file_path = Path(path)
    name = file_path.name.lower()
    if name in _GRADLE_NAMES:
        return "gradle"
    suffix = file_path.suffix.lower()
    if suffix in _JAVA_SUFFIXES:
        return "java"
    if suffix == ".xml":
        return "xml"
    if suffix in _PROPERTY_SUFFIXES:
        return "property"
    return "file"


def _paint_folder(painter: QPainter, color: QColor, expanded: bool) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    if expanded:
        painter.drawRoundedRect(QRectF(1.5, 3.5, 13.0, 9.5), 1.5, 1.5)
        painter.setBrush(color.lighter(122))
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(1.5, 13.0),
                    QPointF(3.2, 6.2),
                    QPointF(14.5, 6.2),
                    QPointF(12.8, 13.0),
                ]
            )
        )
        return
    painter.drawRoundedRect(QRectF(1.5, 3.5, 6.0, 3.2), 1.0, 1.0)
    painter.drawRoundedRect(QRectF(1.5, 5.0, 13.0, 8.0), 1.5, 1.5)


def _paint_page(painter: QPainter, color: QColor, letter: str) -> None:
    page = QPainterPath()
    page.moveTo(3.0, 1.5)
    page.lineTo(9.0, 1.5)
    page.lineTo(13.0, 5.5)
    page.lineTo(13.0, 14.5)
    page.lineTo(3.0, 14.5)
    page.closeSubpath()
    painter.setPen(QPen(color, 1.1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(page)

    fold = QPainterPath()
    fold.moveTo(9.0, 1.5)
    fold.lineTo(9.0, 5.5)
    fold.lineTo(13.0, 5.5)
    painter.drawPath(fold)

    if not letter:
        return
    font = QFont("Segoe UI")
    font.setPixelSize(7)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(QRectF(2.5, 6.0, 11.0, 8.5), Qt.AlignmentFlag.AlignCenter, letter)


@lru_cache(maxsize=32)
def _icon(kind: str, expanded: bool, dark: bool) -> QIcon:
    colors = editor_colors(dark)
    pixmap = QPixmap(ICON_SIZE * _SCALE, ICON_SIZE * _SCALE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(_SCALE, _SCALE)
    if kind == "folder":
        _paint_folder(painter, QColor(colors["icon_folder"]), expanded)
    else:
        _paint_page(painter, QColor(colors[f"icon_{kind}"]), _LETTERS[kind])
    painter.end()
    pixmap.setDevicePixelRatio(_SCALE)
    return QIcon(pixmap)


def icon_for_path(
    path: str | Path,
    is_dir: bool = False,
    expanded: bool = False,
    dark: bool = False,
) -> QIcon:
    """Return the themed icon for a filesystem entry."""
    kind = "folder" if is_dir else icon_kind(path)
    return _icon(kind, bool(expanded) if is_dir else False, dark)
