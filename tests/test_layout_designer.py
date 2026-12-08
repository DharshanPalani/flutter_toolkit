"""Tests for the visual Android layout designer.

The first group is the interface itself - the palette, the device and the header.
The rest covers what the designer can do: place views from the palette, draw them
like Android views, select one by clicking the screen, read and edit its
properties in the sidebar, and delete it again.
"""

import os
import sys
import unittest
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ui.designer.component_palette import ComponentPalette
from ui.designer.components import COMPONENTS, component_by_id, component_names
from ui.designer.element import LayoutTree
from ui.designer.layout_designer import LayoutDesigner
from ui.designer.palette import designer_colors
from ui.designer.preview import (
    DEVICE_HEIGHT_DP,
    DEVICE_WIDTH_DP,
    NAV_BAR_DP,
    STATUS_BAR_DP,
    DevicePreview,
)
from ui.designer.properties import (
    DIMENSIONS_SECTION,
    IDENTITY_SECTION,
    MARGINS_SECTION,
    MATCH_PARENT,
    PADDING_DEFAULT_DP,
    PADDING_SECTION,
    default_properties,
    is_color,
    is_valid_id,
    normalise_dimension,
    parse_dimension,
    properties_for,
)
from ui.designer.properties_panel import NO_PARENT, PropertiesPanel
from ui.designer.renderer import (
    CONTAINER_PADDING_DP,
    ITEM_SPACING_DP,
    PASSWORD_MASK,
    build_frames,
    content_rect,
    input_hint,
    paint_frames,
)
from ui.editor.file_types import MODE_CODE, MODE_DESIGN

LAYOUT = Path("app") / "src" / "main" / "res" / "layout" / "activity_main.xml"


class DesignerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)


class TestComponentCatalogue(unittest.TestCase):
    def test_catalogue_holds_the_seven_initial_components(self):
        self.assertEqual(
            component_names(),
            [
                "TextView",
                "EditText",
                "Button",
                "ImageView",
                "LinearLayout",
                "FrameLayout",
                "ScrollView",
            ],
        )
        self.assertTrue(all(spec.summary for spec in COMPONENTS))

    def test_components_are_looked_up_by_android_class_name(self):
        self.assertEqual(component_by_id("Button").glyph, "button")
        self.assertIsNone(component_by_id("RecyclerView"))


class TestComponentPalette(DesignerTestCase):
    def _palette(self) -> ComponentPalette:
        palette = ComponentPalette()
        self.addCleanup(palette.deleteLater)
        return palette

    def test_palette_lists_the_components_in_order(self):
        palette = self._palette()

        self.assertEqual(palette.component_names(), component_names())
        self.assertEqual(palette.component_id(0), "TextView")
        self.assertEqual(palette.component_id(6), "ScrollView")
        self.assertIsNone(palette.component_id(99))
        self.assertIsNone(palette.selected_component())

    def test_palette_reports_the_selected_component(self):
        palette = self._palette()

        palette.list.setCurrentRow(2)

        self.assertEqual(palette.selected_component(), "Button")

    def test_palette_repaints_after_a_theme_change(self):
        palette = self._palette()
        palette.resize(190, 320)

        palette.refresh_theme(True)

        self.assertTrue(palette._delegate._dark)
        self.assertFalse(palette.grab().isNull())


class TestDevicePreview(DesignerTestCase):
    def _preview(self) -> DevicePreview:
        preview = DevicePreview()
        self.addCleanup(preview.deleteLater)
        return preview

    def test_device_is_centred_and_scaled_to_fit(self):
        preview = self._preview()
        preview.resize(600, 900)

        device = preview.device_rect()
        screen = preview.screen_rect()

        self.assertTrue(QRectF(0, 0, 600, 900).contains(device))
        self.assertAlmostEqual(device.center().x(), 300.0, places=1)
        self.assertAlmostEqual(device.center().y(), 450.0, places=1)
        self.assertAlmostEqual(
            device.width() / device.height(),
            DEVICE_WIDTH_DP / DEVICE_HEIGHT_DP,
            places=3,
        )
        # The screen sits inside the bezel.
        self.assertTrue(device.contains(screen))
        self.assertLess(screen.width(), device.width())

    def test_scale_shrinks_with_the_window_and_never_zooms_past_100(self):
        preview = self._preview()

        preview.resize(400, 1000)
        tall = preview.scale
        preview.resize(200, 320)
        small = preview.scale

        self.assertGreater(tall, small)
        self.assertLessEqual(tall, 1.0)
        self.assertGreater(small, 0.0)

    def test_preview_paints_in_both_themes(self):
        preview = self._preview()
        preview.resize(420, 700)

        for dark in (False, True):
            preview.refresh_theme(dark)
            self.assertEqual(preview.dark, dark)
            self.assertFalse(preview.grab().isNull())


class TestPropertiesPanel(DesignerTestCase):
    def test_empty_state_explains_that_nothing_is_selected(self):
        panel = PropertiesPanel()
        self.addCleanup(panel.deleteLater)

        self.assertTrue(panel.is_empty())
        self.assertEqual(panel.empty_message(), "No element selected")
        self.assertIn("Select a view", panel.empty_hint.text())


class TestLayoutDesigner(DesignerTestCase):
    def _designer(self, path: Path = LAYOUT, dark: bool = False):
        designer = LayoutDesigner(path, dark)
        self.addCleanup(designer.deleteLater)
        return designer

    def test_header_shows_the_file_name_and_both_modes(self):
        designer = self._designer()

        self.assertEqual(designer.file_name, "activity_main.xml")
        self.assertEqual(designer.file_label.text(), "activity_main.xml")
        self.assertEqual(
            [mode.label for mode in designer.mode_switch.modes],
            ["Design", "Code"],
        )
        self.assertFalse(designer.mode_switch.isHidden())
        self.assertEqual(designer.mode_id, MODE_DESIGN)

    def test_header_switch_requests_the_other_mode(self):
        designer = self._designer()
        requested = []
        designer.mode_requested.connect(requested.append)

        self.assertTrue(designer.mode_switch.activate_index(1))

        self.assertEqual(requested, [MODE_CODE])
        self.assertEqual(designer.mode_id, MODE_CODE)

    def test_set_mode_only_displays_the_mode(self):
        designer = self._designer()
        requested = []
        designer.mode_requested.connect(requested.append)

        designer.set_mode(MODE_CODE)

        self.assertEqual(designer.mode_id, MODE_CODE)
        self.assertEqual(requested, [])

    def test_the_three_panes_fill_the_body(self):
        designer = self._designer()
        designer.resize(1000, 700)
        designer.grab()

        self.assertEqual(designer.splitter.count(), 3)
        self.assertEqual(designer.splitter.orientation(), Qt.Orientation.Horizontal)
        self.assertIs(designer.splitter.widget(0), designer.palette)
        self.assertIs(designer.splitter.widget(1), designer.preview)
        self.assertIs(designer.splitter.widget(2), designer.properties)
        self.assertFalse(designer.preview.isHidden())

        # The preview takes the leftover width; the sidebars stay narrow.
        palette_width, preview_width, properties_width = designer.splitter.sizes()
        self.assertGreater(preview_width, palette_width)
        self.assertGreater(preview_width, properties_width)
        self.assertGreater(palette_width, 0)
        self.assertGreater(properties_width, 0)

    def test_designer_paints_in_both_themes(self):
        designer = self._designer()
        designer.resize(1000, 700)

        for dark in (False, True):
            designer.refresh_theme(dark)
            self.assertFalse(designer.grab().isNull())
            self.assertEqual(designer.preview.dark, dark)
            self.assertEqual(
                designer_colors(dark)["canvas_bg"],
                "#141416" if dark else "#F1F1F3",
            )


