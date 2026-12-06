import tempfile
import unittest
from pathlib import Path

from installer.project_manager import (
    ANDROID_PROJECT_TYPE,
    FLUTTER_PROJECT_TYPE,
    detect_project_platforms,
    detect_project_type,
    flutter_create_command,
    flutter_run_command,
    is_native_android_project,
    read_android_identifier,
    validate_project_folder,
    validate_project_name,
    validate_project_type,
    vscode_open_command,
)
from ui.project_controller import ProjectController


class TestProjectManager(unittest.TestCase):
    def test_flutter_create_command_receives_configurable_platforms(self):
        program, native_arguments = flutter_create_command(
            r"C:\Flutter SDK\bin\flutter.bat",
            r"D:\Project Space\sample_app",
            "sample_app",
            ("android", "web"),
        )

        self.assertEqual(program, "cmd.exe")
        self.assertIn("--platforms \"android,web\"", native_arguments)
        self.assertIn("--project-name sample_app", native_arguments)
        self.assertIn(r"D:\Project Space\sample_app", native_arguments)

    def test_project_names_follow_flutter_package_naming_rules(self):
        self.assertEqual(validate_project_name("sample_app2"), "sample_app2")
        with self.assertRaisesRegex(ValueError, "lowercase letter"):
            validate_project_name("Sample App")

    def test_detects_platform_directories_without_changing_creation_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_path = Path(tmp)
            (project_path / "android").mkdir()
            (project_path / "web").mkdir()

            self.assertEqual(detect_project_platforms(project_path), ["android", "web"])

    def test_flutter_run_and_vscode_commands_target_the_selected_project(self):
        flutter_program, flutter_arguments = flutter_run_command(
            r"C:\Flutter\bin\flutter.bat",
            "emulator-5554",
        )
        vscode_program, vscode_arguments = vscode_open_command(
            r"C:\VS Code\bin\code.cmd",
            r"D:\Flutter Projects\sample_app",
        )

        self.assertEqual(flutter_program, "cmd.exe")
        self.assertIn("run -d emulator-5554", flutter_arguments)
        self.assertEqual(vscode_program, "cmd.exe")
        self.assertIn("--new-window", vscode_arguments)
        self.assertIn(r"D:\Flutter Projects\sample_app", vscode_arguments)

    def test_project_type_validation_defaults_to_flutter(self):
        self.assertEqual(validate_project_type(None), FLUTTER_PROJECT_TYPE)
        self.assertEqual(validate_project_type(""), FLUTTER_PROJECT_TYPE)
        self.assertEqual(validate_project_type(" Android "), ANDROID_PROJECT_TYPE)
        with self.assertRaisesRegex(ValueError, "Unsupported project type"):
            validate_project_type("kotlin")

    def test_native_android_detection_requires_settings_and_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            self.assertIsNone(detect_project_type(project))
            self.assertFalse(is_native_android_project(project))

            (project / "settings.gradle.kts").write_text(
                'rootProject.name = "sample_android"\n', encoding="utf-8"
            )
            self.assertFalse(is_native_android_project(project))
            self.assertIsNone(detect_project_type(project))

            (project / "gradlew.bat").write_text("@rem wrapper\n", encoding="utf-8")

            self.assertTrue(is_native_android_project(project))
            self.assertEqual(detect_project_type(project), ANDROID_PROJECT_TYPE)
            self.assertEqual(validate_project_folder(project), ANDROID_PROJECT_TYPE)
            self.assertEqual(
                validate_project_folder(project, ANDROID_PROJECT_TYPE),
                ANDROID_PROJECT_TYPE,
            )
            self.assertEqual(detect_project_platforms(project), ["android"])

    def test_pubspec_wins_over_gradle_files_when_detecting_the_project_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "pubspec.yaml").write_text("name: sample_app\n", encoding="utf-8")
            (project / "settings.gradle.kts").write_text(
                'rootProject.name = "sample_app"\n', encoding="utf-8"
            )
            (project / "gradlew.bat").write_text("@rem wrapper\n", encoding="utf-8")

            self.assertEqual(detect_project_type(project), FLUTTER_PROJECT_TYPE)

    def test_folder_validation_reports_the_requested_project_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Not a native Android project"):
                validate_project_folder(tmp, ANDROID_PROJECT_TYPE)
            with self.assertRaisesRegex(ValueError, "Not a Flutter project"):
                validate_project_folder(tmp, FLUTTER_PROJECT_TYPE)
            with self.assertRaisesRegex(ValueError, "Not a Flutter or native Android project"):
                validate_project_folder(tmp)

    def test_reads_the_android_application_id_from_the_app_build_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            app = project / "app"
            app.mkdir()
            (app / "build.gradle.kts").write_text(
                "android {\n"
                '    namespace = "com.example.sample_app"\n'
                "    defaultConfig {\n"
                '        applicationId = "com.example.sample_app"\n'
                "    }\n"
                "}\n",
                encoding="utf-8",
            )

            self.assertEqual(read_android_identifier(project), "com.example.sample_app")
            self.assertIsNone(read_android_identifier(Path(tmp) / "missing_project"))

    def test_running_emulator_parser_ignores_physical_devices(self):
        devices = ProjectController._parse_emulator_devices(
            "List of devices attached\n"
            "emulator-5554 device product:sdk_phone\n"
            "R58N1234 device product:physical_phone\n"
            "emulator-5556 offline\n"
        )

        self.assertEqual(
            devices,
            [("emulator-5554", "device"), ("emulator-5556", "offline")],
        )


if __name__ == "__main__":
    unittest.main()
