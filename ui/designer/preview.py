"""The designer's centre pane: a mobile-device shaped preview of the layout.

The device is painted, not composed from widgets, so it scales smoothly: ``scale``
fits a 360x800dp screen into the available space, keeps the phone centred and never
magnifies past 100%. The views inside the screen come from the element tree via
:mod:`ui.designer.renderer`, and the preview maps their dp rectangles to widget
coordinates - which is also what turns hit-testing a click into a rectangle lookup.

The preview reports intent, it does not decide anything: a click emits
``selection_requested`` with the element under the pointer (``None`` for empty
space) and the Delete key emits ``delete_requested``. The designer owns the tree,
the selection and the consequences.
"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui.designer.element import LayoutTree
from ui.designer.palette import designer_colors
from ui.designer.renderer import ElementFrame, build_frames, paint_frames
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

# The frame is what gets fitted into the pane, bezel included, so the lit screen
# is exactly DEVICE_WIDTH_DP x DEVICE_HEIGHT_DP dp worth of pixels.
DEVICE_OUTER_WIDTH_DP = DEVICE_WIDTH_DP + 2 * BEZEL_X_DP
DEVICE_OUTER_HEIGHT_DP = DEVICE_HEIGHT_DP + 2 * BEZEL_Y_DP


class DevicePreview(QWidget):
    """Draws the layout inside a centred Android phone frame."""

    selection_requested = Signal(object)
    delete_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerPreview")
        self._dark = current_theme() == DARK_THEME
        self._tree: LayoutTree | None = None
        self._selected_id: str | None = None
        self.setMinimumSize(200, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # State

    def refresh_theme(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    @property
    def dark(self) -> bool:
        return self._dark

    @property
    def scale(self) -> float:
        """Current zoom, where 1.0 is an exact 360x800dp screen."""
        return self._metrics()[2]

    @property
    def tree(self) -> LayoutTree | None:
        """The hierarchy being previewed."""
        return self._tree

    @property
    def selected_id(self) -> str | None:
        """The identifier of the outlined element, if any."""
        return self._selected_id

    def set_tree(self, tree: LayoutTree | None) -> None:
        """Show the elements of ``tree`` on the screen."""
        self._tree = tree
        self.update()

    def set_selected(self, element_id: str | None) -> None:
        """Outline ``element_id``; ``None`` clears the outline."""
        if element_id == self._selected_id:
            return
        self._selected_id = element_id
        self.update()

    def device_rect(self) -> QRectF:
        """The phone frame, bezel included, in widget coordinates."""
        return self._metrics()[0]

    def screen_rect(self) -> QRectF:
        """The lit part of the screen, inside the bezel."""
        return self._metrics()[1]


    # Geometry

    def _metrics(self) -> tuple[QRectF, QRectF, float]:
        available_width = max(1, self.width() - 2 * OUTER_MARGIN)
        available_height = max(1, self.height() - 2 * OUTER_MARGIN)
        scale = min(
            available_width / DEVICE_OUTER_WIDTH_DP,
            available_height / DEVICE_OUTER_HEIGHT_DP,
            MAX_SCALE,
        )
        scale = max(scale, 0.05)
        width = DEVICE_OUTER_WIDTH_DP * scale
        height = DEVICE_OUTER_HEIGHT_DP * scale
        device = QRectF(
            (self.width() - width) / 2.0,
            (self.height() - height) / 2.0,
            width,
            height,
        )
        bezel_x = BEZEL_X_DP * scale
        bezel_y = BEZEL_Y_DP * scale
        screen = device.adjusted(bezel_x, bezel_y, -bezel_x, -bezel_y)
        return device, screen, scale

    def content_rect(self) -> QRectF:
        """The dp area the layout is laid out in: screen minus the system bars."""
        return QRectF(
            0.0,
            0.0,
            DEVICE_WIDTH_DP,
            DEVICE_HEIGHT_DP - STATUS_BAR_DP - NAV_BAR_DP,
        )

    def frames(self) -> list[ElementFrame]:
        """Every element of the tree placed in dp, parents before children."""
        content = self.content_rect()
        return build_frames(self._tree, content.width(), content.height())

    def element_rect(self, element_id: str | None) -> QRectF | None:
        """The widget rectangle of ``element_id``; ``None`` when it is not drawn."""
        for frame in self.frames():
            if frame.element.element_id == element_id:
                return self._to_widget(frame.rect)
        return None

    def element_at(self, point: QPointF) -> str | None:
        """The topmost view under ``point``, which is in widget coordinates.

        The root layout is not a hit: it covers the whole screen, so counting it
        would make every click "select the root" and there would be no way to
        click an empty area to clear the selection.
        """
        for frame in reversed(self.frames()):
            if frame.element.is_root:
                continue
            if self._to_widget(frame.rect).contains(point):
                return frame.element.element_id
        return None

    def _to_widget(self, rect: QRectF) -> QRectF:
        """Map a dp rectangle of the content area into widget coordinates."""
        _, screen, scale = self._metrics()
        return QRectF(
            screen.left() + rect.x() * scale,
            screen.top() + (STATUS_BAR_DP + rect.y()) * scale,
            rect.width() * scale,
            rect.height() * scale,
        )

    # Interaction

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        _, screen, _ = self._metrics()
        if screen.contains(event.position()):
            self.selection_requested.emit(self.element_at(event.position()))
        else:
            self.selection_requested.emit(None)
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.delete_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    # Painting

    def paintEvent(self, _event) -> None:
        colors = designer_colors(self._dark)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(colors["canvas_bg"]))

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
        paint_frames(painter, placed, self._dark, self._selected_id, scale)
        painter.restore()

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
