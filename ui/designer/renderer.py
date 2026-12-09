"""Geometry and paint for the views drawn on the device screen.

The renderer is a pure function of :mod:`ui.designer.element`: :func:`build_frames`
walks the hierarchy and gives every element a rectangle in density independent
pixels, and :func:`paint_frames` draws rectangles so they resemble their Android
counterparts. Nothing here stores state, so the preview is free to rescale the
device on every resize and an edited property is visible on the next repaint - the
element tree stays the single source of truth for what the layout contains.

Every measurement a view draws from - its size, margins, padding, text, colour,
orientation - is read from the element's properties, so the panel never needs to
know how a property becomes pixels.

Frames handed to :func:`paint_frames` are already in the widget coordinates of the
preview; ``scale`` is the device zoom and is only used to turn the dp metrics of
the drawing itself - corner radii, font sizes, padding - into pixels.
"""

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from ui.designer.components import (
    GLYPH_BUTTON,
    GLYPH_IMAGE,
    GLYPH_INPUT,
    GLYPH_SCROLL,
    ComponentSpec,
    component_by_id,
)
from ui.designer.element import LayoutElement, LayoutTree
from ui.designer.palette import designer_colors
from ui.designer.properties import (
    DIMENSION_DP,
    MARGIN_KEYS,
    MATCH_PARENT,
    PADDING_KEYS,
    is_color,
    parse_dimension,
)

# Default layout metrics, in dp, shared by every view.
ITEM_SPACING_DP = 8.0
CONTAINER_PADDING_DP = 8.0
TEXT_PADDING_DP = 10.0
CONTAINER_RADIUS_DP = 3.0
COMPONENT_RADIUS_DP = 4.0
TEXT_SIZE_DP = 14.0
BUTTON_TEXT_SIZE_DP = 13.0
LABEL_SIZE_DP = 10.0
SCROLLBAR_WIDTH_DP = 3.0

# How much of the placeholder an ImageView's picture would cover, per scale type.
# It is a stand-in for the real scaling, which needs a real drawable.
IMAGE_FILL_RATIOS = {
    "fitXY": 0.8,
    "centerCrop": 0.62,
    "centerInside": 0.5,
    "fitCenter": 0.45,
    "center": 0.3,
}

# Hairlines are drawn in pixels so they stay crisp at any zoom.
HAIRLINE_PX = 1.0
SELECTION_PX = 1.5

# Sample content, so a freshly added view does not look broken.
TEXT_SAMPLE = "TextView"
INPUT_HINT = "Text"
BUTTON_LABEL = "Button"

# Two characters that stand in for a masked password field.
PASSWORD_MASK = "\u25cf"


@dataclass(frozen=True)
class ElementFrame:
    """One element placed on the canvas: the model plus its rectangle in dp."""

    element: LayoutElement
    rect: QRectF


def build_frames(
    tree: LayoutTree | None,
    width_dp: float,
    height_dp: float,
) -> list[ElementFrame]:
    """Place every element of ``tree`` inside a ``width_dp`` x ``height_dp`` area.

    The list is ordered the way it must be painted: parents before their children,
    siblings in the order they were added.
    """
    if tree is None or width_dp <= 0 or height_dp <= 0:
        return []
    root = tree.root
    width, height = _size_of(root, width_dp, height_dp)
    root_frame = ElementFrame(root, QRectF(0.0, 0.0, width, height))
    frames = [root_frame]
    _place_children(root, root_frame.rect, frames)
    return frames


def _size_of(
    element: LayoutElement,
    available_width: float,
    available_height: float,
) -> tuple[float, float]:
    """Resolve a view's width and height against the space it was given."""
    spec = component_by_id(element.component)
    intrinsic_width = spec.width_dp if spec is not None else available_width
    intrinsic_height = spec.height_dp if spec is not None else available_height
    return (
        _resolve(element.property("width"), available_width, intrinsic_width),
        _resolve(element.property("height"), available_height, intrinsic_height),
    )


def _resolve(value: object, available: float, intrinsic: float) -> float:
    """Turn ``wrap_content``, ``match_parent`` or ``120dp`` into a dp length."""
    dimension = parse_dimension(value)
    if dimension is not None and dimension.kind == MATCH_PARENT:
        return max(0.0, available)
    if dimension is not None and dimension.kind == DIMENSION_DP:
        return max(0.0, min(dimension.value, available))
    # wrap_content, and anything unreadable, keeps the size the catalogue gives.
    return max(0.0, min(intrinsic, available))


