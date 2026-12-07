import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from ui.editor.code_editor import CodeEditor
from ui.editor.document import (
    NEWLINE_CRLF,
    NEWLINE_LF,
    FileDocument,
    detect_newline,
    normalize_newlines,
)
from ui.editor.file_types import (
    LANGUAGE_GRADLE,
    LANGUAGE_JAVA,
    LANGUAGE_PLAIN,
    LANGUAGE_PROPERTIES,
    LANGUAGE_XML,
    LANGUAGES,
    MODE_CODE,
    MODE_DESIGN,
    editor_modes_for_path,
    is_editable_path,
    is_xml_layout,
    language_for_path,
)
from ui.editor.find_bar import FindReplaceBar
from ui.editor.panel import TAB_BUILD, TAB_TERMINAL
from ui.editor.tab import FileEditorTab
from ui.editor.tab_bar import MAX_TAB_WIDTH, TAB_HEIGHT
from ui.editor.text_utils import (
    indent_for_new_line,
    indent_text_line,
    indent_width_of,
    is_identifier_char,
    matching_bracket_position,
    next_indent_column,
    opens_block,
    previous_indent_column,
    unindent_text_line,
)
from ui.pages.editor import EditorPage
from ui.theme import DARK_THEME, LIGHT_THEME
from ui.window import MainWindow


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _replace_text(editor: CodeEditor, text: str) -> None:
    """Replace the whole content with a real edit so the tab becomes dirty."""
    cursor = editor.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    cursor.insertText(text)


def _click_role(role):
    """Replace ``QMessageBox.exec`` with a click on the button ``role``."""

    def fake_exec(box):
        for button in box.buttons():
            if box.buttonRole(button) == role:
                button.click()
                return 0
        return 0

    return fake_exec


class EditorTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.project = {
            "name": "sample_app",
            "path": str(self.root),
            "platforms": ["android"],
        }

    def tearDown(self):
        self._temp_dir.cleanup()


class TestFileTypes(unittest.TestCase):
    def test_language_is_selected_from_extension_and_gradle_file_names(self):
        self.assertEqual(language_for_path("MainActivity.java").id, LANGUAGE_JAVA)
        self.assertEqual(language_for_path("activity_main.xml").id, LANGUAGE_XML)
        self.assertEqual(language_for_path("build.gradle").id, LANGUAGE_GRADLE)
        self.assertEqual(language_for_path("settings.gradle.kts").id, LANGUAGE_GRADLE)
        self.assertEqual(language_for_path("gradle.properties").id, LANGUAGE_GRADLE)
        self.assertEqual(language_for_path("app.properties").id, LANGUAGE_PROPERTIES)
        self.assertEqual(language_for_path("notes.txt").id, LANGUAGE_PLAIN)
        self.assertEqual(language_for_path("README").id, LANGUAGE_PLAIN)

    def test_gradle_keywords_are_registered_for_highlighting(self):
        language = language_for_path("build.gradle")
        self.assertIn("dependencies", language.keywords)
        self.assertIn("implementation", language.keywords)
        self.assertEqual(LANGUAGES[LANGUAGE_JAVA].label, "Java")

    def test_only_supported_files_are_editable(self):
        self.assertTrue(is_editable_path("app/src/MainActivity.java"))
        self.assertTrue(is_editable_path("app/build.gradle"))
        self.assertTrue(is_editable_path("gradlew.bat"))
        self.assertFalse(is_editable_path("app/build/outputs/app.apk"))
        self.assertFalse(is_editable_path("assets/logo.png"))

    def test_android_layouts_are_recognised_and_open_in_design(self):
        layout = Path("app") / "src" / "main" / "res" / "layout" / "activity_main.xml"
        values = Path("app") / "src" / "main" / "res" / "values" / "strings.xml"

        self.assertTrue(is_xml_layout(layout))
        self.assertFalse(is_xml_layout(values))
        self.assertFalse(is_xml_layout("activity_main.java"))

        modes = editor_modes_for_path(layout)
        self.assertEqual([mode.id for mode in modes], [MODE_DESIGN, MODE_CODE])
        self.assertTrue(all(mode.available for mode in modes))
        self.assertEqual(modes[0].label, "Design")
        self.assertEqual(modes[1].label, "Code")

    def test_other_files_only_expose_the_code_mode(self):
        modes = editor_modes_for_path("MainActivity.java")
        self.assertEqual([mode.id for mode in modes], [MODE_CODE])


