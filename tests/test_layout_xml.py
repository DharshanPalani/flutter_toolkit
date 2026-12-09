"""Tests for reading and writing Android layout XML from the designer.

The first group covers the file format on its own: which views and attribute
values the designer understands, what it keeps verbatim, and that a layout it
read comes back out as the same layout. The second group wires that into a tab:
Design mode reads the code view, a design edit rewrites the code, and a layout
the designer cannot read is reported instead of being overwritten.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from ui.designer.android_xml import (
    APP_NAMESPACE,
    ANDROID_NAMESPACE,
    TOOLS_NAMESPACE,
    LayoutXmlError,
    generate_layout_xml,
    parse_layout_xml,
)
from ui.designer.element import ROOT_ELEMENT_ID, LayoutTree
from ui.editor.code_editor import CodeEditor
from ui.editor.file_types import MODE_CODE, MODE_DESIGN
from ui.editor.tab import FileEditorTab

LAYOUT_XML = """<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:app="http://schemas.android.com/apk/res-auto"
    xmlns:tools="http://schemas.android.com/tools"
    android:layout_width="match_parent"
    android:layout_height="match_parent"
    android:orientation="vertical"
    android:gravity="center"
    tools:context=".MainActivity">

    <FrameLayout
        android:id="@+id/panel"
        android:layout_width="0dp"
        android:layout_height="wrap_content"
        android:layout_weight="1"
        app:layout_constraintTop_toTopOf="parent">

        <TextView
            android:id="@+id/title"
            android:layout_width="wrap_content"
            android:layout_height="wrap_content"
            android:text="Hello"
            android:textSize="18sp"
            android:textColor="#FF0000"
            android:paddingStart="12dp" />

        <Button
            android:layout_width="match_parent"
            android:layout_height="40dp"
            android:text="Go"
            android:enabled="false" />
    </FrameLayout>

    <EditText
        android:id="@+id/input"
        android:layout_width="match_parent"
        android:layout_height="wrap_content"
        android:hint="Type"
        android:inputType="phone"
        android:singleLine="true" />
</LinearLayout>
"""

SIMPLE_XML = """<?xml version="1.0" encoding="utf-8"?>
<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
    android:layout_width="match_parent"
    android:layout_height="match_parent"
    android:orientation="vertical">

    <TextView
        android:id="@+id/greeting"
        android:layout_width="wrap_content"
        android:layout_height="wrap_content"
        android:text="Hello" />
