import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from installer.logger import close_logging
from installer.stages import verification
from ui.pages.welcome import WelcomePage
from ui.window import MainWindow


class TestStage9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def tearDown(self):
        close_logging()

    def test_welcome_page_hides_install_button_when_complete(self):
        page = WelcomePage()

        page.set_installation_complete(True)
        self.assertTrue(page.install_button.isHidden())
        self.assertFalse(page.ready_label.isHidden())

        page.set_installation_complete(False)
        self.assertFalse(page.install_button.isHidden())
        self.assertTrue(page.ready_label.isHidden())

    def _create_fake_layout(self, root: Path, with_emulator: bool = True):
        flutter_bin = root / "flutter" / "bin"
        flutter_bin.mkdir(parents=True, exist_ok=True)
        (flutter_bin / "flutter.bat").write_text("@echo off\r\n", encoding="utf-8")
        (flutter_bin / "dart.bat").write_text("@echo off\r\n", encoding="utf-8")

        (root / "cache" / "gradle").mkdir(parents=True, exist_ok=True)
        (root / "cache" / "pub").mkdir(parents=True, exist_ok=True)
        (root / "android-config").mkdir(parents=True, exist_ok=True)
        avd_home = root / "android-avd"
        avd_home.mkdir(parents=True, exist_ok=True)

        android_dir = root / "android-sdk"
        (android_dir / "cmdline-tools" / "latest" / "bin").mkdir(parents=True, exist_ok=True)
        (android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat").write_text("@echo off\r\n", encoding="utf-8")
        (android_dir / "cmdline-tools" / "latest" / "bin" / "avdmanager.bat").write_text("@echo off\r\n", encoding="utf-8")
        (android_dir / "platforms" / "android-36").mkdir(parents=True, exist_ok=True)
        (android_dir / "build-tools" / "36.1.0").mkdir(parents=True, exist_ok=True)
        (android_dir / "ndk" / "28.2.13676358").mkdir(parents=True, exist_ok=True)
        (android_dir / "ndk" / "28.2.13676358" / "source.properties").write_text(
            "Pkg.Desc = Android NDK\nPkg.Revision = 28.2.13676358\n",
            encoding="utf-8",
        )
        (android_dir / "platform-tools").mkdir(parents=True, exist_ok=True)
        (android_dir / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")
        (android_dir / "licenses").mkdir(parents=True, exist_ok=True)
        (android_dir / "licenses" / "android-sdk-license").write_text("accepted", encoding="utf-8")

        if with_emulator:
            (android_dir / "emulator").mkdir(parents=True, exist_ok=True)
            (android_dir / "emulator" / "emulator.exe").write_text("", encoding="utf-8")
            avd_dir = avd_home / "flutter_emulator.avd"
            avd_dir.mkdir(parents=True, exist_ok=True)
            (avd_home / "flutter_emulator.ini").write_text(f"path={avd_dir}\n", encoding="utf-8")

    def test_verification_passes_without_android_studio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_fake_layout(root, with_emulator=True)
            fake_code = root / "code.cmd"
            fake_code.write_text("@echo off\r\n", encoding="utf-8")

            doctor_stdout = (
                "Doctor summary (to see all details, run flutter doctor -v):\n"
                "[√] Flutter (Channel stable, 3.50.1)\n"
                "[√] Windows Version (Installed version of Windows is version 10 or higher)\n"
                "[√] Android toolchain - develop for Android devices (Android SDK version 36.1.0)\n"
                "[!] Android Studio (not installed)\n"
                "[√] VS Code (version 1.148.0)\n"
            )

            def fake_run_cmd(args, env, timeout=180):
                exe = Path(args[0]).name.lower()
                if exe == "flutter.bat":
                    return subprocess.CompletedProcess(args, 0, stdout=doctor_stdout)
                if exe == "dart.bat":
                    return subprocess.CompletedProcess(args, 0, stdout="Dart SDK version: 3.14.0")
                if exe == "adb.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="Android Debug Bridge version 1.0.41")
                if exe == "emulator.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="flutter_emulator\n")
                raise AssertionError(f"Unexpected cmd: {args}")

            with patch("installer.stages.verification._run_cmd", side_effect=fake_run_cmd), \
                 patch("installer.stages.vscode.find_vscode_cli", return_value=fake_code), \
                 patch("installer.stages.vscode.list_installed_extensions", return_value={"dart-code.flutter", "dart-code.dart-code"}), \
                 patch("installer.stages.verification.emulator.list_avds_via_avdmanager", return_value={"avds": [{"name": "flutter_emulator"}], "unloaded": []}), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"):
                res = verification.run({"root_path": str(root), "ndk_version": "28.2.13676358"})
                self.assertTrue(res["success"], res["message"])
                items = {i["name"]: i for i in res["data"]["verification_results"]}
                self.assertEqual(len(items), 16)
                self.assertTrue(all(i["passed"] for i in items.values()))

    def test_verification_allows_optional_skipped_emulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_fake_layout(root, with_emulator=False)
            fake_code = root / "code.cmd"
            fake_code.write_text("@echo off\r\n", encoding="utf-8")

            doctor_stdout = (
                "[✓] Flutter (Channel stable, 3.50.1)\n"
                "[✓] Android toolchain - develop for Android devices\n"
            )

            def fake_run_cmd(args, env, timeout=180):
                exe = Path(args[0]).name.lower()
                if exe == "flutter.bat":
                    return subprocess.CompletedProcess(args, 0, stdout=doctor_stdout)
                if exe == "dart.bat":
                    return subprocess.CompletedProcess(args, 0, stdout="Dart SDK version: 3.14.0")
                if exe == "adb.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="Android Debug Bridge version 1.0.41")
                raise AssertionError(f"Unexpected cmd: {args}")

            with patch("installer.stages.verification._run_cmd", side_effect=fake_run_cmd), \
                 patch("installer.stages.vscode.find_vscode_cli", return_value=fake_code), \
                 patch("installer.stages.vscode.list_installed_extensions", return_value={"dart-code.flutter", "dart-code.dart-code"}), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"):
                res = verification.run({"root_path": str(root), "emulator_skipped": True})
                self.assertTrue(res["success"], res["message"])
                emu = next(i for i in res["data"]["verification_results"] if i["name"] == "Android Emulator")
                self.assertTrue(emu["optional"])
                self.assertTrue(emu["passed"])

    def test_verification_fails_when_licenses_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_fake_layout(root, with_emulator=True)
            fake_code = root / "code.cmd"
            fake_code.write_text("@echo off\r\n", encoding="utf-8")

            doctor_stdout = (
                "[√] Flutter (Channel stable, 3.50.1)\n"
                "[!] Android toolchain - Android license status unknown.\n"
            )

            def fake_run_cmd(args, env, timeout=180):
                exe = Path(args[0]).name.lower()
                if exe == "flutter.bat":
                    return subprocess.CompletedProcess(args, 0, stdout=doctor_stdout)
                if exe == "dart.bat":
                    return subprocess.CompletedProcess(args, 0, stdout="Dart SDK version: 3.14.0")
                if exe == "adb.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="Android Debug Bridge version 1.0.41")
                if exe == "emulator.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="flutter_emulator\n")
                raise AssertionError(f"Unexpected cmd: {args}")

            with patch("installer.stages.verification._run_cmd", side_effect=fake_run_cmd), \
                 patch("installer.stages.vscode.find_vscode_cli", return_value=fake_code), \
                 patch("installer.stages.vscode.list_installed_extensions", return_value={"dart-code.flutter", "dart-code.dart-code"}), \
                 patch("installer.stages.verification.emulator.list_avds_via_avdmanager", return_value={"avds": [{"name": "flutter_emulator"}], "unloaded": []}), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"):
                res = verification.run({"root_path": str(root)})
                self.assertFalse(res["success"])
                self.assertIn("Android Licenses", res["message"])

    def test_verification_skips_test_project_build_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_fake_layout(root, with_emulator=True)

            doctor_stdout = (
                "[√] Flutter (Channel stable, 3.50.1)\n"
                "[√] Android toolchain - develop for Android devices\n"
            )
            invoked = []

            def fake_run_cmd(args, env, timeout=180):
                invoked.append(args)
                exe = Path(args[0]).name.lower()
                if exe == "flutter.bat":
                    return subprocess.CompletedProcess(args, 0, stdout=doctor_stdout)
                if exe == "dart.bat":
                    return subprocess.CompletedProcess(args, 0, stdout="Dart SDK version: 3.14.0")
                if exe == "adb.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="Android Debug Bridge version 1.0.41")
                if exe == "emulator.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="flutter_emulator\n")
                raise AssertionError(f"Unexpected cmd: {args}")

            with patch("installer.stages.verification._run_cmd", side_effect=fake_run_cmd), \
                 patch("installer.stages.vscode.find_vscode_cli", return_value=None), \
                 patch("installer.stages.verification.emulator.list_avds_via_avdmanager", return_value={"avds": [{"name": "flutter_emulator"}], "unloaded": []}), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"):
                res = verification.run({
                    "root_path": str(root),
                    "ndk_version": "28.2.13676358",
                    "run_test_build": True,
                })
                self.assertTrue(res["success"], res["message"])
                items = {i["name"]: i for i in res["data"]["verification_results"]}
                self.assertNotIn("Flutter Test Build", items)
                self.assertFalse(any(
                    len(cmd) > 2 and Path(cmd[0]).name.lower() == "flutter.bat" and cmd[1] in {"create", "build"}
                    for cmd in invoked
                ))

    def test_verification_treats_vscode_as_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._create_fake_layout(root, with_emulator=True)

            doctor_stdout = (
                "[√] Flutter (Channel stable, 3.50.1)\n"
                "[√] Android toolchain - develop for Android devices\n"
            )

            def fake_run_cmd(args, env, timeout=180):
                exe = Path(args[0]).name.lower()
                if exe == "flutter.bat":
                    return subprocess.CompletedProcess(args, 0, stdout=doctor_stdout)
                if exe == "dart.bat":
                    return subprocess.CompletedProcess(args, 0, stdout="Dart SDK version: 3.14.0")
                if exe == "adb.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="Android Debug Bridge version 1.0.41")
                if exe == "emulator.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="flutter_emulator\n")
                raise AssertionError(f"Unexpected cmd: {args}")

            with patch("installer.stages.verification._run_cmd", side_effect=fake_run_cmd), \
                 patch("installer.stages.vscode.find_vscode_cli", return_value=None), \
                 patch("installer.stages.verification.emulator.list_avds_via_avdmanager", return_value={"avds": [{"name": "flutter_emulator"}], "unloaded": []}), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"):
                res = verification.run({"root_path": str(root), "ndk_version": "28.2.13676358"})
                self.assertTrue(res["success"], res["message"])
                vscode_item = next(
                    i for i in res["data"]["verification_results"]
                    if i["name"] == "VS Code & Extensions"
                )
                self.assertTrue(vscode_item["optional"])
                self.assertFalse(vscode_item["passed"])

    def test_installation_page_renders_verification_results(self):
        window = MainWindow()
        window.show_installation()
        window.show()
        sample_results = [
            {"name": "Flutter SDK", "passed": True, "optional": False, "message": "OK"},
            {"name": "Android Emulator", "passed": True, "optional": True, "message": "Skipped"},
            {"name": "Android Licenses", "passed": False, "optional": False, "message": "Missing"},
        ]
        window.installation_page.show_verification_results(sample_results)
        self.assertTrue(window.installation_page.results_container.isVisible())
        self.assertEqual(window.installation_page.results_layout.count(), 3)

        window.installation_page.clear_verification_results()
        self.assertFalse(window.installation_page.results_container.isVisible())
        self.assertEqual(window.installation_page.results_layout.count(), 0)
        window.close()


if __name__ == "__main__":
    unittest.main()
