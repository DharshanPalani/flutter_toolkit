"""Tests for the visual editing of the layout designer.

The first group is the element tree's new half: inserting at an index, moving a
view between containers, duplicating one with its children, and refusing the
moves that would break the hierarchy. The second is the designer's undo stack.
The rest drives the widgets the way a developer does - dragging from the palette
into the preview, dragging a view around, pulling a resize handle, clicking a row
in the hierarchy - and checks that the element tree and the XML behind it follow
every one of those gestures.

Gestures are simulated with the same Qt events the widgets would receive in a
running application, so the tests cover the wiring rather than the handlers in
isolation.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication

from ui.designer.android_xml import parse_layout_xml
from ui.designer.dnd import (
    COMPONENT_MIME,
    ELEMENT_MIME,
    component_mime,
    drag_kind,
    drag_payload,
    element_mime,
)
from ui.designer.element import LayoutTree
from ui.designer.hierarchy import HierarchyView
from ui.designer.history import DesignHistory
from ui.designer.layout_designer import LayoutDesigner
from ui.designer.preview import (
    DEVICES,
    NAV_BAR_DP,
    RESIZE_MIN_DP,
    STATUS_BAR_DP,
)
from ui.editor.file_types import MODE_CODE, MODE_DESIGN
from ui.editor.tab import FileEditorTab

LAYOUT = Path("app") / "src" / "main" / "res" / "layout" / "activity_main.xml"

# The status and navigation bars the preview keeps free above and below a layout.
SYSTEM_BARS_DP = STATUS_BAR_DP + NAV_BAR_DP

WITH_EXTRAS = """<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:app="http://schemas.android.com/apk/res-auto"
    android:layout_width="match_parent"
    android:layout_height="match_parent"
    android:orientation="vertical">

    <FrameLayout
        android:id="@+id/panel"
        android:layout_width="match_parent"
        android:layout_height="120dp"
        app:layout_constraintTop_toTopOf="parent">

        <TextView
            android:id="@+id/caption"
            android:layout_width="wrap_content"
            android:layout_height="wrap_content"
            android:text="Hello"
            android:layout_weight="1" />
    </FrameLayout>