class TestTextUtils(unittest.TestCase):
    def test_matching_bracket_position_works_in_both_directions(self):
        text = "foo(bar[1])"

        self.assertEqual(matching_bracket_position(text, 3), 10)
        self.assertEqual(matching_bracket_position(text, 7), 9)
        self.assertEqual(matching_bracket_position(text, 10), 3)
        self.assertIsNone(matching_bracket_position(text, 0))
        self.assertIsNone(matching_bracket_position(text, 99))
        self.assertIsNone(matching_bracket_position("(unclosed", 0))

    def test_identifier_characters_exclude_whitespace_and_punctuation(self):
        self.assertTrue(is_identifier_char("a"))
        self.assertTrue(is_identifier_char("_"))
        self.assertTrue(is_identifier_char("$"))
        self.assertTrue(is_identifier_char("7"))
        self.assertFalse(is_identifier_char(" "))
        self.assertFalse(is_identifier_char("("))
        self.assertFalse(is_identifier_char(""))

    def test_indentation_grows_inside_blocks_and_xml_elements(self):
        self.assertTrue(opens_block("    if (ready) {"))
        self.assertTrue(opens_block("    <LinearLayout>"))
        self.assertFalse(opens_block("    <LinearLayout"))
        self.assertFalse(opens_block("    }"))
        self.assertFalse(opens_block("    </LinearLayout>"))
        self.assertFalse(opens_block(""))

        self.assertEqual(indent_width_of("    value"), 4)
        self.assertEqual(indent_width_of("\tvalue"), 4)
        self.assertEqual(indent_for_new_line("    if (ready) {", 4), " " * 8)
        self.assertEqual(indent_for_new_line("        <TextView>", 4), " " * 12)
        self.assertEqual(indent_for_new_line("        <TextView", 4), " " * 8)
        self.assertEqual(indent_for_new_line("    }", 4), " " * 4)

    def test_indent_columns_and_line_helpers(self):
        self.assertEqual(next_indent_column(5, 4), 8)
        self.assertEqual(next_indent_column(8, 4), 12)
        self.assertEqual(next_indent_column(5, 0), 5)
        self.assertEqual(previous_indent_column(5, 4), 4)
        self.assertEqual(previous_indent_column(1, 4), 0)

        self.assertEqual(indent_text_line("value", 4), "    value")
        self.assertEqual(unindent_text_line("      value", 4), "  value")
        self.assertEqual(unindent_text_line("ab", 4), "ab")


class TestFileDocument(EditorTestCase):
    def test_detects_and_preserves_crlf_line_endings(self):
        path = self.root / "build.gradle"
        path.write_bytes(b"plugins {\r\n    id 'java'\r\n}\r\n")

        document = FileDocument.load(path)

        self.assertEqual(document.newline, NEWLINE_CRLF)
        self.assertEqual(document.newline_label, "CRLF")
        self.assertNotIn("\r", document.text)

        document.save("plugins {\n    id 'kotlin'\n}\n")

        self.assertEqual(
            path.read_bytes(),
            b"plugins {\r\n    id 'kotlin'\r\n}\r\n",
        )
        self.assertFalse(document.modified)

    def test_lf_files_keep_lf_line_endings(self):
        path = _write(self.root / "settings.gradle", "rootProject.name\n")

        document = FileDocument.load(path)
        self.assertEqual(document.newline, NEWLINE_LF)
        self.assertEqual(document.newline_label, "LF")

        document.save("rootProject.name = 'app'\n")
        self.assertEqual(path.read_bytes(), b"rootProject.name = 'app'\n")

    def test_binary_and_oversized_files_are_rejected(self):
        binary = self.root / "app.apk"
        binary.write_bytes(b"\x00\x01\x02binary")
        with self.assertRaises(ValueError) as binary_error:
            FileDocument.load(binary)
        self.assertIn("binary", str(binary_error.exception))

        large = _write(self.root / "big.xml", "0123456789")
        with patch("ui.editor.document.MAX_FILE_BYTES", 4):
            with self.assertRaises(ValueError) as size_error:
                FileDocument.load(large)
        self.assertIn("cannot be opened", str(size_error.exception))

    def test_missing_file_raises_a_file_system_error(self):
        with self.assertRaises(OSError):
            FileDocument.load(self.root / "Missing.java")

    def test_newline_helpers_normalize_every_style(self):
        self.assertEqual(detect_newline("a\r\nb"), NEWLINE_CRLF)
        self.assertEqual(detect_newline("a\nb"), NEWLINE_LF)
        self.assertEqual(normalize_newlines("a\r\nb\rc\n", NEWLINE_LF), "a\nb\nc\n")
        self.assertEqual(normalize_newlines("a\nb\n", NEWLINE_CRLF), "a\r\nb\r\n")


