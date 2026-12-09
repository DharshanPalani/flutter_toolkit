"""Undo and redo for the layout designer: one snapshot per operation.

Every designer operation that changes the layout - dropping a view in, moving
it, resizing it, deleting it, duplicating it, editing one of its properties - is
recorded by taking a full copy of the element tree. Copies, rather than inverse
operations, are what make undo exact: an undone layout has the same identifiers,
the same preserved attributes and the same file-origin flags as it had before,
without any operation having to guess how to reverse itself.

The stack is bounded, so a long session cannot grow without end; the oldest
snapshot is dropped when the limit is reached, exactly like an editor dropping
the tail of its undo history.
"""

import copy

from ui.designer.element import LayoutTree

DEFAULT_LIMIT = 60


class DesignHistory:
    """A bounded undo/redo stack over :class:`~ui.designer.element.LayoutTree`.

    The tree the designer edits is the *current* state. :meth:`record` is called
    after an operation changed it, which pushes the state that operation replaced,
    so :meth:`undo` simply hands that snapshot back and the designer shows it.
    """

    def __init__(self, tree: LayoutTree, limit: int = DEFAULT_LIMIT) -> None:
        self._limit = max(1, int(limit))
        self._undo: list[LayoutTree] = []
        self._redo: list[LayoutTree] = []
        self._current: LayoutTree = copy.deepcopy(tree)

    def reset(self, tree: LayoutTree) -> None:
        """Start over from ``tree``, e.g. after the file was read again."""
        self._undo.clear()
        self._redo.clear()
        self._current = copy.deepcopy(tree)

    def record(self, tree: LayoutTree) -> None:
        """Remember the state that ``tree`` replaced, after an operation."""
        self._undo.append(self._current)
        if len(self._undo) > self._limit:
            self._undo.pop(0)
        self._current = copy.deepcopy(tree)
        self._redo.clear()

    def undo(self) -> LayoutTree | None:
        """The layout as it was before the last operation, or ``None``.

        The snapshot is copied on the way out so the caller owns what it gets:
        the designer edits the tree it is handed, and the stack must keep the
        untouched snapshot it would have to hand out again after a redo.
        """
        if not self._undo:
            return None
        self._redo.append(self._current)
        self._current = self._undo.pop()
        return copy.deepcopy(self._current)

    def redo(self) -> LayoutTree | None:
        """The layout an undo replaced, or ``None`` when there is nothing to redo."""
        if not self._redo:
            return None
        self._undo.append(self._current)
        self._current = self._redo.pop()
        return copy.deepcopy(self._current)

    def clear(self) -> None:
        """Forget both stacks, keeping the current state as the starting point."""
        self._undo.clear()
        self._redo.clear()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_depth(self) -> int:
        """How many operations can still be undone."""
        return len(self._undo)

    @property
    def redo_depth(self) -> int:
        """How many undone operations can still be redone."""
        return len(self._redo)
