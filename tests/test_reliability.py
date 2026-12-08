import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from installer import android_cli, env_manager, gradle_config, java_manager, ndk_manager
from installer.logger import CommandResult, close_logging
from installer.stages import android_sdk, emulator, system_check, verification
from ui.window import MainWindow


class TestReliability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def tearDown(self):
        close_logging()

    # 1. Centralized paths & Environment manager
    def test_resolve_install_paths_supports_arbitrary_drive_and_name(self):
        paths = env_manager.resolve_install_paths(r"E:\CustomRoot\FlutterDev")
        self.assertEqual(paths["android"], Path(r"E:\CustomRoot\FlutterDev\android-sdk"))
        self.assertEqual(paths["gradle_home"], Path(r"E:\CustomRoot\FlutterDev\cache\gradle"))
        self.assertEqual(paths["pub_cache"], Path(r"E:\CustomRoot\FlutterDev\cache\pub"))
        self.assertEqual(paths["avd_home"], Path(r"E:\CustomRoot\FlutterDev\android-avd"))
        self.assertEqual(paths["android_user_home"], Path(r"E:\CustomRoot\FlutterDev\android-config"))
        self.assertEqual(paths["flutter"], Path(r"E:\CustomRoot\FlutterDev\flutter"))
        self.assertEqual(paths["cache"], Path(r"E:\CustomRoot\FlutterDev\cache"))
        self.assertEqual(paths["temp"], Path(r"E:\CustomRoot\FlutterDev\temp"))

    def test_expand_windows_vars_handles_nested_and_case_insensitive(self):
        with patch.dict(os.environ, {"ROOT_DEV": r"E:\FlutterDev", "SUB_DIR": r"%ROOT_DEV%\android-sdk"}, clear=False):
            expanded = env_manager.expand_windows_vars(r"%sub_dir%\platform-tools")
            self.assertEqual(expanded, r"E:\FlutterDev\android-sdk\platform-tools")

    def test_set_user_env_updates_process_and_verifies_without_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, {"PATH": r"C:\Windows\System32"}, clear=False):
                verified = env_manager.set_user_env(
                    env_vars={
                        "ANDROID_HOME": str(root / "android-sdk"),
                        "PUB_CACHE": str(root / ".pub-cache"),
                    },
                    path_additions=[str(root / "flutter" / "bin"), str(root / "flutter" / "bin")],
                    persist=False,
                )
                self.assertEqual(verified["ANDROID_HOME"], str(root / "android-sdk"))
                self.assertEqual(os.environ["PUB_CACHE"], str(root / ".pub-cache"))
                path_parts = os.environ["PATH"].split(";")
                self.assertEqual(path_parts.count(str(root / "flutter" / "bin")), 1)

    def test_configure_managed_env_creates_all_selected_paths_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Flutter Development"
            paths = env_manager.resolve_install_paths(root)
            with patch.dict(os.environ, {}, clear=False):
                verified = env_manager.configure_managed_env(paths, persist=False)

            expected = env_manager.build_managed_env_vars(paths)
            self.assertEqual(verified, expected)
            self.assertTrue(paths["android"].is_dir())
            self.assertTrue(paths["avd_home"].is_dir())
            self.assertTrue(paths["android_user_home"].is_dir())
            self.assertTrue(paths["gradle_home"].is_dir())
            self.assertTrue(paths["pub_cache"].is_dir())

    # 2. Java detection & compatibility
    def test_java_version_parsing_and_agp_gradle_compatibility(self):
        self.assertEqual(java_manager.parse_java_version('openjdk version "1.8.0_401"'), ("1.8.0_401", 8))
        self.assertEqual(java_manager.parse_java_version('openjdk version "17.0.12"'), ("17.0.12", 17))
        self.assertEqual(java_manager.parse_java_version('java version "21.0.5"'), ("21.0.5", 21))

        jre = java_manager.JavaInstallation(path=r"C:\Java\jre17", version="17.0.12", major_version=17, is_jdk=False, source="test")
        ok_jre, msg_jre = java_manager.check_java_compatibility(jre, gradle_version="8.7", agp_version="8.5.0")
        self.assertFalse(ok_jre)
        self.assertIn("JRE", msg_jre)

        jdk8 = java_manager.JavaInstallation(path=r"C:\Java\jdk8", version="1.8.0_401", major_version=8, is_jdk=True, source="test")
        ok_8, _ = java_manager.check_java_compatibility(jdk8, gradle_version="8.7", agp_version="8.5.0")
        self.assertFalse(ok_8)

        jdk25 = java_manager.JavaInstallation(path=r"C:\Java\jdk25", version="25.0.0", major_version=25, is_jdk=True, source="test")
        ok_25, _ = java_manager.check_java_compatibility(jdk25, gradle_version="8.5", agp_version="8.5.0")
        self.assertFalse(ok_25)

        jdk17 = java_manager.JavaInstallation(path=r"C:\Java\jdk17", version="17.0.12", major_version=17, is_jdk=True, source="test")
        ok_17, _ = java_manager.check_java_compatibility(jdk17, gradle_version="8.7", agp_version="8.5.0")
        self.assertTrue(ok_17)

    def test_inspect_project_java_requirements_ignores_template_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp:
            flutter_dir = Path(tmp) / "flutter"
            tmpl = flutter_dir / "packages" / "flutter_tools" / "templates" / "app" / "android.tmpl"
            (tmpl / "gradle" / "wrapper").mkdir(parents=True, exist_ok=True)
            (tmpl / "gradle" / "wrapper" / "gradle-wrapper.properties").write_text(
                "distributionUrl=https\\://services.gradle.org/distributions/gradle-8.10.2-all.zip\n",
                encoding="utf-8",
            )
            (tmpl / "settings.gradle.kts.tmpl").write_text(
                'id("com.android.application") version "{{agpVersion}}" apply false\n',
                encoding="utf-8",
            )
            reqs = java_manager.inspect_project_java_requirements(flutter_dir=flutter_dir)
            self.assertEqual(reqs["gradle_version"], "8.10.2")
            self.assertEqual(reqs["agp_version"], "")

    def test_select_compatible_java_preserves_valid_java_home_and_replaces_invalid(self):
        jdk17 = java_manager.JavaInstallation(path=r"C:\Java\jdk-17", version="17.0.12", major_version=17, is_jdk=True, source="JAVA_HOME")
        jdk21 = java_manager.JavaInstallation(path=r"C:\Java\jdk-21", version="21.0.5", major_version=21, is_jdk=True, source="dir:Java")

        with patch.dict(os.environ, {"JAVA_HOME": r"C:\Java\jdk-17"}, clear=False), \
             patch("installer.java_manager.detect_java_installations", return_value=[jdk17, jdk21]):
            sel = java_manager.select_compatible_java(gradle_version="8.10.2", agp_version="8.6.0")
            self.assertTrue(sel["compatible"])
            self.assertEqual(sel["selected"].path, r"C:\Java\jdk-17")
            self.assertFalse(sel["should_configure_java_home"])

        jdk8 = java_manager.JavaInstallation(path=r"C:\Java\jdk-8", version="1.8.0_401", major_version=8, is_jdk=True, source="JAVA_HOME")
        with patch.dict(os.environ, {"JAVA_HOME": r"C:\Java\jdk-8"}, clear=False), \
             patch("installer.java_manager.detect_java_installations", return_value=[jdk8, jdk21]):
            sel = java_manager.select_compatible_java(gradle_version="8.10.2", agp_version="8.6.0")
            self.assertTrue(sel["compatible"])
            self.assertEqual(sel["selected"].path, r"C:\Java\jdk-21")
            self.assertTrue(sel["should_configure_java_home"])

    # 3. RAM-aware Gradle configuration
    def test_gradle_config_ram_aware_and_preserves_unrelated_properties(self):
        self.assertIn("-Xmx2G ", gradle_config.compute_gradle_jvmargs(8.0))
        self.assertIn("-Xmx4G ", gradle_config.compute_gradle_jvmargs(16.0))

        with tempfile.TemporaryDirectory() as tmp:
            props = Path(tmp) / "gradle.properties"
            props.write_text(
                "android.useAndroidX=true\n"
                "org.gradle.jvmargs=-Xmx8G -XX:MaxMetaspaceSize=4G\n"
                "org.gradle.daemon=true\n",
                encoding="utf-8",
            )
            res = gradle_config.configure_gradle_properties(props, total_ram_gib=8.0)
            self.assertEqual(res["action"], "updated")
            content = props.read_text(encoding="utf-8")
            self.assertIn("android.useAndroidX=true", content)
            self.assertIn("org.gradle.daemon=true", content)
            self.assertIn("org.gradle.jvmargs=-Xmx2G -XX:MaxMetaspaceSize=1G", content)

            # Safe existing config should be preserved without modification
            props.write_text("org.gradle.jvmargs=-Xmx1536m\nandroid.enableJetifier=false\n", encoding="utf-8")
            res2 = gradle_config.configure_gradle_properties(props, total_ram_gib=8.0)
            self.assertEqual(res2["action"], "preserved")
            self.assertIn("org.gradle.jvmargs=-Xmx1536m", props.read_text(encoding="utf-8"))

    # 4. Android CLI detection (forwarding sdkmanager.bat vs android.exe vs legacy sdkmanager.bat)
    def test_android_cli_detects_forwarding_sdkmanager_and_uses_android_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdk_dir = Path(tmp) / "android-sdk"
            bin_dir = sdk_dir / "cmdline-tools" / "latest" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            (sdk_dir / "cmdline-tools" / "latest" / "source.properties").write_text("Pkg.Revision=20.0\n", encoding="utf-8")
            (bin_dir / "android.exe").write_text("", encoding="utf-8")
            (bin_dir / "sdkmanager.bat").write_text('@echo off\r\necho Forwarding to android.exe\r\n"%~dp0android.exe" sdk %*\r\n', encoding="utf-8")

            probe_res = CommandResult(["android.exe", "sdk", "--help"], 0, "Commands: list, install, licenses", "", 0.1)
            with patch("installer.android_cli.run_logged_command", return_value=probe_res):
                info = android_cli.detect_android_cli(sdk_dir)
                self.assertEqual(info.mode, "android_cli")
                self.assertEqual(info.executable, bin_dir / "android.exe")
                self.assertTrue(info.sdkmanager_is_forwarding)
                self.assertTrue(info.supports_licenses_subcommand)
                self.assertEqual(info.version, "20.0")

            # Verify package syntax translation and command construction for newer Android CLI
            self.assertEqual(android_cli.translate_package_id("ndk;28.2.13676358", "android_cli"), "ndk/28.2.13676358")
            self.assertEqual(android_cli.translate_package_id("ndk/28.2.13676358", "sdkmanager"), "ndk;28.2.13676358")

            captured_cmds = []

            def fake_stream(exe, cmd, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50, label=""):
                captured_cmds.append(cmd)
                return CommandResult(cmd, 0, "│ ndk/28.2.13676358 │ 28.2.13676358 │ NDK │", "", 0.1)

            with patch("installer.android_cli.run_cli_streaming", side_effect=fake_stream):
                pkgs = android_cli.list_packages(info, sdk_dir, env={}, pattern="ndk*", include_all=True)
                self.assertIn("ndk/28.2.13676358", pkgs)
                android_cli.install_packages(info, sdk_dir, ["ndk;28.2.13676358"], env={})
                self.assertEqual(
                    captured_cmds[0],
                    [str(bin_dir / "android.exe"), f"--sdk={sdk_dir}", "sdk", "list", "--all", "ndk*"],
                )
                self.assertEqual(
                    captured_cmds[1],
                    [str(bin_dir / "android.exe"), f"--sdk={sdk_dir}", "sdk", "install", "ndk/28.2.13676358"],
                )

    def test_android_cli_detects_legacy_sdkmanager_when_android_exe_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdk_dir = Path(tmp) / "android-sdk"
            bin_dir = sdk_dir / "cmdline-tools" / "latest" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            (sdk_dir / "cmdline-tools" / "latest" / "source.properties").write_text("Pkg.Revision=12.0\n", encoding="utf-8")
            (bin_dir / "sdkmanager.bat").write_text("@echo off\r\njava -jar sdkmanager.jar %*\r\n", encoding="utf-8")

            info = android_cli.detect_android_cli(sdk_dir)
            self.assertEqual(info.mode, "sdkmanager")
            self.assertEqual(info.executable, bin_dir / "sdkmanager.bat")
            self.assertFalse(info.sdkmanager_is_forwarding)

    def test_android_cli_23_without_licenses_subcommand_and_forwarding_sdkmanager(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdk_dir = Path(tmp) / "android-sdk"
            bin_dir = sdk_dir / "cmdline-tools" / "latest" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            (sdk_dir / "cmdline-tools" / "latest" / "source.properties").write_text("Pkg.Revision=23.0\n", encoding="utf-8")
            (bin_dir / "android.exe").write_text("", encoding="utf-8")
            (bin_dir / "sdkmanager.bat").write_text(
                '@echo off\r\nif "%ARG%"=="--licenses" echo Warning: The --licenses option is no longer needed.\r\n'
                '"%SCRIPT_DIR%android.exe" --sdk="!SDK_ROOT!" sdk %*\r\n',
                encoding="utf-8",
            )

            help_text = "Commands:\n  install  Installs SDK packages\n  list     Lists packages\n"
            probe_res = CommandResult(["android.exe", "sdk", "--help"], 0, help_text, "", 0.1)
            with patch("installer.android_cli.run_logged_command", return_value=probe_res):
                info = android_cli.detect_android_cli(sdk_dir)
                self.assertEqual(info.mode, "android_cli")
                self.assertTrue(info.sdkmanager_is_forwarding)
                self.assertFalse(info.supports_licenses_subcommand)

            captured_cmds = []

            def fake_stream(exe, cmd, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50, label=""):
                captured_cmds.append(cmd)
                (sdk_dir / "licenses").mkdir(parents=True, exist_ok=True)
                (sdk_dir / "licenses" / "android-sdk-license").write_text("24333f8a63b6825ea9c5514f83c2829b004d1fee\n", encoding="utf-8")
                return CommandResult(cmd, 0, "Installed", "", 0.1)

            with patch("installer.android_cli.run_cli_streaming", side_effect=fake_stream):
                msg = android_cli.accept_licenses(info, sdk_dir, env={})
                self.assertIn("accepted", msg.lower())
                self.assertEqual(
                    captured_cmds,
                    [[str(bin_dir / "android.exe"), f"--sdk={sdk_dir}", "sdk", "install", "platform-tools"]],
                )

    def test_env_conflict_dialog_uses_visible_dark_text_on_light_background(self):
        from PySide6.QtWidgets import QLabel, QMessageBox

        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow()
            window.installation_path = tmp
            conflicts = [r"ANDROID_HOME: C:\Old\android-sdk -> " + tmp + r"\android-sdk"]
            dialog = window._build_env_conflict_dialog(conflicts)
            try:
                sheet = dialog.styleSheet()
                self.assertIn("background-color: #FFFFFF", sheet)
                self.assertIn("color: #171717", sheet)
                self.assertIn(conflicts[0], dialog.informativeText())
                labels = dialog.findChildren(QLabel)
                self.assertTrue(any(conflicts[0] in lbl.text() for lbl in labels))
                self.assertIsNotNone(dialog.button(QMessageBox.StandardButton.Yes))
                self.assertIsNotNone(dialog.button(QMessageBox.StandardButton.No))
            finally:
                dialog.close()
                window.close()

    # 5. NDK detection & verification
    def test_ndk_detection_and_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flutter_dir = root / "flutter"
            kotlin_ext = flutter_dir / "packages" / "flutter_tools" / "gradle" / "src" / "main" / "kotlin" / "FlutterExtension.kt"
            kotlin_ext.parent.mkdir(parents=True, exist_ok=True)
            kotlin_ext.write_text('val ndkVersion: String = "28.2.13676358"\n', encoding="utf-8")

            proj_dir = root / "my_app"
            (proj_dir / "android" / "app").mkdir(parents=True, exist_ok=True)
            (proj_dir / "android" / "app" / "build.gradle.kts").write_text("android {\n    ndkVersion = flutter.ndkVersion\n}\n", encoding="utf-8")

            detected = ndk_manager.detect_required_ndk_version(project_dir=proj_dir, flutter_dir=flutter_dir)
            self.assertEqual(detected["version"], "28.2.13676358")

            android_dir = root / "android-sdk"
            ok_missing, _ = ndk_manager.is_ndk_installed(android_dir, "28.2.13676358")
            self.assertFalse(ok_missing)

            ndk_dir = android_dir / "ndk" / "28.2.13676358"
            ndk_dir.mkdir(parents=True, exist_ok=True)
            (ndk_dir / "source.properties").write_text("Pkg.Revision = 27.0.12077973\n", encoding="utf-8")
            ok_mismatch, msg_mismatch = ndk_manager.is_ndk_installed(android_dir, "28.2.13676358")
            self.assertFalse(ok_mismatch)
            self.assertIn("mismatch", msg_mismatch)

            (ndk_dir / "source.properties").write_text("Pkg.Revision = 28.2.13676358\n", encoding="utf-8")
            ok_valid, _ = ndk_manager.is_ndk_installed(android_dir, "28.2.13676358")
            self.assertTrue(ok_valid)

    # 6. AVD location verification
    def test_verify_avd_location_rejects_c_user_profile_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp) / ".android" / "avd"
            avd_home.mkdir(parents=True, exist_ok=True)
            (avd_home / "flutter_emulator.avd").mkdir()
            (avd_home / "flutter_emulator.ini").write_text(
                r"path=C:\Users\someone\.android\avd\flutter_emulator.avd" + "\n",
                encoding="utf-8",
            )
            ok, msg = emulator.verify_avd_location(avd_home, "flutter_emulator")
            self.assertFalse(ok)
            self.assertIn("outside configured ANDROID_AVD_HOME", msg)

    # 7. End-to-end verification & system_check Java reporting
    def test_system_check_reports_missing_java(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("installer.java_manager.detect_java_installations", return_value=[]):
                report = system_check.run(tmp)
                java_item = next(r for r in report["results"] if r["name"] == "Java JDK")
                self.assertFalse(java_item["passed"])
                self.assertIn("No Java JDK", java_item["message"])

    def test_verification_runs_minimal_test_project_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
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
            (android_dir / "cmdline-tools" / "latest" / "bin" / "android.exe").write_text("", encoding="utf-8")
            (android_dir / "platforms" / "android-36").mkdir(parents=True, exist_ok=True)
            (android_dir / "build-tools" / "36.1.0").mkdir(parents=True, exist_ok=True)
            (android_dir / "ndk" / "28.2.13676358").mkdir(parents=True, exist_ok=True)
            (android_dir / "ndk" / "28.2.13676358" / "source.properties").write_text("Pkg.Revision=28.2.13676358\n", encoding="utf-8")
            (android_dir / "platform-tools").mkdir(parents=True, exist_ok=True)
            (android_dir / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")
            (android_dir / "licenses").mkdir(parents=True, exist_ok=True)
            (android_dir / "licenses" / "android-sdk-license").write_text("accepted\n", encoding="utf-8")
            fake_code = root / "code.cmd"
            fake_code.write_text("@echo off\r\n", encoding="utf-8")

            invoked = []

            def fake_run_cmd(args, env, timeout=180, cwd=None):
                invoked.append(args)
                exe = Path(args[0]).name.lower()
                if exe == "flutter.bat" and args[1] == "doctor":
                    return subprocess.CompletedProcess(args, 0, stdout="[√] Flutter\n[√] Android toolchain\n")
                if exe == "flutter.bat" and args[1] == "create":
                    app_dir = Path(args[3])
                    (app_dir / "android" / "app").mkdir(parents=True, exist_ok=True)
                    (app_dir / "android" / "app" / "build.gradle.kts").write_text('ndkVersion = "28.2.13676358"\n', encoding="utf-8")
                    (app_dir / "android" / "gradle.properties").write_text("org.gradle.jvmargs=-Xmx8G\n", encoding="utf-8")
                    return subprocess.CompletedProcess(args, 0, stdout="Created\n")
                if exe == "flutter.bat" and args[1] == "build":
                    # Verify RAM-aware gradle.properties was applied before build
                    props_txt = (Path(cwd) / "android" / "gradle.properties").read_text(encoding="utf-8")
                    self.assertNotIn("-Xmx8G", props_txt)
                    return subprocess.CompletedProcess(args, 0, stdout="Built build/app/outputs/flutter-apk/app-debug.apk\n")
                if exe == "dart.bat":
                    return subprocess.CompletedProcess(args, 0, stdout="Dart SDK version: 3.14.0\n")
                if exe == "adb.exe":
                    return subprocess.CompletedProcess(args, 0, stdout="Android Debug Bridge version 1.0.41\n")
                raise AssertionError(f"Unexpected cmd: {args}")

            with patch("installer.stages.verification._run_cmd", side_effect=fake_run_cmd), \
                 patch("installer.stages.verification.RUN_TEST_PROJECT_BUILD", True), \
                 patch("installer.stages.vscode.find_vscode_cli", return_value=fake_code), \
                 patch("installer.stages.vscode.list_installed_extensions", return_value={"dart-code.flutter", "dart-code.dart-code"}), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"):
                res = verification.run({
                    "root_path": str(root),
                    "emulator_skipped": True,
                    "run_test_build": True,
                })
                self.assertTrue(res["success"], res["message"])
                items = {i["name"]: i for i in res["data"]["verification_results"]}
                self.assertTrue(items["Flutter Test Build"]["passed"])
                self.assertTrue(any(len(c) > 2 and c[1] == "build" for c in invoked))


if __name__ == "__main__":
    import sys
    unittest.main()
