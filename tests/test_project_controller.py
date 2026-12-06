import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from ui.project_controller import ProjectController


class TestProjectController(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_create_project_runs_flutter_and_reports_created_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = root / "parent folder"
            parent.mkdir()
            flutter_bin = root / "flutter" / "bin"
            flutter_bin.mkdir(parents=True)
            flutter_bat = flutter_bin / "flutter.bat"
            flutter_bat.write_text(
                '@echo off\r\n'
                'if not "%~1"=="create" exit /b 2\r\n'
                'mkdir "%~6" >nul 2>nul\r\n'
                'echo name: sample_app>"%~6\\pubspec.yaml"\r\n',
                encoding="utf-8",
            )

            controller = ProjectController()
            controller.set_installation({
                "root_path": str(root),
                "paths": {
                    "flutter": str(root / "flutter"),
                    "android": str(root / "android-sdk"),
                    "avd_home": str(root / "android-avd"),
                },
            })
            loop = QEventLoop()
            created = []
            failures = []

            controller.project_created.connect(
                lambda path, platforms: (created.append((path, platforms)), loop.quit())
            )
            controller.status_changed.connect(
                lambda message, success: (
                    failures.append(message) if not success else None,
                    loop.quit() if not success else None,
                )
            )
            QTimer.singleShot(15000, loop.quit)

            with patch.dict(os.environ, {"JAVA_HOME": str(root / "java")}, clear=False):
                controller.create_project(parent, "sample_app", ("android",))
                loop.exec()

            controller.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

            self.assertFalse(failures, failures)
            self.assertEqual(len(created), 1)
            self.assertEqual(created[0][1], ("android",))
            self.assertTrue((parent / "sample_app" / "pubspec.yaml").is_file())

    def test_create_android_project_renders_the_bundled_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = root / "parent folder"
            parent.mkdir()

            controller = ProjectController()
            controller.set_installation({
                "root_path": str(root),
                "paths": {"android": str(root / "android-sdk")},
            })
            created = []
            failures = []
            output = []
            controller.project_created.connect(
                lambda path, platforms: created.append((path, platforms))
            )
            controller.status_changed.connect(
                lambda message, success: failures.append(message) if not success else None
            )
            controller.output_received.connect(output.append)

            controller.create_project(
                parent,
                "sample_android",
                project_type="android",
                android_identifier="com.example.sample_android",
            )

            controller.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

            target = parent / "sample_android"
            self.assertFalse(failures, failures)
            self.assertEqual(len(created), 1)
            self.assertEqual(Path(created[0][0]), target)
            self.assertEqual(created[0][1], ("android",))
            self.assertTrue((target / "gradlew.bat").is_file())
            self.assertTrue((target / "gradle" / "wrapper" / "gradle-wrapper.jar").is_file())
            settings = (target / "settings.gradle.kts").read_text(encoding="utf-8")
            self.assertIn('rootProject.name = "sample_android"', settings)
            self.assertTrue(
                (
                    target
                    / "app"
                    / "src"
                    / "main"
                    / "java"
                    / "com"
                    / "example"
                    / "sample_android"
                    / "MainActivity.java"
                ).is_file()
            )
            self.assertIn("Rendered", "".join(output))

    def test_android_projects_resolve_the_launch_component_and_require_a_running_app_to_reload(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = root / "parent"
            parent.mkdir()

            controller = ProjectController()
            controller.set_installation({
                "root_path": str(root),
                "paths": {"android": str(root / "android-sdk")},
            })
            controller.create_project(parent, "sample_android", project_type="android")
            target = parent / "sample_android"
            controller.set_project({
                "name": "sample_android",
                "path": str(target),
                "type": "android",
                "platforms": ["android"],
            })

            self.assertEqual(controller._project_path(), target)
            self.assertEqual(
                controller._android_application_id(),
                "com.example.sample_android",
            )
            self.assertEqual(
                controller._android_launch_component(),
                "com.example.sample_android/.MainActivity",
            )

            messages = []
            controller.status_changed.connect(
                lambda message, success: messages.append((message, success))
            )
            controller.reload_project()
            controller.restart_project()

            controller.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

            self.assertEqual(
                messages,
                [
                    ("Run the project before reloading it.", False),
                    ("Hot restart is only available for Flutter projects.", False),
                ],
            )

    def test_android_reload_force_stops_the_app_and_rebuilds_the_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = root / "parent"
            parent.mkdir()

            controller = ProjectController()
            controller.set_installation({
                "root_path": str(root),
                "paths": {"android": str(root / "android-sdk")},
            })
            controller.create_project(parent, "sample_android", project_type="android")
            target = parent / "sample_android"
            controller.set_project({
                "name": "sample_android",
                "path": str(target),
                "type": "android",
                "platforms": ["android"],
                "android_identifier": "com.example.sample_android",
            })

            statuses = []
            states = []
            adb_calls = []
            builds = []
            controller.run_status_changed.connect(
                lambda phase, message: statuses.append((phase, message))
            )
            controller.run_state_changed.connect(
                lambda running, can_reload: states.append((running, can_reload))
            )
            controller._run_requested = True
            controller._android_serial = "emulator-5554"
            controller._run_adb_command = lambda arguments, callback: (
                adb_calls.append(list(arguments)),
                callback("", 0, ""),
            )
            controller._start_android_build = builds.append

            controller.reload_project()

            controller.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

            self.assertEqual(
                adb_calls,
                [
                    [
                        "-s",
                        "emulator-5554",
                        "shell",
                        "am",
                        "force-stop",
                        "com.example.sample_android",
                    ]
                ],
            )
            self.assertEqual(builds, ["emulator-5554"])
            self.assertTrue(controller._android_reload_requested)
            self.assertEqual(states, [(True, False)])
            self.assertEqual(statuses, [("reloading", "Reloading the Android app...")])

    def test_android_launch_after_reload_reports_the_reload_and_reenables_it(self):
        controller = ProjectController()
        states = []
        statuses = []
        controller.run_state_changed.connect(
            lambda running, can_reload: states.append((running, can_reload))
        )
        controller.run_status_changed.connect(
            lambda phase, message: statuses.append((phase, message))
        )
        controller._run_requested = True
        controller._android_reload_requested = True

        controller._handle_android_launch(
            "Starting: Intent { cmp=com.example.sample_android/.MainActivity }",
            0,
            "",
        )

        controller.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

        self.assertEqual(states, [(True, True)])
        self.assertEqual(statuses, [("running", "Application reloaded on emulator")])
        self.assertFalse(controller._android_reload_requested)

    def test_flutter_output_reports_execution_stages_and_summarizes_failures(self):
        controller = ProjectController()
        statuses = []
        output = []
        controller.run_status_changed.connect(
            lambda phase, message: statuses.append((phase, message))
        )
        controller.output_received.connect(output.append)

        for line in (
            "Launching lib/main.dart on emulator-5554 in debug mode...",
            "Resolving dependencies...",
            "Running Gradle task 'assembleDebug'...",
            "Built build/app/outputs/flutter-apk/app-debug.apk",
            "Installing build/app/outputs/flutter-apk/app-debug.apk...",
            "Syncing files to device emulator-5554...",
            "Flutter run key commands.",
            "Performing hot restart...",
            "Restarted application in 500ms.",
        ):
            controller._update_run_status_from_flutter_line(line)

        self.assertEqual(
            [phase for phase, _ in statuses],
            [
                "checking_flutter",
                "resolving_dependencies",
                "building",
                "installing",
                "installing",
                "launching",
                "running",
                "restarting",
                "running",
            ],
        )

        controller._set_run_status("building", "Building Flutter project...")
        controller._fail_run("Gradle task failed with exit code 1.")
        self.assertEqual(statuses[-1], ("failed", "Build failed"))
        self.assertIn(
            "[Run] Gradle task failed with exit code 1.",
            "".join(output),
        )
        controller.deleteLater()

    def test_reload_restart_and_stop_keys_reach_flutter_run_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flutter_bin = root / "flutter" / "bin"
            flutter_bin.mkdir(parents=True)
            project_path = root / "project folder"
            project_path.mkdir()
            (project_path / "pubspec.yaml").write_text("name: sample_app\n", encoding="utf-8")
            keys_file = root / "flutter_keys.txt"
            flutter_bat = flutter_bin / "flutter.bat"
            flutter_bat.write_text(
                '@echo off\r\n'
                f'echo %* > "{keys_file}"\r\n'
                'set /p first=\r\n'
                f'echo first=%first%>>"{keys_file}"\r\n'
                'set /p second=\r\n'
                f'echo second=%second%>>"{keys_file}"\r\n'
                'set /p third=\r\n'
                f'echo third=%third%>>"{keys_file}"\r\n',
                encoding="utf-8",
            )

            controller = ProjectController()
            controller.set_installation({
                "root_path": str(root),
                "paths": {
                    "flutter": str(root / "flutter"),
                    "android": str(root / "android-sdk"),
                },
            })
            controller.set_project({
                "name": "sample_app",
                "path": str(project_path),
                "platforms": ["android"],
            })
            loop = QEventLoop()
            stop_timer = QTimer()
            stop_timer.setInterval(50)
            restart_sent = [False]
            stop_sent = [False]

            def on_run_state(running, can_reload):
                if running and can_reload:
                    controller.reload_project()
                elif not running:
                    loop.quit()

            def send_restart_and_stop():
                if not keys_file.is_file():
                    return
                keys = keys_file.read_text(encoding="utf-8")
                if "first=r" in keys and not restart_sent[0]:
                    restart_sent[0] = True
                    controller.restart_project()
                elif "second=R" in keys and not stop_sent[0]:
                    stop_sent[0] = True
                    controller.stop_project()

            controller.run_state_changed.connect(on_run_state)
            stop_timer.timeout.connect(send_restart_and_stop)
            QTimer.singleShot(15000, loop.quit)

            with patch.dict(os.environ, {"JAVA_HOME": str(root / "java")}, clear=False):
                controller._start_flutter("emulator-5554")
                stop_timer.start()
                loop.exec()

            stop_timer.stop()
            controller.shutdown()
            controller.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

            self.assertTrue(stop_sent[0], "Flutter did not receive the hot restart command.")
            self.assertTrue(restart_sent[0], "Hot restart was not requested after hot reload.")
            keys = keys_file.read_text(encoding="utf-8")
            self.assertIn("first=r", keys)
            self.assertIn("second=R", keys)
            self.assertIn("third=q", keys)


if __name__ == "__main__":
    unittest.main()
