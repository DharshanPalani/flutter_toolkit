"""Tests for the standalone project console window and its building blocks.

The console is composed of independent panels, so every panel is exercised on
its own as well as through the window that hosts it.
"""

import os
import sys
import unittest

from PySide6.QtWidgets import QApplication

from ui.panels.build_checklist import BuildChecklistPanel, checklist_steps
from ui.panels.execution_status import ExecutionStatusPanel
from ui.panels.output_console import OutputConsolePanel
from ui.panels.run_controls import RunControlsPanel
from ui.windows.project_console import ProjectConsoleWindow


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


class ConsoleTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def make_window(self) -> ProjectConsoleWindow:
        window = ProjectConsoleWindow()
        self.addCleanup(window.deleteLater)
        return window


class TestProjectConsoleWindow(ConsoleTestCase):
    def test_console_follows_the_selected_project(self):
        window = self.make_window()

        self.assertEqual(window.project_title.text(), "No project selected")
        self.assertFalse(window.controls.run_button.isEnabled())
        self.assertFalse(window.controls.open_button.isEnabled())

        window.set_project(FLUTTER_PROJECT)
        self.assertEqual(window.project_title.text(), "sample_app")
        self.assertEqual(window.project_path.text(), r"D:\projects\sample_app")
        self.assertIn("sample_app", window.windowTitle())
        self.assertTrue(window.controls.run_button.isEnabled())
        self.assertTrue(window.controls.open_button.isEnabled())
        self.assertTrue(window.controls.editor_button.isEnabled())
        self.assertFalse(window.controls.reload_button.isEnabled())
        self.assertFalse(window.controls.restart_button.isEnabled())
        self.assertEqual(
            window.output_console.output.placeholderText(),
            "Flutter command output will appear here.",
        )

        window.set_project(None)
        self.assertEqual(window.project_title.text(), "No project selected")

    def test_native_android_projects_offer_reload_but_hide_hot_restart(self):
        window = self.make_window()
        window.set_project(ANDROID_PROJECT)

        self.assertFalse(window.controls.reload_button.isHidden())
        self.assertEqual(window.controls.reload_button.text(), "Reload")
        self.assertEqual(
            window.controls.reload_button.toolTip(),
            "Rebuilds the APK and restarts the app on the emulator.",
        )
        self.assertTrue(window.controls.restart_button.isHidden())
        self.assertEqual(
            window.output_console.output.placeholderText(),
            "Gradle build output will appear here.",
        )

        window.set_running(True, False)
        self.assertEqual(window.controls.run_button.text(), "Stop Project")
        self.assertFalse(window.controls.reload_button.isEnabled())

        window.set_execution_status("building", "Building the APK with Gradle 9.5.0...")
        rows = window.checklist.rows
        self.assertFalse(rows["build"][2].isHidden())
        self.assertEqual(rows["build"][1].text(), "Building the APK with Gradle")

        window.set_running(True, True)
        self.assertTrue(window.controls.reload_button.isEnabled())

        window.set_execution_status("running", "Application running on emulator")
        self.assertEqual(
            window.status_panel.status_label.text(),
            "Application running on emulator",
        )

    def test_android_reload_restarts_the_checklist_and_reports_progress(self):
        window = self.make_window()
        window.set_project(ANDROID_PROJECT)

        window.set_execution_status("building", "Building the APK...")
        window.set_execution_status("installing", "Installing the application...")
        window.set_execution_status("launching", "Launching the application...")
        window.set_execution_status("running", "Application running on emulator")
        self.assertEqual(list(window.checklist.rows), ["build", "install", "launch"])

        window.set_execution_status("reloading", "Reloading the Android app...")
        self.assertEqual(list(window.checklist.rows), ["reload"])
        label = window.checklist.rows["reload"][1]
        self.assertEqual(label.text(), "Reloading the app on the emulator")
        self.assertFalse(window.checklist.rows["reload"][2].isHidden())
        self.assertIn("#2563EB", window.status_panel.status_label.styleSheet())
        self.assertEqual(
            window.status_panel.status_label.text(),
            "Reloading the Android app...",
        )

        window.set_execution_status("building", "Building the APK with Gradle 9.5.0...")
        self.assertEqual(list(window.checklist.rows), ["reload", "build"])
        self.assertEqual(window.checklist.row_count, 2)
        self.assertEqual(window.checklist.rows["reload"][0].text(), "✓")
        self.assertFalse(window.checklist.rows["build"][2].isHidden())

        window.set_execution_status("running", "Application reloaded on emulator")
        self.assertEqual(window.checklist.rows["build"][0].text(), "✓")
        self.assertIn("#15803D", window.status_panel.status_label.styleSheet())
        self.assertFalse(window.status_panel.active)

    def test_reopening_the_same_project_keeps_the_live_run_state(self):
        window = self.make_window()
        window.set_project(FLUTTER_PROJECT)
        window.set_running(True, True)
        window.set_execution_status("building", "Building the APK...")

        window.set_project(dict(FLUTTER_PROJECT))

        self.assertEqual(window.controls.run_button.text(), "Stop Project")
        self.assertTrue(window.controls.reload_button.isEnabled())
        self.assertEqual(
            window.status_panel.status_label.text(), "Building the APK..."
        )
        self.assertIn("build", window.checklist.rows)

    def test_console_forwards_panel_signals(self):
        window = self.make_window()
        window.set_project(FLUTTER_PROJECT)
        fired = []
        window.run_project_clicked.connect(lambda: fired.append("run"))
        window.reload_project_clicked.connect(lambda: fired.append("reload"))
        window.restart_project_clicked.connect(lambda: fired.append("restart"))
        window.open_project_clicked.connect(lambda: fired.append("vscode"))
        window.open_editor_clicked.connect(lambda: fired.append("editor"))

        window.set_running(True, True)
        window.controls.run_button.click()
        window.controls.reload_button.click()
        window.controls.restart_button.click()
        window.controls.editor_button.click()
        self.assertEqual(fired, ["run", "reload", "restart", "editor"])

        # Opening VS Code is blocked while the project is running.
        window.controls.open_button.click()
        self.assertEqual(fired, ["run", "reload", "restart", "editor"])

        window.set_running(False, False)
        window.controls.open_button.click()
        self.assertEqual(fired[-1], "vscode")


class TestStatusPanel(ConsoleTestCase):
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


class TestBuildChecklistPanel(ConsoleTestCase):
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
        self.assertEqual(panel.rows["build"][1].text(), "Building the APK with Gradle")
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


class TestOutputConsolePanel(ConsoleTestCase):
    def test_output_is_appended_and_cleared(self):
        panel = OutputConsolePanel()
        self.addCleanup(panel.deleteLater)

        panel.set_project_type("android")
        self.assertEqual(
            panel.output.placeholderText(), "Gradle build output will appear here."
        )

        panel.append("one\n")
        panel.append("two\n")
        self.assertEqual(panel.text, "one\ntwo\n")

        panel.append("")
        self.assertEqual(panel.text, "one\ntwo\n")

        panel.clear()
        self.assertEqual(panel.text, "")


class TestRunControlsPanel(ConsoleTestCase):
    def test_controls_follow_the_project_and_run_state(self):
        panel = RunControlsPanel()
        self.addCleanup(panel.deleteLater)

        self.assertFalse(panel.run_button.isEnabled())
        self.assertFalse(panel.editor_button.isEnabled())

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
