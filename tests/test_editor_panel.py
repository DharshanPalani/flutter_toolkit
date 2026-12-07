"""Tests for the editor's bottom panel and the widgets it is built from.

The panel replaces the old floating console window, so it is exercised both as
a whole (tabs, project wiring, run state) and through each building block.
"""

import os
import sys
import unittest

from PySide6.QtWidgets import QApplication

from ui.editor.panel import (
    TAB_TERMINAL,
    EditorPanel,
)
from ui.panels.build_checklist import BuildChecklistPanel, checklist_steps
from ui.panels.execution_status import ExecutionStatusPanel
from ui.panels.output_console import OutputConsolePanel
from ui.panels.run_controls import RunControlsPanel


FLUTTER_PROJECT = {
    "name": "sample_app",
    "path": r"D:\projects\sample_app",
    "platforms": ["android"],
}

ANDROID_PROJECT = {
    "name": "sample_android",
    "path": r"D:\projects\sample_android",
    "type": "android",
    "platforms": ["android"],
}


class PanelTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def make_panel(self) -> EditorPanel:
        panel = EditorPanel()
        self.addCleanup(panel.deleteLater)
        return panel


class TestEditorPanel(PanelTestCase):
    def test_panel_offers_problems_output_terminal_and_build(self):
        panel = self.make_panel()

        labels = [panel.tabs.tabText(index) for index in range(panel.tabs.count())]
        self.assertEqual(labels, ["PROBLEMS", "OUTPUT", "TERMINAL", "BUILD"])
        self.assertEqual(panel.tabs.currentIndex(), TAB_TERMINAL)
        self.assertIn("No problems", panel.problems_hint.text())
        self.assertIn("build steps", panel.build_hint.text())
        self.assertFalse(panel.is_open())

    def test_panel_follows_the_selected_project(self):
        panel = self.make_panel()

        self.assertIsNone(panel.project)
        self.assertFalse(panel.controls.run_button.isEnabled())
        self.assertFalse(panel.controls.open_button.isEnabled())

        panel.set_project(FLUTTER_PROJECT)
        self.assertEqual(panel.project["name"], "sample_app")
        self.assertTrue(panel.controls.run_button.isEnabled())
        self.assertTrue(panel.controls.open_button.isEnabled())
        self.assertFalse(panel.controls.reload_button.isEnabled())
        self.assertEqual(
            panel.output_console.output.placeholderText(),
            "Flutter command output will appear here.",
        )

        panel.set_project(None)
        self.assertIsNone(panel.project)
        self.assertFalse(panel.controls.run_button.isEnabled())

    def test_native_android_projects_offer_reload_but_hide_hot_restart(self):
        panel = self.make_panel()
        panel.set_project(ANDROID_PROJECT)

        self.assertFalse(panel.controls.reload_button.isHidden())
        self.assertEqual(panel.controls.reload_button.text(), "Reload")
        self.assertTrue(panel.controls.restart_button.isHidden())
        self.assertEqual(
            panel.output_console.output.placeholderText(),
            "Gradle build output will appear here.",
        )

        panel.set_running(True, False)
        self.assertEqual(panel.controls.run_button.text(), "Stop Project")

        panel.set_execution_status(
            "building", "Building the APK with Gradle 9.5.0..."
        )
        rows = panel.checklist.rows
        self.assertFalse(rows["build"][2].isHidden())
        self.assertEqual(rows["build"][1].text(), "Building the APK with Gradle")
        self.assertFalse(panel.build_hint.isVisible())

        panel.set_running(True, True)
        self.assertTrue(panel.controls.reload_button.isEnabled())

        panel.set_execution_status("running", "Application running on emulator")
        self.assertEqual(
            panel.status_panel.status_label.text(),
            "Application running on emulator",
        )

    def test_android_reload_restarts_the_checklist_and_reports_progress(self):
        panel = self.make_panel()
        panel.set_project(ANDROID_PROJECT)

        panel.set_execution_status("building", "Building the APK...")
        panel.set_execution_status("installing", "Installing the application...")
        panel.set_execution_status("launching", "Launching the application...")
        panel.set_execution_status("running", "Application running on emulator")
        self.assertEqual(
            list(panel.checklist.rows), ["build", "install", "launch"]
        )

        panel.set_execution_status("reloading", "Reloading the Android app...")
        self.assertEqual(list(panel.checklist.rows), ["reload"])
        self.assertIn("#2563EB", panel.status_panel.status_label.styleSheet())

        panel.set_execution_status("building", "Building the APK with Gradle...")
        self.assertEqual(list(panel.checklist.rows), ["reload", "build"])
        self.assertEqual(panel.checklist.rows["reload"][0].text(), "\u2713")

        panel.set_execution_status("running", "Application reloaded on emulator")
        self.assertEqual(panel.checklist.rows["build"][0].text(), "\u2713")
        self.assertIn("#15803D", panel.status_panel.status_label.styleSheet())
        self.assertFalse(panel.status_panel.active)

    def test_reopening_the_same_project_keeps_the_live_run_state(self):
        panel = self.make_panel()
        panel.set_project(FLUTTER_PROJECT)
        panel.set_running(True, True)
        panel.set_execution_status("building", "Building the APK...")

        panel.set_project(dict(FLUTTER_PROJECT))

        self.assertEqual(panel.controls.run_button.text(), "Stop Project")
        self.assertTrue(panel.controls.reload_button.isEnabled())
        self.assertEqual(
            panel.status_panel.status_label.text(), "Building the APK..."
        )
        self.assertIn("build", panel.checklist.rows)

    def test_output_is_appended_and_cleared(self):
        panel = self.make_panel()

        panel.append_output("one\n")
        panel.append_output("two\n")
        self.assertEqual(panel.output_text, "one\ntwo\n")

        panel.clear_output()
        self.assertEqual(panel.output_text, "")

        panel.append_output("three\n")
        panel.clear_button.click()
        self.assertEqual(panel.output_text, "")

    def test_panel_forwards_panel_signals(self):
        panel = self.make_panel()
        panel.set_project(FLUTTER_PROJECT)
        fired = []
        panel.run_project_clicked.connect(lambda: fired.append("run"))
        panel.reload_project_clicked.connect(lambda: fired.append("reload"))
        panel.restart_project_clicked.connect(lambda: fired.append("restart"))
        panel.open_project_clicked.connect(lambda: fired.append("vscode"))
        panel.close_requested.connect(lambda: fired.append("close"))

        panel.set_running(True, True)
        panel.controls.run_button.click()
        panel.controls.reload_button.click()
        panel.controls.restart_button.click()
        self.assertEqual(fired, ["run", "reload", "restart"])

        # Opening VS Code is blocked while the project is running.
        panel.controls.open_button.click()
        self.assertEqual(fired, ["run", "reload", "restart"])

        panel.set_running(False, False)
        panel.controls.open_button.click()
        self.assertEqual(fired[-1], "vscode")

        panel.close_button.click()
        self.assertEqual(fired[-1], "close")

    def test_reveal_asks_the_host_page_to_show_the_panel(self):
        panel = self.make_panel()
        requests = []
        panel.reveal_requested.connect(lambda: requests.append(True))

        panel.reveal()

        self.assertEqual(requests, [True])
        self.assertFalse(panel.is_open())