class TestFindReplaceBar(EditorTestCase):
    def _make_bar(self, text: str) -> tuple[CodeEditor, FindReplaceBar]:
        editor = CodeEditor(LANGUAGES[LANGUAGE_JAVA])
        editor.setPlainText(text)
        bar = FindReplaceBar()
        bar.attach(editor)
        self.addCleanup(editor.deleteLater)
        self.addCleanup(bar.deleteLater)
        return editor, bar

    def test_find_next_wraps_around_the_document(self):
        editor, bar = self._make_bar("alpha beta alpha")
        bar.find_input.setText("alpha")

        self.assertTrue(bar.find_next())
        self.assertEqual(bar.result_label.text(), "Match found")
        self.assertTrue(bar.find_next())
        self.assertTrue(bar.find_next())  # wraps back to the first match
        self.assertEqual(editor.textCursor().selectedText(), "alpha")

    def test_find_previous_starts_from_the_end_when_nothing_selected(self):
        editor, bar = self._make_bar("alpha beta alpha")
        bar.find_input.setText("alpha")
        editor.moveCursor(QTextCursor.MoveOperation.Start)

        self.assertTrue(bar.find_previous())
        self.assertEqual(editor.textCursor().selectedText(), "alpha")

    def test_case_sensitive_option_changes_the_match_count(self):
        _, bar = self._make_bar("Alpha alpha ALPHA")
        bar.find_input.setText("alpha")
        bar.replace_input.setText("omega")

        bar.replace_all()
        self.assertEqual(bar.result_label.text(), "Replaced 3 match(es)")

        _, bar = self._make_bar("Alpha alpha ALPHA")
        bar.find_input.setText("alpha")
        bar.replace_input.setText("omega")
        bar.case_check.setChecked(True)

        bar.replace_all()
        self.assertEqual(bar.result_label.text(), "Replaced 1 match(es)")

    def test_replace_all_rewrites_every_match(self):
        editor, bar = self._make_bar("name = 'old'\nother = 'old'\n")
        bar.find_input.setText("old")
        bar.replace_input.setText("new")

        bar.replace_all()

        self.assertEqual(editor.toPlainText(), "name = 'new'\nother = 'new'\n")
        self.assertEqual(bar.result_label.text(), "Replaced 2 match(es)")

    def test_replace_current_replaces_one_match_then_moves_on(self):
        editor, bar = self._make_bar("one two one")
        bar.find_input.setText("one")
        bar.replace_input.setText("three")

        bar.replace_current()

        self.assertEqual(editor.toPlainText(), "three two one")
        self.assertEqual(bar.result_label.text(), "Replaced 1 match")

    def test_empty_query_and_missing_matches_are_reported(self):
        _, bar = self._make_bar("alpha beta")

        self.assertFalse(bar.find_next())
        self.assertEqual(bar.result_label.text(), "Enter text to find")

        bar.find_input.setText("zeta")
        self.assertFalse(bar.find_next())
        self.assertEqual(bar.result_label.text(), "No matches")
        self.assertIn("#A33A32", bar.result_label.styleSheet())

    def test_open_for_and_close_bar_manage_visibility(self):
        _, bar = self._make_bar("alpha")
        self.assertTrue(bar.isHidden())
        closed = []
        bar.closed.connect(lambda: closed.append(True))

        bar.open_for(replace=True)
        self.assertFalse(bar.isHidden())

        bar.close_bar()
        self.assertTrue(bar.isHidden())
        self.assertEqual(closed, [True])

class TestCodeEditor(EditorTestCase):
    def _make_editor(self, text: str) -> CodeEditor:
        editor = CodeEditor(language_for_path("A.java"))
        self.addCleanup(editor.deleteLater)
        editor.setPlainText(text)
        return editor

    def test_bracket_selection_highlights_the_partner_in_both_directions(self):
        editor = self._make_editor("value(alpha[1])")
        cursor = editor.textCursor()

        cursor.setPosition(5)  # sits on the "(" opener
        editor.setTextCursor(cursor)
        selection = editor._bracket_selection()
        self.assertIsNotNone(selection)
        self.assertEqual(selection.cursor.selectionStart(), 5)
        self.assertEqual(selection.cursor.selectionEnd(), 6)

        cursor.setPosition(15)  # sits right after the ")" closer
        editor.setTextCursor(cursor)
        selection = editor._bracket_selection()
        self.assertIsNotNone(selection)
        self.assertEqual(selection.cursor.selectionStart(), 14)
        self.assertEqual(selection.cursor.selectionEnd(), 15)

        cursor.setPosition(0)
        editor.setTextCursor(cursor)
        self.assertIsNone(editor._bracket_selection())


