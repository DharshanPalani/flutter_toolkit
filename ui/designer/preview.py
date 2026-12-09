"""The designer's centre pane: a mobile-device shaped preview of the layout.

The device is painted, not composed from widgets, so it scales smoothly: ``scale``
fits the chosen screen size into the available space, keeps the phone centred and
never magnifies past 100%. The views inside the screen come from the element tree
via :mod:`ui.designer.renderer`, and the preview maps their dp rectangles to
widget coordinates - which is also what turns hit-testing a click into a
rectangle lookup.

The preview reports intent, it does not decide anything. A click emits
``selection_requested`` with the element under the pointer (``None`` for empty
space), the Delete key emits ``delete_requested``, a view dragged in from the
palette emits ``component_dropped`` and one moved inside the screen emits
``element_dropped``, both with the container and the index they landed on, and
the resize handles emit ``resize_requested`` with the new size in dp. The
designer owns the tree, the selection and the consequences.

Three things are painted on top of the layout and none of them is part of it: the
dashed hover outline, the selection outline with its square resize handles, and
the insertion line a drop would land on. Keeping them out of the renderer is what
keeps the preview honest - what is drawn as the layout is the layout.
"""

from dataclasses import dataclass

from PySide6.QtCore import QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from ui.designer.dnd import drag_kind, drag_payload, element_mime
from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.palette import designer_colors
from ui.designer.properties import PADDING_KEYS
from ui.designer.renderer import (
    ElementFrame,
    build_frames,
    content_rect,
    frame_for,
    paint_frames,
)
from ui.theme import DARK_THEME, current_theme

# Screen size in Android density independent pixels (a Pixel-ish device).
DEVICE_WIDTH_DP = 360
DEVICE_HEIGHT_DP = 800
STATUS_BAR_DP = 24
NAV_BAR_DP = 20
CORNER_DP = 26
OUTER_MARGIN = 24
MAX_SCALE = 1.0

# The frame around the screen. It is deliberately thicker at the top and the
# bottom - like the chin and forehead of a real phone - and that thickness is
# derived from the screen's aspect ratio, so the frame and the screen share it.
BEZEL_X_DP = 8.0
BEZEL_Y_DP = BEZEL_X_DP * DEVICE_HEIGHT_DP / DEVICE_WIDTH_DP

# Interaction metrics, in pixels: they stay constant while the device zooms, so
# a handle is as easy to grab at 40% as at 100%.
HANDLE_PX = 7.0
HANDLE_HIT_PX = 4.0
HANDLE_MIN_PX = 18.0
DROP_LINE_PX = 2.0
TINY_RECT_PX = 14.0
HIT_PADDING_PX = 4.0
RESIZE_MIN_DP = 8.0


@dataclass(frozen=True)
class DeviceSpec:
    """One preview screen size, in density independent pixels."""

    name: str
    width_dp: float
    height_dp: float

    @property
    def label(self) -> str:
        """How the device selector names this screen."""
        return f"{self.name}  {int(self.width_dp)}×{int(self.height_dp)}"


# The sizes the selector offers, smallest first so the list reads like a ladder.
DEVICES: tuple[DeviceSpec, ...] = (
    DeviceSpec("Pixel", DEVICE_WIDTH_DP, DEVICE_HEIGHT_DP),
    DeviceSpec("Compact", 320, 640),
    DeviceSpec("Large", 412, 915),
    DeviceSpec("Tablet", 600, 1024),
)

DEFAULT_DEVICE_INDEX = 0


def device_specs() -> tuple[DeviceSpec, ...]:
    """Return the screen sizes the preview can show, in selector order."""
    return DEVICES


