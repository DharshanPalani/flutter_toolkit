"""The designer's element tree: what a layout contains, independent of paint.

The designer keeps two models apart on purpose. This module owns the hierarchy -
every view, its component kind, its unique identifier, its parent and the
editable values it carries - and knows nothing about pixels, themes or Qt.
:mod:`ui.designer.renderer` turns the same elements into geometry and paint, so a
later stage can serialise this tree to XML without touching a single painting
routine.

Identifiers follow the Android convention (``textView1``, ``button2``) and are
generated per component kind from a counter that never rewinds: a deleted view's
name is never handed out a second time, so references added by later stages stay
unambiguous.
"""

from ui.designer.components import component_by_id, is_container_component
from ui.designer.properties import MATCH_PARENT, default_properties, is_valid_id

# A new layout starts as a vertical LinearLayout because that is the template the
# generated Android projects use.
ROOT_COMPONENT = "LinearLayout"
ROOT_ELEMENT_ID = "root"

_ID_PREFIXES = {
    "TextView": "textView",
    "EditText": "editText",
    "Button": "button",
    "ImageView": "imageView",
    "LinearLayout": "linearLayout",
    "FrameLayout": "frameLayout",
    "ScrollView": "scrollView",
}


class LayoutElement:
    """One view in the layout hierarchy.

    Elements are plain records: a component kind, an identifier, a parent, an
    ordered list of children and the editable properties of the view. Containers
    are the only elements that accept children, and only the tree may reparent or
    rename them.

    The properties are seeded from :mod:`ui.designer.properties` when the element
    is created and are edited in place afterwards, so the preview always paints
    the current values instead of a snapshot.
    """

    def __init__(
        self,
        element_id: str,
        component: str,
        parent: "LayoutElement | None" = None,
        properties: "dict[str, object] | None" = None,
    ) -> None:
        self._element_id = element_id
        self._component = component
        self._parent = parent
        self._children: list[LayoutElement] = []
        self._properties: dict[str, object] = default_properties(component)
        if properties:
            self._properties.update(properties)

    def __repr__(self) -> str:
        return f"LayoutElement({self._element_id!r}, {self._component!r})"

    @property
    def element_id(self) -> str:
        """The unique internal identifier, e.g. ``textView1``."""
        return self._element_id

    @property
    def component(self) -> str:
        """The Android class name, e.g. ``Button``."""
        return self._component

    @property
    def parent(self) -> "LayoutElement | None":
        return self._parent

    @property
    def children(self) -> tuple["LayoutElement", ...]:
        return tuple(self._children)

    @property
    def is_root(self) -> bool:
        """True for the layout's own root view, which cannot be deleted."""
        return self._parent is None

    @property
    def is_container(self) -> bool:
        return is_container_component(self._component)

    # Editable properties

    @property
    def properties(self) -> dict[str, object]:
        """The editable values of this view, keyed like the property specs.

        The dictionary is the element's own storage: editing it directly and
        calling :meth:`set_property` are the same thing, which keeps the tree and
        the preview looking at one copy of the values.
        """
        return self._properties

    def property(self, key: str, default: object = None) -> object:
        """Return one editable value, falling back to ``default``."""
        return self._properties.get(key, default)

    def set_property(self, key: str, value: object) -> None:
        """Store one editable value; the identifier is renamed by the tree."""
        self._properties[key] = value

    def rename_to(self, new_id: str) -> None:
        """Change the identifier; only :class:`LayoutTree` may call this.

        The tree validates the name and its uniqueness first, so an element never
        carries an identifier another element already uses.
        """
        self._element_id = new_id

    # Hierarchy

    def append(self, child: "LayoutElement") -> None:
        """Make ``child`` the last child of this element."""
        if child is self:
            raise ValueError("A view cannot be its own parent.")
        if not self.is_container:
            raise ValueError(f"{self._component} cannot contain views.")
        child._parent = self
        self._children.append(child)

    def detach(self, child: "LayoutElement") -> bool:
        """Remove ``child`` from this element; ``False`` when it was not a child."""
        try:
            self._children.remove(child)
        except ValueError:
            return False
        child._parent = None
        return True

    def walk(self):
        """Yield this element and its descendants, parents before children."""
        yield self
        for child in self._children:
            yield from child.walk()


class LayoutTree:
    """The hierarchy of one layout file, rooted at its root view."""

    def __init__(
        self,
        root_component: str = ROOT_COMPONENT,
        root_id: str = ROOT_ELEMENT_ID,
    ) -> None:
        self._root = LayoutElement(root_id, root_component)
        # The root fills the window, like a layout's own root view does in
        # Android; the sizes are still properties, so the panel can change them.
        self._root.set_property("width", MATCH_PARENT)
        self._root.set_property("height", MATCH_PARENT)
        self._counters: dict[str, int] = {}

    @property
    def root(self) -> LayoutElement:
        return self._root

    def elements(self) -> list[LayoutElement]:
        """Every element of the tree, the root first."""
        return list(self._root.walk())

    def __len__(self) -> int:
        return len(self.elements())

    def find(self, element_id: str | None) -> LayoutElement | None:
        if not element_id:
            return None
        for element in self._root.walk():
            if element.element_id == element_id:
                return element
        return None

    def add(
        self,
        component: str,
        parent: LayoutElement | None = None,
    ) -> LayoutElement:
        """Create ``component`` under ``parent``, which defaults to the root."""
        if component_by_id(component) is None:
            raise ValueError(f"'{component}' is not a known component.")
        target = parent if parent is not None else self._root
        if not target.is_container:
            raise ValueError(f"{target.component} cannot contain views.")
        element = LayoutElement(self._next_id(component), component, target)
        target.append(element)
        return element

    def remove(self, element_id: str) -> bool:
        """Delete an element; the root and unknown ids report ``False``."""
        element = self.find(element_id)
        if element is None or element.is_root or element.parent is None:
            return False
        return element.parent.detach(element)

    def rename(self, element_id: str, new_id: str) -> str | None:
        """Give an element a new identifier and report what went wrong.

        Returns ``None`` when the name was accepted and a sentence for the
        developer otherwise, so the properties panel can show the reason next to
        the field instead of guessing which rule was broken.
        """
        element = self.find(element_id)
        if element is None:
            return "That view is no longer in the layout."
        candidate = new_id.strip()
        if candidate == element.element_id:
            return None
        if not is_valid_id(candidate):
            return "Use a letter or underscore, then letters, digits or underscores."
        if self.find(candidate) is not None:
            return f"'{candidate}' is already used by another view."
        element.rename_to(candidate)
        return None

    def _next_id(self, component: str) -> str:
        prefix = _ID_PREFIXES.get(component) or component.lower()
        number = self._counters.get(component, 0)
        while True:
            number += 1
            candidate = f"{prefix}{number}"
            if self.find(candidate) is None:
                self._counters[component] = number
                return candidate