class TestFileEditorTab(EditorTestCase):
    def test_tab_tracks_dirty_state_and_saves_to_disk(self):
        path = _write(self.root / "MainActivity.java", "class MainActivity {}\n")
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)

        self.assertFalse(tab.has_unsaved_changes())
        self.assertEqual(tab.display_title(), "MainActivity.java")
        self.assertEqual(tab.language.id, LANGUAGE_JAVA)
        self.assertEqual(tab.mode_id, MODE_CODE)
        self.assertEqual([mode.id for mode in tab.modes], [MODE_CODE])
        self.assertEqual(tab.cursor_summary(), "Ln 1, Col 1")

        changes = []
        tab.modified_changed.connect(changes.append)
        _replace_text(tab.editor, "class MainActivity { int x = 1; }\n")

        self.assertTrue(tab.has_unsaved_changes())
        self.assertEqual(tab.display_title(), "MainActivity.java")
        self.assertEqual(changes, [True])

        tab.save()

        self.assertFalse(tab.has_unsaved_changes())
        self.assertEqual(tab.display_title(), "MainActivity.java")
        self.assertEqual(
            path.read_text(encoding="utf-8"),
            "class MainActivity { int x = 1; }\n",
        )

    def test_xml_layout_tab_opens_in_design_mode(self):
        path = _write(
            self.root / "res" / "layout" / "activity_main.xml",
            "<LinearLayout />\n",
        )
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)

        self.assertEqual([mode.id for mode in tab.modes], [MODE_DESIGN, MODE_CODE])
        self.assertEqual(tab.mode_id, MODE_DESIGN)
        self.assertIsNotNone(tab.design)
        self.assertIs(tab._view_stack.currentWidget(), tab.design)
        self.assertEqual(tab.design.file_name, "activity_main.xml")
        self.assertEqual(tab.design.mode_id, MODE_DESIGN)

    def test_tab_switches_between_design_and_code(self):
        path = _write(
            self.root / "res" / "layout" / "activity_main.xml",
            "<LinearLayout />\n",
        )
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)
        changes = []
        tab.mode_changed.connect(changes.append)

        self.assertEqual(tab.mode_views[MODE_DESIGN], tab.design)
        tab.set_mode(MODE_CODE)

        self.assertEqual(tab.mode_id, MODE_CODE)
        self.assertIs(tab._view_stack.currentWidget(), tab.editor)
        self.assertEqual(tab.design.mode_id, MODE_CODE)
        self.assertEqual(changes, [MODE_CODE])

        tab.set_mode(MODE_CODE)
        self.assertEqual(changes, [MODE_CODE])

        # The designer's own header switch reports the same mode back.
        tab.set_mode(MODE_DESIGN)
        self.assertEqual(changes, [MODE_CODE, MODE_DESIGN])

    def test_java_tabs_only_have_the_code_view(self):
        path = _write(self.root / "MainActivity.java", "class A {}\n")
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)

        self.assertIsNone(tab.design)
        self.assertEqual(list(tab.mode_views), [MODE_CODE])
        self.assertFalse(tab.has_mode(MODE_DESIGN))

    def test_find_bar_is_hidden_until_requested(self):
        path = _write(self.root / "build.gradle", "plugins {}\n")
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)

        self.assertTrue(tab.find_bar.isHidden())

        tab.show_find()

        self.assertFalse(tab.find_bar.isHidden())

    def test_refresh_theme_forwards_to_the_editor(self):
        path = _write(self.root / "build.gradle", "plugins {}\n")
        tab = FileEditorTab(path)
        self.addCleanup(tab.deleteLater)

        tab.refresh_theme(True)

        self.assertTrue(tab._dark)
        self.assertTrue(tab.editor._dark)


