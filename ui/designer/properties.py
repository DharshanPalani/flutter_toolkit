"""The editable properties of a view: what the panel offers and what it means.

The definitions are data plus the small parsing rules that go with them. Nothing
here knows about widgets, painting or the element tree, so the properties panel
can build its form and the renderer can read metrics without either of them
owning what a property is.

Values are stored the way ``android:`` attributes are written: dimensions are the
strings Android accepts (``wrap_content``, ``match_parent``, ``120dp``), spacing
and text sizes are whole numbers of dp or sp, and the rest are plain strings and
flags. A later stage can therefore serialise them without guessing.
"""

import re
from dataclasses import dataclass

from ui.designer.components import component_by_id

# The kinds decide which widget the panel creates and how a value is validated.
KIND_ID = "id"
KIND_TEXT = "text"
KIND_INT = "int"
KIND_CHECK = "check"
KIND_CHOICE = "choice"
KIND_DIMENSION = "dimension"
KIND_COLOR = "color"

# Android's two symbolic sizes; anything else is an absolute number of dp.
WRAP_CONTENT = "wrap_content"
MATCH_PARENT = "match_parent"
DIMENSION_DP = "dp"
DIMENSION_CHOICES = (WRAP_CONTENT, MATCH_PARENT)

# Sections, in the order the panel lays them out.
IDENTITY_SECTION = "Identity"
DIMENSIONS_SECTION = "Dimensions"
MARGINS_SECTION = "Margins"
PADDING_SECTION = "Padding"

MARGIN_KEYS = ("margin_start", "margin_top", "margin_end", "margin_bottom")
PADDING_KEYS = ("padding_start", "padding_top", "padding_end", "padding_bottom")

# A laid-out container keeps the breathing room it always had; a leaf view only
# gets padding when the developer asks for it.
PADDING_DEFAULT_DP = 8

GRAVITY_CHOICES = ("start", "center", "end")
INPUT_TYPES = ("text", "number", "phone", "password", "email")
SCALE_TYPES = ("fitCenter", "centerCrop", "centerInside", "fitXY", "center")
ORIENTATIONS = ("vertical", "horizontal")

# Android resource names: a letter or underscore, then letters, digits or
# underscores. The ``@+id/`` prefix is added when the layout is written out.
ID_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_COLOR_PATTERN = re.compile(r"#[0-9A-Fa-f]{6}")
_DP_PATTERN = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*dp")
_NUMBER_PATTERN = re.compile(r"[0-9]+(?:\.[0-9]+)?")


@dataclass(frozen=True)
class PropertySpec:
    """One editable property and the little the panel needs to edit it."""

    key: str
    label: str
    kind: str
    default: object
    section: str
    summary: str = ""
    choices: tuple[str, ...] = ()
    minimum: int = 0
    maximum: int = 999
    suffix: str = ""
    placeholder: str = ""


@dataclass(frozen=True)
class Dimension:
    """A parsed ``android:layout_width``-style value."""

    kind: str
    value: float = 0.0


# Identity and metrics every view has. The default of the id is empty because the
# tree hands out the generated one (``textView1``) when an element is created.
COMMON_PROPERTIES: tuple[PropertySpec, ...] = (
    PropertySpec(
        "id",
        "ID",
        KIND_ID,
        "",
        IDENTITY_SECTION,
        summary="Unique Android resource name, for example submitButton.",
        placeholder="textView1",
    ),
    PropertySpec(
        "width",
        "Width",
        KIND_DIMENSION,
        WRAP_CONTENT,
        DIMENSIONS_SECTION,
        summary="wrap_content, match_parent or a size in dp.",
        choices=DIMENSION_CHOICES,
        placeholder="160dp",
    ),
    PropertySpec(
        "height",
        "Height",
        KIND_DIMENSION,
        WRAP_CONTENT,
        DIMENSIONS_SECTION,
        summary="wrap_content, match_parent or a size in dp.",
        choices=DIMENSION_CHOICES,
        placeholder="48dp",
    ),
    PropertySpec(
        "margin_start",
        "Start",
        KIND_INT,
        0,
        MARGINS_SECTION,
        summary="Space before the view, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "margin_end",
        "End",
        KIND_INT,
        0,
        MARGINS_SECTION,
        summary="Space after the view, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "margin_top",
        "Top",
        KIND_INT,
        0,
        MARGINS_SECTION,
        summary="Space above the view, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "margin_bottom",
        "Bottom",
        KIND_INT,
        0,
        MARGINS_SECTION,
        summary="Space below the view, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "padding_start",
        "Start",
        KIND_INT,
        0,
        PADDING_SECTION,
        summary="Inner space on the start edge, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "padding_end",
        "End",
        KIND_INT,
        0,
        PADDING_SECTION,
        summary="Inner space on the end edge, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "padding_top",
        "Top",
        KIND_INT,
        0,
        PADDING_SECTION,
        summary="Inner space at the top, in dp.",
        suffix=" dp",
    ),
    PropertySpec(
        "padding_bottom",
        "Bottom",
        KIND_INT,
        0,
        PADDING_SECTION,
        summary="Inner space at the bottom, in dp.",
        suffix=" dp",
    ),
)