class TestElementTree(unittest.TestCase):
    def test_a_new_layout_starts_with_a_linear_layout_root(self):
        tree = LayoutTree()

        self.assertEqual(tree.root.component, "LinearLayout")
        self.assertEqual(tree.root.element_id, "root")
        self.assertTrue(tree.root.is_root)
        self.assertTrue(tree.root.is_container)
        self.assertEqual(tree.elements(), [tree.root])
        self.assertEqual(tree.root.children, ())

    def test_added_views_get_unique_android_style_ids(self):
        tree = LayoutTree()

        added = [tree.add(spec.id) for spec in COMPONENTS]

        self.assertEqual(
            [element.element_id for element in added],
            [
                "textView1",
                "editText1",
                "button1",
                "imageView1",
                "linearLayout1",
                "frameLayout1",
                "scrollView1",
            ],
        )
        self.assertEqual(len({element.element_id for element in added}), 7)

    def test_new_views_belong_to_the_root_layout_in_order(self):
        tree = LayoutTree()

        first = tree.add("TextView")
        second = tree.add("Button")

        self.assertIs(first.parent, tree.root)
        self.assertIs(second.parent, tree.root)
        self.assertEqual(tree.root.children, (first, second))
        self.assertEqual(len(tree), 3)
        self.assertEqual(tree.elements()[0], tree.root)
        self.assertIs(tree.find("button1"), second)

    def test_containers_nest_and_non_containers_do_not(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        nested = tree.add("Button", column)

        self.assertIs(nested.parent, column)
        self.assertEqual(column.children, (nested,))
        text = tree.add("TextView")
        with self.assertRaises(ValueError):
            tree.add("Button", text)

    def test_ids_are_never_handed_out_twice(self):
        tree = LayoutTree()

        tree.add("Button")
        deleted = tree.add("Button")
        self.assertTrue(tree.remove(deleted.element_id))
        replacement = tree.add("Button")

        self.assertEqual(deleted.element_id, "button2")
        self.assertEqual(replacement.element_id, "button3")
        self.assertIsNone(tree.find("button2"))

    def test_unknown_components_and_missing_ids_are_rejected(self):
        tree = LayoutTree()

        with self.assertRaises(ValueError):
            tree.add("RecyclerView")

        self.assertFalse(tree.remove("nothing"))
        self.assertFalse(tree.remove(tree.root.element_id))
        self.assertTrue(tree.root.is_root)

    def test_find_tolerates_an_empty_selection(self):
        tree = LayoutTree()

        self.assertIsNone(tree.find(None))
        self.assertIsNone(tree.find(""))
        self.assertIsNone(tree.find("textView1"))


class TestRenderer(unittest.TestCase):
    WIDTH_DP = DEVICE_WIDTH_DP
    HEIGHT_DP = DEVICE_HEIGHT_DP - STATUS_BAR_DP - NAV_BAR_DP

    def _frames(self, *components: str):
        tree = LayoutTree()
        for component in components:
            tree.add(component)
        return build_frames(tree, self.WIDTH_DP, self.HEIGHT_DP)

    def _frame(self, frames, element_id: str) -> QRectF:
        for frame in frames:
            if frame.element.element_id == element_id:
                return frame.rect
        self.fail(f"{element_id} was not placed")

    def test_an_empty_layout_draws_nothing(self):
        self.assertEqual(build_frames(None, self.WIDTH_DP, self.HEIGHT_DP), [])
        self.assertEqual(build_frames(LayoutTree(), 0, 0), [])

    def test_the_root_spans_the_whole_content_area(self):
        frames = self._frames()

        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].element.component, "LinearLayout")
        self.assertEqual(
            frames[0].rect, QRectF(0, 0, self.WIDTH_DP, self.HEIGHT_DP)
        )

    def test_views_flow_downwards_with_spacing_and_padding(self):
        frames = self._frames("TextView", "Button")

        text = self._frame(frames, "textView1")
        button = self._frame(frames, "button1")

        self.assertAlmostEqual(text.left(), CONTAINER_PADDING_DP)
        self.assertAlmostEqual(text.top(), CONTAINER_PADDING_DP)
        self.assertAlmostEqual(text.width(), 160.0)
        self.assertAlmostEqual(button.top(), text.bottom() + ITEM_SPACING_DP)
        self.assertAlmostEqual(button.width(), 120.0)

    def test_a_filling_view_stretches_to_the_parent_content_width(self):
        frames = self._frames("EditText")

        field = self._frame(frames, "editText1")
        inner = content_rect(build_frames(LayoutTree(), 360, 756)[0].rect)

        self.assertAlmostEqual(field.width(), inner.width())
        self.assertAlmostEqual(field.right(), inner.right())

    def test_every_element_is_placed_parents_before_children(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        tree.add("Button", column)
        tree.add("TextView")

        frames = build_frames(tree, self.WIDTH_DP, self.HEIGHT_DP)

        self.assertEqual(
            [frame.element.element_id for frame in frames],
            ["root", "linearLayout1", "button1", "textView1"],
        )

    def test_nested_children_stay_inside_their_container(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        tree.add("Button", column)
        frames = build_frames(tree, self.WIDTH_DP, self.HEIGHT_DP)

        container = self._frame(frames, "linearLayout1")
        button = self._frame(frames, "button1")
        inner = content_rect(container)

        self.assertTrue(container.contains(button))
        self.assertAlmostEqual(button.left(), inner.left())
        self.assertAlmostEqual(button.top(), inner.top())

    def test_a_frame_layout_stacks_its_children_on_one_origin(self):
        tree = LayoutTree()
        stack = tree.add("FrameLayout")
        tree.add("TextView", stack)
        tree.add("Button", stack)
        frames = build_frames(tree, self.WIDTH_DP, self.HEIGHT_DP)

        stack_rect = self._frame(frames, "frameLayout1")
        text = self._frame(frames, "textView1")
        button = self._frame(frames, "button1")

        self.assertEqual(text.topLeft(), button.topLeft())
        self.assertEqual(text.topLeft(), content_rect(stack_rect).topLeft())


class TestDevicePreviewInteraction(DesignerTestCase):
    def _preview(self, *components: str):
        preview = DevicePreview()
        self.addCleanup(preview.deleteLater)
        preview.resize(600, 900)
        tree = LayoutTree()
        for component in components:
            tree.add(component)
        preview.set_tree(tree)
        preview.grab()
        return preview, tree

    def test_the_tree_is_drawn_inside_the_screen(self):
        preview, _ = self._preview("TextView", "Button")

        self.assertEqual(
            [frame.element.element_id for frame in preview.frames()],
            ["root", "textView1", "button1"],
        )
        screen = preview.screen_rect()
        for element_id in ("root", "textView1", "button1"):
            rect = preview.element_rect(element_id)
            self.assertIsNotNone(rect)
            self.assertTrue(screen.contains(rect))

    def test_a_freshly_added_view_sits_below_the_status_bar(self):
        preview, _ = self._preview("TextView")

        rect = preview.element_rect("textView1")
        screen = preview.screen_rect()

        self.assertGreater(
            rect.top(), screen.top() + STATUS_BAR_DP * preview.scale
        )

    def test_unknown_elements_have_no_rectangle(self):
        preview, _ = self._preview("TextView")

        self.assertIsNone(preview.element_rect("nope"))
        self.assertIsNone(preview.element_at(QPointF(0, 0)))
        self.assertIsNone(preview.element_at(QPointF(9999, 9999)))

    def test_hit_testing_finds_the_view_under_the_pointer(self):
        preview, _ = self._preview("TextView", "Button")

        for element_id in ("textView1", "button1"):
            rect = preview.element_rect(element_id)
            self.assertEqual(preview.element_at(rect.center()), element_id)

    def test_clicking_a_view_asks_the_designer_to_select_it(self):
        preview, _ = self._preview("TextView", "Button")
        requested = []
        preview.selection_requested.connect(requested.append)

        QTest.mouseClick(
            preview,
            Qt.MouseButton.LeftButton,
            pos=preview.element_rect("button1").center().toPoint(),
        )

        self.assertEqual(requested, ["button1"])

    def test_clicking_empty_space_clears_the_selection_instead_of_the_root(self):
        preview, _ = self._preview("TextView")
        preview.set_selected("textView1")
        requested = []
        preview.selection_requested.connect(requested.append)
        screen = preview.screen_rect()

        QTest.mouseClick(
            preview,
            Qt.MouseButton.LeftButton,
            pos=QPointF(screen.center().x(), screen.bottom() - 6).toPoint(),
        )

        self.assertEqual(requested, [None])
        self.assertEqual(preview.selected_id, "textView1")

    def test_the_delete_key_is_reported_not_acted_on(self):
        preview, _ = self._preview("Button")
        requests = []
        preview.delete_requested.connect(lambda: requests.append(True))

        QTest.keyClick(preview, Qt.Key.Key_Delete)

        self.assertEqual(requests, [True])
        self.assertIsNotNone(preview.tree.find("button1"))

    def test_the_outline_follows_the_selection(self):
        preview, _ = self._preview("TextView", "Button")

        preview.set_selected("button1")
        self.assertEqual(preview.selected_id, "button1")

        preview.set_selected(None)
        self.assertIsNone(preview.selected_id)
        self.assertFalse(preview.grab().isNull())


class TestLayoutDesignerContent(DesignerTestCase):
    def _designer(self, dark: bool = False) -> LayoutDesigner:
        designer = LayoutDesigner(LAYOUT, dark)
        self.addCleanup(designer.deleteLater)
        designer.resize(1000, 700)
        designer.preview.resize(600, 900)
        return designer

    def test_clicking_a_palette_row_adds_that_component(self):
        designer = self._designer()

        designer.palette.list.itemClicked.emit(designer.palette.list.item(2))

        self.assertEqual(designer.element_ids(), ["root", "button1"])
        self.assertEqual(designer.selected_id, "button1")
        element = designer.selected_element
        self.assertEqual(element.component, "Button")
        self.assertIs(element.parent, designer.tree.root)

    def test_every_palette_component_can_be_placed(self):
        designer = self._designer()

        added = [designer.add_component(spec.id) for spec in COMPONENTS]

        self.assertEqual(
            [element.element_id for element in added],
            [
                "textView1",
                "editText1",
                "button1",
                "imageView1",
                "linearLayout1",
                "frameLayout1",
                "scrollView1",
            ],
        )
        self.assertEqual(len(designer.element_ids()), 8)
        self.assertEqual(len(designer.preview.frames()), 8)
        self.assertEqual(designer.selected_id, "scrollView1")

    def test_ids_stay_unique_while_adding_the_same_view_twice(self):
        designer = self._designer()

        designer.add_component("Button")
        designer.add_component("Button")
        third = designer.add_component("Button")

        self.assertEqual(third.element_id, "button3")
        self.assertEqual(len(set(designer.element_ids())), 4)

    def test_unknown_components_are_ignored(self):
        designer = self._designer()

        self.assertIsNone(designer.add_component("RecyclerView"))
        self.assertEqual(designer.element_ids(), ["root"])
        self.assertIsNone(designer.selected_id)

    def test_a_new_view_becomes_the_selection(self):
        designer = self._designer()

        designer.add_component("EditText")

        self.assertEqual(designer.selected_id, "editText1")
        self.assertEqual(designer.preview.selected_id, "editText1")
        self.assertEqual(designer.properties.element_type(), "EditText")
        self.assertEqual(designer.properties.id_value.text(), "editText1")
        self.assertEqual(designer.properties.parent_value.text(), "LinearLayout")
        self.assertFalse(designer.properties.details_page.isHidden())
        self.assertTrue(designer.properties.empty_state.isHidden())
        self.assertTrue(designer.properties.delete_button.isEnabled())

    def test_clicking_the_device_selects_the_view_under_the_cursor(self):
        designer = self._designer()
        designer.add_component("TextView")
        designer.add_component("Button")

        rect = designer.preview.element_rect("button1")
        QTest.mouseClick(
            designer.preview,
            Qt.MouseButton.LeftButton,
            pos=rect.center().toPoint(),
        )

        self.assertEqual(designer.selected_id, "button1")
        self.assertEqual(designer.properties.id_value.text(), "button1")

    def test_clicking_empty_space_clears_the_selection(self):
        designer = self._designer()
        designer.add_component("TextView")
        screen = designer.preview.screen_rect()

        QTest.mouseClick(
            designer.preview,
            Qt.MouseButton.LeftButton,
            pos=QPointF(screen.center().x(), screen.bottom() - 6).toPoint(),
        )

        self.assertIsNone(designer.selected_id)
        self.assertIsNone(designer.preview.selected_id)
        self.assertTrue(designer.properties.is_empty())
        self.assertEqual(designer.properties.empty_message(), "No element selected")

    def test_selecting_another_view_moves_the_selection(self):
        designer = self._designer()
        designer.add_component("TextView")
        designer.add_component("Button")

        designer.select_element("textView1")

        self.assertEqual(designer.selected_id, "textView1")
        self.assertEqual(designer.preview.selected_id, "textView1")
        self.assertEqual(designer.properties.element_type(), "TextView")


class TestLayoutDesignerDeletion(DesignerTestCase):
    def _designer(self) -> LayoutDesigner:
        designer = LayoutDesigner(LAYOUT)
        self.addCleanup(designer.deleteLater)
        designer.resize(1000, 700)
        designer.preview.resize(600, 900)
        return designer

    def test_the_delete_button_removes_the_selection(self):
        designer = self._designer()
        designer.add_component("Button")

        designer.properties.delete_button.click()

        self.assertEqual(designer.element_ids(), ["root"])
        self.assertIsNone(designer.tree.find("button1"))
        self.assertIsNone(designer.selected_id)
        self.assertTrue(designer.properties.is_empty())

    def test_the_delete_key_removes_the_selection(self):
        designer = self._designer()
        designer.add_component("TextView")
        designer.add_component("Button")
        designer.select_element("textView1")
        self.assertTrue(designer._delete_shortcut.isEnabled())

        QTest.keyClick(designer.preview, Qt.Key.Key_Delete)

        self.assertEqual(designer.element_ids(), ["root", "button1"])
        self.assertIsNone(designer.selected_id)

    def test_the_delete_key_does_nothing_without_a_selection(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.select_element(None)

        self.assertFalse(designer._delete_shortcut.isEnabled())
        self.assertFalse(designer.delete_selected())
        self.assertEqual(designer.element_ids(), ["root", "button1"])

    def test_the_root_layout_can_be_inspected_but_never_deleted(self):
        designer = self._designer()
        designer.add_component("Button")

        designer.select_element("root")

        self.assertEqual(designer.properties.element_type(), "LinearLayout")
        self.assertEqual(designer.properties.id_value.text(), "root")
        self.assertEqual(designer.properties.parent_value.text(), NO_PARENT)
        self.assertFalse(designer.properties.delete_button.isEnabled())
        self.assertFalse(designer._delete_shortcut.isEnabled())
        self.assertFalse(designer.delete_selected())
        self.assertEqual(designer.element_ids(), ["root", "button1"])

    def test_deleting_one_view_keeps_the_others_in_order(self):
        designer = self._designer()
        for component in ("TextView", "EditText", "Button"):
            designer.add_component(component)
        designer.select_element("editText1")

        self.assertTrue(designer.delete_selected())

        self.assertEqual(designer.element_ids(), ["root", "textView1", "button1"])
        self.assertEqual(
            [frame.element.element_id for frame in designer.preview.frames()],
            ["root", "textView1", "button1"],
        )
        self.assertIsNone(designer.preview.selected_id)

    def test_a_deleted_view_can_be_added_again_under_a_new_name(self):
        designer = self._designer()
        designer.add_component("Button")
        designer.delete_selected()

        replacement = designer.add_component("Button")

        self.assertEqual(replacement.element_id, "button2")
        self.assertEqual(designer.element_ids(), ["root", "button2"])

    def test_views_are_placed_in_both_themes(self):
        designer = self._designer()

        for dark in (False, True):
            designer.refresh_theme(dark)
            designer.add_component("Button")

            self.assertEqual(designer.preview.dark, dark)
            self.assertEqual(designer.properties.element_type(), "Button")
            self.assertEqual(designer.properties.parent_value.text(), "LinearLayout")
            self.assertEqual(len(designer.preview.frames()), len(designer.tree))
            self.assertFalse(designer.grab().isNull())


class TestViewProperties(unittest.TestCase):
    """The property catalogue: what a view offers and what its values mean."""

    def test_every_view_offers_identity_dimensions_and_spacing(self):
        for spec in COMPONENTS:
            keys = [definition.key for definition in properties_for(spec.id)]
            self.assertEqual(keys[0], "id", spec.id)
            for key in (
                "width",
                "height",
                "margin_start",
                "margin_end",
                "margin_top",
                "margin_bottom",
                "padding_start",
                "padding_end",
                "padding_top",
                "padding_bottom",
            ):
                self.assertIn(key, keys, spec.id)

    def test_only_relevant_properties_are_offered(self):
        def keys(component):
            return [spec.key for spec in properties_for(component)]

        self.assertIn("hint", keys("EditText"))
        self.assertIn("input_type", keys("EditText"))
        self.assertIn("single_line", keys("EditText"))
        self.assertNotIn("hint", keys("Button"))
        self.assertNotIn("text_color", keys("EditText"))
        self.assertIn("text_color", keys("TextView"))
        self.assertIn("scale_type", keys("ImageView"))
        self.assertNotIn("text", keys("ImageView"))
        self.assertIn("orientation", keys("LinearLayout"))
        self.assertNotIn("orientation", keys("FrameLayout"))
        self.assertIn("fill_viewport", keys("ScrollView"))
        self.assertNotIn("fill_viewport", keys("TextView"))

    def test_defaults_follow_the_component_catalogue(self):
        text = default_properties("TextView")
        self.assertEqual(text["width"], "160dp")
        self.assertEqual(text["height"], "24dp")
        self.assertEqual(text["text"], "TextView")
        self.assertEqual(text["gravity"], "start")
        self.assertEqual(default_properties("EditText")["width"], MATCH_PARENT)
        self.assertEqual(default_properties("Button")["text"], "Button")
        self.assertIs(default_properties("Button")["enabled"], True)

    def test_containers_get_padding_and_leaf_views_do_not(self):
        self.assertEqual(
            default_properties("LinearLayout")["padding_top"],
            PADDING_DEFAULT_DP,
        )
        self.assertEqual(
            default_properties("ScrollView")["padding_start"],
            PADDING_DEFAULT_DP,
        )
        self.assertEqual(default_properties("Button")["padding_start"], 0)
        self.assertEqual(default_properties("Button")["margin_top"], 0)

    def test_identifiers_follow_android_resource_names(self):
        for name in ("textView1", "submit_button", "_private", "a1", "loginButton"):
            self.assertTrue(is_valid_id(name), name)
        for name in ("", "1button", "two words", "dash-name", "@+id/button", "b!"):
            self.assertFalse(is_valid_id(name), name)

    def test_dimensions_parse_and_normalise(self):
        self.assertEqual(parse_dimension("wrap_content").kind, "wrap_content")
        self.assertEqual(parse_dimension("match_parent").kind, "match_parent")
        self.assertEqual(parse_dimension("120dp").value, 120.0)
        self.assertEqual(parse_dimension(" 12.5 dp ").value, 12.5)
        self.assertIsNone(parse_dimension("wide"))
        self.assertIsNone(parse_dimension(None))
        self.assertEqual(normalise_dimension("120"), "120dp")
        self.assertEqual(normalise_dimension("96dp"), "96dp")
        self.assertEqual(normalise_dimension("match_parent"), "match_parent")
        self.assertIsNone(normalise_dimension("big"))

    def test_colours_must_be_six_digit_hex(self):
        self.assertTrue(is_color("#FF0000"))
        self.assertTrue(is_color("#1a2B3c"))
        self.assertFalse(is_color("red"))
        self.assertFalse(is_color("#FFF"))
        self.assertFalse(is_color(""))


class TestElementProperties(unittest.TestCase):
    """The element tree's half of editing: values and identifiers."""

    def test_a_new_element_carries_the_component_defaults(self):
        tree = LayoutTree()
        button = tree.add("Button")

        self.assertEqual(button.property("text"), "Button")
        self.assertEqual(button.property("width"), "120dp")
        self.assertIs(button.property("enabled"), True)
        self.assertEqual(button.property("padding_start"), 0)

    def test_edits_are_stored_on_the_element(self):
        tree = LayoutTree()
        text = tree.add("TextView")

        text.set_property("text", "Hello")
        text.set_property("text_size", 20)

        self.assertEqual(text.property("text"), "Hello")
        self.assertEqual(text.properties["text_size"], 20)
        self.assertEqual(tree.find("textView1").property("text"), "Hello")

    def test_the_root_fills_the_preview_by_default(self):
        tree = LayoutTree()

        self.assertEqual(tree.root.property("width"), MATCH_PARENT)
        self.assertEqual(tree.root.property("height"), MATCH_PARENT)

    def test_renaming_keeps_the_values_and_the_hierarchy(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        button = tree.add("Button", column)
        button.set_property("text", "Save")

        self.assertIsNone(tree.rename("button1", "submitButton"))

        self.assertEqual(button.element_id, "submitButton")
        self.assertIs(tree.find("submitButton"), button)
        self.assertIsNone(tree.find("button1"))
        self.assertEqual(tree.root.children, (column,))
        self.assertEqual(button.property("text"), "Save")

    def test_renaming_refuses_duplicates_and_bad_names(self):
        tree = LayoutTree()
        tree.add("Button")
        tree.add("TextView")

        self.assertIn("already used", tree.rename("textView1", "button1"))
        self.assertIn("letter or underscore", tree.rename("textView1", "9lives"))
        self.assertIn("no longer", tree.rename("nothing", "anything"))
        self.assertIsNone(tree.rename("textView1", "textView1"))
        self.assertEqual(tree.find("textView1").element_id, "textView1")

    def test_a_renamed_view_never_lends_its_old_name_out(self):
        tree = LayoutTree()
        button = tree.add("Button")

        tree.rename(button.element_id, "submitButton")

        self.assertEqual(tree.add("Button").element_id, "button2")


class TestRendererProperties(DesignerTestCase):
    """What the selected view's values do to the geometry and the pixels."""

    WIDTH_DP = DEVICE_WIDTH_DP
    HEIGHT_DP = DEVICE_HEIGHT_DP - STATUS_BAR_DP - NAV_BAR_DP
    BACKGROUND = "#FFFFFF"

    def _tree(self, *components: str) -> LayoutTree:
        tree = LayoutTree()
        for component in components:
            tree.add(component)
        return tree

    def _frames(self, tree: LayoutTree):
        return build_frames(tree, self.WIDTH_DP, self.HEIGHT_DP)

    def _rect(self, tree: LayoutTree, element_id: str) -> QRectF:
        for frame in self._frames(tree):
            if frame.element.element_id == element_id:
                return frame.rect
        self.fail(f"{element_id} was not placed")

    def _render(self, tree: LayoutTree, dark: bool = False, selected=None):
        """Paint the tree onto a blank screen, exactly like the preview does."""
        image = QImage(
            int(self.WIDTH_DP),
            int(self.HEIGHT_DP),
            QImage.Format.Format_ARGB32,
        )
        image.fill(QColor(self.BACKGROUND))
        painter = QPainter(image)
        paint_frames(painter, self._frames(tree), dark, selected)
        painter.end()
        return image

    @staticmethod
    def _pixels(image) -> bytes:
        return bytes(image.constBits())

    def _ink_bounds(self, image, rect: QRectF):
        """The left and right pixel of whatever was drawn inside ``rect``."""
        background = QColor(self.BACKGROUND)
        left = right = None
        for x in range(int(rect.left()), int(rect.right())):
            for y in range(int(rect.top()), int(rect.bottom())):
                if image.pixelColor(x, y) != background:
                    left = x if left is None else left
                    right = x
                    break
        return left, right

    def _contains_colour(self, image, rect: QRectF, colour: QColor, tolerance=48):
        """True when ``rect`` holds a pixel within ``tolerance`` of ``colour``."""
        for x in range(int(rect.left()), int(rect.right())):
            for y in range(int(rect.top()), int(rect.bottom())):
                pixel = image.pixelColor(x, y)
                if (
                    abs(pixel.red() - colour.red()) <= tolerance
                    and abs(pixel.green() - colour.green()) <= tolerance
                    and abs(pixel.blue() - colour.blue()) <= tolerance
                ):
                    return True
        return False

    def test_a_view_keeps_the_size_it_is_given(self):
        tree = self._tree("TextView")
        text = tree.find("textView1")
        text.set_property("width", "200dp")
        text.set_property("height", "48dp")

        rect = self._rect(tree, "textView1")

        self.assertAlmostEqual(rect.width(), 200.0)
        self.assertAlmostEqual(rect.height(), 48.0)

    def test_wrap_content_uses_the_catalogue_size_and_match_parent_stretches(self):
        tree = self._tree("TextView", "EditText")
        inner = content_rect(
            build_frames(LayoutTree(), self.WIDTH_DP, self.HEIGHT_DP)[0].rect
        )

        self.assertAlmostEqual(self._rect(tree, "textView1").width(), 160.0)
        self.assertAlmostEqual(self._rect(tree, "editText1").width(), inner.width())

        tree.find("editText1").set_property("width", "wrap_content")

        self.assertAlmostEqual(self._rect(tree, "editText1").width(), 288.0)

    def test_margins_push_a_view_away_from_its_neighbours(self):
        tree = self._tree("TextView", "Button")
        text = tree.find("textView1")
        text.set_property("margin_start", 16)
        text.set_property("margin_top", 12)
        text.set_property("margin_bottom", 20)

        text_rect = self._rect(tree, "textView1")

        self.assertAlmostEqual(text_rect.left(), CONTAINER_PADDING_DP + 16)
        self.assertAlmostEqual(text_rect.top(), CONTAINER_PADDING_DP + 12)
        self.assertAlmostEqual(
            self._rect(tree, "button1").top(),
            text_rect.bottom() + 20 + ITEM_SPACING_DP,
        )

    def test_a_containers_padding_shrinks_the_area_its_children_live_in(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        tree.add("Button", column)
        column.set_property("padding_start", 20)
        column.set_property("padding_top", 16)

        container = self._rect(tree, "linearLayout1")
        button = self._rect(tree, "button1")

        self.assertAlmostEqual(button.left(), container.left() + 20)
        self.assertAlmostEqual(button.top(), container.top() + 16)

    def test_a_layouts_gravity_moves_its_children_across_the_cross_axis(self):
        tree = LayoutTree()
        column = tree.add("LinearLayout")
        tree.add("Button", column)
        container = self._rect(tree, "linearLayout1")

        centered = self._rect(tree, "button1")
        column.set_property("gravity", "center")
        button = self._rect(tree, "button1")

        self.assertAlmostEqual(button.center().x(), container.center().x(), places=1)

        column.set_property("gravity", "end")
        button = self._rect(tree, "button1")

        self.assertAlmostEqual(
            button.right(),
            container.right() - CONTAINER_PADDING_DP,
        )
        self.assertGreater(button.left(), centered.left())

    def test_text_gravity_moves_the_label_inside_the_view(self):
        tree = self._tree("TextView")
        text = tree.find("textView1")
        text.set_property("text", "Pick me")

        start = self._ink_bounds(self._render(tree), self._rect(tree, "textView1"))
        text.set_property("gravity", "end")
        end = self._ink_bounds(self._render(tree), self._rect(tree, "textView1"))

        self.assertIsNotNone(start[0])
        self.assertGreater(end[0], start[0])
        self.assertLessEqual(start[0], int(CONTAINER_PADDING_DP) + 2)

    def test_a_horizontal_linear_layout_lays_children_in_a_row(self):
        tree = LayoutTree()
        row = tree.add("LinearLayout")
        tree.add("Button", row)
        tree.add("TextView", row)

        stacked_top = self._rect(tree, "textView1").top()

        row.set_property("orientation", "horizontal")
        first = self._rect(tree, "button1")
        second = self._rect(tree, "textView1")

        self.assertNotAlmostEqual(second.top(), stacked_top)
        self.assertAlmostEqual(first.top(), second.top())
        self.assertAlmostEqual(second.left(), first.right() + ITEM_SPACING_DP)

    def test_a_scroll_view_stretches_its_child_only_when_asked(self):
        tree = LayoutTree()
        scroll = tree.add("ScrollView")
        child = tree.add("Button", scroll)
        child.set_property("height", MATCH_PARENT)
        container = self._rect(tree, "scrollView1")

        stretched = self._rect(tree, "button1").height()
        scroll.set_property("fill_viewport", False)
        natural = self._rect(tree, "button1").height()

        self.assertAlmostEqual(stretched, container.height() - 2 * CONTAINER_PADDING_DP)
        self.assertAlmostEqual(natural, 40.0)

    def test_the_text_colour_and_size_reach_the_canvas(self):
        tree = self._tree("TextView")
        text = tree.find("textView1")
        text.set_property("text", "Red")
        text.set_property("height", "48dp")
        plain = self._render(tree)
        rect = self._rect(tree, "textView1")
        plain_ink = self._ink_bounds(plain, rect)

        text.set_property("text_color", "#FF0000")
        text.set_property("text_size", 28)
        red = self._render(tree)

        self.assertFalse(self._contains_colour(plain, rect, QColor("#FF0000")))
        self.assertTrue(self._contains_colour(red, rect, QColor("#FF0000")))
        self.assertIsNotNone(plain_ink[0])
        self.assertNotEqual(self._pixels(plain), self._pixels(red))

    def test_a_disabled_button_is_drawn_in_the_muted_colours(self):
        tree = self._tree("Button")
        rect = self._rect(tree, "button1")
        colors = designer_colors(False)
        # A point well inside the button, clear of the corner radius and the label.
        inside = (int(rect.left()) + 6, int(rect.top()) + 6)

        enabled = self._render(tree)
        self.assertEqual(
            enabled.pixelColor(*inside).name(),
            QColor(colors["button_fill"]).name(),
        )

        tree.find("button1").set_property("enabled", False)
        disabled = self._render(tree)

        self.assertEqual(
            disabled.pixelColor(*inside).name(),
            QColor(colors["button_disabled_fill"]).name(),
        )
        self.assertNotEqual(self._pixels(enabled), self._pixels(disabled))
        self.assertTrue(
            self._contains_colour(
                disabled,
                rect,
                QColor(colors["button_disabled_fill"]),
                tolerance=6,
            )
        )

    def test_a_password_field_masks_its_hint(self):
        tree = self._tree("EditText")
        field = tree.find("editText1")
        field.set_property("hint", "secret")
        rect = self._rect(tree, "editText1")

        self.assertEqual(input_hint(field), "secret")
        self.assertIsNotNone(self._ink_bounds(self._render(tree), rect)[0])

        field.set_property("input_type", "password")
        masked = input_hint(field)

        self.assertNotEqual(masked, "secret")
        self.assertNotIn("secret", masked)
        self.assertEqual(masked, PASSWORD_MASK * len("secret"))
        self.assertIsNotNone(self._ink_bounds(self._render(tree), rect)[0])

    def test_every_theme_paints_the_same_layout_differently(self):
        tree = self._tree("TextView", "EditText", "Button", "ImageView")

        light = self._render(tree, dark=False)
        dark = self._render(tree, dark=True)

        self.assertFalse(light.isNull())
        self.assertNotEqual(self._pixels(light), self._pixels(dark))

    def test_the_selection_outline_names_the_selected_view(self):
        tree = self._tree("TextView")
        plain = self._render(tree)

        selected = self._render(tree, selected="textView1")

        self.assertNotEqual(self._pixels(plain), self._pixels(selected))
        self.assertTrue(
            self._contains_colour(
                selected,
                self._rect(tree, "textView1"),
                QColor(designer_colors(False)["accent"]),
                tolerance=24,
            )
        )


class TestPropertiesPanelEditing(DesignerTestCase):
    """The sidebar itself: the form it builds and the edits it reports."""

    def _panel(self) -> PropertiesPanel:
        panel = PropertiesPanel()
        self.addCleanup(panel.deleteLater)
        panel.resize(260, 640)
        return panel

    def _show(self, panel: PropertiesPanel, component: str, **properties):
        element = LayoutTree().add(component)
        for key, value in properties.items():
            element.set_property(key, value)
        panel.show_element(element)
        return element

    def test_the_form_lists_the_properties_of_the_selected_kind(self):
        panel = self._panel()

        element = self._show(panel, "Button")

        self.assertEqual(element.component, "Button")
        self.assertEqual(panel.element_type(), "Button")
        self.assertEqual(
            panel.property_keys(),
            [spec.key for spec in properties_for("Button")],
        )
        self.assertEqual(
            panel.section_titles(),
            [
                IDENTITY_SECTION,
                DIMENSIONS_SECTION,
                MARGINS_SECTION,
                PADDING_SECTION,
                "Text",
                "State",
            ],
        )
        self.assertFalse(panel.has_property("hint"))
        self.assertTrue(panel.has_property("enabled"))
        self.assertFalse(panel.is_empty())

    def test_the_form_shows_the_values_of_the_element(self):
        panel = self._panel()

        self._show(panel, "TextView", text="Shop now", text_size=20, width="200dp")

        self.assertEqual(panel.id_value.text(), "textView1")
        self.assertEqual(panel.type_value.text(), "TextView")
        self.assertEqual(panel.parent_value.text(), NO_PARENT)
        self.assertEqual(panel.field_value("text"), "Shop now")
        self.assertEqual(panel.field_value("text_size"), 20)
        self.assertEqual(panel.field_value("width"), "200dp")
        self.assertEqual(panel.field_value("margin_start"), 0)

    def test_typing_a_text_property_reports_the_edit(self):
        panel = self._panel()
        self._show(panel, "Button")
        edits = []
        panel.property_changed.connect(lambda key, value: edits.append((key, value)))
        field = panel.field("text")

        field.selectAll()
        QTest.keyClicks(field, "Save")

        # Every keystroke is reported, so the preview follows the typing, and the
        # last one carries the whole word.
        self.assertTrue(edits)
        self.assertEqual({key for key, _ in edits}, {"text"})
        self.assertEqual(edits[-1], ("text", "Save"))
        for _, value in edits:
            self.assertTrue("Save".startswith(value))

    def test_a_spin_box_reports_whole_dp_values(self):
        panel = self._panel()
        self._show(panel, "TextView")
        edits = []
        panel.property_changed.connect(lambda key, value: edits.append((key, value)))

        panel.field("margin_start").setValue(16)
        panel.field("text_size").setValue(24)

        self.assertEqual(edits, [("margin_start", 16), ("text_size", 24)])

    def test_choices_and_checks_report_the_value_they_pick(self):
        panel = self._panel()
        self._show(panel, "Button")
        edits = []
        panel.property_changed.connect(lambda key, value: edits.append((key, value)))

        panel.field("enabled").setChecked(False)

        self.assertEqual(edits, [("enabled", False)])

        panel.clear()
        self._show(panel, "LinearLayout")
        edits.clear()

        panel.field("orientation").setCurrentText("horizontal")

        self.assertEqual(edits, [("orientation", "horizontal")])

    def test_a_dimension_is_normalised_before_it_is_reported(self):
        panel = self._panel()
        self._show(panel, "TextView")
        edits = []
        panel.property_changed.connect(lambda key, value: edits.append((key, value)))

        panel.field("width").setEditText("120")
        panel.field("height").setEditText("wrap_content")
        panel.field("width").setEditText("wide")

        self.assertEqual(
            edits,
            [("width", "120dp"), ("height", "wrap_content")],
        )

    def test_an_unfinished_colour_is_flagged_instead_of_reported(self):
        panel = self._panel()
        self._show(panel, "TextView")
        edits = []
        panel.property_changed.connect(lambda key, value: edits.append((key, value)))
        field = panel.field("text_color")

        field.setText("#FF00")
        field.textEdited.emit("#FF00")

        self.assertEqual(edits, [])
        self.assertEqual(field.property("invalid"), "true")

        field.setText("#00FF00")
        field.textEdited.emit("#00FF00")

        self.assertEqual(edits, [("text_color", "#00FF00")])
        self.assertEqual(field.property("invalid"), "false")

    def test_an_identifier_edit_is_reported_as_a_rename(self):
        panel = self._panel()
        self._show(panel, "TextView")
        renames = []
        panel.id_changed.connect(renames.append)

        panel.id_value.selectAll()
        QTest.keyClicks(panel.id_value, "titleText")

        self.assertEqual(renames[-1], "titleText")

    def test_a_refused_identifier_is_shown_next_to_the_field(self):
        panel = self._panel()
        self._show(panel, "TextView")

        panel.set_id_error("'button1' is already used by another view.")

        self.assertFalse(panel.error_label.isHidden())
        self.assertIn("already used", panel.error_label.text())
        self.assertEqual(panel.id_value.property("invalid"), "true")

        panel.set_id_error(None)

        self.assertTrue(panel.error_label.isHidden())
        self.assertEqual(panel.id_value.property("invalid"), "false")

    def test_switching_between_two_views_of_one_kind_keeps_each_value(self):
        panel = self._panel()
        tree = LayoutTree()
        first = tree.add("Button")
        second = tree.add("Button")
        first.set_property("text", "First")
        second.set_property("text", "Second")

        panel.show_element(first, "LinearLayout")
        field = panel.field("text")
        self.assertEqual(panel.field_value("text"), "First")
        edits = []
        panel.property_changed.connect(lambda key, value: edits.append((key, value)))

        panel.show_element(second, "LinearLayout")

        self.assertEqual(edits, [])
        self.assertIs(panel.field("text"), field)
        self.assertEqual(panel.field_value("text"), "Second")
        self.assertEqual(panel.id_value.text(), "button2")

    def test_the_delete_action_is_disabled_for_the_root_layout(self):
        panel = self._panel()
        requests = []
        panel.delete_requested.connect(lambda: requests.append(True))

        panel.show_element(LayoutTree().root, None, deletable=False)
        panel.delete_button.click()

        self.assertEqual(panel.parent_value.text(), NO_PARENT)
        self.assertFalse(panel.delete_button.isEnabled())
        self.assertEqual(requests, [])

        panel.show_element(LayoutTree().add("Button"), "LinearLayout")
        panel.delete_button.click()

        self.assertTrue(panel.delete_button.isEnabled())
        self.assertEqual(requests, [True])

    def test_clearing_the_selection_returns_to_the_empty_state(self):
        panel = self._panel()
        self._show(panel, "Button")

        panel.clear()

        self.assertTrue(panel.is_empty())
        self.assertEqual(panel.element_type(), "")
        self.assertEqual(panel.empty_message(), "No element selected")
        self.assertTrue(panel.details_page.isHidden())
        self.assertFalse(panel.empty_state.isHidden())


class TestLayoutDesignerProperties(DesignerTestCase):
    """Edits made in the sidebar reach the element tree and the preview."""

    def _designer(self) -> LayoutDesigner:
        designer = LayoutDesigner(LAYOUT)
        self.addCleanup(designer.deleteLater)
        designer.resize(1000, 700)
        designer.preview.resize(600, 900)
        return designer

    def test_a_new_view_shows_its_own_properties(self):
        designer = self._designer()

        designer.add_component("EditText")

        panel = designer.properties
        self.assertEqual(panel.element_type(), "EditText")
        self.assertEqual(panel.id_value.text(), "editText1")
        self.assertEqual(panel.field_value("hint"), "Text")
        self.assertEqual(panel.field_value("input_type"), "text")
        self.assertEqual(panel.field_value("width"), MATCH_PARENT)
        self.assertIs(panel.field_value("single_line"), True)

    def test_typing_a_label_changes_the_element_and_the_preview(self):
        designer = self._designer()
        designer.add_component("Button")
        field = designer.properties.field("text")

        field.selectAll()
        QTest.keyClicks(field, "Save")

        self.assertEqual(designer.selected_element.property("text"), "Save")
        self.assertEqual(designer.preview.selected_id, "button1")
        self.assertFalse(designer.preview.grab().isNull())

    def test_a_size_edit_repaints_the_view_larger(self):
        designer = self._designer()
        designer.add_component("TextView")
        before = designer.preview.element_rect("textView1")

        designer.properties.field("width").setEditText("240dp")
        designer.properties.field("height").setEditText("64")

        element = designer.selected_element
        self.assertEqual(element.property("width"), "240dp")
        self.assertEqual(element.property("height"), "64dp")
        after = designer.preview.element_rect("textView1")
        self.assertGreater(after.width(), before.width())
        self.assertGreater(after.height(), before.height())

    def test_edit_property_refuses_what_it_cannot_store(self):
        designer = self._designer()
        designer.add_component("TextView")

        self.assertFalse(designer.edit_property("favourite_colour", "red"))
        self.assertFalse(designer.edit_property("width", "wide"))
        self.assertEqual(designer.selected_element.property("width"), "160dp")

        designer.select_element(None)

        self.assertFalse(designer.edit_property("width", "120dp"))

    def test_rename_selected_moves_the_selection_with_the_view(self):
        designer = self._designer()
        designer.add_component("Button")

        self.assertIsNone(designer.rename_selected("submitButton"))

        self.assertEqual(designer.selected_id, "submitButton")
        self.assertEqual(designer.preview.selected_id, "submitButton")
        self.assertIsNotNone(designer.tree.find("submitButton"))
        self.assertIsNone(designer.tree.find("button1"))
        self.assertEqual(designer.properties.id_value.text(), "submitButton")
        self.assertIsNotNone(designer.preview.element_rect("submitButton"))

    def test_rename_selected_reports_why_a_name_was_refused(self):
        designer = self._designer()
        designer.add_component("TextView")
        designer.add_component("Button")
        designer.select_element("button1")

        message = designer.rename_selected("textView1")

        self.assertIn("already used", message)
        self.assertEqual(designer.selected_id, "button1")
        self.assertIsNotNone(designer.tree.find("button1"))

        self.assertIn("letter or underscore", designer.rename_selected("1st"))

        designer.select_element(None)

        self.assertIn("Select a view", designer.rename_selected("anything"))

    def test_typing_an_identifier_in_the_panel_renames_the_selection(self):
        designer = self._designer()
        designer.add_component("TextView")
        field = designer.properties.id_value

        field.selectAll()
        QTest.keyClicks(field, "titleText")

        self.assertEqual(designer.selected_id, "titleText")
        self.assertEqual(designer.selected_element.element_id, "titleText")
        self.assertTrue(designer.properties.error_label.isHidden())

    def test_a_taken_identifier_is_refused_next_to_the_panel_field(self):
        designer = self._designer()
        designer.add_component("TextView")
        designer.add_component("Button")
        designer.select_element("button1")
        field = designer.properties.id_value

        field.setText("textView1")
        field.textEdited.emit("textView1")

        self.assertFalse(designer.properties.error_label.isHidden())
        self.assertIn("already used", designer.properties.error_label.text())
        self.assertEqual(designer.selected_id, "button1")
        self.assertEqual(designer.element_ids(), ["root", "textView1", "button1"])

    def test_each_view_keeps_its_own_values_while_switching(self):
        designer = self._designer()
        first = designer.add_component("Button")
        second = designer.add_component("Button")

        designer.select_element(first.element_id)
        designer.properties.field("text").setText("First")
        designer.properties.field("text").textEdited.emit("First")

        designer.select_element(second.element_id)
        designer.properties.field("text").setText("Second")
        designer.properties.field("text").textEdited.emit("Second")

        designer.select_element(first.element_id)

        self.assertEqual(first.property("text"), "First")
        self.assertEqual(second.property("text"), "Second")
        self.assertEqual(designer.properties.field_value("text"), "First")

    def test_an_edit_repaints_the_preview_immediately(self):
        designer = self._designer()
        designer.add_component("TextView")
        field = designer.properties.field("text")
        before = designer.preview.grab().toImage()

        field.setText("Something much longer than before")
        field.textEdited.emit("Something much longer than before")
        after = designer.preview.grab().toImage()

        self.assertEqual(
            designer.selected_element.property("text"),
            "Something much longer than before",
        )
        self.assertNotEqual(
            bytes(before.constBits()),
            bytes(after.constBits()),
        )

    def test_every_property_kind_survives_a_repaint_in_both_themes(self):
        designer = self._designer()
        designer.add_component("TextView")
        designer.add_component("EditText")
        designer.add_component("ImageView")
        designer.add_component("FrameLayout")

        for dark in (False, True):
            designer.refresh_theme(dark)
            for element_id in designer.element_ids():
                designer.select_element(element_id)
                self.assertEqual(
                    designer.properties.element_type(),
                    designer.tree.find(element_id).component,
                )
                self.assertFalse(designer.preview.grab().isNull())
            self.assertFalse(designer.grab().isNull())

    def test_the_root_layout_can_be_edited_but_never_deleted(self):
        designer = self._designer()
        designer.select_element("root")

        self.assertTrue(designer.edit_property("padding_start", 24))
        self.assertEqual(designer.tree.root.property("padding_start"), 24)
        self.assertFalse(designer.properties.delete_button.isEnabled())
        self.assertFalse(designer.delete_selected())
        self.assertIs(designer.tree.root.parent, None)
