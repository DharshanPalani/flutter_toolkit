"""The component catalogue offered by the layout designer palette.

The catalogue is data only: the palette lists whatever is here, :mod:`ui.designer
.element` creates elements from it and :mod:`ui.designer.renderer` gives them a
default look. Because the defaults live next to the names, adding a component is
still a one-line change.

Sizes are in density independent pixels on a 360dp wide screen, which is what the
device preview draws.
"""

from dataclasses import dataclass

GLYPH_TEXT = "text"
GLYPH_INPUT = "input"
GLYPH_BUTTON = "button"
GLYPH_IMAGE = "image"
GLYPH_LINEAR = "linear"
GLYPH_FRAME = "frame"
GLYPH_SCROLL = "scroll"


@dataclass(frozen=True)
class ComponentSpec:
    """One Android view the palette can offer.

    ``id`` is the Android class name, which is what the generated XML will use,
    and ``glyph`` selects the small vector icon painted next to the label.

    The remaining fields describe what a freshly added element looks like:
    ``width_dp``/``height_dp`` are its default size (``fills_width`` stretches it
    to the parent's content width instead) and ``is_container`` marks the views
    that may hold children.
    """

    id: str
    label: str
    glyph: str
    summary: str
    width_dp: float = 120.0
    height_dp: float = 32.0
    fills_width: bool = False
    is_container: bool = False


COMPONENTS: tuple[ComponentSpec, ...] = (
    ComponentSpec(
        "TextView",
        "TextView",
        GLYPH_TEXT,
        "Displays read-only text.",
        width_dp=160.0,
        height_dp=24.0,
    ),
    ComponentSpec(
        "EditText",
        "EditText",
        GLYPH_INPUT,
        "Lets the user type text.",
        width_dp=288.0,
        height_dp=40.0,
        fills_width=True,
    ),
    ComponentSpec(
        "Button",
        "Button",
        GLYPH_BUTTON,
        "A tappable button.",
        width_dp=120.0,
        height_dp=40.0,
    ),
    ComponentSpec(
        "ImageView",
        "ImageView",
        GLYPH_IMAGE,
        "Shows an image or drawable.",
        width_dp=96.0,
        height_dp=96.0,
    ),
    ComponentSpec(
        "LinearLayout",
        "LinearLayout",
        GLYPH_LINEAR,
        "Lines its children up in a row or column.",
        width_dp=288.0,
        height_dp=96.0,
        fills_width=True,
        is_container=True,
    ),
    ComponentSpec(
        "FrameLayout",
        "FrameLayout",
        GLYPH_FRAME,
        "Stacks its children on top of each other.",
        width_dp=288.0,
        height_dp=96.0,
        fills_width=True,
        is_container=True,
    ),
    ComponentSpec(
        "ScrollView",
        "ScrollView",
        GLYPH_SCROLL,
        "Scrolls a single child vertically.",
        width_dp=288.0,
        height_dp=120.0,
        fills_width=True,
        is_container=True,
    ),
)


def component_by_id(component_id: str) -> ComponentSpec | None:
    """Return the catalogue entry for an Android class name, if any."""
    for spec in COMPONENTS:
        if spec.id == component_id:
            return spec
    return None


def component_names() -> list[str]:
    """Return the labelled component names in palette order."""
    return [spec.label for spec in COMPONENTS]


def container_names() -> list[str]:
    """Return the components that may contain other views."""
    return [spec.id for spec in COMPONENTS if spec.is_container]


def is_container_component(component_id: str) -> bool:
    """True when ``component_id`` is a layout that accepts children."""
    spec = component_by_id(component_id)
    return spec is not None and spec.is_container