class TestStatusPanel(PanelTestCase):
    def test_elapsed_clock_runs_while_a_phase_is_active(self):
        panel = ExecutionStatusPanel()
        self.addCleanup(panel.deleteLater)
        self.assertEqual(panel.phase, "idle")
        self.assertEqual(panel.status_label.text(), "Ready to run")
        self.assertFalse(panel.active)

        panel.set_phase("building", "Building Flutter project...")
        self.assertTrue(panel.active)
        self.assertIn("elapsed", panel.elapsed_text)
        self.assertIn("#62645D", panel.status_label.styleSheet())

        panel.set_phase("failed", "Build failed")
        self.assertFalse(panel.active)
        self.assertIn("Finished in", panel.elapsed_text)
        self.assertIn("#A33A32", panel.status_label.styleSheet())

        panel.reset()
        self.assertEqual(panel.phase, "idle")
        self.assertEqual(panel.elapsed_text, "")

    def test_plain_messages_use_the_status_colours(self):
        panel = ExecutionStatusPanel()
        self.addCleanup(panel.deleteLater)

        panel.set_message("Project selected.", success=True)
        self.assertIn("#62645D", panel.status_label.styleSheet())
        self.assertEqual(panel.status_label.text(), "Project selected.")

        panel.set_message("Could not save.", success=False)
        self.assertIn("#A33A32", panel.status_label.styleSheet())