class DevicePreview(QWidget):
    """Draws the layout inside a centred Android phone frame."""

    selection_requested = Signal(object)
    delete_requested = Signal()
    # ``component, parent_id, index`` for a view dragged in from the palette.
    component_dropped = Signal(str, str, int)
    # ``element_id, parent_id, index`` for a view moved inside the screen.
    element_dropped = Signal(str, str, int)
    # ``element_id, width_dp, height_dp`` when a resize gesture ends.
    resize_requested = Signal(str, int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerPreview")
        self._dark = current_theme() == DARK_THEME
        self._tree: LayoutTree | None = None
        self._selected_id: str | None = None
        self._hovered_id: str | None = None
        self._device_index = DEFAULT_DEVICE_INDEX
        self._press: dict | None = None
        self._resize: dict | None = None
        self._drop: tuple[str, int] | None = None
        self._drop_area: QRectF | None = None
        self._drop_line: QRectF | None = None
        self.setMinimumSize(200, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)

    # State

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    @property
    def dark(self) -> bool:
        return self._dark

    @property
    def scale(self) -> float:
        """Current zoom, where 1.0 is one widget pixel per dp."""
        return self._metrics()[2]

    @property
    def zoom_percent(self) -> int:
        """The zoom as the whole percentage the canvas caption shows."""
        return int(round(self.scale * 100))

    @property
    def tree(self) -> LayoutTree | None:
        """The hierarchy being previewed."""
        return self._tree

    @property
    def selected_id(self) -> str | None:
        """The identifier of the outlined element, if any."""
        return self._selected_id

    @property
    def hovered_id(self) -> str | None:
        """The identifier of the element under the pointer, if any."""
        return self._hovered_id

    @property
    def device(self) -> DeviceSpec:
        """The screen size currently shown."""
        return DEVICES[self._device_index]

    @property
    def device_index(self) -> int:
        return self._device_index

    @property
    def screen_width_dp(self) -> float:
        return self.device.width_dp

    @property
    def screen_height_dp(self) -> float:
        return self.device.height_dp

    def device_labels(self) -> list[str]:
        """The entries the device selector shows, in order."""
        return [spec.label for spec in DEVICES]

    def set_device(self, device: int | DeviceSpec | str) -> bool:
        """Show another screen size: an index, a spec or one of its names."""
        index = self._device_index_of(device)
        if index is None or index == self._device_index:
            return False
        self._device_index = index
        self._clear_gestures()
        self.update()
        return True

    def _device_index_of(self, device: int | DeviceSpec | str) -> int | None:
        """The selector position of ``device``, or ``None`` when it is unknown."""
        if isinstance(device, DeviceSpec):
            return DEVICES.index(device) if device in DEVICES else None
        if isinstance(device, int) and not isinstance(device, bool):
            return device if 0 <= device < len(DEVICES) else None
        for index, spec in enumerate(DEVICES):
            if device in (spec.name, spec.label):
                return index
        return None

    def set_tree(self, tree: LayoutTree | None) -> None:
        """Show the elements of ``tree`` on the screen."""
        self._tree = tree
        self._clear_gestures()
        self.update()

    def set_selected(self, element_id: str | None) -> None:
        """Outline ``element_id``; ``None`` clears the outline."""
        if element_id == self._selected_id:
            return
        self._selected_id = element_id
        self._resize = None
        self.update()

    def set_hovered(self, element_id: str | None) -> None:
        """Draw the hover outline around ``element_id``."""
        if element_id == self._hovered_id:
            return
        self._hovered_id = element_id
        self.update()

    def device_rect(self) -> QRectF:
        """The phone frame, bezel included, in widget coordinates."""
        return self._metrics()[0]

    def screen_rect(self) -> QRectF:
        """The lit part of the screen, inside the bezel."""
        return self._metrics()[1]

    def caption(self) -> str:
        """The line drawn above the device: its size and the current zoom."""
        device = self.device
        return (
            f"{device.name}  ·  {int(device.width_dp)} × {int(device.height_dp)} dp"
            f"  ·  {self.zoom_percent}%"
        )


    # Geometry

    def _metrics(self) -> tuple[QRectF, QRectF, float]:
        device = self.device
        # The bezel is derived from the screen, so every size looks like the same
        # phone seen at a different scale instead of a different phone.
        bezel_x = BEZEL_X_DP
        bezel_y = BEZEL_X_DP * device.height_dp / device.width_dp
        outer_width = device.width_dp + 2 * bezel_x
        outer_height = device.height_dp + 2 * bezel_y

        available_width = max(1, self.width() - 2 * OUTER_MARGIN)
        available_height = max(1, self.height() - 2 * OUTER_MARGIN)
        scale = min(
            available_width / outer_width,
            available_height / outer_height,
            MAX_SCALE,
        )
        scale = max(scale, 0.05)
        width = outer_width * scale
        height = outer_height * scale
        frame = QRectF(
            (self.width() - width) / 2.0,
            (self.height() - height) / 2.0,
            width,
            height,
        )
        screen = frame.adjusted(
            bezel_x * scale,
            bezel_y * scale,
            -bezel_x * scale,
            -bezel_y * scale,
        )
        return frame, screen, scale

    def content_rect(self) -> QRectF:
        """The dp area the layout is laid out in: screen minus the system bars."""
        return QRectF(
            0.0,
            0.0,
            self.device.width_dp,
            self.device.height_dp - STATUS_BAR_DP - NAV_BAR_DP,
        )

    def frames(self) -> list[ElementFrame]:
        """Every element of the tree placed in dp, parents before children."""
        content = self.content_rect()
        return build_frames(self._tree, content.width(), content.height())

    def element_rect(self, element_id: str | None) -> QRectF | None:
        """The widget rectangle of ``element_id``; ``None`` when it is not drawn."""
        frame = frame_for(self.frames(), element_id)
        return None if frame is None else self._to_widget(frame.rect)

    def element_at(self, point: QPointF, top_level: bool = False) -> str | None:
        """The topmost view under ``point``, which is in widget coordinates.

        The root layout is not a hit: it covers the whole screen, so counting it
        would make every click "select the root" and there would be no way to
        click an empty area to clear the selection.

        ``top_level`` asks for the outermost container instead, which is how
        Alt+click reaches the layout that holds a small view. A view only a few
        pixels across is also hit just outside its bounds, so a 20dp tall text
        does not have to be hit exactly.
        """
        frames = self.frames()
        if top_level:
            for frame in frames:
                if not frame.element.is_root and self._hit_rect(frame).contains(point):
                    return frame.element.element_id
            return None
        for frame in reversed(frames):
            if frame.element.is_root:
                continue
            if self._hit_rect(frame).contains(point):
                return frame.element.element_id
        return None

    def _hit_rect(self, frame: ElementFrame) -> QRectF:
        """The rectangle a click on ``frame`` counts for."""
        rect = self._to_widget(frame.rect)
        if rect.width() < TINY_RECT_PX or rect.height() < TINY_RECT_PX:
            rect = rect.adjusted(
                -HIT_PADDING_PX, -HIT_PADDING_PX, HIT_PADDING_PX, HIT_PADDING_PX
            )
        return rect

    def _to_widget(self, rect: QRectF) -> QRectF:
        """Map a dp rectangle of the content area into widget coordinates."""
        _, screen, scale = self._metrics()
        return QRectF(
            screen.left() + rect.x() * scale,
            screen.top() + (STATUS_BAR_DP + rect.y()) * scale,
            rect.width() * scale,
            rect.height() * scale,
        )

    # Selection handles

    def resize_handles(self, element_id: str | None = None) -> dict[str, QRectF]:
        """The four corner handles of the selection, in widget coordinates.

        A view smaller than a handle is not resizable by hand - dragging a 17px
        square would move the pointer further than the view is wide - so it simply
        has no handles and the properties panel stays the way to size it.
        """
        target = self._selected_id if element_id is None else element_id
        rect = self.element_rect(target)
        if rect is None:
            return {}
        if rect.width() < HANDLE_MIN_PX or rect.height() < HANDLE_MIN_PX:
            return {}
        half = HANDLE_PX / 2.0
        corners = {
            "top_left": rect.topLeft(),
            "top_right": rect.topRight(),
            "bottom_left": rect.bottomLeft(),
            "bottom_right": rect.bottomRight(),
        }
        return {
            name: QRectF(point.x() - half, point.y() - half, HANDLE_PX, HANDLE_PX)
            for name, point in corners.items()
        }

    def handle_at(self, point: QPointF) -> str | None:
        """The name of the resize handle under ``point``, if any."""
        for name, rect in self.resize_handles().items():
            if rect.adjusted(
                -HANDLE_HIT_PX, -HANDLE_HIT_PX, HANDLE_HIT_PX, HANDLE_HIT_PX
            ).contains(point):
                return name
        return None

    @property
    def pending_size(self) -> tuple[int, int] | None:
        """The size a running resize gesture would commit, in dp."""
        if self._resize is None:
            return None
        return (
            int(round(self._resize["width_dp"])),
            int(round(self._resize["height_dp"])),
        )

    # Drop target

    @property
    def drop_target(self) -> tuple[str, int] | None:
        """Where a drop would land right now: the container and the index."""
        return self._drop

    def drop_indicator(self) -> QRectF | None:
        """The widget rectangle of the insertion line shown while dragging."""
        return self._drop_line

    def drop_area(self) -> QRectF | None:
        """The widget rectangle of the container a drop would go into."""
        return self._drop_area

    def _mime_kind(self, mime: QMimeData) -> str | None:
        """Which kind of drag ``mime`` carries, if it is one of ours."""
        return drag_kind(mime)

    def _mime_text(self, mime: QMimeData) -> str:
        """The component name or element id inside a drag ``mime`` carries."""
        return drag_payload(mime)

    def _can_drop_into(self, container: LayoutElement, dragged: str | None) -> bool:
        """True when ``container`` may receive the dragged view."""
        if not container.is_container:
            return False
        if dragged is None or self._tree is None:
            return True
        element = self._tree.find(dragged)
        if element is None:
            return True
        # A view cannot be dropped into itself or into one of its own children:
        # that would turn the hierarchy into a loop. Dropping it into a parent or
        # a sibling is exactly what a reorder is, so those stay allowed.
        return not element.contains(container)

    def _container_at(self, point: QPointF, dragged: str | None) -> LayoutElement | None:
        """The innermost container that would accept a drop at ``point``."""
        if self._tree is None:
            return None
        for frame in reversed(self.frames()):
            if frame.element.is_root:
                continue
            if not self._hit_rect(frame).contains(point):
                continue
            # A click lands on a leaf; the drop goes into the nearest layout
            # above it, which is the only thing that can hold a view.
            element: LayoutElement | None = frame.element
            while element is not None and not element.is_root:
                if self._can_drop_into(element, dragged):
                    return element
                element = element.parent
        root = self._tree.root
        return root if self._can_drop_into(root, dragged) else None

    def _insertion_index(
        self,
        container: LayoutElement,
        point: QPointF,
        frames: list[ElementFrame],
    ) -> int:
        """Where among its children ``container`` would place a dropped view."""
        children = container.children
        if not children or container.component == "FrameLayout":
            # A frame layout stacks, so a new view goes on top of the others.
            return len(children)
        horizontal = container.property("orientation", "vertical") == "horizontal"
        for index, child in enumerate(children):
            rect = self._frame_rect(frames, child)
            if rect is None:
                continue
            middle = rect.center().x() if horizontal else rect.center().y()
            edge = point.x() if horizontal else point.y()
            if edge < middle:
                return index
        return len(children)

    def _frame_rect(
        self,
        frames: list[ElementFrame],
        element: LayoutElement,
    ) -> QRectF | None:
        """The widget rectangle of ``element`` inside ``frames``."""
        frame = frame_for(frames, element.element_id)
        return None if frame is None else self._to_widget(frame.rect)

    def _insertion_line(
        self,
        container: LayoutElement,
        index: int,
        frames: list[ElementFrame],
    ) -> QRectF:
        """The widget rectangle of the line a drop before ``index`` draws."""
        frame = frame_for(frames, container.element_id)
        if frame is None:
            return QRectF()
        inner = self._to_widget(self._padded_rect(container, frame.rect))
        children = container.children
        before = self._frame_rect(frames, children[index]) if index < len(children) else None
        after = self._frame_rect(frames, children[index - 1]) if index > 0 else None
        if container.property("orientation", "vertical") == "horizontal":
            if before is not None:
                x = before.left()
            elif after is not None:
                x = after.right()
            else:
                x = inner.left()
            return QRectF(
                x - DROP_LINE_PX / 2.0,
                inner.top(),
                DROP_LINE_PX,
                max(inner.height(), DROP_LINE_PX),
            )
        if before is not None:
            y = before.top()
        elif after is not None:
            y = after.bottom()
        else:
            y = inner.top()
        return QRectF(
            inner.left(),
            y - DROP_LINE_PX / 2.0,
            max(inner.width(), DROP_LINE_PX),
            DROP_LINE_PX,
        )

    def _padded_rect(self, container: LayoutElement, rect: QRectF) -> QRectF:
        """The dp area ``container`` lays its children out in."""
        start, top, end, bottom = (
            float(container.property(key, 0) or 0) for key in PADDING_KEYS
        )
        inset = content_rect(rect, start, top, end, bottom)
        return inset if not inset.isNull() else QRectF(rect)

    def _update_drop(self, point: QPointF, dragged: str | None = None) -> bool:
        """Recompute the drop target for ``point``; ``False`` when it is not one."""
        self._drop = None
        self._drop_area = None
        self._drop_line = None
        if self._tree is None:
            return False
        _, screen, _ = self._metrics()
        if not screen.contains(point):
            return False
        container = self._container_at(point, dragged)
        if container is None:
            return False
        frames = self.frames()
        frame = frame_for(frames, container.element_id)
        if frame is None:
            return False
        index = self._insertion_index(container, point, frames)
        self._drop = (container.element_id, index)
        inner = frame.rect if container.is_root else self._padded_rect(container, frame.rect)
        self._drop_area = self._to_widget(inner)
        self._drop_line = self._insertion_line(container, index, frames)
        return True

    def _clear_drop(self, update: bool = True) -> None:
        """Forget the drop target, and repaint unless the caller will."""
        self._drop = None
        self._drop_area = None
        self._drop_line = None
        if update:
            self.update()

    def _clear_gestures(self) -> None:
        """Forget whatever hover, press, resize or drop was in progress."""
        self._press = None
        self._resize = None
        self._hovered_id = None
        self._clear_drop(update=False)


    # Pointer and keyboard

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        point = event.position()
        handle = self.handle_at(point)
        if handle is not None:
            self._begin_resize(handle, point)
            event.accept()
            return
        _, screen, _ = self._metrics()
        if not screen.contains(point):
            self.selection_requested.emit(None)
            event.accept()
            return
        # Alt picks the container a small view sits in, which is the only way to
        # reach a layout that is completely covered by its own children.
        top_level = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        element_id = self.element_at(point, top_level=top_level)
        self._press = {
            "point": QPointF(point),
            "element": element_id,
            "dragged": False,
        }
        self.selection_requested.emit(element_id)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        point = event.position()
        if self._resize is not None:
            self._update_resize(point)
            event.accept()
            return
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if not self._press["dragged"] and self._drag_distance(event) > (
                QApplication.startDragDistance()
            ):
                self._press["dragged"] = True
                self._start_drag(self._press["element"])
            event.accept()
            return
        self.set_hovered(self.element_at(point))
        self._update_cursor(point)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        if self._resize is not None:
            self._commit_resize()
        self._press = None
        self._update_cursor(event.position())
        event.accept()

    def leaveEvent(self, event) -> None:
        self.set_hovered(None)
        self.unsetCursor()
        super().leaveEvent(event)

    def _drag_distance(self, event) -> float:
        """How far the pointer travelled since it was pressed, in pixels."""
        if self._press is None:
            return 0.0
        delta = event.position() - self._press["point"]
        return max(abs(delta.x()), abs(delta.y()))

    def _start_drag(self, element_id: str | None) -> None:
        """Carry ``element_id`` away, to be dropped where the preview accepts it."""
        element = None if self._tree is None else self._tree.find(element_id)
        if element is None or element.is_root:
            return
        mime = element_mime(element.element_id)
        drag = QDrag(self)
        drag.setMimeData(mime)
        rect = self.element_rect(element.element_id)
        if rect is not None and rect.width() >= 2 and rect.height() >= 2:
            pixmap = self.grab(rect.toRect())
            if not pixmap.isNull():
                drag.setPixmap(pixmap)
                drag.setHotSpot((rect.center() - rect.topLeft()).toPoint())
        drag.exec(Qt.DropAction.MoveAction)
        self._clear_drop()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.delete_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


    # Resizing

    def _begin_resize(self, handle: str, point: QPointF) -> None:
        """Remember what a resize gesture started from."""
        frame = frame_for(self.frames(), self._selected_id)
        if frame is None:
            return
        self._resize = {
            "element": self._selected_id,
            "handle": handle,
            "start": QPointF(point),
            "rect": QRectF(frame.rect),
            "width_dp": frame.rect.width(),
            "height_dp": frame.rect.height(),
        }
        self.update()

    def _update_resize(self, point: QPointF) -> None:
        """Turn the pointer's travel into a new width and height, in dp."""
        if self._resize is None:
            return
        scale = max(self.scale, 0.0001)
        delta = point - self._resize["start"]
        handle = self._resize["handle"]
        origin = self._resize["rect"]
        dx = delta.x() / scale
        dy = delta.y() / scale
        width = origin.width() + (-dx if "left" in handle else dx)
        height = origin.height() + (-dy if "top" in handle else dy)
        width_limit = max(RESIZE_MIN_DP, self.screen_width_dp)
        height_limit = max(RESIZE_MIN_DP, self.content_rect().height())
        self._resize["width_dp"] = min(max(width, RESIZE_MIN_DP), width_limit)
        self._resize["height_dp"] = min(max(height, RESIZE_MIN_DP), height_limit)
        self.update()

    def _commit_resize(self) -> None:
        """Report the size a finished resize gesture asked for."""
        pending = self._resize
        self._resize = None
        if pending is None:
            return
        width = int(round(pending["width_dp"]))
        height = int(round(pending["height_dp"]))
        self.update()
        if (width, height) == (
            int(round(pending["rect"].width())),
            int(round(pending["rect"].height())),
        ):
            return
        self.resize_requested.emit(str(pending["element"]), width, height)

    def _update_cursor(self, point: QPointF) -> None:
        """Point the cursor at what clicking here would do."""
        handle = self.handle_at(point)
        if handle is not None:
            diagonal = handle in ("top_left", "bottom_right")
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor
                if diagonal
                else Qt.CursorShape.SizeBDiagCursor
            )
            return
        if self.element_at(point) is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            return
        self.unsetCursor()

    # Drag and drop

    def dragEnterEvent(self, event) -> None:
        kind = self._mime_kind(event.mimeData())
        dragged = self._mime_text(event.mimeData()) if kind == "element" else None
        if kind is None or not self._update_drop(event.position(), dragged):
            event.ignore()
            return
        self.update()
        event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        self.dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._clear_drop()
        event.accept()

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        kind = self._mime_kind(mime)
        if kind is None:
            event.ignore()
            return
        payload = self._mime_text(mime)
        dragged = payload if kind == "element" else None
        if not self._update_drop(event.position(), dragged):
            self._clear_drop()
            event.ignore()
            return
        target = self._drop
        self._clear_drop(update=False)
        event.acceptProposedAction()
        if target is None:
            return
        parent_id, index = target
        if kind == "component":
            self.component_dropped.emit(payload, parent_id, index)
        else:
            self.element_dropped.emit(payload, parent_id, index)

    # Painting

    def paintEvent(self, _event) -> None:
        colors = designer_colors(self._dark)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(colors["canvas_bg"]))
        self._paint_caption(painter, colors)

        device, screen, scale = self._metrics()
        radius = CORNER_DP * scale

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 46))
        painter.drawRoundedRect(device.translated(0, 4 * scale), radius, radius)

        painter.setBrush(QColor(colors["device_frame"]))
        painter.drawRoundedRect(device, radius, radius)

        painter.setBrush(QColor(colors["device_screen"]))
        screen_radius = max(1.0, radius - BEZEL_X_DP * scale)
        painter.drawRoundedRect(screen, screen_radius, screen_radius)

        self._paint_components(painter, screen, scale)
        self._paint_status_bar(painter, screen, scale, colors)
        self._paint_nav_bar(painter, screen, scale, colors)
        self._paint_drop_target(painter, colors)
        self._paint_resize_preview(painter, colors)
        self._paint_handles(painter, colors)
        painter.end()

    def _paint_components(
        self,
        painter: QPainter,
        screen: QRectF,
        scale: float,
    ) -> None:
        """Draw the layout between the status bar and the navigation bar.

        Painting is clipped to the screen: a layout that grows past the visible
        area is simply cut off, exactly like Android does without a scroll view.
        """
        frames = self.frames()
        if not frames:
            return
        placed = [
            ElementFrame(frame.element, self._to_widget(frame.rect))
            for frame in frames
        ]
        painter.save()
        painter.setClipRect(screen)
        paint_frames(
            painter,
            placed,
            self._dark,
            self._selected_id,
            scale,
            self._hovered_id,
        )
        painter.restore()

    def _paint_caption(self, painter: QPainter, colors: dict) -> None:
        """Name the screen and the zoom above the device, when there is room."""
        if self.device_rect().top() < 18:
            return
        font = QFont("Segoe UI")
        font.setPixelSize(10)
        painter.setFont(font)
        painter.setPen(QColor(colors["canvas_caption"]))
        painter.drawText(
            QRectF(OUTER_MARGIN, 6, max(0.0, self.width() - 2 * OUTER_MARGIN), 14),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.caption(),
        )

    def _paint_drop_target(self, painter: QPainter, colors: dict) -> None:
        """Tint the container a drop would go into and draw the insertion line."""
        if self._drop_area is not None:
            tint = QColor(colors["drop_target"])
            tint.setAlpha(150)
            painter.fillRect(self._drop_area, tint)
        line = self._drop_line
        if line is None or line.isNull():
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["drop_indicator"]))
        painter.drawRect(line)
        # A dot at each end says "the view lands exactly here".
        if line.width() > line.height():
            ends = (
                QPointF(line.left(), line.center().y()),
                QPointF(line.right(), line.center().y()),
            )
        else:
            ends = (
                QPointF(line.center().x(), line.top()),
                QPointF(line.center().x(), line.bottom()),
            )
        for end in ends:
            painter.drawEllipse(end, DROP_LINE_PX, DROP_LINE_PX)

    def _paint_resize_preview(self, painter: QPainter, colors: dict) -> None:
        """Show the rectangle a running resize gesture will produce."""
        if self._resize is None:
            return
        scale = max(self.scale, 0.0001)
        origin = self._to_widget(self._resize["rect"])
        preview = QRectF(
            origin.left(),
            origin.top(),
            self._resize["width_dp"] * scale,
            self._resize["height_dp"] * scale,
        )
        tint = QColor(colors["handle_border"])
        tint.setAlpha(26)
        painter.fillRect(preview, tint)
        pen = QPen(QColor(colors["handle_border"]), 1.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(preview)
        pending = self.pending_size
        if pending is not None:
            _paint_badge(painter, preview, f"{pending[0]} × {pending[1]} dp", colors)

    def _paint_handles(self, painter: QPainter, colors: dict) -> None:
        """Draw the square handles that make the selection resizable."""
        handles = self.resize_handles()
        if not handles:
            return
        painter.setPen(QPen(QColor(colors["handle_border"]), 1.0))
        painter.setBrush(QColor(colors["handle_fill"]))
        for rect in handles.values():
            painter.drawRect(rect)

    def _paint_status_bar(
        self,
        painter: QPainter,
        screen: QRectF,
        scale: float,
        colors: dict,
    ) -> None:
        height = STATUS_BAR_DP * scale
        if height < 8:
            return
        bar = QRectF(screen.left(), screen.top(), screen.width(), height)

        font = QFont("Segoe UI")
        font.setPixelSize(max(7, int(9 * scale)))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(colors["device_text"]))
        painter.drawText(
            QRectF(
                bar.left() + 12 * scale,
                bar.top(),
                bar.width() * 0.5,
                bar.height(),
            ),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            "12:30",
        )

        icon_pen = QPen(QColor(colors["device_text"]), max(1.0, 1.1 * scale))
        icon_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(icon_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        right = bar.right() - 12 * scale
        center_y = bar.center().y()

        # Battery: a small rounded cell with a filled bar inside.
        cell = QRectF(
            right - 11 * scale, center_y - 4 * scale, 11 * scale, 8 * scale
        )
        painter.drawRoundedRect(cell, 2.0, 2.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["device_text"]))
        painter.drawRect(
            QRectF(
                cell.left() + 1.5 * scale,
                cell.top() + 1.5 * scale,
                5.0 * scale,
                5.0 * scale,
            )
        )
        painter.setPen(icon_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Wi-Fi: two nested arcs above a dot.
        wifi_center = QPointF(right - 27 * scale, center_y + 3.5 * scale)
        painter.drawArc(
            QRectF(
                wifi_center.x() - 6 * scale,
                wifi_center.y() - 6 * scale,
                12 * scale,
                12 * scale,
            ),
            45 * 16,
            90 * 16,
        )
        painter.drawArc(
            QRectF(
                wifi_center.x() - 3 * scale,
                wifi_center.y() - 3 * scale,
                6 * scale,
                6 * scale,
            ),
            45 * 16,
            90 * 16,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["device_text"]))
        painter.drawEllipse(wifi_center, 1.1 * scale, 1.1 * scale)

    def _paint_nav_bar(
        self,
        painter: QPainter,
        screen: QRectF,
        scale: float,
        colors: dict,
    ) -> None:
        height = NAV_BAR_DP * scale
        if height < 6:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["device_nav"]))
        pill = QRectF(
            screen.center().x() - 44 * scale,
            screen.bottom() - height / 2.0 - 1.6 * scale,
            88 * scale,
            3.2 * scale,
        )
        painter.drawRoundedRect(pill, pill.height() / 2.0, pill.height() / 2.0)


def _paint_badge(
    painter: QPainter,
    rect: QRectF,
    text: str,
    colors: dict,
) -> None:
    """A small accent label with ``text``, centred above ``rect``."""
    font = QFont("Segoe UI")
    font.setPixelSize(10)
    font.setBold(True)
    painter.setFont(font)
    metrics = painter.fontMetrics()
    width = metrics.horizontalAdvance(text) + 12.0
    height = metrics.height() + 4.0
    top = rect.top() - height - 4.0
    if top < 0:
        top = rect.top() + 4.0
    badge = QRectF(rect.center().x() - width / 2.0, top, width, height)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors["handle_border"]))
    painter.drawRoundedRect(badge, 3.0, 3.0)
    painter.setPen(QColor(colors["device_screen"]))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

