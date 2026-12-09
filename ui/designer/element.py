"""The designer's element tree: what a layout contains, independent of paint.

The designer keeps two models apart on purpose. This module owns the hierarchy -
every view, its component kind, its unique identifier, its parent and the
editable values it carries - and knows nothing about pixels, themes or Qt.
:mod:`ui.designer.renderer` turns the same elements into geometry and paint, and
:mod:`ui.designer.android_xml` serialises them, without either touching a single
painting or parsing routine in the other.

Adding, moving, duplicating and removing views all happen here, so all of them
obey the same rules: only a container holds children, a view can never become its
own ancestor, and every identifier in a tree is unique.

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

    ``extras`` holds the attributes of the file the panel does not edit, keyed by
    the name the file writes them with (``android:layout_weight``). The tree keeps
    them so :mod:`ui.designer.android_xml` can write a loaded layout back without
    dropping anything it could not represent as a property.
    """

    def __init__(
        self,
        element_id: str,
        component: str,
        parent: "LayoutElement | None" = None,
        properties: "dict[str, object] | None" = None,
        extras: "dict[str, str] | None" = None,
        from_file: bool = False,
    ) -> None:
        self._element_id = element_id
        self._component = component
        self._parent = parent
        self._children: list[LayoutElement] = []
        self._properties: dict[str, object] = default_properties(component)
        if properties:
            self._properties.update(properties)
        self._extras: dict[str, str] = dict(extras or {})
        # Keys a file states or a developer edits, as opposed to the ones the
        # element was seeded with. A view read from a file is written back with
        # only what the file said, so loading and saving one changes nothing.
        self._explicit: set[str] = set(properties or {})
        self._from_file = from_file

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

    @property
    def from_file(self) -> bool:
        """True for a view read from a layout file rather than added here."""
        return self._from_file

    @property
    def explicit_properties(self) -> frozenset[str]:
        """The keys the file states or the developer has set.

        Everything else still holds the value the element was created with, so
        writing a loaded view back only emits what the file actually said.
        """
        return frozenset(self._explicit)

    @property
    def extras(self) -> dict[str, str]:
        """The attributes the panel does not edit, so a loaded file round-trips.

        The keys are the names the file uses (``android:layout_weight``,
        ``app:layout_constraintTop_toTopOf``) and the values are untouched, which
        is what lets a layout be written back with everything still in place.
        """
        return dict(self._extras)

    def property(self, key: str, default: object = None) -> object:
        """Return one editable value, falling back to ``default``."""
        return self._properties.get(key, default)

    def set_property(self, key: str, value: object) -> None:
        """Store one editable value; the identifier is renamed by the tree."""
        self._properties[key] = value
        self._explicit.add(key)

    # Preserved attributes

    def set_extra(self, name: str, value: str) -> None:
        """Preserve one attribute the designer does not edit."""
        self._extras[name] = value

    def remove_extra(self, name: str) -> bool:
        """Forget one preserved attribute; ``False`` when it was not kept."""
        return self._extras.pop(name, None) is not None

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

    def insert(self, index: int, child: "LayoutElement") -> None:
        """Make ``child`` the ``index``-th child, clamped to the children there are.

        Inserting is what makes a drop precise: the preview knows where the
        pointer is, so a view can land between two existing siblings instead of
        only at the end.
        """
        if child is self:
            raise ValueError("A view cannot be its own parent.")
        if not self.is_container:
            raise ValueError(f"{self._component} cannot contain views.")
        child._parent = self
        position = max(0, min(int(index), len(self._children)))
        self._children.insert(position, child)

    def detach(self, child: "LayoutElement") -> bool:
        """Remove ``child`` from this element; ``False`` when it was not a child."""
        try:
            self._children.remove(child)
        except ValueError:
            return False
        child._parent = None
        return True

    def index_of(self, child: "LayoutElement") -> int:
        """The position of ``child`` among the children, or ``-1``."""
        try:
            return self._children.index(child)
        except ValueError:
            return -1

    def contains(self, element: "LayoutElement") -> bool:
        """True when ``element`` is this view or one of its descendants."""
        node: "LayoutElement | None" = element
        while node is not None:
            if node is self:
                return True
            node = node.parent
        return False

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
        from_file: bool = False,
    ) -> None:
        self._root = LayoutElement(root_id, root_component, from_file=from_file)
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
        index: int | None = None,
    ) -> LayoutElement:
        """Create ``component`` under ``parent``, which defaults to the root.

        ``index`` places the new view among its siblings, which is what a drop
        between two children asks for; ``None`` appends it.
        """
        if component_by_id(component) is None:
            raise ValueError(f"'{component}' is not a known component.")
        target = parent if parent is not None else self._root
        if not target.is_container:
            raise ValueError(f"{target.component} cannot contain views.")
        element = LayoutElement(self._next_id(component), component)
        if index is None:
            target.append(element)
        else:
            target.insert(index, element)
        return element

    def restore(
        self,
        component: str,
        element_id: str,
        parent: LayoutElement | None = None,
    ) -> LayoutElement:
        """Add an element that already has an identifier, e.g. read from a file.

        ``element_id`` is kept when it is a valid, unused resource name and a
        generated one is used otherwise, so a file can never break the rule that
        every identifier in the tree is unique.
        """
        if component_by_id(component) is None:
            raise ValueError(f"'{component}' is not a known component.")
        target = parent if parent is not None else self._root
        if not target.is_container:
            raise ValueError(f"{target.component} cannot contain views.")
        wanted = element_id.strip() if isinstance(element_id, str) else ""
        if not is_valid_id(wanted) or self.find(wanted) is not None:
            wanted = self._next_id(component)
        element = LayoutElement(wanted, component, target, from_file=True)
        target.append(element)
        return element

    # Rearranging

    def index_of(self, element_id: str) -> int:
        """The position of ``element_id`` among its siblings, or ``-1``."""
        element = self.find(element_id)
        if element is None or element.parent is None:
            return -1
        return element.parent.index_of(element)

    def can_move(self, element_id: str, parent: LayoutElement | None) -> str | None:
        """Why ``element_id`` cannot move under ``parent``; ``None`` when it can.

        A move is refused when the target cannot hold views (a leaf view, a
        missing container) or when the target sits inside the view being moved -
        the second rule is what keeps the hierarchy a tree instead of a cycle.
        """
        element = self.find(element_id)
        if element is None:
            return "That view is no longer in the layout."
        if element.is_root:
            return "The root layout cannot be moved."
        if parent is None:
            return "Choose a layout to move the view into."
        if not parent.is_container:
            return f"{parent.component} cannot contain views."
        if element.contains(parent):
            return f"{element.element_id} cannot be placed inside itself."
        return None

    def move(
        self,
        element_id: str,
        parent: LayoutElement | None,
        index: int | None = None,
    ) -> str | None:
        """Move ``element_id`` under ``parent`` at ``index``; report a refusal.

        Moving inside the same parent reorders it, moving elsewhere reparents it,
        and either way the element keeps its identifier, its values and its own
        children, so nothing about the view itself changes.
        """
        error = self.can_move(element_id, parent)
        if error is not None:
            return error
        element = self.find(element_id)
        source = element.parent
        current = source.index_of(element)
        target = parent
        position = len(target.children) if index is None else int(index)
        position = max(0, min(position, len(target.children)))
        if source is target:
            if position == current:
                return None
            # The element still counts as a child while the index is computed.
            if position > current:
                position -= 1
            source.detach(element)
            target.insert(position, element)
            return None
        source.detach(element)
        target.insert(position, element)
        return None

    def duplicate(self, element_id: str) -> LayoutElement | None:
        """Copy a view and everything inside it, right after the original."""
        element = self.find(element_id)
        if element is None or element.parent is None:
            return None
        clone = self._clone(element)
        parent = element.parent
        parent.insert(parent.index_of(element) + 1, clone)
        return clone

    def _clone(self, element: LayoutElement) -> LayoutElement:
        """A copy of ``element`` with fresh identifiers, children included."""
        clone = LayoutElement(
            self._next_id(element.component),
            element.component,
            properties=dict(element.properties),
            extras=element.extras,
            from_file=element.from_file,
        )
        # The copy came from wherever the original came from, so writing it back
        # keeps the same omissions instead of spelling every default out.
        clone._explicit = set(element.explicit_properties)
        for child in element.children:
            clone.append(self._clone(child))
        return clone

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