class TestEditorPage(EditorTestCase):
    def _make_page(self) -> EditorPage:
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)
        return page

    def test_set_project_points_tree_and_clears_tabs(self):
        page = self._make_page()

        self.assertEqual(page.project, self.project)
        self.assertEqual(page.project_label.text(), "sample_app")
        self.assertEqual(page.file_tree.root, self.root)
        self.assertEqual(page.tab_count(), 0)
        self.assertEqual(page.file_status_label.text(), "No file open")
        self.assertTrue(page.run_button.isEnabled())
        self.assertFalse(page.panel_visible)

        page.set_project(None)

        self.assertIsNone(page.project)
        self.assertEqual(page.project_label.text(), "No project")
        self.assertIsNone(page.file_tree.root)
        self.assertFalse(page.run_button.isEnabled())

    def test_open_file_creates_a_tab_and_reuses_it(self):
        java = _write(self.root / "app" / "MainActivity.java", "class A {}\n")
        page = self._make_page()

        tab = page.open_file(str(java))

        self.assertIsNotNone(tab)
        self.assertEqual(page.tab_count(), 1)
        self.assertEqual(page.tabs.tabText(0), "MainActivity.java")
        self.assertIs(page.current_tab(), tab)
        self.assertEqual(
            page.file_status_label.text(),
            "MainActivity.java  ·  Java  ·  LF",
        )
        self.assertEqual(page.position_label.text(), "Ln 1, Col 1")
        self.assertIn("Opened MainActivity.java", page.notice_label.text())

        again = page.open_file(str(java))

        self.assertIs(again, tab)
        self.assertEqual(page.tab_count(), 1)

    def test_layout_switch_appears_in_the_toolbar_and_swaps_the_views(self):
        layout = _write(
            self.root / "app" / "src" / "main" / "res" / "layout" / "activity_main.xml",
            "<LinearLayout />\n",
        )
        page = self._make_page()
        self.assertTrue(page.mode_switch.isHidden())

        tab = page.open_file(str(layout))

        self.assertFalse(page.mode_switch.isHidden())
        self.assertEqual(
            [mode.id for mode in page.mode_switch.modes],
            [MODE_DESIGN, MODE_CODE],
        )
        self.assertEqual(page.mode_switch.mode_id, MODE_DESIGN)
        self.assertEqual(page.position_label.text(), "")

        # Picking Code in the toolbar swaps the tab over to the text editor.
        page.mode_switch.activate_index(1)
        self.assertEqual(tab.mode_id, MODE_CODE)
        self.assertIs(tab._view_stack.currentWidget(), tab.editor)
        self.assertEqual(page.position_label.text(), "Ln 1, Col 1")

        # Picking Design in the designer header updates the toolbar again.
        tab.design.mode_switch.activate_index(0)
        self.assertEqual(tab.mode_id, MODE_DESIGN)
        self.assertEqual(page.mode_switch.mode_id, MODE_DESIGN)

    def test_the_switch_stays_hidden_for_files_with_one_mode(self):
        java = _write(self.root / "app" / "MainActivity.java", "class A {}\n")
        page = self._make_page()

        page.open_file(str(java))

        self.assertTrue(page.mode_switch.isHidden())

    def test_files_outside_the_project_are_rejected(self):
        page = self._make_page()
        with tempfile.TemporaryDirectory() as other_dir:
            outside = _write(Path(other_dir) / "Outside.java", "class B {}\n")
            tab = page.open_file(str(outside))

        self.assertIsNone(tab)
        self.assertEqual(page.tab_count(), 0)
        self.assertEqual(
            page.notice_label.text(),
            "Only files inside the project can be edited.",
        )

    def test_projects_must_be_selected_before_opening_files(self):
        page = EditorPage()
        self.addCleanup(page.deleteLater)

        self.assertIsNone(page.open_file(str(self.root / "MainActivity.java")))
        self.assertEqual(
            page.notice_label.text(),
            "Select a project before opening files.",
        )

    def test_binary_and_missing_files_report_friendly_errors(self):
        binary = self.root / "app.apk"
        binary.write_bytes(b"\x00binary")
        page = self._make_page()

        self.assertIsNone(page.open_file(str(binary)))
        self.assertIn("looks like a binary file", page.notice_label.text())

        self.assertIsNone(page.open_file(str(self.root / "Missing.java")))
        self.assertIn("Missing.java", page.notice_label.text())
        self.assertIn("#A33A32", page.notice_label.styleSheet())

    def test_close_tab_keeps_dirty_tabs_when_the_user_cancels(self):
        java = _write(self.root / "MainActivity.java", "class A {}\n")
        page = self._make_page()
        tab = page.open_file(str(java))
        _replace_text(tab.editor, "class A { int x = 1; }\n")
        self.assertTrue(page.has_unsaved_changes())
        self.assertTrue(page.tab_bar.is_dirty(0))

        with patch.object(EditorPage, "_confirm_discard_tab", return_value=False) as ask:
            self.assertFalse(page.close_tab(0))
        ask.assert_called_once()
        self.assertEqual(page.tab_count(), 1)

        with patch.object(EditorPage, "_confirm_discard_tab", return_value=True):
            self.assertTrue(page.close_tab(0))
        self.assertEqual(page.tab_count(), 0)
        self.assertFalse(page.has_unsaved_changes())

    def test_save_current_and_save_all_write_pending_changes(self):
        first = _write(self.root / "One.java", "class One {}\n")
        second = _write(self.root / "Two.java", "class Two {}\n")
        page = self._make_page()

        self.assertFalse(page.save_current())

        page.open_file(str(first))
        page.open_file(str(second))
        page.open_file(str(first))
        _replace_text(page.current_tab().editor, "class One { int x = 1; }\n")
        self.assertEqual(page.current_tab().path, first)

        self.assertTrue(page.save_current())
        self.assertEqual(
            first.read_text(encoding="utf-8"),
            "class One { int x = 1; }\n",
        )
        self.assertIn("Saved One.java.", page.notice_label.text())

        for tab in page.open_tabs():
            _replace_text(tab.editor, f"// {tab.file_name}\n")
        self.assertTrue(page.save_all())
        self.assertEqual(second.read_text(encoding="utf-8"), "// Two.java\n")
        self.assertEqual(page.tabs.tabText(0), "One.java")
        self.assertFalse(page.has_unsaved_changes())

        self.assertFalse(page.save_all())
        self.assertEqual(page.notice_label.text(), "Nothing to save.")

    def test_open_tabs_and_tab_titles_follow_edits(self):
        java = _write(self.root / "MainActivity.java", "class A {}\n")
        gradle = _write(self.root / "build.gradle", "plugins {}\n")
        page = self._make_page()
        page.open_file(str(java))
        page.open_file(str(gradle))

        self.assertEqual(
            [tab.file_name for tab in page.open_tabs()],
            ["MainActivity.java", "build.gradle"],
        )

        page.tabs.setCurrentIndex(0)
        page.current_tab().editor.insertPlainText("// edited\n")

        self.assertEqual(page.tabs.tabText(0), "MainActivity.java")
        self.assertTrue(page.tab_bar.is_dirty(0))
        self.assertIn("#15803D", page.notice_label.styleSheet())


