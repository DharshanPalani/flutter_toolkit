import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
)


from installer import project_manager
from ui.pages.directory import DirectoryPage
from ui.pages.installation import InstallationPage
from ui.pages.project_hub import ProjectHubPage
from ui.pages.projects import ProjectPage
from ui.pages.requirements import RequirementsPage
from ui.pages.settings import SettingsPage
from ui.pages.welcome import WelcomePage
from ui.theme import DARK_THEME, LIGHT_THEME, apply_theme
from ui.window import MainWindow


class TestProjectPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_workspace_actions_and_explorer_follow_selected_project(self):
        page = ProjectPage()
        self.assertFalse(page.open_button.isEnabled())
        self.assertFalse(page.run_button.isEnabled())

        page.set_project({
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        })
        self.assertTrue(page.open_button.isEnabled())
        self.assertTrue(page.run_button.isEnabled())
        self.assertFalse(page.restart_button.isEnabled())
        self.assertEqual(page.workspace_heading.text(), "sample_app")
        self.assertEqual(page.workspace_hint.text(), r"D:\projects\sample_app")
        self.assertFalse(page.reload_button.isEnabled())

        page.set_running(True, True)
        self.assertEqual(page.run_button.text(), "Stop Project")
        self.assertTrue(page.reload_button.isEnabled())
        self.assertTrue(page.restart_button.isEnabled())
        self.assertFalse(page.open_button.isEnabled())
        self.assertFalse(page.back_button.isEnabled())

        page.set_running(False, False)
        self.assertEqual(page.run_button.text(), "Run Project")
        self.assertFalse(page.reload_button.isEnabled())
        self.assertFalse(page.restart_button.isEnabled())
        self.assertTrue(page.back_button.isEnabled())

    def test_native_android_projects_offer_reload_but_hide_hot_restart(self):
        page = ProjectPage()
        page.set_project({
            "name": "sample_android",
            "path": r"D:\projects\sample_android",
            "type": "android",
            "platforms": ["android"],
        })

        self.assertTrue(page.run_button.isEnabled())
        self.assertTrue(page.open_button.isEnabled())
        self.assertFalse(page.reload_button.isHidden())
        self.assertEqual(page.reload_button.text(), "Reload")
        self.assertEqual(
            page.reload_button.toolTip(),
            "Rebuilds the APK and restarts the app on the emulator.",
        )
        self.assertFalse(page.reload_button.isEnabled())
        self.assertTrue(page.restart_button.isHidden())
        self.assertEqual(
            page.output.placeholderText(),
            "Gradle build output will appear here.",
        )

        page.set_running(True, False)
        self.assertEqual(page.run_button.text(), "Stop Project")
        self.assertFalse(page.reload_button.isEnabled())

        page.set_execution_status("building", "Building the APK with Gradle 9.5.0...")
        self.assertFalse(page._checklist_rows["build"][2].isHidden())
        self.assertEqual(page._checklist_rows["build"][1].text(), "Building the APK with Gradle")

        page.set_running(True, True)
        self.assertTrue(page.reload_button.isEnabled())

        page.set_execution_status("running", "Application running on emulator")
        self.assertEqual(page.status_label.text(), "Application running on emulator")

        page.set_running(False, False)
        self.assertEqual(page.run_button.text(), "Run Project")
        self.assertFalse(page.reload_button.isEnabled())
        page.deleteLater()

    def test_android_reload_restarts_the_checklist_and_reports_progress(self):
        page = ProjectPage()
        page.set_project({
            "name": "sample_android",
            "path": r"D:\projects\sample_android",
            "type": "android",
            "platforms": ["android"],
        })

        page.set_execution_status("building", "Building the APK...")
        page.set_execution_status("installing", "Installing the application...")
        page.set_execution_status("launching", "Launching the application...")
        page.set_execution_status("running", "Application running on emulator")
        self.assertEqual(list(page._checklist_rows), ["build", "install", "launch"])

        page.set_execution_status("reloading", "Reloading the Android app...")
        self.assertEqual(list(page._checklist_rows), ["reload"])
        marker, label, activity = page._checklist_rows["reload"]
        self.assertEqual(label.text(), "Reloading the app on the emulator")
        self.assertFalse(activity.isHidden())
        self.assertIn("#2563EB", page.status_label.styleSheet())
        self.assertEqual(page.status_label.text(), "Reloading the Android app...")

        page.set_execution_status("building", "Building the APK with Gradle 9.5.0...")
        self.assertEqual(list(page._checklist_rows), ["reload", "build"])
        self.assertEqual(page.checklist_layout.count(), 2)
        self.assertEqual(page._checklist_rows["reload"][0].text(), "✓")
        self.assertFalse(page._checklist_rows["build"][2].isHidden())

        page.set_execution_status("running", "Application reloaded on emulator")
        self.assertEqual(page._checklist_rows["build"][0].text(), "✓")
        self.assertIn("#15803D", page.status_label.styleSheet())
        self.assertEqual(page.status_label.text(), "Application reloaded on emulator")
        page.deleteLater()

    def test_execution_status_shows_activity_and_failure_clearly(self):
        page = ProjectPage()
        page.set_project({
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        })

        page.set_running(True, False)
        page.set_execution_status("building", "Building Flutter project...")
        self.assertEqual(page.run_button.text(), "Cancel Run")
        self.assertEqual(page.status_label.text(), "Building Flutter project...")
        self.assertFalse(page.checklist.isHidden())
        self.assertFalse(page._checklist_rows["build"][2].isHidden())
        self.assertIn("elapsed", page.elapsed_label.text())

        page.set_running(True, True)
        self.assertEqual(page.run_button.text(), "Stop Project")
        page.set_running(False, False)
        page.set_execution_status("failed", "Build failed")
        self.assertTrue(page._checklist_rows["build"][2].isHidden())
        self.assertEqual(page.status_label.text(), "Build failed")

    def test_run_checklist_keeps_completed_steps_and_finishes_without_loading(self):
        page = ProjectPage()
        page.set_project({
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        })

        page.set_execution_status("starting_emulator", "Starting Android emulator...")
        page.set_execution_status("waiting_for_device", "Waiting for emulator...")
        page.set_execution_status("building", "Building Flutter project...")
        page.set_execution_status("installing", "Installing application...")
        page.set_execution_status("launching", "Launching application...")
        page.set_execution_status("running", "Application running on emulator")

        self.assertEqual(
            list(page._checklist_rows),
            ["emulator", "boot", "build", "install", "launch"],
        )
        for key in ("emulator", "boot", "build", "install", "launch"):
            marker, label, activity = page._checklist_rows[key]
            self.assertEqual(marker.text(), "✓")
            self.assertIn("#15803D", label.styleSheet())
            self.assertTrue(activity.isHidden())
        self.assertEqual(page.status_label.text(), "Application running on emulator")
        self.assertIn("#15803D", page.status_label.styleSheet())
        self.assertFalse(page._execution_active)
        page.deleteLater()

    def test_hub_lists_projects_and_opens_clicked_item(self):
        page = ProjectHubPage()
        project = {
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        }
        selected = []
        page.project_selected.connect(selected.append)
        page.set_projects([project])

        self.assertEqual(page.project_list.count(), 1)
        self.assertEqual(page.project_list.item(0).text(), "sample_app")
        page.project_list.itemClicked.emit(page.project_list.item(0))
        self.assertEqual(selected, [project])

    def test_created_project_is_opened_and_marked_active_in_hub(self):
        project = {
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        }
        with patch("ui.window.get_completed_installation", return_value=None):
            window = MainWindow()
        try:
            with patch(
                "ui.window.project_state.save_project",
                return_value=project,
            ), patch(
                "ui.window.project_state.get_projects",
                return_value=[project],
            ):
                window.project_controller.project_created.emit(
                    project["path"],
                    tuple(project["platforms"]),
                )

            self.assertIs(
                window.pages.currentWidget(),
                window.project_page,
            )
            self.assertEqual(window.project_controller.project, project)
            active_item = window.project_hub_page.project_list.currentItem()
            self.assertIsNotNone(active_item)
            self.assertEqual(
                active_item.data(Qt.ItemDataRole.UserRole),
                project,
            )
            self.assertTrue(active_item.isSelected())
        finally:
            window.close()

    def test_new_project_dialog_collects_type_and_application_id(self):
        captured = {}

        def fake_exec(dialog):
            combo = dialog.findChild(QComboBox, "projectTypeCombo")
            name_input = dialog.findChild(QLineEdit, "projectNameInput")
            identifier_input = dialog.findChild(QLineEdit, "projectIdentifierInput")
            captured["types"] = [combo.itemData(index) for index in range(combo.count())]
            captured["flutter_name"] = name_input.text()
            captured["flutter_identifier_visible"] = identifier_input.isVisibleTo(dialog)

            combo.setCurrentIndex(
                combo.findData(project_manager.ANDROID_PROJECT_TYPE)
            )
            captured["android_name"] = name_input.text()
            captured["android_identifier"] = identifier_input.text()
            captured["android_identifier_visible"] = identifier_input.isVisibleTo(dialog)

            name_input.setText("custom_app")
            captured["derived_identifier"] = identifier_input.text()

            identifier_input.setText("com.acme.custom")
            identifier_input.textEdited.emit("com.acme.custom")
            name_input.setText("renamed_app")
            captured["custom_identifier"] = identifier_input.text()
            return QDialog.DialogCode.Accepted

        with patch("ui.window.get_completed_installation", return_value=None), patch.object(
            QDialog,
            "exec",
            fake_exec,
        ):
            window = MainWindow()
            try:
                selection = window._prompt_new_project()
            finally:
                window.close()

        self.assertEqual(
            captured["types"],
            [
                project_manager.FLUTTER_PROJECT_TYPE,
                project_manager.ANDROID_PROJECT_TYPE,
            ],
        )
        self.assertEqual(captured["flutter_name"], "my_flutter_app")
        self.assertFalse(captured["flutter_identifier_visible"])
        self.assertEqual(captured["android_name"], "my_android_app")
        self.assertTrue(captured["android_identifier_visible"])
        self.assertEqual(captured["android_identifier"], "com.example.my_android_app")
        self.assertEqual(captured["derived_identifier"], "com.example.custom_app")
        self.assertEqual(captured["custom_identifier"], "com.acme.custom")
        self.assertEqual(
            selection,
            ("renamed_app", project_manager.ANDROID_PROJECT_TYPE, "com.acme.custom"),
        )

    def test_installed_startup_shows_hub_instead_of_active_project(self):
        project = {
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        }
        with patch(
            "ui.window.get_completed_installation",
            return_value={"root_path": tempfile.gettempdir(), "paths": {}},
        ), patch("ui.window.project_state.get_projects", return_value=[project]), patch(
            "ui.window.project_state.get_active_project",
            side_effect=AssertionError("The active project should not auto-open."),
        ):
            window = MainWindow()
            try:
                self.assertIs(window.pages.currentWidget(), window.project_hub_page)
                self.assertEqual(window.project_hub_page.project_list.count(), 1)
                self.assertIsNone(window.project_controller.project)
            finally:
                window.close()

    def test_main_window_cannot_be_resized_maximized_or_fullscreened(self):
        with patch("ui.window.get_completed_installation", return_value=None):
            window = MainWindow()
            try:
                window.show()
                self.app.processEvents()

                self.assertEqual(window.minimumSize(), QSize(900, 560))
                self.assertEqual(window.maximumSize(), QSize(900, 560))
                self.assertFalse(
                    window.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint
                )

                window.resize(1100, 700)
                self.assertEqual(window.size(), QSize(900, 560))

                window.showFullScreen()
                self.app.processEvents()
                self.assertFalse(window.isFullScreen())
                self.assertFalse(window.isMaximized())
                self.assertEqual(window.size(), QSize(900, 560))
            finally:
                window.close()

    def test_welcome_install_button_is_centered_and_content_has_insets(self):
        page = WelcomePage()
        try:
            page.resize(900, 560)
            page.show()
            self.app.processEvents()

            margins = page.layout().contentsMargins()
            self.assertEqual(
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
                (32, 24, 32, 22),
            )
            self.assertEqual(page.install_button.size(), QSize(220, 44))
            self.assertAlmostEqual(
                page.install_button.geometry().center().x(),
                page.rect().center().x(),
                delta=1,
            )
        finally:
            page.close()

    def test_directory_step_has_insets_without_sdk_explainer(self):
        page = DirectoryPage()
        try:
            margins = page.layout().contentsMargins()
            self.assertEqual(
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
                (32, 24, 32, 22),
            )
            labels = [label.text() for label in page.findChildren(QLabel)]
            self.assertIn("Where should Flutter live?", labels)
            self.assertNotIn(
                "Choose a location for your Flutter SDK. "
                "We'll keep everything organized in this directory.",
                labels,
            )
        finally:
            page.close()

    def test_system_check_and_installation_steps_have_consistent_insets(self):
        for page_type in (RequirementsPage, InstallationPage):
            with self.subTest(page=page_type.__name__):
                page = page_type()
                try:
                    margins = page.layout().contentsMargins()
                    self.assertEqual(
                        (
                            margins.left(),
                            margins.top(),
                            margins.right(),
                            margins.bottom(),
                        ),
                        (32, 24, 32, 22),
                    )
                finally:
                    page.close()

    def test_settings_lists_available_emulators_and_returns_to_projects(self):
        installation = {
            "root_path": r"D:\FlutterToolkit",
            "paths": {"avd_home": r"D:\FlutterToolkit\android-avd"},
        }
        with patch(
            "ui.window.get_completed_installation",
            return_value=installation,
        ), patch("ui.window.project_state.get_projects", return_value=[]), patch(
            "ui.window.emulator_manager.list_avd_statuses",
            return_value=[
                {"name": "flutter_emulator", "state": "stopped", "running": False},
                {"name": "Pixel_API_35", "state": "running", "running": True},
            ],
        ) as list_statuses:
            window = MainWindow()
            try:
                self.assertEqual(
                    window.project_hub_page.settings_button.text(),
                    "⚙",
                )
                self.assertEqual(
                    window.project_hub_page.settings_button.toolTip(),
                    "Settings",
                )
                self.assertEqual(
                    window.project_hub_page.brand_label.text(),
                    "Flutter Toolkit",
                )
                self.assertFalse(window.project_hub_page.logo_label.pixmap().isNull())
                self.assertFalse(window.windowIcon().isNull())
                window.project_hub_page.settings_button.click()

                self.assertIs(window.pages.currentWidget(), window.settings_page)
                self.assertEqual(window.settings_page.back_button.text(), "‹")
                self.assertEqual(
                    window.settings_page.back_button.toolTip(),
                    "Back to Projects",
                )
                self.assertEqual(
                    window.settings_page.emulator_tab_button.text(),
                    "Emulators",
                )
                self.assertTrue(
                    window.settings_page.emulator_tab_button.isChecked()
                )
                self.assertEqual(window.settings_page.emulator_list.count(), 2)
                self.assertEqual(
                    window.settings_page.emulator_list.item(0).text(),
                    "flutter_emulator",
                )
                self.assertEqual(
                    window.settings_page.emulator_list.item(1).toolTip(),
                    r"D:\FlutterToolkit\android-avd\Pixel_API_35.avd",
                )
                list_statuses.assert_called_once()

                window.settings_page.back_button.click()
                self.assertIs(
                    window.pages.currentWidget(),
                    window.project_hub_page,
                )
            finally:
                window.close()

    def test_settings_emulator_actions_call_emulator_manager(self):
        installation = {
            "root_path": r"D:\FlutterToolkit",
            "paths": {
                "android": r"D:\FlutterToolkit\android-sdk",
                "avd_home": r"D:\FlutterToolkit\android-avd",
                "logs": r"D:\FlutterToolkit\logs",
            },
        }
        statuses = [{"name": "flutter_emulator", "state": "stopped"}]
        with patch(
            "ui.window.get_completed_installation", return_value=installation
        ), patch("ui.window.project_state.get_projects", return_value=[]), patch(
            "ui.window.emulator_manager.list_avd_statuses", return_value=statuses
        ), patch(
            "ui.window.emulator_manager.start_avd", return_value={"pid": 7}
        ) as start_avd, patch(
            "ui.window.emulator_manager.stop_avd", return_value={"stopped": True}
        ) as stop_avd, patch(
            "ui.window.emulator_manager.reset_avd",
            return_value={
                "name": "flutter_emulator",
                "stopped": True,
                "removed": ["snapshots"],
                "freed_bytes": 2 * 1024 * 1024,
            },
        ) as reset_avd, patch(
            "ui.window.android_project.android_build_environment",
            return_value={"ANDROID_AVD_HOME": r"D:\FlutterToolkit\android-avd"},
        ), patch(
            "ui.window.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            window = MainWindow()
            try:
                window.start_emulator("flutter_emulator")
                args, kwargs = start_avd.call_args
                self.assertEqual(args[0], "flutter_emulator")
                self.assertEqual(str(args[1]), r"D:\FlutterToolkit\android-avd")
                self.assertEqual(
                    str(args[2]),
                    r"D:\FlutterToolkit\android-sdk\emulator\emulator.exe",
                )
                self.assertEqual(
                    str(args[3]),
                    r"D:\FlutterToolkit\android-sdk\platform-tools\adb.exe",
                )
                self.assertEqual(
                    kwargs["env"],
                    {"ANDROID_AVD_HOME": r"D:\FlutterToolkit\android-avd"},
                )
                self.assertEqual(
                    str(kwargs["log_path"]), r"D:\FlutterToolkit\logs\emulator.log"
                )
                self.assertIn(
                    "Starting Android emulator 'flutter_emulator'",
                    window.settings_page.status_label.text(),
                )

                window.stop_emulator("flutter_emulator")
                stop_avd.assert_called_once()
                self.assertIn(
                    "Stopped Android emulator 'flutter_emulator'",
                    window.settings_page.status_label.text(),
                )

                window.reset_emulator("flutter_emulator")
                reset_avd.assert_called_once()
                self.assertIn(
                    "2 MB of saved state cleared",
                    window.settings_page.status_label.text(),
                )
            finally:
                window.close()

    def test_settings_reset_requires_confirmation(self):
        with patch("ui.window.get_completed_installation", return_value=None):
            window = MainWindow()
        try:
            with patch(
                "ui.window.QMessageBox.question",
                return_value=QMessageBox.StandardButton.No,
            ), patch("ui.window.emulator_manager.reset_avd") as reset_avd:
                window.reset_emulator("flutter_emulator")
            reset_avd.assert_not_called()
        finally:
            window.close()

    def test_settings_emulator_rows_expose_start_stop_reset_actions(self):
        page = SettingsPage()
        started, stopped, reset = [], [], []
        page.start_emulator_requested.connect(started.append)
        page.stop_emulator_requested.connect(stopped.append)
        page.reset_emulator_requested.connect(reset.append)

        page.set_emulators(
            [
                {"name": "idle_avd", "state": "stopped"},
                {"name": "boot_avd", "state": "booting"},
                {"name": "live_avd", "state": "running"},
            ],
            r"D:\FlutterToolkit\android-avd",
        )

        self.assertEqual(page.emulator_list.count(), 3)
        self.assertEqual(
            page.status_label.text(), "3 emulators available · 2 running"
        )
        self.assertEqual(
            page.emulator_list.item(2).toolTip(),
            r"D:\FlutterToolkit\android-avd\live_avd.avd",
        )

        idle = page.emulator_rows["idle_avd"]
        booting = page.emulator_rows["boot_avd"]
        live = page.emulator_rows["live_avd"]
        self.assertEqual(idle["status"].text(), "Stopped")
        self.assertTrue(idle["start"].isEnabled())
        self.assertFalse(idle["stop"].isEnabled())
        self.assertEqual(booting["status"].text(), "Starting...")
        self.assertFalse(booting["start"].isEnabled())
        self.assertTrue(booting["stop"].isEnabled())
        self.assertEqual(live["status"].text(), "Running")
        self.assertFalse(live["start"].isEnabled())
        self.assertTrue(live["stop"].isEnabled())
        self.assertEqual(live["reset"].accessibleName(), "Reset emulator live_avd")

        idle["start"].click()
        idle["stop"].click()  # disabled, must not emit
        live["stop"].click()
        live["reset"].click()
        self.assertEqual(started, ["idle_avd"])
        self.assertEqual(stopped, ["live_avd"])
        self.assertEqual(reset, ["live_avd"])

    def test_settings_reports_when_no_emulators_exist(self):
        page = SettingsPage()
        page.set_emulators([], r"D:\FlutterToolkit\android-avd")
        self.assertEqual(page.emulator_list.count(), 0)
        self.assertEqual(
            page.status_label.text(), "No emulators found in this location."
        )
        self.assertIn("#DC2626", page.status_label.styleSheet())

    def test_settings_can_select_and_persist_dark_theme(self):
        page = SettingsPage()
        selected_themes = []
        page.theme_changed.connect(selected_themes.append)

        page.appearance_tab_button.click()
        self.assertEqual(page.content_stack.currentIndex(), 1)
        self.assertTrue(page.appearance_tab_button.isChecked())
        visible_labels = [label.text() for label in page.findChildren(QLabel)]
        self.assertNotIn(
            "Choose how Flutter Toolkit looks on this device.",
            visible_labels,
        )
        self.assertNotIn(
            "Select light or dark colors for the application.",
            visible_labels,
        )
        self.assertNotIn(
            "Android Virtual Devices available to Flutter Toolkit.",
            visible_labels,
        )
        self.assertIn("QWidget#settingsContent QLabel", page.styleSheet())
        self.assertIn("QWidget#appearanceContent QLabel", page.styleSheet())

        with patch("ui.pages.settings.save_theme") as save_theme:
            page.theme_selector.setCurrentIndex(
                page.theme_selector.findData(LIGHT_THEME)
            )
            page.theme_selector.setCurrentIndex(
                page.theme_selector.findData(DARK_THEME)
            )

        self.assertEqual(selected_themes[-1], DARK_THEME)
        save_theme.assert_any_call(DARK_THEME)

    def test_theme_change_updates_existing_and_dynamic_widget_styles(self):
        with patch("ui.window.get_completed_installation", return_value=None):
            window = MainWindow()
        try:
            apply_theme(self.app, DARK_THEME, window)
            self.assertIn(
                "background-color: #1F1F23;",
                window.project_hub_page.styleSheet(),
            )
            self.assertIn(
                "selection-background-color: #24364F;",
                window.settings_page.theme_selector.styleSheet(),
            )

            window.settings_page.set_emulators(
                ["test_emulator"],
                r"D:\FlutterToolkit\android-avd",
            )
            visible_labels = [
                label.text()
                for label in window.settings_page.findChildren(QLabel)
            ]
            self.assertFalse(
                any(text.startswith("AVD location:") for text in visible_labels)
            )
            self.assertIn(
                "color: #A1A1AA;",
                window.settings_page.status_label.styleSheet(),
            )

            apply_theme(self.app, LIGHT_THEME, window)
            self.assertIn(
                "background-color: #FFFFFF;",
                window.project_hub_page.styleSheet(),
            )
            self.assertIn(
                "color: #77756F;",
                window.settings_page.status_label.styleSheet(),
            )
            self.assertIn(
                "background-color: #FFFFFF;",
                window.settings_page.theme_selector.styleSheet(),
            )
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
