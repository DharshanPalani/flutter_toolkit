"""Reading and writing the Android layout XML the designer edits.

The designer works on :mod:`ui.designer.element`; this module is the only place
that knows how those elements are stored in a file. :func:`parse_layout_xml`
turns the text of a layout into a tree and :func:`generate_layout_xml` writes a
tree back out the way Android expects, which is what lets one tab show the same
layout as Design and as Code.

The mapping is deliberately narrow: the components of
:mod:`ui.designer.components`, the properties of :mod:`ui.designer.properties`
and the ``android:`` attribute each property is written to. Everything else - a
view the catalogue does not know, or an attribute the panel does not edit - is
either reported as unreadable or kept verbatim in the element's ``extras``, so a
layout is never rewritten from a tree that has silently lost parts of it.
"""

import re
import xml.etree.ElementTree as ElementTree
from xml.sax.saxutils import quoteattr

from ui.designer.components import component_by_id
from ui.designer.element import ROOT_ELEMENT_ID, LayoutElement, LayoutTree
from ui.designer.properties import (
    KIND_CHECK,
    KIND_CHOICE,
    KIND_COLOR,
    KIND_DIMENSION,
    KIND_INT,
    PropertySpec,
    is_color,
    is_valid_id,
    normalise_dimension,
    property_spec,
)

ANDROID_NAMESPACE = "http://schemas.android.com/apk/res/android"
APP_NAMESPACE = "http://schemas.android.com/apk/res-auto"
TOOLS_NAMESPACE = "http://schemas.android.com/tools"

NAMESPACE_URIS = {
    "android": ANDROID_NAMESPACE,
    "app": APP_NAMESPACE,
    "tools": TOOLS_NAMESPACE,
}
NAMESPACE_PREFIXES = {uri: prefix for prefix, uri in NAMESPACE_URIS.items()}

XML_DECLARATION = '<?xml version="1.0" encoding="utf-8"?>'
INDENT = "    "

# The ``android:`` attribute each editable property is stored in, in the order
# the designer writes them: size first, then spacing, then what the view shows.
PROPERTY_ATTRIBUTES: dict[str, str] = {
    "width": "layout_width",
    "height": "layout_height",
    "margin_start": "layout_marginStart",
    "margin_end": "layout_marginEnd",
    "margin_top": "layout_marginTop",
    "margin_bottom": "layout_marginBottom",
    "padding_start": "paddingStart",
    "padding_end": "paddingEnd",
    "padding_top": "paddingTop",
    "padding_bottom": "paddingBottom",
    "text": "text",
    "hint": "hint",
    "text_size": "textSize",
    "text_color": "textColor",
    "gravity": "gravity",
    "input_type": "inputType",
    "single_line": "singleLine",
    "enabled": "enabled",
    "content_description": "contentDescription",
    "scale_type": "scaleType",
    "orientation": "orientation",
    "fill_viewport": "fillViewport",
}
ATTRIBUTE_PROPERTIES = {attribute: key for key, attribute in PROPERTY_ATTRIBUTES.items()}

# Properties whose empty value means "use the theme", so the attribute is left
# out instead of being written as an empty string.
_OMIT_WHEN_EMPTY = frozenset({"text_color", "content_description"})

# Android rejects a view without a size, so these are written even when a loaded
# view left them out.
_ALWAYS_WRITTEN = frozenset({"width", "height"})

_ID_MARKERS = ("@+id/", "@id/")
_LENGTH_SUFFIXES = ("dip", "dp", "sp")
_WHOLE_NUMBER = re.compile(r"[+-]?[0-9]+(?:[,.][0-9]+)?")


class LayoutXmlError(ValueError):
    """A layout file the designer cannot read back without losing something."""


def parse_layout_xml(text: str) -> LayoutTree:
    """Build the layout tree of an Android layout file.

    Raises :class:`LayoutXmlError` when the text is not XML, when the root is not
    a view the palette knows, or when a nested view is unsupported. Refusing to
    read such a file is what protects it: a tree that dropped the parts it did
    not understand would delete them the moment the designer wrote it back.
    """
    if not text.strip():
        raise LayoutXmlError("This layout is empty, so there is nothing to design.")
    try:
        node = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise LayoutXmlError(f"Malformed XML: {error}.") from error

    component = _component_for_tag(node.tag)
    if component is None:
        raise LayoutXmlError(_unsupported_message(node.tag))

    tree = LayoutTree(component, _view_id(node) or ROOT_ELEMENT_ID, from_file=True)
    _read_attributes(tree.root, node)
    _read_children(tree, tree.root, node)
    return tree