class TestUnsavedChangeGuards(EditorTestCase):
    def _dirty_page(self) -> EditorPage:
        java = _write(self.root / "MainActivity.java", "class A {}\n")
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)
        page.open_file(str(java))
        _replace_text(page.current_tab().editor, "class A { int x = 1; }\n")
        return page

    def test_clean_editor_needs_no_confirmation(self):
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)

        self.assertTrue(page.confirm_discard_changes("close the editor"))

    def test_discard_button_allows_leaving_without_saving(self):
        page = self._dirty_page()
        java = page.current_tab().path

        with patch.object(
            QMessageBox,
            "exec",
            _click_role(QMessageBox.ButtonRole.DestructiveRole),
        ):
            self.assertTrue(page.confirm_discard_changes("close the editor"))

        self.assertEqual(java.read_text(encoding="utf-8"), "class A {}\n")

    def test_saving_from_the_prompt_persists_changes_before_leaving(self):
        page = self._dirty_page()
        java = page.current_tab().path

        with patch.object(
            QMessageBox,
            "exec",
            _click_role(QMessageBox.ButtonRole.AcceptRole),
        ):
            self.assertTrue(page.confirm_discard_changes("close the editor"))

        self.assertEqual(
            java.read_text(encoding="utf-8"),
            "class A { int x = 1; }\n",
        )
        self.assertFalse(page.has_unsaved_changes())

    def test_cancel_button_keeps_the_changes_and_blocks_navigation(self):
        page = self._dirty_page()

        with patch.object(
            QMessageBox,
            "exec",
            _click_role(QMessageBox.ButtonRole.RejectRole),
        ):
            self.assertFalse(page.confirm_discard_changes("close the editor"))

        self.assertTrue(page.has_unsaved_changes())
        self.assertEqual(page.tab_count(), 1)

    def test_close_all_tabs_can_skip_the_confirmation(self):
        page = self._dirty_page()

        self.assertTrue(page.close_all_tabs(confirm=False))

        self.assertEqual(page.tab_count(), 0)
        self.assertEqual(page.open_tabs(), [])
        self.assertFalse(page.has_unsaved_changes())