</LinearLayout>
"""


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _replace_text(editor: CodeEditor, text: str) -> None:
    """Replace the whole content with a real edit so the tab becomes dirty."""
    cursor = editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    cursor.insertText(text)


class TestParseLayoutXml(unittest.TestCase):
    def test_the_views_and_their_identifiers_are_read(self):
        tree = parse_layout_xml(LAYOUT_XML)

        self.assertIsInstance(tree, LayoutTree)
        self.assertEqual(tree.root.component, "LinearLayout")
        self.assertEqual(tree.root.element_id, ROOT_ELEMENT_ID)
        self.assertEqual(
            [element.component for element in tree.elements()],
            ["LinearLayout", "FrameLayout", "TextView", "Button", "EditText"],
        )
        self.assertEqual(
            [element.element_id for element in tree.elements()],
            [ROOT_ELEMENT_ID, "panel", "title", "button1", "input"],
        )

    def test_the_properties_the_panel_edits_are_read(self):
        tree = parse_layout_xml(LAYOUT_XML)

        panel = tree.find("panel")
        self.assertEqual(panel.property("width"), "0dp")
        self.assertEqual(panel.property("height"), "wrap_content")
        title = tree.find("title")
        self.assertEqual(title.property("text"), "Hello")
        self.assertEqual(title.property("text_size"), 18)
        self.assertEqual(title.property("text_color"), "#FF0000")
        self.assertEqual(title.property("padding_start"), 12)
        button = tree.find("button1")
        self.assertEqual(button.property("text"), "Go")
        self.assertIs(button.property("enabled"), False)
        field = tree.find("input")
        self.assertEqual(field.property("hint"), "Type")
        self.assertEqual(field.property("input_type"), "phone")
        self.assertIs(field.property("single_line"), True)

    def test_attributes_the_panel_does_not_edit_are_kept_verbatim(self):
        tree = parse_layout_xml(LAYOUT_XML)

        self.assertEqual(
            tree.find("panel").extras["android:layout_weight"], "1"
        )
        self.assertEqual(
            tree.find("panel").extras["app:layout_constraintTop_toTopOf"],
            "parent",
        )
        self.assertEqual(tree.root.extras["tools:context"], ".MainActivity")

    def test_values_the_panel_cannot_read_are_not_half_read(self):
        tree = parse_layout_xml(
            f'<LinearLayout xmlns:android="{ANDROID_NAMESPACE}"\n'
            '    android:layout_width="@dimen/screen"\n'
            '    android:layout_height="match_parent"\n'
            '    android:orientation="diagonal"\n'
            '    android:gravity="center" />\n'
        )

        # A dimension is written back as it came in, so a resource reference
        # survives; a choice the panel has no option for is kept as an extra.
        self.assertEqual(tree.root.property("width"), "@dimen/screen")
        self.assertEqual(tree.root.extras["android:orientation"], "diagonal")
        self.assertEqual(tree.root.property("gravity"), "center")
        written = generate_layout_xml(tree)
        self.assertEqual(written.count("orientation"), 1)
        self.assertIn('android:orientation="diagonal"', written)

    def test_an_identifier_the_panel_cannot_use_is_kept(self):
        tree = parse_layout_xml(
            f'<FrameLayout xmlns:android="{ANDROID_NAMESPACE}"\n'
            '    android:layout_width="match_parent"\n'
            '    android:layout_height="match_parent">\n'
            '    <TextView android:id="@android:id/text1"\n'
            '        android:layout_width="wrap_content"\n'
            '        android:layout_height="wrap_content" />\n'
            "</FrameLayout>\n"
        )

        child = tree.elements()[1]
        self.assertEqual(child.element_id, "textView1")
        self.assertEqual(child.extras["android:id"], "@android:id/text1")
        self.assertIn('android:id="@android:id/text1"', generate_layout_xml(tree))

    def test_an_empty_or_malformed_file_is_reported(self):
        for text, fragment in (
            ("   \n", "empty"),
            ("<LinearLayout>", "Malformed XML"),
            ("", "empty"),
        ):
            with self.assertRaises(LayoutXmlError) as raised:
                parse_layout_xml(text)
            self.assertIn(fragment, str(raised.exception))

    def test_views_the_palette_does_not_know_are_reported(self):
        for text, fragment in (
            (
                f'<GridLayout xmlns:android="{ANDROID_NAMESPACE}" />',
                "GridLayout is not a view",
            ),
            (
                f'<LinearLayout xmlns:android="{ANDROID_NAMESPACE}">'
                "<WebView /></LinearLayout>",
                "WebView is not a view",
            ),
            (
                f'<LinearLayout xmlns:android="{ANDROID_NAMESPACE}">'
                "<TextView><Button /></TextView></LinearLayout>",
                "cannot contain views",
            ),
        ):
            with self.assertRaises(LayoutXmlError) as raised:
                parse_layout_xml(text)
            self.assertIn(fragment, str(raised.exception))


class TestGenerateLayoutXml(unittest.TestCase):
    def test_a_layout_is_written_so_android_can_read_it(self):
        text = generate_layout_xml(parse_layout_xml(LAYOUT_XML))

        self.assertTrue(text.startswith('<?xml version="1.0" encoding="utf-8"?>'))
        self.assertIn(f'xmlns:android="{ANDROID_NAMESPACE}"', text)
        self.assertIn(f'xmlns:app="{APP_NAMESPACE}"', text)
        self.assertIn("<LinearLayout", text)
        self.assertIn('android:id="@+id/panel"', text)
        self.assertIn('android:id="@+id/title"', text)
        self.assertIn('android:text="Hello"', text)
        self.assertIn('android:textSize="18sp"', text)
        self.assertTrue(text.endswith("\n"))

        again = parse_layout_xml(text)
        self.assertEqual(
            [element.element_id for element in again.elements()],
            [element.element_id for element in parse_layout_xml(LAYOUT_XML).elements()],
        )

    def test_only_the_namespaces_in_use_are_declared(self):
        tree = parse_layout_xml(SIMPLE_XML)
        text = generate_layout_xml(tree)

        self.assertNotIn("xmlns:app", text)
        self.assertNotIn("xmlns:tools", text)

        tree.find("greeting").set_extra("tools:text", "Preview")
        text = generate_layout_xml(tree)

        self.assertIn(f'xmlns:tools="{TOOLS_NAMESPACE}"', text)
        self.assertIn('tools:text="Preview"', text)

    def test_a_view_added_here_is_written_with_all_of_its_values(self):
        tree = LayoutTree()
        button = tree.add("Button")
        button.set_property("text", "Save")

        text = generate_layout_xml(tree)

        self.assertIn('android:id="@+id/button1"', text)
        self.assertIn('android:text="Save"', text)
        # Android refuses a layout without them, so a size is never left out.
        self.assertEqual(text.count("android:layout_width"), 2)
        self.assertEqual(text.count("android:layout_height"), 2)

    def test_a_loaded_view_is_written_with_the_attributes_it_came_with(self):
        tree = parse_layout_xml(LAYOUT_XML)
        title = tree.find("title")
        title.set_property("text", "Goodbye")

        text = generate_layout_xml(tree)

        self.assertIn('android:text="Goodbye"', text)
        self.assertNotIn('android:text="Hello"', text)
        # Everything the panel does not edit is still there, once.
        self.assertIn('android:layout_weight="1"', text)
        self.assertIn('app:layout_constraintTop_toTopOf="parent"', text)
        self.assertIn('tools:context=".MainActivity"', text)
        self.assertEqual(text.count("android:layout_weight"), 1)

    def test_an_attribute_nothing_can_edit_is_written_once(self):
        tree = parse_layout_xml(LAYOUT_XML)
        panel = tree.find("panel")
        panel.set_extra("android:elevation", "2dp")

        text = generate_layout_xml(tree)

        self.assertEqual(text.count("android:elevation"), 1)

    def test_a_loaded_layout_round_trips_through_the_file_format(self):
        first = generate_layout_xml(parse_layout_xml(LAYOUT_XML))
        second = generate_layout_xml(parse_layout_xml(first))

        self.assertEqual(first, second)
        self.assertEqual(
            generate_layout_xml(parse_layout_xml(SIMPLE_XML)).count("<TextView"),
            1,
        )


class TestDesignCodeSync(unittest.TestCase):
    """Design and Code are one layout: each mode shows what the other wrote."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)

    def tearDown(self):
        self._temp_dir.cleanup()

    def _open(self, text: str) -> FileEditorTab:
        path = _write(
            self.root / "app" / "src" / "main" / "res" / "layout" / "activity_main.xml",
            text,
        )
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)
        return tab

    def test_opening_a_layout_shows_its_views_in_design_mode(self):
        tab = self._open(LAYOUT_XML)

        self.assertEqual(tab.mode_id, MODE_DESIGN)
        self.assertEqual(
            tab.design.element_ids(),
            [ROOT_ELEMENT_ID, "panel", "title", "button1", "input"],
        )
        self.assertIsNone(tab.design.xml_error)
        self.assertTrue(tab.design.xml_banner.isHidden())
        # Merely looking at the design does not touch the file.
        self.assertFalse(tab.has_unsaved_changes())

    def test_a_design_edit_rewrites_the_code_in_one_undo_step(self):
        tab = self._open(SIMPLE_XML)

        tab.design.add_component("Button")

        code = tab.editor.toPlainText()
        self.assertIn('@+id/button1', code)
        self.assertIn('android:id="@+id/greeting"', code)
        self.assertTrue(tab.has_unsaved_changes())

        tab.editor.undo()

        self.assertEqual(tab.editor.toPlainText(), SIMPLE_XML)
        self.assertFalse(tab.has_unsaved_changes())

    def test_saving_after_a_design_edit_writes_the_new_layout_to_disk(self):
        tab = self._open(SIMPLE_XML)
        tab.design.add_component("EditText")
        tab.design.select_element("editText1")
        tab.design.edit_property("hint", "Name")

        tab.save()

        written = tab.path.read_text(encoding="utf-8")
        self.assertIn("@+id/editText1", written)
        self.assertIn('android:hint="Name"', written)
        self.assertEqual(
            [element.component for element in parse_layout_xml(written).elements()],
            ["LinearLayout", "TextView", "EditText"],
        )
        self.assertFalse(tab.has_unsaved_changes())

    def test_edits_made_in_code_mode_reach_the_designer(self):
        tab = self._open(SIMPLE_XML)
        tab.set_mode(MODE_CODE)
        _replace_text(
            tab.editor,
            f'<LinearLayout xmlns:android="{ANDROID_NAMESPACE}"\n'
            '    android:layout_width="match_parent"\n'
            '    android:layout_height="match_parent">\n'
            '    <ScrollView android:id="@+id/scroller"\n'
            '        android:layout_width="match_parent"\n'
            '        android:layout_height="match_parent">\n'
            '        <TextView android:text="Scrolled"\n'
            '            android:layout_width="wrap_content"\n'
            '            android:layout_height="wrap_content" />\n'
            "    </ScrollView>\n"
            "</LinearLayout>\n",
        )

        tab.set_mode(MODE_DESIGN)

        self.assertEqual(
            tab.design.element_ids(),
            [ROOT_ELEMENT_ID, "scroller", "textView1"],
        )
        self.assertIsNone(tab.design.xml_error)

    def test_switching_modes_without_editing_keeps_the_file_as_it_was(self):
        tab = self._open(LAYOUT_XML)

        tab.set_mode(MODE_CODE)
        tab.set_mode(MODE_DESIGN)

        self.assertEqual(tab.editor.toPlainText(), LAYOUT_XML)
        self.assertFalse(tab.has_unsaved_changes())

    def test_a_layout_the_designer_cannot_read_is_reported_and_left_alone(self):
        tab = self._open(SIMPLE_XML)
        self.assertEqual(tab.design.element_ids(), [ROOT_ELEMENT_ID, "greeting"])
        broken = SIMPLE_XML.replace(
            '<TextView\n        android:id="@+id/greeting"',
            '<WebView\n        android:id="@+id/greeting"',
        )
        notices = []
        tab.notice_requested.connect(lambda message, ok: notices.append((message, ok)))

        tab.set_mode(MODE_CODE)
        _replace_text(tab.editor, broken)
        tab.set_mode(MODE_DESIGN)

        self.assertIn("WebView", tab.design.xml_error)
        self.assertFalse(tab.design.xml_banner.isHidden())
        self.assertEqual(len(notices), 1)
        self.assertFalse(notices[0][1])
        self.assertIn("WebView", notices[0][0])
        # The designer has nothing to design, and writing back would lose the
        # parts of the file it did not understand, so the code stays untouched.
        self.assertIsNone(tab.design.to_xml())
        tab.design.add_component("Button")
        self.assertEqual(tab.editor.toPlainText(), broken)

    def test_fixing_the_code_clears_the_banner(self):
        tab = self._open(SIMPLE_XML)
        tab.set_mode(MODE_CODE)
        _replace_text(tab.editor, "<LinearLayout><WebView /></LinearLayout>")
        tab.set_mode(MODE_DESIGN)
        self.assertIsNotNone(tab.design.xml_error)

        tab.set_mode(MODE_CODE)
        _replace_text(tab.editor, SIMPLE_XML)
        tab.set_mode(MODE_DESIGN)

        self.assertIsNone(tab.design.xml_error)
        self.assertTrue(tab.design.xml_banner.isHidden())
        self.assertEqual(tab.design.element_ids(), [ROOT_ELEMENT_ID, "greeting"])

