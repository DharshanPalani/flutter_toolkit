import tempfile
import unittest
from pathlib import Path

from installer.project_manager import (
    detect_project_platforms,
    flutter_create_command,
    flutter_run_command,
    validate_project_name,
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