class TestEditorToolbar(EditorTestCase):
    def test_project_actions_need_a_project_and_announce_clicks(self):
        page = EditorPage()
        self.addCleanup(page.deleteLater)
        fired = []
        page.run_project_clicked.connect(lambda: fired.append("run"))
        page.reload_project_clicked.connect(lambda: fired.append("reload"))

        self.assertFalse(page.run_button.isEnabled())
        self.assertFalse(page.reload_button.isEnabled())
        page.run_button.click()
        self.assertEqual(fired, [])

        page.set_project(self.project)
        self.assertTrue(page.run_button.isEnabled())
        # Reload only earns its place while a run session can take it.
        self.assertFalse(page.reload_button.isEnabled())
        page.run_button.click()
        page.reload_button.click()
        self.assertEqual(fired, ["run"])

        page.set_running(True, True)
        self.assertEqual(page.run_button.text(), "Stop")
        self.assertTrue(page.reload_button.isEnabled())
        page.reload_button.click()
        self.assertEqual(fired, ["run", "reload"])

        page.set_running(False)
        self.assertEqual(page.run_button.text(), "Run")
        self.assertFalse(page.reload_button.isEnabled())

        page.set_project(None)
        self.assertFalse(page.run_button.isEnabled())
        self.assertFalse(page.reload_button.isEnabled())

    def test_toolbar_only_keeps_the_actions_that_earn_their_space(self):
        page = EditorPage()
        self.addCleanup(page.deleteLater)

        labels = [
            button.text()
            for button in page.findChildren(QPushButton)
            if button.objectName() in ("editorToolButton", "editorPrimaryButton")
        ]
        self.assertEqual(labels, ["‹  Projects", "Run", "Reload"])

    def test_editor_shortcuts_survive_the_toolbar_cleanup(self):
        page = EditorPage()
        self.addCleanup(page.deleteLater)

        sequences = {
            shortcut.key().toString() for shortcut in page.findChildren(QShortcut)
        }
        for expected in (
            "Ctrl+S",
            "Ctrl+F",
            "Ctrl+H",
            "Ctrl+Shift+S",
            "Ctrl+W",
            "Ctrl+J",
            "F5",
        ):
            self.assertIn(expected, sequences)

    def test_panel_toggle_opens_and_hides_the_bottom_panel(self):
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)

        self.assertFalse(page.panel_visible)
        page.panel_toggle_button.click()
        self.assertTrue(page.panel_visible)
        self.assertTrue(page.panel_toggle_button.isChecked())

        page.panel_toggle_button.click()
        self.assertFalse(page.panel_visible)
        self.assertFalse(page.panel_toggle_button.isChecked())

        page.reveal_panel()
        self.assertTrue(page.panel_visible)
        page.panel.close_button.click()
        self.assertFalse(page.panel_visible)

    def test_run_requests_reveal_the_panel_on_the_terminal_tab(self):
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)

        page.panel.tabs.setCurrentIndex(TAB_BUILD)
        page.panel.reveal()

        self.assertTrue(page.panel_visible)
        self.assertEqual(page.panel.tabs.currentIndex(), TAB_TERMINAL)


class TestExplorerCompaction(EditorTestCase):
    def _packaged_project(self, with_layout: bool = False) -> EditorPage:
        package = (
            self.root / "app" / "src" / "main" / "java" / "com" / "example" / "app"
        )
        package.mkdir(parents=True)
        _write(package / "MainActivity.java", "class MainActivity {}\n")
        _write(self.root / "app" / "build.gradle", "plugins {}\n")
        if with_layout:
            layout = self.root / "app" / "src" / "main" / "res" / "layout"
            layout.mkdir(parents=True)
            _write(layout / "activity_main.xml", "<LinearLayout />\n")
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)
        return page

    @staticmethod
    def _labels(page: EditorPage) -> list[str]:
        tree = page.file_tree
        return [tree.topLevelItem(index).text(0) for index in range(tree.topLevelItemCount())]

    def _node(self, page: EditorPage, label: str):
        tree = page.file_tree
        item = tree.topLevelItem(self._labels(page).index(label))
        item.setExpanded(True)
        return item

    def test_single_child_directory_chains_collapse_into_one_row(self):
        page = self._packaged_project()

        app_item = self._node(page, "app")

        self.assertEqual(
            [app_item.child(index).text(0) for index in range(app_item.childCount())],
            ["src/main/java/com/example/app", "build.gradle"],
        )

    def test_compacted_rows_keep_the_real_paths(self):
        page = self._packaged_project()
        tree = page.file_tree
        node = self._node(page, "app").child(0)

        deepest = (
            self.root
            / "app"
            / "src"
            / "main"
            / "java"
            / "com"
            / "example"
            / "app"
        )
        self.assertEqual(node.toolTip(0), str(deepest))

        node.setExpanded(True)
        self.assertEqual(node.childCount(), 1)
        file_item = node.child(0)
        self.assertEqual(file_item.text(0), "MainActivity.java")
        self.assertEqual(file_item.toolTip(0), str(deepest / "MainActivity.java"))

        opened: list[str] = []
        tree.file_open_requested.connect(opened.append)
        tree._on_item_clicked(file_item, 0)
        self.assertEqual(opened, [str(deepest / "MainActivity.java")])

    def test_directories_with_more_than_one_entry_stay_separate(self):
        page = self._packaged_project(with_layout=True)

        node = self._node(page, "app").child(0)
        self.assertEqual(node.text(0), "src/main")

        node.setExpanded(True)
        self.assertEqual(
            [node.child(index).text(0) for index in range(node.childCount())],
            ["java/com/example/app", "res/layout"],
        )

    def test_opening_a_file_through_the_tree_creates_a_tab(self):
        page = self._packaged_project()
        tree = page.file_tree
        node = self._node(page, "app").child(0)
        node.setExpanded(True)

        tree._on_item_clicked(node.child(0), 0)

        self.assertEqual(page.tab_count(), 1)
        self.assertEqual(page.tabs.tabText(0), "MainActivity.java")


