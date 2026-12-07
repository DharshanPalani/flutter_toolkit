"""The component catalogue offered by the layout designer palette.

The catalogue is data only: the palette paints whatever is listed here, and the
later stages will use the same records to create real elements on the canvas.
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
    """

    id: str
    label: str
    glyph: str
    summary: str


COMPONENTS: tuple[ComponentSpec, ...] = (
    ComponentSpec(
        "TextView",
        "TextView",
        GLYPH_TEXT,
        "Displays read-only text.",
    ),
    ComponentSpec(
        "EditText",
        "EditText",
        GLYPH_INPUT,
        "Lets the user type text.",
    ),
    ComponentSpec(
        "Button",
        "Button",
        GLYPH_BUTTON,
        "A tappable button.",
    ),
    ComponentSpec(
        "ImageView",
        "ImageView",
        GLYPH_IMAGE,
        "Shows an image or drawable.",
    ),
    ComponentSpec(
        "LinearLayout",
        "LinearLayout",
        GLYPH_LINEAR,
        "Lines its children up in a row or column.",
    ),
    ComponentSpec(
        "FrameLayout",
        "FrameLayout",
        GLYPH_FRAME,
        "Stacks its children on top of each other.",
    ),
    ComponentSpec(
        "ScrollView",
        "ScrollView",
        GLYPH_SCROLL,
        "Scrolls a single child vertically.",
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
