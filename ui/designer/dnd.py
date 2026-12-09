"""The drag-and-drop vocabulary the designer speaks.

Two drags exist in the designer: a component carried out of the palette and a view
carried around the preview. Both are MIME types rather than Python objects, because
that is what lets Qt route a drag between widgets - and, later, to another window.

Keeping the names and the packing here means the palette (the source of one), the
preview (the source and the destination of the other) and the tests all agree on
what a drag means without importing each other.
"""

from PySide6.QtCore import QByteArray, QMimeData

# A component dragged out of the palette, e.g. ``Button``.
COMPONENT_MIME = "application/x-android-designer-component"
# A view already in the layout, carried around or between containers.
ELEMENT_MIME = "application/x-android-designer-element"


def component_mime(component_id: str) -> QMimeData:
    """A drag that asks for one more ``component_id``."""
    mime = QMimeData()
    mime.setData(COMPONENT_MIME, QByteArray(component_id.encode("utf-8")))
    mime.setText(component_id)
    return mime


def element_mime(element_id: str) -> QMimeData:
    """A drag that carries the view called ``element_id``."""
    mime = QMimeData()
    mime.setData(ELEMENT_MIME, QByteArray(element_id.encode("utf-8")))
    mime.setText(element_id)
    return mime


def drag_kind(mime: QMimeData | None) -> str | None:
    """``"component"``, ``"element"`` or ``None`` for a drag ``mime`` describes."""
    if mime is None:
        return None
    if mime.hasFormat(COMPONENT_MIME):
        return "component"
    if mime.hasFormat(ELEMENT_MIME):
        return "element"
    return None


def drag_payload(mime: QMimeData | None) -> str:
    """The component name or element identifier a drag carries."""
    kind = drag_kind(mime)
    if kind is None:
        return ""
    raw = mime.data(COMPONENT_MIME if kind == "component" else ELEMENT_MIME)
    return bytes(raw).decode("utf-8", "replace")