def _insets(
    element: LayoutElement,
    keys: tuple[str, ...],
) -> tuple[float, float, float, float]:
    """Read the four dp insets of one view: start, top, end, bottom."""
    start, top, end, bottom = (float(element.property(key, 0) or 0) for key in keys)
    return start, top, end, bottom


def _align(gravity: object, left: float, width: float, length: float) -> float:
    """Place ``length`` inside a ``width`` slot the way Android gravity does."""
    if gravity == "center":
        return left + (width - length) / 2.0
    if gravity == "end":
        return left + width - length
    return left


def _place_children(
    container: LayoutElement,
    rect: QRectF,
    frames: list[ElementFrame],
) -> None:
    """Lay ``container``'s children out inside ``rect``, recursing into layouts.

    A LinearLayout flows down its orientation, a FrameLayout puts every child on
    the same origin and a ScrollView stacks its single child vertically. Each
    child's own size, margins and gravity are read from its properties. Anything
    that does not fit is still placed - the preview clips it - so nothing silently
    vanishes from the hierarchy.
    """
    if not container.is_container:
        return
    start, top, end, bottom = _insets(container, PADDING_KEYS)
    content = content_rect(rect, start, top, end, bottom)
    if content.width() <= 0 or content.height() <= 0:
        return

    horizontal = container.property("orientation", "vertical") == "horizontal"
    gravity = container.property("gravity", "start")
    stacked = container.component == "FrameLayout"
    scroll = container.component == "ScrollView"
    fill_viewport = bool(container.property("fill_viewport", True))

    cursor = content.left() if horizontal else content.top()
    for child in container.children:
        child_spec = component_by_id(child.component)
        if child_spec is None:
            continue
        m_start, m_top, m_end, m_bottom = _insets(child, MARGIN_KEYS)
        if stacked:
            # Every child of a frame layout sits on the same padded origin, only
            # shifted by its own gravity and margins.
            slot = QRectF(
                content.left() + m_start,
                content.top() + m_top,
                max(0.0, content.width() - m_start - m_end),
                max(0.0, content.height() - m_top - m_bottom),
            )
            width, height = _size_of(child, slot.width(), slot.height())
            child_rect = QRectF(
                _align(gravity, slot.left(), slot.width(), width),
                slot.top(),
                width,
                height,
            )
        elif horizontal:
            available_width = max(0.0, content.right() - cursor - m_start - m_end)
            available_height = max(0.0, content.height() - m_top - m_bottom)
            width, height = _size_of(child, available_width, available_height)
            left = cursor + m_start
            child_rect = QRectF(
                left,
                _align(gravity, content.top() + m_top, available_height, height),
                width,
                height,
            )
            cursor = left + width + m_end + ITEM_SPACING_DP
        else:
            available_width = max(0.0, content.width() - m_start - m_end)
            available_height = max(0.0, content.height() - m_top - m_bottom)
            if scroll and not fill_viewport:
                # Without fillViewport a scroll view keeps its child at the
                # height it asks for instead of stretching it to the viewport.
                available_height = child_spec.height_dp
            width, height = _size_of(child, available_width, available_height)
            child_top = cursor + m_top
            child_rect = QRectF(
                _align(gravity, content.left() + m_start, available_width, width),
                child_top,
                width,
                height,
            )
            cursor = child_top + height + m_bottom + ITEM_SPACING_DP

        frames.append(ElementFrame(child, child_rect))
        _place_children(child, child_rect, frames)


def content_rect(
    rect: QRectF,
    start: float = CONTAINER_PADDING_DP,
    top: float = CONTAINER_PADDING_DP,
    end: float = CONTAINER_PADDING_DP,
    bottom: float = CONTAINER_PADDING_DP,
) -> QRectF:
    """The padded area a container lays its children out in."""
    padded = rect.adjusted(start, top, -end, -bottom)
    return padded if padded.width() > 0 and padded.height() > 0 else QRectF()


# Painting


def paint_frames(
    painter: QPainter,
    frames: list[ElementFrame],
    dark: bool,
    selected_id: str | None = None,
    scale: float = 1.0,
    hovered_id: str | None = None,
) -> None:
    """Draw ``frames`` in order, then the hover and selection outlines on top."""
    if not frames:
        return
    colors = designer_colors(dark)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    for frame in frames:
        _paint_element(painter, frame, colors, scale)
    if hovered_id is not None and hovered_id != selected_id:
        hovered = frame_for(frames, hovered_id)
        if hovered is not None:
            _paint_hover(painter, hovered.rect, colors)
    for frame in frames:
        if frame.element.element_id == selected_id:
            _paint_selection(
                painter,
                frame.rect,
                colors,
                frame.element.element_id,
                scale,
            )
            break
    painter.restore()


