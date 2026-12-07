"""The designer's centre pane: a mobile-device shaped preview of the layout.

Nothing is rendered from XML yet - this stage builds the frame the future canvas
will draw into. The device is painted, not composed from widgets, so it scales
smoothly: ``scale`` fits a 360x800dp screen into the available space, keeps the
phone centred and never magnifies past 100%.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui.designer.palette import designer_colors
from ui.theme import DARK_THEME, current_theme

# Screen size in Android density independent pixels (a Pixel-ish device).
DEVICE_WIDTH_DP = 360
DEVICE_HEIGHT_DP = 800
BEZEL_DP = 10
CORNER_DP = 26
STATUS_BAR_DP = 24
NAV_BAR_DP = 20
OUTER_MARGIN = 24
MAX_SCALE = 1.0


class DevicePreview(QWidget):
    """Draws an empty Android screen inside a centred phone frame."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("designerPreview")
        self._dark = current_theme() == DARK_THEME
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
            available_width / DEVICE_WIDTH_DP,
            available_height / DEVICE_HEIGHT_DP,
            MAX_SCALE,
        )
        scale = max(scale, 0.05)
        width = DEVICE_WIDTH_DP * scale
        height = DEVICE_HEIGHT_DP * scale
        device = QRectF(
            (self.width() - width) / 2.0,
            (self.height() - height) / 2.0,
            width,
            height,
        )
        bezel = BEZEL_DP * scale
        screen = device.adjusted(bezel, bezel, -bezel, -bezel)
        return device, screen, scale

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
        screen_radius = max(1.0, radius - BEZEL_DP * scale)
        painter.drawRoundedRect(screen, screen_radius, screen_radius)

        self._paint_status_bar(painter, screen, scale, colors)
        self._paint_nav_bar(painter, screen, scale, colors)
        painter.end()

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