class TestBuildChecklistPanel(PanelTestCase):
    def test_steps_change_with_the_project_type(self):
        self.assertEqual(
            checklist_steps("android")["building"],
            ("build", "Building the APK with Gradle"),
        )
        self.assertEqual(
            checklist_steps("flutter")["reloading"],
            ("reload", "Applying hot reload"),
        )

        panel = BuildChecklistPanel()
        self.addCleanup(panel.deleteLater)
        panel.set_project_type("android")
        panel.update_for_phase("building")
        self.assertEqual(list(panel.rows), ["build"])
        self.assertEqual(
            panel.rows["build"][1].text(), "Building the APK with Gradle"
        )
        self.assertFalse(panel.isHidden())

        panel.reset()
        self.assertEqual(panel.row_count, 0)
        self.assertEqual(panel.rows, {})
        self.assertTrue(panel.isHidden())

    def test_failed_rows_are_marked_and_stop_spinning(self):
        panel = BuildChecklistPanel()
        self.addCleanup(panel.deleteLater)
        panel.update_for_phase("installing")
        panel.update_for_phase("failed")

        marker, label, activity = panel.rows["install"]
        self.assertEqual(marker.text(), "!")
        self.assertIn("#A33A32", label.styleSheet())
        self.assertTrue(activity.isHidden())


class TestOutputConsolePanel(PanelTestCase):
    def test_output_is_appended_and_cleared(self):
        panel = OutputConsolePanel()
        self.addCleanup(panel.deleteLater)

        panel.set_project_type("android")
        self.assertEqual(
            panel.output.placeholderText(),
            "Gradle build output will appear here.",
        )

        panel.append("one\n")
        panel.append("two\n")
        self.assertEqual(panel.text, "one\ntwo\n")

        panel.append("")
        self.assertEqual(panel.text, "one\ntwo\n")

        panel.clear()
        self.assertEqual(panel.text, "")

    def test_heading_can_be_hidden_when_the_host_tab_provides_one(self):
        panel = OutputConsolePanel(title="OUTPUT", show_heading=False)
        self.addCleanup(panel.deleteLater)

        self.assertTrue(panel.heading_label.isHidden())


class TestRunControlsPanel(PanelTestCase):
    def test_controls_follow_the_project_and_run_state(self):
        panel = RunControlsPanel()
        self.addCleanup(panel.deleteLater)

        self.assertFalse(panel.run_button.isEnabled())

        panel.set_project(FLUTTER_PROJECT)
        self.assertTrue(panel.run_button.isEnabled())
        self.assertEqual(panel.run_button.text(), "Run Project")
        self.assertFalse(panel.reload_button.isEnabled())
        self.assertFalse(panel.restart_button.isEnabled())

        panel.set_running(True, False)
        self.assertEqual(panel.run_button.text(), "Cancel Run")
        self.assertFalse(panel.open_button.isEnabled())

        panel.set_running(True, True)
        self.assertEqual(panel.run_button.text(), "Stop Project")
        self.assertTrue(panel.reload_button.isEnabled())
        self.assertTrue(panel.restart_button.isEnabled())

        panel.mark_stopping()
        self.assertEqual(panel.run_button.text(), "Stopping...")
        self.assertFalse(panel.run_button.isEnabled())

        panel.set_running(False, False)
        self.assertEqual(panel.run_button.text(), "Run Project")
        self.assertTrue(panel.open_button.isEnabled())


if __name__ == "__main__":
    unittest.main()