def generate_layout_xml(tree: LayoutTree) -> str:
    """Write ``tree`` as the layout XML Android Studio would accept."""
    writer = _LayoutWriter(tree)
    lines = writer.element_lines(tree.root, 0, True)
    return "\n".join([XML_DECLARATION, *lines]) + "\n"


class _LayoutWriter:
    """Writes one tree out, keeping its namespaces straight while it goes."""

    def __init__(self, tree: LayoutTree) -> None:
        # ``android`` is always declared; the others only when something uses them.
        self._declarations: dict[str, str] = {"android": ANDROID_NAMESPACE}
        self._names: dict[str, str] = {}
        self._synthetic = 0
        for element in tree.elements():
            for name in element.extras:
                self.attribute_name(name)

    def attribute_name(self, stored: str) -> str:
        """The XML name a preserved attribute is written with."""
        if stored in self._names:
            return self._names[stored]
        prefix, local, uri = _attribute_parts(stored)
        if prefix is None and uri is not None:
            # A namespace the parser could not name; declare one of our own.
            prefix = self._next_prefix()
            self._declarations[prefix] = uri
        elif prefix is not None and prefix not in self._declarations:
            if NAMESPACE_URIS.get(prefix):
                self._declarations[prefix] = NAMESPACE_URIS[prefix]
        name = f"{prefix}:{local}" if prefix else local
        self._names[stored] = name
        return name

    def element_lines(
        self,
        element: LayoutElement,
        depth: int,
        is_root: bool,
    ) -> list[str]:
        """The indented lines of ``element`` and everything inside it."""
        indent = INDENT * depth
        attribute_indent = INDENT * (depth + 1)
        lines = [f"{indent}<{element.component}"]
        for name, value in self._attributes(element, is_root):
            lines.append(f"{attribute_indent}{name}={quoteattr(value)}")
        if not element.children:
            lines[-1] += " />"
            return lines
        lines[-1] += ">"
        for child in element.children:
            lines.append("")
            lines.extend(self.element_lines(child, depth + 1, False))
        lines.append("")
        lines.append(f"{indent}</{element.component}>")
        return lines

    def _attributes(
        self,
        element: LayoutElement,
        is_root: bool,
    ) -> list[tuple[str, str]]:
        """Every attribute of ``element``: declarations, id, properties, extras."""
        extras = sorted(
            (self.attribute_name(name), value)
            for name, value in element.extras.items()
        )
        preserved = {name for name, _ in extras}

        attributes: list[tuple[str, str]] = []
        if is_root:
            attributes.extend(
                (f"xmlns:{prefix}", uri)
                for prefix, uri in self._declarations.items()
            )
        if not (is_root and element.element_id == ROOT_ELEMENT_ID):
            if "android:id" not in preserved:
                attributes.append(("android:id", f"@+id/{element.element_id}"))
        for key, attribute in PROPERTY_ATTRIBUTES.items():
            name = f"android:{attribute}"
            # A value the panel could not read is preserved as an extra; writing
            # the property too would give the element the same attribute twice.
            if name in preserved:
                continue
            spec = property_spec(element.component, key)
            if spec is None:
                continue
            if (
                element.from_file
                and key not in element.explicit_properties
                and key not in _ALWAYS_WRITTEN
            ):
                # A view that came from a file keeps the file's own omissions;
                # only the two attributes Android insists on are always there.
                continue
            value = _format_property(spec, element.property(key, spec.default))
            if value is not None:
                attributes.append((name, value))
        attributes.extend(extras)
        return attributes

    def _next_prefix(self) -> str:
        self._synthetic += 1
        return f"ns{self._synthetic}"


# Reading


def _read_attributes(element: LayoutElement, node: ElementTree.Element) -> None:
    """Store the attributes the panel edits and preserve the rest verbatim."""
    for name, raw in node.attrib.items():
        prefix, local, uri = _attribute_parts(name)
        if prefix == "android" and local == "id":
            # Identifiers are the tree's own business. An id it cannot use - an
            # Android framework id, say - is kept so writing the file back does
            # not drop it.
            if _view_id(node) is None:
                element.set_extra(_stored_name(name), raw)
            continue
        spec = None
        if uri in (None, ANDROID_NAMESPACE):
            key = ATTRIBUTE_PROPERTIES.get(local)
            if key is not None:
                spec = property_spec(element.component, key)
        if spec is not None:
            understood, value = _read_property(spec, raw)
            if understood:
                element.set_property(spec.key, value)
                continue
        element.set_extra(_stored_name(name), raw)


