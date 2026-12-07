"""Tests for the visual Android layout designer (interface only)."""

import os
import sys
import unittest
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QApplication

from ui.designer.component_palette import ComponentPalette
from ui.designer.components import COMPONENTS, component_by_id, component_names
from ui.designer.layout_designer import LayoutDesigner
from ui.designer.palette import designer_colors
from ui.designer.preview import (
    DEVICE_HEIGHT_DP,
    DEVICE_WIDTH_DP,
    DevicePreview,
)
from ui.designer.properties_panel import PropertiesPanel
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