def frame_for(
    frames: list[ElementFrame],
    element_id: str | None,
) -> ElementFrame | None:
    """The frame of ``element_id``, or ``None`` when it is not placed."""
    for frame in frames:
        if frame.element.element_id == element_id:
            return frame
    return None


def _paint_element(
    painter: QPainter,
    frame: ElementFrame,
    colors: dict[str, str],
    scale: float,
) -> None:
    """Draw one view the way its component kind looks on Android."""
    spec = component_by_id(frame.element.component)
    if spec is None:
        return
    if spec.is_container:
        _paint_container(painter, frame, spec, colors, scale)
    elif spec.glyph == GLYPH_INPUT:
        _paint_input(painter, frame.element, frame.rect, colors, scale)
    elif spec.glyph == GLYPH_BUTTON:
        _paint_button(painter, frame.element, frame.rect, colors, scale)
    elif spec.glyph == GLYPH_IMAGE:
        _paint_image(painter, frame.element, frame.rect, colors, scale)
    else:
        _paint_text(painter, frame.element, frame.rect, colors, scale)


def _paint_text(
    painter: QPainter,
    element: LayoutElement,
    rect: QRectF,
    colors: dict[str, str],
    scale: float,
) -> None:
    """A TextView: its text on the bare screen, placed by its gravity."""
    inner = _inner_rect(element, rect, scale)
    painter.setFont(_font(_length(element, "text_size", TEXT_SIZE_DP), scale))
    painter.setPen(_colour(element.property("text_color")) or QColor(colors["component_text"]))
    painter.drawText(
        inner,
        _alignment(element.property("gravity", "start"))
        | Qt.AlignmentFlag.AlignVCenter,
        _elide(painter, _text(element, "text", TEXT_SAMPLE), inner.width()),
    )