</LinearLayout>
"""


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _drag_enter(widget, point: QPointF, mime) -> QDragEnterEvent:
    """Send a drag entering ``widget`` at ``point``."""
    event = QDragEnterEvent(
        QPointF(point),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    return event


def _drag_move(widget, point: QPointF, mime) -> QDragMoveEvent:
    """Send a drag moving over ``widget`` at ``point``."""
    event = QDragMoveEvent(
        QPointF(point),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    return event


def _drop(widget, point: QPointF, mime) -> QDropEvent:
    """Send a drop on ``widget`` at ``point``.

    Qt only delivers a drop event while a drag is in progress, so the drag is
    announced first - which is exactly what happens before a real drop.
    """
    _drag_enter(widget, point, mime)
    event = QDropEvent(
        QPointF(point),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    return event


class DesignerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)


class TestTreeRearranging(unittest.TestCase):
    """Inserting, moving and duplicating inside the element tree."""

    def _three_views(self) -> LayoutTree:
        tree = LayoutTree()
        tree.add("Button")
        tree.add("TextView")
        tree.add("ImageView")
        return tree

    def _ids(self, tree: LayoutTree) -> list[str]:
        return [element.element_id for element in tree.root.children]

    def test_a_view_can_be_added_at_an_index(self):
        tree = self._three_views()

        tree.add("EditText", None, 1)

        self.assertEqual(
            self._ids(tree), ["button1", "editText1", "textView1", "imageView1"]
        )
        self.assertEqual(tree.index_of("editText1"), 1)

    def test_an_out_of_range_index_is_clamped_instead_of_raising(self):
        tree = LayoutTree()

        tree.add("Button", None, 99)
        tree.add("TextView", None, -4)

        self.assertEqual(self._ids(tree), ["textView1", "button1"])

    def test_only_a_container_accepts_an_insert(self):
        tree = LayoutTree()
        button = tree.add("Button")
        other = tree.add("TextView")

        with self.assertRaises(ValueError):
            button.insert(0, other)
        self.assertIs(other.parent, tree.root)

    def test_moving_inside_one_parent_reorders_it(self):
        tree = self._three_views()

        self.assertIsNone(tree.move("imageView1", tree.root, 0))

        self.assertEqual(
            self._ids(tree), ["imageView1", "button1", "textView1"]
        )
        self.assertEqual(tree.index_of("imageView1"), 0)

    def test_moving_down_the_same_parent_lands_where_it_was_dropped(self):
        tree = self._three_views()

        self.assertIsNone(tree.move("button1", tree.root, 3))

        self.assertEqual(
            self._ids(tree), ["textView1", "imageView1", "button1"]
        )

    def test_moving_between_containers_keeps_values_and_attributes(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        button = tree.add("Button")
        button.set_property("text", "Save")
        button.set_extra("android:layout_weight", "1")

        self.assertIsNone(tree.move("button1", column, 0))

        moved = tree.find("button1")
        self.assertIs(moved, button)
        self.assertIs(moved.parent, column)
        self.assertEqual(moved.property("text"), "Save")
        self.assertEqual(moved.extras["android:layout_weight"], "1")
        self.assertEqual(column.children, (button,))

    def test_a_container_moves_with_its_own_subtree(self):
        tree = LayoutTree()
        outer = tree.add("LinearLayout")
        inner = tree.add("FrameLayout", outer)
        tree.add("Button", inner)

        self.assertIsNone(tree.move("frameLayout1", tree.root, 0))

        self.assertIs(tree.find("frameLayout1").parent, tree.root)
        self.assertIs(tree.find("button1").parent, inner)
        self.assertEqual(tree.find("frameLayout1").children, (tree.find("button1"),))

    def test_a_container_cannot_be_moved_inside_itself(self):
        tree = LayoutTree()
        outer = tree.add("LinearLayout")
        inner = tree.add("FrameLayout", outer)

        error = tree.move("linearLayout1", inner)

        self.assertIn("cannot be placed inside itself", error)
        self.assertIs(tree.find("frameLayout1").parent, outer)
        self.assertEqual(outer.children, (inner,))

    def test_a_leaf_view_cannot_receive_a_move(self):
        tree = self._three_views()

        error = tree.move("button1", tree.find("textView1"))

        self.assertIn("cannot contain views", error)
        self.assertEqual(tree.index_of("button1"), 0)

    def test_the_root_never_moves(self):
        tree = self._three_views()

        self.assertIn("root layout cannot be moved", tree.can_move("root", tree.root))
        self.assertIsNone(tree.can_move("button1", tree.root))

    def test_duplicating_copies_the_subtree_with_fresh_identifiers(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        button = tree.add("Button", column)
        button.set_property("text", "Save")

        clone = tree.duplicate("linearLayout1")

        self.assertIsNotNone(clone)
        self.assertEqual(clone.element_id, "linearLayout2")
        self.assertEqual(clone.component, "LinearLayout")
        self.assertEqual([child.component for child in clone.children], ["Button"])
        copied = clone.children[0]
        self.assertNotEqual(copied.element_id, "button1")
        self.assertEqual(copied.property("text"), "Save")
        self.assertEqual(self._ids(tree), ["linearLayout1", "linearLayout2"])

    def test_a_duplicate_lands_directly_after_its_original(self):
        tree = LayoutTree()
        tree.add("Button")
        tree.add("TextView")

        tree.duplicate("button1")

        self.assertEqual(
            self._ids(tree), ["button1", "button2", "textView1"]
        )

    def test_a_duplicate_keeps_the_attributes_the_panel_cannot_edit(self):
        tree = LayoutTree()
        button = tree.add("Button")
        button.set_extra("app:layout_constraintTop_toTopOf", "parent")

        clone = tree.duplicate("button1")

        self.assertEqual(clone.extras["app:layout_constraintTop_toTopOf"], "parent")

    def test_unknown_views_cannot_be_moved_or_duplicated(self):
        tree = self._three_views()

        self.assertIn("no longer", tree.move("nothing", tree.root))
        self.assertIsNone(tree.duplicate("nothing"))

    def test_contains_knows_ancestors_and_itself(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        button = tree.add("Button", column)

        self.assertTrue(column.contains(column))
        self.assertTrue(column.contains(button))
        self.assertFalse(button.contains(column))
        self.assertFalse(button.contains(tree.root))



class TestDesignHistory(unittest.TestCase):
    """The snapshot stack behind undo and redo."""

    @staticmethod
    def _ids(tree: LayoutTree) -> list[str]:
        return [element.element_id for element in tree.elements()]

    def test_undo_restores_the_layout_before_the_edit(self):
        tree = LayoutTree()
        history = DesignHistory(tree)
        tree.add("Button")
        history.record(tree)

        restored = history.undo()

        self.assertEqual(self._ids(restored), ["root"])
        self.assertFalse(history.can_undo())
        self.assertTrue(history.can_redo())

    def test_redo_replays_the_edit_that_was_undone(self):
        tree = LayoutTree()
        history = DesignHistory(tree)
        tree.add("Button")
        history.record(tree)
        history.undo()

        replayed = history.redo()

        self.assertEqual(self._ids(replayed), ["root", "button1"])
        self.assertFalse(history.can_redo())

    def test_a_new_edit_forgets_the_redo_branch(self):
        tree = LayoutTree()
        history = DesignHistory(tree)
        tree.add("Button")
        history.record(tree)
        history.undo()

        tree.remove("button1")
        tree.add("TextView")
        history.record(tree)

        self.assertFalse(history.can_redo())
        # The undone edit is gone for good: only the new one can be undone.
        self.assertEqual(history.undo_depth, 1)

    def test_a_snapshot_is_not_changed_by_later_edits(self):
        tree = LayoutTree()
        history = DesignHistory(tree)
        tree.add("Button")
        history.record(tree)
        history.undo()

        # Editing the live tree after an undo must not rewrite the snapshot the
        # redo stack is holding.
        tree.add("ImageView")
        history.record(tree)

        self.assertEqual(self._ids(history.undo()), ["root"])

    def test_the_stack_is_bounded_and_drops_the_oldest_snapshot(self):
        tree = LayoutTree()
        history = DesignHistory(tree, limit=2)
        for component in ("Button", "TextView", "ImageView"):
            tree.add(component)
            history.record(tree)

        self.assertEqual(history.undo_depth, 2)
        self.assertTrue(history.undo())
        self.assertTrue(history.undo())
        self.assertFalse(history.can_undo())

    def test_reset_starts_a_new_session(self):
        tree = LayoutTree()
        history = DesignHistory(tree)
        tree.add("Button")
        history.record(tree)

        history.reset(LayoutTree())

        self.assertFalse(history.can_undo())
        self.assertFalse(history.can_redo())


class DesignerWidgetTestCase(DesignerTestCase):
    """A designer with a laid-out preview, ready to receive gestures."""

    def _designer(self, text: str | None = None) -> LayoutDesigner:
        designer = LayoutDesigner(LAYOUT)
        self.addCleanup(designer.deleteLater)
        designer.resize(1100, 760)
        # The preview is sized rather than shown: it only needs a size to map dp
        # to pixels, and a shown window would take the focus from later tests.
        designer.preview.resize(600, 900)
        if text is not None:
            self.assertIsNone(designer.load_xml(text))
        self.app.processEvents()
        return designer

    def _point(self, rect, dx: float = 0.0, dy: float = 0.0) -> QPointF:
        """A widget point inside ``rect``, offset from its top left."""
        return QPointF(rect.left() + dx, rect.top() + dy)



class TestPaletteDrag(DesignerWidgetTestCase):
    """The palette is a drag source, and a click source at the same time."""

    def test_a_palette_row_hands_its_component_to_a_drag(self):
        designer = self._designer()
        row = designer.palette.list.item(2)

        mime = designer.palette.list.mimeData([row])

        self.assertEqual(drag_kind(mime), "component")
        self.assertEqual(drag_payload(mime), "Button")
        self.assertTrue(mime.hasFormat(COMPONENT_MIME))

    def test_the_palette_rows_can_be_dragged(self):
        designer = self._designer()

        self.assertTrue(designer.palette.list.dragEnabled())
        self.assertEqual(
            designer.palette.list.dragDropMode(),
            QAbstractItemView.DragDropMode.DragOnly,
        )

    def test_clicking_a_row_still_adds_the_component(self):
        designer = self._designer()

        designer.palette.list.itemClicked.emit(designer.palette.list.item(2))

        self.assertEqual(designer.element_ids(), ["root", "button1"])


class TestPreviewDrops(DesignerWidgetTestCase):
    """Dropping a component in, and moving a view around, inside the preview."""

    def test_a_dragged_view_speaks_the_designers_own_vocabulary(self):
        mime = element_mime("button1")

        self.assertTrue(mime.hasFormat(ELEMENT_MIME))
        self.assertEqual(drag_kind(mime), "element")
        self.assertEqual(drag_payload(mime), "button1")
        self.assertIsNone(drag_kind(None))

    def test_a_component_dropped_above_a_view_lands_before_it(self):
        designer = self._designer()
        designer.add_component("TextView")
        preview = designer.preview
        text = preview.element_rect("textView1")
        point = self._point(text, 4, 4)
        mime = component_mime("Button")

        _drag_enter(preview, point, mime)

        self.assertEqual(preview.drop_target, ("root", 0))
        self.assertIsNotNone(preview.drop_indicator())
        self.assertIsNotNone(preview.drop_area())

        _drop(preview, point, mime)

        self.assertEqual(designer.element_ids(), ["root", "button1", "textView1"])
        self.assertIsNone(preview.drop_target)
        self.assertEqual(designer.selected_id, "button1")

    def test_a_component_dropped_after_the_last_view_is_appended(self):
        designer = self._designer()
        designer.add_component("TextView")
        preview = designer.preview
        text = preview.element_rect("textView1")
        point = self._point(text, 4, text.height() + 40)

        _drag_enter(preview, point, component_mime("Button"))

        self.assertEqual(preview.drop_target, ("root", 1))

        _drop(preview, point, component_mime("Button"))

        self.assertEqual(designer.element_ids(), ["root", "textView1", "button1"])

    def test_a_component_dropped_in_a_nested_layout_lands_inside_it(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        preview = designer.preview
        container = preview.element_rect("linearLayout1")
        point = self._point(container, 20, container.height() - 8)

        _drag_enter(preview, point, component_mime("TextView"))

        self.assertEqual(preview.drop_target, ("linearLayout1", 0))

        _drop(preview, point, component_mime("TextView"))

        nested = designer.tree.find("textView1")
        self.assertIs(nested.parent, designer.tree.find("linearLayout1"))
        self.assertEqual(designer.tree.find("linearLayout1").children, (nested,))

    def test_the_indicator_follows_the_pointer(self):
        designer = self._designer()
        designer.add_component("TextView")
        preview = designer.preview
        text = preview.element_rect("textView1")

        _drag_enter(preview, self._point(text, 4, 4), component_mime("Button"))
        above = preview.drop_target

        _drag_move(
            preview,
            self._point(text, 4, text.height() + 40),
            component_mime("Button"),
        )

        self.assertEqual(above, ("root", 0))
        self.assertEqual(preview.drop_target, ("root", 1))

    def test_a_drop_outside_the_screen_is_refused(self):
        designer = self._designer()

        event = _drag_enter(designer.preview, QPointF(2, 2), component_mime("Button"))

        self.assertFalse(event.isAccepted())
        self.assertIsNone(designer.preview.drop_target)

    def test_a_container_dragged_onto_itself_never_becomes_its_own_child(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        preview = designer.preview
        container = preview.element_rect("linearLayout1")
        point = self._point(container, 20, container.height() - 10)
        mime = element_mime("linearLayout1")

        _drag_enter(preview, point, mime)

        # The container itself cannot receive the drop, so its parent is asked
        # instead - and putting it back where it already is changes nothing.
        target = preview.drop_target
        self.assertIsNotNone(target)
        self.assertNotEqual(target[0], "linearLayout1")

        _drop(preview, point, mime)

        self.assertIs(
            designer.tree.find("linearLayout1").parent, designer.tree.root
        )
        self.assertEqual(designer.element_ids(), ["root", "linearLayout1"])

    def test_a_view_dropped_in_another_container_moves_there(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        designer.add_component("Button")
        preview = designer.preview
        container = preview.element_rect("linearLayout1")
        point = self._point(container, 20, container.height() - 10)
        mime = element_mime("button1")

        _drag_enter(preview, point, mime)

        self.assertEqual(preview.drop_target, ("linearLayout1", 0))

        _drop(preview, point, mime)

        self.assertIs(
            designer.tree.find("button1").parent,
            designer.tree.find("linearLayout1"),
        )
        self.assertIs(designer.selected_element, designer.tree.find("button1"))
        xml = designer.to_xml()
        self.assertLess(xml.index("<LinearLayout"), xml.index("<Button"))

    def test_a_view_dropped_above_a_sibling_moves_before_it(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.add_component("TextView")
        preview = designer.preview
        button = preview.element_rect("button1")
        point = self._point(button, 4, 4)

        _drag_enter(preview, point, element_mime("textView1"))

        self.assertEqual(preview.drop_target, ("root", 0))

        _drop(preview, point, element_mime("textView1"))

        self.assertEqual(designer.element_ids(), ["root", "textView1", "button1"])

    def test_the_preview_never_accepts_a_foreign_drag(self):
        designer = self._designer()
        mime = component_mime("Button")
        mime.removeFormat(COMPONENT_MIME)

        event = _drag_enter(
            designer.preview, designer.preview.screen_rect().center(), mime
        )

        self.assertFalse(event.isAccepted())




class TestResizeHandles(DesignerWidgetTestCase):
    """Resizing by pulling a handle, and the properties that come out of it."""

    def test_a_selected_view_shows_four_corner_handles(self):
        designer = self._designer()
        designer.add_component("Button")
        preview = designer.preview

        handles = preview.resize_handles()

        self.assertEqual(
            set(handles),
            {"top_left", "top_right", "bottom_left", "bottom_right"},
        )
        rect = preview.element_rect("button1")
        # The handles straddle the corners, so their centres are the corners.
        self.assertAlmostEqual(handles["top_left"].center().x(), rect.left(), places=1)
        self.assertAlmostEqual(handles["top_left"].center().y(), rect.top(), places=1)
        self.assertAlmostEqual(
            handles["bottom_right"].center().x(), rect.right(), places=1
        )
        self.assertAlmostEqual(
            handles["bottom_right"].center().y(), rect.bottom(), places=1
        )

    def test_nothing_selected_means_no_handles(self):
        designer = self._designer()

        self.assertEqual(designer.preview.resize_handles(), {})
        self.assertIsNone(designer.preview.handle_at(QPointF(10, 10)))

    def test_a_view_too_small_to_grab_has_no_handles(self):
        designer = self._designer()
        element = designer.add_component("Button")
        element.set_property("height", "8dp")
        designer.preview.update()

        self.assertEqual(designer.preview.resize_handles(), {})

    def test_the_pointer_finds_the_handle_it_is_over(self):
        designer = self._designer()
        designer.add_component("Button")
        preview = designer.preview

        self.assertEqual(
            preview.handle_at(preview.resize_handles()["bottom_right"].center()),
            "bottom_right",
        )
        self.assertIsNone(preview.handle_at(preview.element_rect("button1").center()))

    def test_pulling_a_handle_commits_a_new_size(self):
        designer = self._designer()
        designer.add_component("Button")
        preview = designer.preview
        before = preview.element_rect("button1")
        handle = preview.resize_handles()["bottom_right"].center()
        target = (handle + QPointF(60, 40)).toPoint()

        QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=handle.toPoint())
        QTest.mouseMove(preview, target)
        pending = preview.pending_size
        QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=target)

        self.assertIsNotNone(pending)
        element = designer.tree.find("button1")
        self.assertEqual(element.property("width"), f"{pending[0]}dp")
        self.assertEqual(element.property("height"), f"{pending[1]}dp")
        self.assertGreater(preview.element_rect("button1").width(), before.width())
        self.assertIsNone(preview.pending_size)

    def test_the_properties_panel_shows_the_size_a_resize_produced(self):
        designer = self._designer()
        designer.add_component("Button")
        preview = designer.preview
        handle = preview.resize_handles()["bottom_right"].center()
        target = (handle + QPointF(60, 40)).toPoint()

        QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=handle.toPoint())
        QTest.mouseMove(preview, target)
        QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=target)

        element = designer.tree.find("button1")
        self.assertEqual(
            designer.properties.field_value("width"), element.property("width")
        )
        self.assertEqual(
            designer.properties.field_value("height"), element.property("height")
        )
        self.assertIn(
            f'android:layout_width="{element.property("width")}"', designer.to_xml()
        )

    def test_a_handle_dragged_past_the_edge_cannot_make_a_view_negative(self):
        designer = self._designer()
        designer.add_component("Button")
        preview = designer.preview
        handle = preview.resize_handles()["bottom_right"].center()
        target = (handle - QPointF(400, 400)).toPoint()

        QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=handle.toPoint())
        QTest.mouseMove(preview, target)

        self.assertEqual(
            preview.pending_size, (int(RESIZE_MIN_DP), int(RESIZE_MIN_DP))
        )

        QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=target)

        element = designer.tree.find("button1")
        self.assertEqual(element.property("width"), f"{int(RESIZE_MIN_DP)}dp")
        self.assertEqual(element.property("height"), f"{int(RESIZE_MIN_DP)}dp")

    def test_a_click_without_movement_resizes_nothing(self):
        designer = self._designer()
        designer.add_component("Button")
        preview = designer.preview
        handle = preview.resize_handles()["bottom_left"].center()

        QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=handle.toPoint())
        QTest.mouseRelease(preview, Qt.MouseButton.LeftButton, pos=handle.toPoint())

        element = designer.tree.find("button1")
        self.assertEqual(element.property("width"), "120dp")
        self.assertEqual(element.property("height"), "40dp")



class TestHierarchyView(DesignerWidgetTestCase):
    """The compact tree in the sidebar: select, expand and move."""

    def _nested(self) -> LayoutDesigner:
        designer = self._designer()
        designer.add_component("LinearLayout")
        designer.add_component("Button", designer.tree.find("linearLayout1"))
        return designer

    def test_the_rows_mirror_the_element_tree(self):
        designer = self._nested()

        self.assertEqual(
            designer.hierarchy.element_ids(), ["root", "linearLayout1", "button1"]
        )
        self.assertEqual(designer.hierarchy.row_count(), 3)
        self.assertEqual(designer.hierarchy._items["button1"].text(1), "Button")

    def test_clicking_a_row_selects_the_view_in_the_preview(self):
        designer = self._nested()

        designer.hierarchy.tree.setCurrentItem(designer.hierarchy._items["button1"])

        self.assertEqual(designer.selected_id, "button1")
        self.assertEqual(designer.preview.selected_id, "button1")
        self.assertEqual(designer.properties.element_type(), "Button")

    def test_selecting_in_the_preview_moves_the_hierarchy_selection(self):
        designer = self._nested()

        designer.select_element("linearLayout1")

        self.assertEqual(designer.hierarchy.selected_element(), "linearLayout1")
        designer.select_element(None)
        self.assertIsNone(designer.hierarchy.selected_element())

    def test_a_nested_layout_can_be_collapsed_and_stays_collapsed(self):
        designer = self._nested()

        self.assertTrue(designer.hierarchy.is_expanded("linearLayout1"))
        self.assertTrue(designer.hierarchy.set_expanded("linearLayout1", False))

        designer.add_component("TextView")

        self.assertFalse(designer.hierarchy.is_expanded("linearLayout1"))

        designer.hierarchy.expand_all()
        self.assertTrue(designer.hierarchy.is_expanded("linearLayout1"))
        designer.hierarchy.collapse_all()
        self.assertFalse(designer.hierarchy.is_expanded("linearLayout1"))
        self.assertFalse(designer.hierarchy.set_expanded("nothing", False))

    def test_the_drop_rules_place_a_row_inside_or_between(self):
        designer = self._nested()
        tree = designer.hierarchy.tree
        positions = QAbstractItemView.DropIndicatorPosition
        container = designer.hierarchy._items["linearLayout1"]

        self.assertEqual(
            tree.target_for(container, positions.OnItem),
            ("linearLayout1", 1),
        )
        self.assertEqual(
            tree.target_for(container, positions.AboveItem),
            ("root", 0),
        )
        self.assertEqual(
            tree.target_for(container, positions.BelowItem),
            ("root", 1),
        )
        self.assertEqual(
            tree.target_for(None, positions.OnViewport),
            ("root", 1),
        )
        self.assertIsNone(tree.target_for(None, positions.OnItem))

    def test_a_row_dropped_on_a_container_moves_the_view_into_it(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        designer.add_component("Button")

        designer.hierarchy.move_requested.emit("button1", "linearLayout1", 0)

        self.assertIs(
            designer.tree.find("button1").parent,
            designer.tree.find("linearLayout1"),
        )
        self.assertEqual(
            designer.hierarchy.element_ids(), ["root", "linearLayout1", "button1"]
        )

    def test_the_hierarchy_shows_a_view_that_was_deleted_or_undone(self):
        designer = self._nested()
        designer.select_element("button1")
        designer.delete_selected()

        self.assertEqual(designer.hierarchy.element_ids(), ["root", "linearLayout1"])

        designer.undo()

        self.assertEqual(
            designer.hierarchy.element_ids(), ["root", "linearLayout1", "button1"]
        )

    def test_a_standalone_view_shows_a_tree_without_a_designer(self):
        tree = LayoutTree()
        tree.add("Button")
        view = HierarchyView()
        self.addCleanup(view.deleteLater)

        view.set_tree(tree)

        self.assertEqual(view.element_ids(), ["root", "button1"])
        view.refresh_theme(True)
        self.assertEqual(view.element_ids(), ["root", "button1"])



class TestDesignerOperations(DesignerWidgetTestCase):
    """Duplicating, deleting, undo and redo, and what they do to the XML."""

    def test_duplicating_adds_the_copy_right_after_the_selection(self):
        designer = self._designer()
        designer.add_component("Button")

        clone = designer.duplicate_selected()

        self.assertEqual(clone.element_id, "button2")
        self.assertEqual(designer.element_ids(), ["root", "button1", "button2"])
        self.assertEqual(designer.selected_id, "button2")
        self.assertEqual(designer.to_xml().count("<Button"), 2)

    def test_the_duplicate_button_copies_the_selection(self):
        designer = self._designer()
        designer.add_component("Button")

        designer.properties.duplicate_button.click()

        self.assertEqual(designer.element_ids(), ["root", "button1", "button2"])
        self.assertEqual(designer.properties.id_value.text(), "button2")

    def test_the_duplicate_button_is_off_for_the_root_layout(self):
        designer = self._designer()
        designer.select_element("root")

        self.assertFalse(designer.properties.duplicate_button.isEnabled())
        self.assertFalse(designer.properties.delete_button.isEnabled())

    def test_the_root_layout_cannot_be_duplicated(self):
        designer = self._designer()
        designer.select_element("root")

        self.assertIsNone(designer.duplicate_selected())

    def test_duplicating_a_container_copies_its_children_into_the_xml(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        designer.add_component("Button", designer.tree.find("linearLayout1"))
        designer.select_element("linearLayout1")

        designer.duplicate_selected()

        xml = designer.to_xml()
        self.assertEqual(xml.count("<LinearLayout"), 3)
        self.assertEqual(xml.count("<Button"), 2)

    def test_undo_takes_back_a_drop_and_redo_brings_it_back(self):
        designer = self._designer()
        designer.add_component("Button")

        self.assertTrue(designer.undo())
        self.assertEqual(designer.element_ids(), ["root"])
        self.assertNotIn("<Button", designer.to_xml())

        self.assertTrue(designer.redo())
        self.assertEqual(designer.element_ids(), ["root", "button1"])
        self.assertIn("@+id/button1", designer.to_xml())

    def test_undo_walks_back_through_a_whole_session(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.add_component("TextView")
        designer.duplicate_selected()
        designer.delete_selected()

        states = [designer.element_ids()]
        while designer.undo():
            states.append(designer.element_ids())

        self.assertEqual(
            states,
            [
                ["root", "button1", "textView1"],
                ["root", "button1", "textView1", "textView2"],
                ["root", "button1", "textView1"],
                ["root", "button1"],
                ["root"],
            ],
        )

    def test_undo_restores_a_deleted_view_with_its_values(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.edit_property("text", "Save")
        designer.delete_selected()

        self.assertTrue(designer.undo())

        restored = designer.tree.find("button1")
        self.assertIsNotNone(restored)
        self.assertEqual(restored.property("text"), "Save")

    def test_a_property_edit_can_be_undone(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.edit_property("text", "Save")

        self.assertTrue(designer.undo())

        self.assertEqual(designer.tree.find("button1").property("text"), "Button")

    def test_a_move_can_be_undone(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        designer.add_component("Button")
        self.assertTrue(designer.move_element("button1", "linearLayout1", 0))

        self.assertTrue(designer.undo())

        self.assertIs(designer.tree.find("button1").parent, designer.tree.root)
        self.assertEqual(designer.to_xml().count("<Button"), 1)


    def test_a_refused_move_is_reported_and_leaves_the_layout_alone(self):
        designer = self._designer()
        designer.add_component("LinearLayout")
        designer.add_component("Button", designer.tree.find("linearLayout1"))
        notices = []
        designer.notice_requested.connect(
            lambda message, success: notices.append((message, success))
        )
        before = designer.to_xml()

        self.assertFalse(designer.move_element("linearLayout1", "button1"))

        self.assertFalse(notices[-1][1])
        self.assertIn("cannot contain views", notices[-1][0])
        self.assertEqual(designer.to_xml(), before)

    def test_a_move_to_a_container_that_is_gone_is_reported(self):
        designer = self._designer()
        designer.add_component("Button")
        notices = []
        designer.notice_requested.connect(
            lambda message, success: notices.append((message, success))
        )

        self.assertFalse(designer.move_element("button1", "nothing"))

        self.assertFalse(notices[-1][1])
        self.assertIn("no longer", notices[-1][0])

    def test_moving_a_view_rewrites_the_xml_order(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.add_component("TextView")

        self.assertTrue(designer.move_element("textView1", "root", 0))

        xml = designer.to_xml()
        self.assertLess(xml.index("@+id/textView1"), xml.index("@+id/button1"))

    def test_every_operation_keeps_the_attributes_it_cannot_edit(self):
        designer = self._designer(WITH_EXTRAS)
        designer.select_element("panel")

        designer.duplicate_selected()

        xml = designer.to_xml()
        self.assertEqual(xml.count("app:layout_constraintTop_toTopOf"), 2)
        self.assertEqual(xml.count('android:layout_weight="1"'), 2)

        designer.undo()

        self.assertEqual(designer.to_xml().count("app:layout_constraintTop_toTopOf"), 1)
        self.assertEqual(designer.to_xml().count('android:layout_weight="1"'), 1)

    def test_shortcuts_are_wired_to_the_same_operations(self):
        designer = self._designer()
        designer.add_component("Button")

        self.assertEqual(designer._duplicate_shortcut.key().toString(), "Ctrl+D")

        designer._duplicate_shortcut.activated.emit()
        self.assertEqual(designer.element_ids(), ["root", "button1", "button2"])

        designer._undo_shortcut.activated.emit()
        self.assertEqual(designer.element_ids(), ["root", "button1"])

        designer._redo_shortcut.activated.emit()
        self.assertEqual(designer.element_ids(), ["root", "button1", "button2"])

    def test_the_shortcuts_stay_off_for_the_root_layout(self):
        designer = self._designer()
        designer.add_component("Button")

        designer.select_element("root")
        self.assertFalse(designer._delete_shortcut.isEnabled())
        self.assertFalse(designer._duplicate_shortcut.isEnabled())

        designer.select_element("button1")
        self.assertTrue(designer._delete_shortcut.isEnabled())
        self.assertTrue(designer._duplicate_shortcut.isEnabled())



class TestPreviewDevices(DesignerWidgetTestCase):
    """The screen sizes the preview can show, and staying inside the canvas."""

    def test_the_selector_offers_several_screen_sizes(self):
        designer = self._designer()

        self.assertGreaterEqual(len(DEVICES), 3)
        self.assertEqual(designer.device_combo.count(), len(DEVICES))
        self.assertEqual(designer.device_combo.currentIndex(), 0)
        self.assertEqual(designer.preview.device, DEVICES[0])

    def test_choosing_a_device_changes_the_screen_size(self):
        designer = self._designer()

        designer.device_combo.setCurrentIndex(1)

        self.assertEqual(designer.preview.device, DEVICES[1])
        self.assertEqual(designer.preview.screen_width_dp, DEVICES[1].width_dp)
        self.assertEqual(
            designer.preview.content_rect().width(), DEVICES[1].width_dp
        )

    def test_the_layout_stays_inside_every_screen(self):
        designer = self._designer()
        designer.add_component("Button")

        for index, spec in enumerate(DEVICES):
            designer.set_device(index)
            content = designer.preview.content_rect()
            screen = designer.preview.screen_rect()
            rect = designer.preview.element_rect("button1")

            self.assertEqual(content.width(), spec.width_dp)
            self.assertAlmostEqual(
                content.height(), spec.height_dp - SYSTEM_BARS_DP, places=0
            )
            self.assertTrue(screen.contains(rect))
            self.assertGreater(designer.preview.scale, 0.0)

    def test_changing_the_device_never_changes_the_layout(self):
        designer = self._designer()
        designer.add_component("Button")
        before = designer.to_xml()

        self.assertTrue(designer.set_device("Tablet"))

        self.assertEqual(designer.preview.device.name, "Tablet")
        self.assertEqual(designer.to_xml(), before)
        self.assertEqual(designer.element_ids(), ["root", "button1"])

    def test_an_unknown_device_is_ignored(self):
        designer = self._designer()

        self.assertFalse(designer.set_device(99))
        self.assertFalse(designer.set_device("Nokia 3310"))
        self.assertEqual(designer.preview.device, DEVICES[0])

    def test_the_canvas_names_the_screen_and_the_zoom(self):
        designer = self._designer()

        caption = designer.preview.caption()
        device = designer.preview.device

        self.assertIn(device.name, caption)
        self.assertIn(f"{int(device.width_dp)} × {int(device.height_dp)}", caption)
        self.assertIn(f"{designer.preview.zoom_percent}%", caption)

    def test_the_preview_keeps_fitting_when_the_pane_shrinks(self):
        designer = self._designer()
        preview = designer.preview

        preview.resize(600, 900)
        large = preview.scale
        preview.resize(240, 320)
        small = preview.scale

        self.assertGreater(large, small)
        self.assertLessEqual(large, 1.0)
        self.assertGreater(small, 0.0)
        self.assertTrue(QRectF(0, 0, 240, 320).contains(preview.device_rect()))
        self.assertEqual(preview.element_rect("nope"), None)

    def test_a_device_with_no_layout_still_paints(self):
        designer = self._designer()

        for dark in (False, True):
            designer.refresh_theme(dark)
            self.assertEqual(designer.preview.dark, dark)
            self.assertFalse(designer.preview.grab().isNull())
            self.assertFalse(designer.grab().isNull())

    def test_the_three_panes_keep_their_shape_with_the_hierarchy(self):
        designer = self._designer()
        designer.resize(1000, 700)

        self.assertEqual(designer.splitter.count(), 3)
        self.assertIs(designer.splitter.widget(0), designer.palette)
        self.assertIs(designer.splitter.widget(1), designer.preview)
        self.assertIs(designer.splitter.widget(2), designer.properties)
        self.assertIs(designer.hierarchy, designer.palette.hierarchy)
        self.assertEqual(designer.palette.sidebar.count(), 2)



class TestDesignAndCodeStayInStep(unittest.TestCase):
    """A design gesture rewrites the code of its tab, and undo takes it back."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)

    def tearDown(self):
        self._temp_dir.cleanup()

    def _open(self, text: str = WITH_EXTRAS) -> FileEditorTab:
        path = _write(
            self.root
            / "app"
            / "src"
            / "main"
            / "res"
            / "layout"
            / "activity_main.xml",
            text,
        )
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)
        tab.design.preview.resize(600, 900)
        return tab

    def test_dropping_a_component_rewrites_the_code(self):
        tab = self._open()
        point = tab.design.preview.screen_rect().center()

        _drop(tab.design.preview, point, component_mime("Button"))

        code = tab.editor.toPlainText()
        self.assertIn("@+id/button1", code)
        self.assertTrue(tab.has_unsaved_changes())
        self.assertEqual(tab.mode_id, MODE_DESIGN)

    def test_moving_a_view_rewrites_the_code_order(self):
        tab = self._open()

        self.assertTrue(tab.design.move_element("caption", "root", 0))

        code = tab.editor.toPlainText()
        self.assertLess(code.index("@+id/caption"), code.index("@+id/panel"))

    def test_a_refused_move_reports_on_the_status_bar_without_editing(self):
        tab = self._open()
        notices = []
        tab.notice_requested.connect(
            lambda message, success: notices.append((message, success))
        )
        before = tab.editor.toPlainText()

        self.assertFalse(tab.design.move_element("panel", "caption"))

        self.assertFalse(notices[-1][1])
        self.assertIn("cannot contain views", notices[-1][0])
        self.assertEqual(tab.editor.toPlainText(), before)

    def test_designer_undo_takes_the_drop_back_out_of_the_code(self):
        tab = self._open()
        tab.design.add_component("Button")
        self.assertIn("@+id/button1", tab.editor.toPlainText())

        self.assertTrue(tab.design.undo())

        self.assertNotIn("@+id/button1", tab.editor.toPlainText())

    def test_duplicating_and_deleting_reach_the_code(self):
        tab = self._open()
        tab.design.select_element("caption")

        tab.design.duplicate_selected()

        code = tab.editor.toPlainText()
        self.assertEqual(code.count("@+id/caption"), 1)
        self.assertEqual(code.count("<TextView"), 2)

        tab.design.delete_selected()

        self.assertEqual(tab.editor.toPlainText().count("<TextView"), 1)

    def test_switching_to_code_and_back_keeps_a_move(self):
        tab = self._open()
        tab.design.move_element("caption", "root", 0)

        tab.set_mode(MODE_CODE)
        code = tab.editor.toPlainText()
        self.assertLess(code.index("@+id/caption"), code.index("@+id/panel"))

        tab.set_mode(MODE_DESIGN)
        self.assertEqual(tab.design.element_ids()[1], "caption")
        self.assertIsNone(tab.design.xml_error)

    def test_the_attributes_it_cannot_edit_survive_every_operation(self):
        tab = self._open()

        tab.design.resize_element("panel", 300, 200)
        tab.design.move_element("caption", "root", 0)

        code = tab.editor.toPlainText()
        self.assertIn("app:layout_constraintTop_toTopOf", code)
        self.assertIn('android:layout_weight="1"', code)
        self.assertIn('android:layout_width="300dp"', code)

    def test_the_file_stays_a_layout_android_can_read(self):
        tab = self._open()
        tab.design.add_component("LinearLayout")
        tab.design.select_element("linearLayout1")
        tab.design.duplicate_selected()
        tab.design.move_element("caption", "linearLayout1", 0)
        tab.design.resize_element("caption", 120, 32)
        tab.design.delete_selected()

        tree = parse_layout_xml(tab.editor.toPlainText())

        self.assertEqual(tree.root.component, "LinearLayout")
        self.assertEqual(
            [element.component for element in tree.elements()],
            ["LinearLayout", "FrameLayout", "LinearLayout", "LinearLayout"],
        )

    def test_editing_the_code_starts_a_fresh_undo_history(self):
        tab = self._open()
        tab.design.add_component("Button")
        self.assertTrue(tab.design.can_undo())

        tab.set_mode(MODE_CODE)
        tab.editor.setPlainText(
            tab.editor.toPlainText().replace("@+id/panel", "@+id/panel2")
        )
        tab.set_mode(MODE_DESIGN)

        self.assertFalse(tab.design.can_undo())
        self.assertIn("panel2", tab.design.element_ids())