class TestEditorTabBar(EditorTestCase):
    def _page_with_two_tabs(self) -> EditorPage:
        page = EditorPage()
        page.set_project(self.project)
        self.addCleanup(page.deleteLater)
        first = _write(self.root / "One.java", "class One {}\n")
        second = _write(self.root / "Two.java", "class Two {}\n")
        page.open_file(str(first))
        page.open_file(str(second))
        return page

    def test_tabs_stay_compact_and_track_unsaved_changes(self):
        page = self._page_with_two_tabs()
        bar = page.tab_bar

        self.assertEqual(bar.count(), 2)
        self.assertEqual(bar.currentIndex(), 1)
        self.assertFalse(bar.is_dirty(1))

        size = bar.tabSizeHint(0)
        self.assertEqual(size.height(), TAB_HEIGHT)
        self.assertLessEqual(size.width(), MAX_TAB_WIDTH)

        _replace_text(page.current_tab().editor, "class Two { int x = 1; }\n")
        self.assertTrue(bar.is_dirty(1))
        self.assertFalse(bar.is_dirty(0))
        self.assertEqual(page.tabs.tabText(1), "Two.java")

        page.current_tab().save()
        self.assertFalse(bar.is_dirty(1))

    def test_clicking_the_close_glyph_closes_the_tab(self):
        page = self._page_with_two_tabs()
        bar = page.tab_bar

        glyph = bar._glyph_rect(bar.tabRect(0)).center()
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=glyph)

        self.assertEqual(page.tab_count(), 1)
        self.assertEqual(page.tabs.tabText(0), "Two.java")

    def test_clicking_a_tab_body_switches_tabs_instead_of_closing(self):
        page = self._page_with_two_tabs()
        bar = page.tab_bar

        rect = bar.tabRect(0)
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=rect.center())

        self.assertEqual(page.tab_count(), 2)
        self.assertEqual(bar.currentIndex(), 0)


class TestEditorWindowIntegration(EditorTestCase):
    def _window(self) -> MainWindow:
        with patch("ui.window.get_completed_installation", return_value=None):
            window = MainWindow()

        def _close_window() -> None:
            with patch.object(
                QMessageBox,
                "exec",
                _click_role(QMessageBox.ButtonRole.DestructiveRole),
            ):
                window.close()

        self.addCleanup(_close_window)
        return window

    def test_showing_the_editor_requires_a_selected_project(self):
        window = self._window()

        window.show_editor()

        self.assertIsNone(window._editor_page)
        self.assertIn(
            "Select a project before editing its files.",
            window.console.status_panel.status_label.text(),
        )

    def test_opening_a_project_goes_straight_to_the_editor(self):
        window = self._window()

        window._select_project(self.project)
        self.assertEqual(window.active_project, self.project)

        editor = window._editor_page
        self.assertIsNotNone(editor)
        self.assertIs(window.pages.currentWidget(), editor)
        self.assertEqual(editor.project_label.text(), "sample_app")
        self.assertEqual(editor.file_tree.root, self.root)
        self.assertEqual(window.console.project["name"], "sample_app")

        window.leave_editor()

        self.assertIs(window.pages.currentWidget(), window.project_hub_page)

    def test_theme_changes_reach_the_editor_page(self):
        window = self._window()
        window._select_project(self.project)
        window.show_editor()
        editor = window._editor_page

        window._apply_theme(DARK_THEME)
        self.assertTrue(editor._dark)

        window._apply_theme(LIGHT_THEME)
        self.assertFalse(editor._dark)

    def test_leaving_the_editor_is_blocked_while_files_are_dirty(self):
        window = self._window()
        window._select_project(self.project)
        java = _write(self.root / "MainActivity.java", "class A {}\n")
        window.show_editor()
        tab = window._editor_page.open_file(str(java))
        _replace_text(tab.editor, "class A { int x = 1; }\n")

        with patch.object(
            QMessageBox,
            "exec",
            _click_role(QMessageBox.ButtonRole.RejectRole),
        ):
            window.leave_editor()

        self.assertIs(window.pages.currentWidget(), window._editor_page)

        with patch.object(
            QMessageBox,
            "exec",
            _click_role(QMessageBox.ButtonRole.DestructiveRole),
        ):
            window.leave_editor()

        self.assertIs(window.pages.currentWidget(), window.project_hub_page)

    def test_selecting_another_project_repoints_the_editor(self):
        window = self._window()
        window._select_project(self.project)
        window.show_editor()
        editor = window._editor_page

        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        other_project = {"name": "other_app", "path": other.name, "platforms": []}

        window._select_project(other_project)

        self.assertEqual(editor.project, other_project)
        self.assertEqual(editor.project_label.text(), "other_app")
        self.assertEqual(editor.tab_count(), 0)


if __name__ == "__main__":
    unittest.main()