# What each view adds on top of the common properties. Only the properties that
# mean something for the component are listed, so the panel never shows a hint
# field on a button or a scale type on a text.
COMPONENT_PROPERTIES: dict[str, tuple[PropertySpec, ...]] = {
    "TextView": (
        PropertySpec(
            "text",
            "Text",
            KIND_TEXT,
            "TextView",
            "Text",
            summary="The text the view displays.",
        ),
        PropertySpec(
            "text_size",
            "Text size",
            KIND_INT,
            14,
            "Text",
            summary="Text size in scale independent pixels.",
            minimum=6,
            maximum=96,
            suffix=" sp",
        ),
        PropertySpec(
            "text_color",
            "Text color",
            KIND_COLOR,
            "",
            "Text",
            summary="Hex colour such as #212121; empty uses the theme colour.",
            placeholder="#212121",
        ),
        PropertySpec(
            "gravity",
            "Gravity",
            KIND_CHOICE,
            "start",
            "Text",
            summary="Where the text sits inside the view.",
            choices=GRAVITY_CHOICES,
        ),
    ),
    "EditText": (
        PropertySpec(
            "hint",
            "Hint",
            KIND_TEXT,
            "Text",
            "Input",
            summary="The prompt shown while the field is empty.",
        ),
        PropertySpec(
            "input_type",
            "Input type",
            KIND_CHOICE,
            "text",
            "Input",
            summary="The kind of value the field expects.",
            choices=INPUT_TYPES,
        ),
        PropertySpec(
            "text_size",
            "Text size",
            KIND_INT,
            14,
            "Input",
            summary="Text size in scale independent pixels.",
            minimum=6,
            maximum=96,
            suffix=" sp",
        ),
        PropertySpec(
            "single_line",
            "Single line",
            KIND_CHECK,
            True,
            "Input",
            summary="Keep the field to one line of text.",
        ),
    ),
    "Button": (
        PropertySpec(
            "text",
            "Text",
            KIND_TEXT,
            "Button",
            "Text",
            summary="The label on the button.",
        ),
        PropertySpec(
            "text_size",
            "Text size",
            KIND_INT,
            13,
            "Text",
            summary="Label size in scale independent pixels.",
            minimum=6,
            maximum=96,
            suffix=" sp",
        ),
        PropertySpec(
            "enabled",
            "Enabled",
            KIND_CHECK,
            True,
            "State",
            summary="Disabled buttons look muted and ignore taps.",
        ),
    ),
    "ImageView": (
        PropertySpec(
            "content_description",
            "Description",
            KIND_TEXT,
            "",
            "Content",
            summary="Accessibility description of the picture.",
            placeholder="Describe the image",
        ),
        PropertySpec(
            "scale_type",
            "Scale type",
            KIND_CHOICE,
            "fitCenter",
            "Content",
            summary="How the picture is fitted into the view.",
            choices=SCALE_TYPES,
        ),
    ),
    "LinearLayout": (
        PropertySpec(
            "orientation",
            "Orientation",
            KIND_CHOICE,
            "vertical",
            "Layout",
            summary="Stack the children in a column or a row.",
            choices=ORIENTATIONS,
        ),
        PropertySpec(
            "gravity",
            "Gravity",
            KIND_CHOICE,
            "start",
            "Layout",
            summary="Where the children sit on the other axis.",
            choices=GRAVITY_CHOICES,
        ),
    ),
    "FrameLayout": (
        PropertySpec(
            "gravity",
            "Gravity",
            KIND_CHOICE,
            "start",
            "Layout",
            summary="Where the stacked children sit.",
            choices=GRAVITY_CHOICES,
        ),
    ),
    "ScrollView": (
        PropertySpec(
            "fill_viewport",
            "Fill viewport",
            KIND_CHECK,
            True,
            "Layout",
            summary="Stretch a match_parent child to the visible area.",
        ),
    ),
}


def properties_for(component: str) -> tuple[PropertySpec, ...]:
    """Every property the panel shows for ``component``, in display order."""
    return COMMON_PROPERTIES + COMPONENT_PROPERTIES.get(component, ())


def property_spec(component: str, key: str) -> PropertySpec | None:
    """The definition of one property of one component, if it has it."""
    for definition in properties_for(component):
        if definition.key == key:
            return definition
    return None


def default_properties(component: str) -> dict[str, object]:
    """The values a freshly created element of ``component`` starts with.

    The size comes from the catalogue and containers keep a little padding, so a
    new layout never has children touching its edge.
    """
    spec = component_by_id(component)
    defaults: dict[str, object] = {}
    for definition in properties_for(component):
        if definition.kind != KIND_ID:
            defaults[definition.key] = definition.default
    if spec is not None:
        defaults["width"] = (
            MATCH_PARENT if spec.fills_width else format_dimension(spec.width_dp)
        )
        defaults["height"] = format_dimension(spec.height_dp)
    padding = PADDING_DEFAULT_DP if spec is not None and spec.is_container else 0
    for key in PADDING_KEYS:
        defaults[key] = padding
    return defaults


def is_valid_id(value: object) -> bool:
    """True when ``value`` is a usable Android resource name."""
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def is_color(value: object) -> bool:
    """True when ``value`` is a ``#RRGGBB`` colour."""
    return isinstance(value, str) and _COLOR_PATTERN.fullmatch(value) is not None


def parse_dimension(value: object) -> "Dimension | None":
    """Read a dimension string; ``None`` when the text is not a dimension."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text == WRAP_CONTENT:
        return Dimension(WRAP_CONTENT)
    if text == MATCH_PARENT:
        return Dimension(MATCH_PARENT)
    match = _DP_PATTERN.fullmatch(text)
    if match is not None:
        return Dimension(DIMENSION_DP, float(match.group(1)))
    if _NUMBER_PATTERN.fullmatch(text) is not None:
        return Dimension(DIMENSION_DP, float(text))
    return None


def normalise_dimension(value: object) -> str | None:
    """Return the text Android would be given, e.g. ``120`` becomes ``120dp``."""
    dimension = parse_dimension(value)
    if dimension is None:
        return None
    if dimension.kind == DIMENSION_DP:
        return format_dimension(dimension.value)
    return dimension.kind


def format_dimension(dp: float) -> str:
    """Write a length in dp the way Android expects it."""
    return f"{round(float(dp), 2):g}dp"