def _paint_input(
    painter: QPainter,
    element: LayoutElement,
    rect: QRectF,
    colors: dict[str, str],
    scale: float,
) -> None:
    """An EditText: a rounded, filled field with its hint inside."""
    radius = COMPONENT_RADIUS_DP * scale
    _fill_rounded(painter, rect, colors["control_fill"], radius)
    _stroke_rounded(painter, rect, colors["control_border"], radius, solid=True)

    hint = input_hint(element)
    inner = _inner_rect(element, rect, scale, extra=TEXT_PADDING_DP)
    painter.setFont(_font(_length(element, "text_size", TEXT_SIZE_DP), scale))
    painter.setPen(QColor(colors["component_hint"]))
    if bool(element.property("single_line", True)):
        painter.drawText(
            inner,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            _elide(painter, hint, inner.width()),
        )
        return
    # A multi-line field wraps its hint into the top of the box instead of
    # centring it on one line, which is how the extra rows become visible.
    flags = int(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    painter.drawText(inner, flags | int(Qt.TextFlag.TextWordWrap), hint)


def input_hint(element: LayoutElement) -> str:
    """The text an EditText draws: its hint, masked when it takes a password.

    Masking keeps one character per hint character, so a password field shows
    how much was typed while never showing what.
    """
    hint = _text(element, "hint", INPUT_HINT)
    if element.property("input_type") == "password":
        return PASSWORD_MASK * len(hint)
    return hint


def _paint_button(
    painter: QPainter,
    element: LayoutElement,
    rect: QRectF,
    colors: dict[str, str],
    scale: float,
) -> None:
    """A Button: the raised, rounded, centred-label stock Android button."""
    radius = COMPONENT_RADIUS_DP * scale
    enabled = bool(element.property("enabled", True))
    fill = "button_fill" if enabled else "button_disabled_fill"
    label_colour = "button_text" if enabled else "button_disabled_text"
    _fill_rounded(painter, rect, colors[fill], radius)
    _stroke_rounded(painter, rect, colors["button_border"], radius, solid=True)

    size = _length(element, "text_size", BUTTON_TEXT_SIZE_DP)
    painter.setFont(_font(size, scale, bold=True))
    painter.setPen(QColor(colors[label_colour]))
    inner = _inner_rect(element, rect, scale, extra=TEXT_PADDING_DP)
    painter.drawText(
        inner,
        Qt.AlignmentFlag.AlignCenter,
        _elide(painter, _text(element, "text", BUTTON_LABEL), inner.width()),
    )


def _paint_image(
    painter: QPainter,
    element: LayoutElement,
    rect: QRectF,
    colors: dict[str, str],
    scale: float,
) -> None:
    """An ImageView: a placeholder with a picture glyph and its description.

    The glyph grows or shrinks with the scale type, which is as close as an empty
    placeholder can get to showing how a real picture would be fitted.
    """
    radius = COMPONENT_RADIUS_DP * scale
    _fill_rounded(painter, rect, colors["image_fill"], radius)
    _stroke_rounded(painter, rect, colors["image_border"], radius, solid=True)

    inner = _inner_rect(element, rect, scale)
    description = _text(element, "content_description", "")
    ratio = IMAGE_FILL_RATIOS.get(
        str(element.property("scale_type", "fitCenter")),
        0.45,
    )
    box = QRectF(inner)
    if description:
        # Keep the bottom rows of the placeholder for the description.
        box.setHeight(max(0.0, inner.height() - LABEL_SIZE_DP * 2.0 * scale))

    size = min(box.width(), box.height()) * ratio
    if size >= 6.0:
        glyph = QRectF(
            box.center().x() - size / 2.0,
            box.center().y() - size / 2.0,
            size,
            size,
        )
        pen = QPen(QColor(colors["image_glyph"]), max(1.0, 1.4 * scale))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(glyph, 1.5 * scale, 1.5 * scale)
        painter.drawLine(
            QPointF(glyph.left() + size * 0.14, glyph.bottom() - size * 0.16),
            QPointF(glyph.left() + size * 0.42, glyph.top() + size * 0.36),
        )
        painter.drawLine(
            QPointF(glyph.left() + size * 0.42, glyph.top() + size * 0.36),
            QPointF(glyph.right() - size * 0.14, glyph.bottom() - size * 0.16),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["image_glyph"]))
        painter.drawEllipse(
            QPointF(glyph.right() - size * 0.26, glyph.top() + size * 0.24),
            size * 0.08,
            size * 0.08,
        )

    if not description or LABEL_SIZE_DP * scale < 5.0:
        return
    caption = QRectF(
        inner.left(),
        inner.bottom() - LABEL_SIZE_DP * 2.0 * scale,
        inner.width(),
        LABEL_SIZE_DP * 2.0 * scale,
    )
    if caption.width() < 8.0 or caption.height() < 6.0:
        return
    painter.setFont(_font(LABEL_SIZE_DP, scale))
    painter.setPen(QColor(colors["container_label"]))
    painter.drawText(
        caption,
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
        _elide(painter, description, caption.width()),
    )


def _paint_container(
    painter: QPainter,
    frame: ElementFrame,
    spec: ComponentSpec,
    colors: dict[str, str],
    scale: float,
) -> None:
    """A layout: a faint surface and a dashed outline showing its bounds.

    The root view is left bare - it fills the screen, so a box around it would
    only be noise - but its name is still shown while it is empty, which is what
    Android Studio does for an empty layout.
    """
    rect = frame.rect
    radius = CONTAINER_RADIUS_DP * scale
    if not frame.element.is_root:
        _fill_rounded(painter, rect, colors["container_fill"], radius)
        _stroke_rounded(painter, rect, colors["container_border"], radius, solid=False)

    if frame.element.children:
        return
    if spec.glyph == GLYPH_SCROLL:
        _paint_scrollbar(painter, rect, colors)

    if LABEL_SIZE_DP * scale < 5.0 or rect.height() < TEXT_PADDING_DP * scale:
        return
    inner = _inner_rect(frame.element, rect, scale)
    painter.setFont(_font(LABEL_SIZE_DP, scale))
    painter.setPen(QColor(colors["container_label"]))
    painter.drawText(
        inner,
        Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
        _elide(painter, frame.element.element_id, inner.width()),
    )


def _paint_scrollbar(
    painter: QPainter,
    rect: QRectF,
    colors: dict[str, str],
) -> None:
    """The thin scrollbar hint that makes a ScrollView recognisable."""
    width = SCROLLBAR_WIDTH_DP
    if rect.width() < 4 * width or rect.height() < 6 * width:
        return
    track = QRectF(
        rect.right() - width * 2.0,
        rect.top() + width,
        width,
        rect.height() - 3 * width,
    )
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors["container_border"]))
    painter.drawRoundedRect(track, width / 2.0, width / 2.0)