def _read_children(
    tree: LayoutTree,
    parent: LayoutElement,
    node: ElementTree.Element,
) -> None:
    """Create the child elements of ``node`` under ``parent``, recursively."""
    for child_node in node:
        component = _component_for_tag(child_node.tag)
        if component is None:
            raise LayoutXmlError(_unsupported_message(child_node.tag))
        if not parent.is_container:
            raise LayoutXmlError(
                f"{parent.component} cannot contain views, so "
                f"{_local_tag(child_node.tag)} cannot be inside it."
            )
        element = tree.restore(component, _view_id(child_node) or "", parent)
        _read_attributes(element, child_node)
        _read_children(tree, element, child_node)


def _component_for_tag(tag: str) -> str | None:
    """The catalogue entry for an XML tag, e.g. ``LinearLayout``."""
    name = _local_tag(tag)
    return name if component_by_id(name) is not None else None


def _local_tag(tag: str) -> str:
    """The view name of a tag, without namespace or package (``android.widget``)."""
    return tag.rsplit("}", 1)[-1].rsplit(".", 1)[-1]


def _view_id(node: ElementTree.Element) -> str | None:
    """The resource name in ``android:id``, if the panel can use it."""
    raw = node.attrib.get(f"{{{ANDROID_NAMESPACE}}}id")
    if not raw:
        return None
    text = raw.strip()
    for marker in _ID_MARKERS:
        if text.startswith(marker):
            text = text[len(marker) :]
            break
    return text if is_valid_id(text) else None


def _unsupported_message(tag: str) -> str:
    return (
        f"{_local_tag(tag)} is not a view the designer can edit; "
        "open this layout in Code mode instead."
    )


def _attribute_parts(name: str) -> tuple[str | None, str, str | None]:
    """Split an attribute name into its prefix, local name and namespace URI."""
    if name.startswith("{"):
        uri, _, local = name[1:].partition("}")
        return NAMESPACE_PREFIXES.get(uri), local, uri
    prefix, separator, local = name.partition(":")
    if separator:
        return prefix, local, None
    return None, name, None


def _stored_name(name: str) -> str:
    """The key a preserved attribute is kept under, e.g. ``android:layout_weight``."""
    prefix, local, uri = _attribute_parts(name)
    if prefix:
        return f"{prefix}:{local}"
    if uri is not None:
        # A namespace without a known prefix keeps its Clark notation, which the
        # writer turns back into a declaration of its own.
        return name
    return local


# Values


def _read_property(spec: PropertySpec, raw: str) -> tuple[bool, object]:
    """Read one attribute's text into the property it belongs to.

    The flag reports whether the designer understood the value; when it did not,
    the attribute is preserved as an extra instead of being half-read.
    """
    if spec.kind == KIND_DIMENSION:
        normalised = normalise_dimension(raw)
        return True, normalised if normalised is not None else raw
    if spec.kind == KIND_INT:
        number = _as_int(raw)
        return (False, None) if number is None else (True, number)
    if spec.kind == KIND_CHECK:
        lowered = raw.strip().lower()
        if lowered in ("true", "false"):
            return True, lowered == "true"
        return False, None
    if spec.kind == KIND_CHOICE:
        return raw in spec.choices, raw
    if spec.kind == KIND_COLOR:
        return is_color(raw), raw
    return True, raw


def _format_property(spec: PropertySpec, value: object) -> str | None:
    """Write one property as attribute text, or ``None`` to leave it out."""
    if spec.kind == KIND_DIMENSION:
        text = "" if value is None else str(value).strip()
        return text or None
    if spec.kind == KIND_INT:
        number = _as_int(value)
        if number is None:
            return None
        return f"{number}{spec.suffix.strip() or 'dp'}"
    if spec.kind == KIND_CHECK:
        return "true" if value else "false"
    text = "" if value is None else str(value)
    if not text and spec.key in _OMIT_WHEN_EMPTY:
        return None
    return text


def _as_int(value: object) -> int | None:
    """Read a whole number of dp or sp from a value or an attribute's text."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(value))
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    for suffix in _LENGTH_SUFFIXES:
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
            break
    if _WHOLE_NUMBER.fullmatch(text) is None:
        return None
    return int(round(float(text.replace(",", "."))))