def _paint_hover(
    painter: QPainter,
    rect: QRectF,
    colors: dict[str, str],
) -> None:
    """The faint dashed outline that marks the view under the pointer.

    It is dashed and thinner than the selection so the two never look alike,
    and it is drawn just inside the bounds like the selection outline is.
    """
    inset = min(HAIRLINE_PX, rect.width() / 2.0, rect.height() / 2.0)
    pen = QPen(QColor(colors["hover_outline"]), HAIRLINE_PX * 1.5)
    pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(rect.adjusted(inset, inset, -inset, -inset))


def _paint_selection(
    painter: QPainter,
    rect: QRectF,
    colors: dict[str, str],
    label: str | None = None,
    scale: float = 1.0,
) -> None:
    """The accent outline that marks the selected view, plus its identifier.

    The outline is drawn just inside the view's bounds so it never spills over a
    neighbour and never gets cut off at the edge of the screen. The tag in the
    corner names the view, so a renamed element is named on the canvas too.
    """
    inset = min(SELECTION_PX / 2.0, rect.width() / 2.0, rect.height() / 2.0)
    outline = rect.adjusted(inset, inset, -inset, -inset)
    pen = QPen(QColor(colors["accent"]), SELECTION_PX)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(outline)
    if label:
        _paint_selection_tag(painter, outline, label, colors, scale)


def _paint_selection_tag(
    painter: QPainter,
    outline: QRectF,
    label: str,
    colors: dict[str, str],
    scale: float,
) -> None:
    """A small accent badge in the corner of the outline, naming the view."""
    if scale < 0.45 or outline.width() < 24.0 or outline.height() < 12.0:
        return
    painter.setFont(_font(LABEL_SIZE_DP, scale, bold=True))
    metrics = painter.fontMetrics()
    width = metrics.horizontalAdvance(label) + 8.0 * scale
    height = metrics.height() + 2.0 * scale
    if width > outline.width() - 2.0 or height > outline.height():
        return
    tag = QRectF(outline.left(), outline.top(), width, height)
    radius = height / 3.0
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors["accent"]))
    painter.drawRoundedRect(tag, radius, radius)
    # The screen colour stays readable on the accent in both themes.
    painter.setPen(QColor(colors["device_screen"]))
    painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)


# Small drawing helpers


def _font(size_dp: float, scale: float, bold: bool = False) -> QFont:
    font = QFont("Segoe UI")
    font.setPixelSize(max(1, int(round(size_dp * scale))))
    font.setBold(bold)
    return font


def _fill_rounded(
    painter: QPainter,
    rect: QRectF,
    color: str,
    radius: float,
) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(rect, radius, radius)


def _stroke_rounded(
    painter: QPainter,
    rect: QRectF,
    color: str,
    radius: float,
    solid: bool,
) -> None:
    pen = QPen(QColor(color), HAIRLINE_PX)
    if not solid:
        pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)


def _elide(painter: QPainter, text: str, width: float) -> str:
    return painter.fontMetrics().elidedText(
        text,
        Qt.TextElideMode.ElideRight,
        max(0, int(width)),
    )


def _inner_rect(
    element: LayoutElement,
    rect: QRectF,
    scale: float,
    extra: float = 0.0,
) -> QRectF:
    """The rectangle a view draws its own content in: its bounds minus padding."""
    start, top, end, bottom = _insets(element, PADDING_KEYS)
    inner = rect.adjusted(
        (start + extra) * scale,
        top * scale,
        -(end + extra) * scale,
        -(bottom + extra) * scale,
    )
    return inner if inner.width() > 0 and inner.height() > 0 else rect


def _length(element: LayoutElement, key: str, default: float) -> float:
    """One dp or sp property as a number, falling back when it is unreadable."""
    try:
        return float(element.property(key))
    except (TypeError, ValueError):
        return float(default)


def _text(element: LayoutElement, key: str, default: str) -> str:
    """One text property, falling back when the element does not carry it."""
    value = element.property(key)
    return default if value is None else str(value)


def _colour(value: object) -> QColor | None:
    """A ``#RRGGBB`` property as a colour; ``None`` means "use the theme"."""
    return QColor(value) if is_color(value) else None


def _alignment(gravity: object) -> Qt.AlignmentFlag:
    """Android gravity on the horizontal axis, as a Qt text alignment."""
    if gravity == "center":
        return Qt.AlignmentFlag.AlignHCenter
    if gravity == "end":
        return Qt.AlignmentFlag.AlignRight
    return Qt.AlignmentFlag.AlignLeft

