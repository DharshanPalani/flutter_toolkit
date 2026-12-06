import hashlib
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from installer import env_manager
from installer.logger import close_logging
from installer.stages import android_sdk, android_tools, prepare
from installer.worker import InstallWorker
from ui.window import MainWindow


class TestStage5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def tearDown(self):
        close_logging()

    def test_prepare_reports_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            progress_events = []
            result = prepare.run(
                {"root_path": tmp},
                on_progress=lambda op, pct: progress_events.append((op, pct)),
            )
            self.assertTrue(result["success"])
            self.assertTrue((Path(tmp) / "android-sdk").is_dir())
            self.assertTrue(progress_events)
            self.assertEqual(progress_events[-1][1], 100)

    def test_live_cmdline_tools_metadata(self):
        meta = android_tools.fetch_cmdline_tools_metadata()
        self.assertTrue(meta["url"].startswith("https://dl.google.com/android/repository/"))
        self.assertTrue(meta["filename"].endswith(".zip"))
        self.assertGreater(meta["size"], 1_000_000)
        self.assertIn(meta["checksum_type"], ("sha1", "sha256"))
        self.assertGreater(len(meta["checksum"]), 20)

    def test_android_tools_reuses_existing_and_extracts_cached_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare.run({"root_path": str(root)})

            zip_path = root / "cache" / "cmdline-tools-test.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("cmdline-tools/bin/sdkmanager.bat", "@echo off\r\necho 1.0\r\n")

            digest = hashlib.sha1(zip_path.read_bytes()).hexdigest()
            fake_meta = {
                "url": "https://example.invalid/cmdline-tools-test.zip",
                "filename": zip_path.name,
                "size": zip_path.stat().st_size,
                "checksum": digest,
                "checksum_type": "sha1",
            }

            with patch("installer.stages.android_tools.fetch_cmdline_tools_metadata", return_value=fake_meta):
                res = android_tools.run({"root_path": str(root)})
                self.assertTrue(res["success"], res["message"])
                sdkman = root / "android-sdk" / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"
                self.assertTrue(sdkman.is_file())

            # Second run reuses existing sdkmanager.bat without fetching metadata
            with patch("installer.stages.android_tools.fetch_cmdline_tools_metadata", side_effect=AssertionError("Should reuse")):
                res2 = android_tools.run({"root_path": str(root)})
                self.assertTrue(res2["success"])

    def test_parse_latest_sdk_packages_ignores_previews(self):
        sample_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <sdk-repository>
            <remotePackage path="platforms;android-35">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="platforms;android-36">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="platforms;android-37-ext1">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="platforms;android-CANARY">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="build-tools;35.0.1">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="build-tools;36.1.0">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="build-tools;37.0.0-rc1">
                <channelRef ref="channel-0"/>
            </remotePackage>
        </sdk-repository>"""
        selected = android_sdk.parse_latest_sdk_packages(sample_xml)
        self.assertEqual(selected["platform_tools"], "platform-tools")
        self.assertEqual(selected["platform"], "platforms;android-36")
        self.assertEqual(selected["build_tools"], "build-tools;36.1.0")

    def test_live_sdk_package_discovery(self):
        selected = android_sdk.select_latest_sdk_packages()
        self.assertEqual(selected["platform_tools"], "platform-tools")
        self.assertRegex(selected["platform"], r"^platforms;android-\d+$")
        self.assertRegex(selected["build_tools"], r"^build-tools;\d+\.\d+\.\d+$")

    def test_merge_path_entries_preserves_and_deduplicates(self):
        existing = r"C:\Windows\System32;D:\Tools\bin"
        merged = env_manager.merge_path_entries(
            existing,
            [r"d:\tools\bin", r"D:\Dev\android-sdk\platform-tools"],
        )
        self.assertEqual(
            merged,
            r"C:\Windows\System32;D:\Tools\bin;D:\Dev\android-sdk\platform-tools",
        )

    def test_android_sdk_stage_installs_and_reuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            android_dir = root / "android-sdk"
            sdkmanager_bat = android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"
            sdkmanager_bat.parent.mkdir(parents=True, exist_ok=True)
            sdkmanager_bat.write_text("@echo off\r\n", encoding="utf-8")

            calls = []

            def fake_run_sdkmanager(bat, sdk_dir, args, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50):
                calls.append(args)
                if args == ["--licenses"]:
                    (sdk_dir / "licenses").mkdir(parents=True, exist_ok=True)
                    (sdk_dir / "licenses" / "android-sdk-license").write_text("accepted\n", encoding="utf-8")
                else:
                    (sdk_dir / "platform-tools").mkdir(parents=True, exist_ok=True)
                    (sdk_dir / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")
                    (sdk_dir / "platforms" / "android-36").mkdir(parents=True, exist_ok=True)
                    (sdk_dir / "build-tools" / "36.1.0").mkdir(parents=True, exist_ok=True)

            with patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.android_sdk.select_latest_sdk_packages", return_value={
                     "platform_tools": "platform-tools",
                     "platform": "platforms;android-36",
                     "build_tools": "build-tools;36.1.0",
                 }), \
                 patch("installer.stages.android_sdk._run_sdkmanager", side_effect=fake_run_sdkmanager):
                res = android_sdk.run({"root_path": str(root), "configure_env": False})
                self.assertTrue(res["success"], res["message"])
                self.assertEqual(calls[0], ["--licenses"])
                self.assertEqual(calls[1], ["platform-tools", "platforms;android-36", "build-tools;36.1.0"])

                # Second run detects installed components and accepted licenses without re-running sdkmanager
                calls.clear()
                res2 = android_sdk.run({"root_path": str(root), "configure_env": False})
                self.assertTrue(res2["success"])
                self.assertEqual(calls, [])

    def test_android_sdk_stage_modern_android_cli_accepts_licenses_during_install(self):
        from installer import android_cli
        from installer.logger import CommandResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            android_dir = root / "android-sdk"
            bin_dir = android_dir / "cmdline-tools" / "latest" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            (bin_dir / "android.exe").write_text("", encoding="utf-8")
            (bin_dir / "sdkmanager.bat").write_text(
                '@echo off\r\n"%SCRIPT_DIR%android.exe" --sdk="!SDK_ROOT!" sdk %*\r\n',
                encoding="utf-8",
            )

            cli_info = android_cli.AndroidCliInfo(
                mode="android_cli",
                executable=bin_dir / "android.exe",
                cmdline_tools_dir=android_dir / "cmdline-tools" / "latest",
                version="23.0",
                sdkmanager_path=bin_dir / "sdkmanager.bat",
                supports_licenses_subcommand=False,
                sdkmanager_is_forwarding=True,
            )

            captured_cmds = []

            def fake_stream(exe, cmd, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50, label=""):
                captured_cmds.append(cmd)
                if "install" in cmd:
                    (android_dir / "licenses").mkdir(parents=True, exist_ok=True)
                    (android_dir / "licenses" / "android-sdk-license").write_text("24333f8a63\n", encoding="utf-8")
                    (android_dir / "platform-tools").mkdir(parents=True, exist_ok=True)
                    (android_dir / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")
                    (android_dir / "platforms" / "android-36").mkdir(parents=True, exist_ok=True)
                    (android_dir / "build-tools" / "36.1.0").mkdir(parents=True, exist_ok=True)
                return CommandResult(cmd, 0, "Installed", "", 0.1)

            with patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.android_cli.detect_android_cli", return_value=cli_info), \
                 patch("installer.stages.android_sdk.select_latest_sdk_packages", return_value={
                     "platform_tools": "platform-tools",
                     "platform": "platforms;android-36",
                     "build_tools": "build-tools;36.1.0",
                 }), \
                 patch("installer.android_cli.run_cli_streaming", side_effect=fake_stream):
                res = android_sdk.run({"root_path": str(root), "configure_env": False})
                self.assertTrue(res["success"], res["message"])
                self.assertEqual(len(captured_cmds), 1)
                self.assertEqual(
                    captured_cmds[0],
                    [
                        str(bin_dir / "android.exe"),
                        f"--sdk={android_dir}",
                        "sdk",
                        "install",
                        "platform-tools",
                        "platforms/android-36",
                        "build-tools/36.1.0",
                    ],
                )

    def test_run_sdkmanager_preserves_semicolons_and_equals_in_batch_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sdk path"
            android_dir = root / "android-sdk"
            android_dir.mkdir(parents=True, exist_ok=True)
            log_file = root / "args.txt"
            bat = root / "sdkmanager.bat"
            bat.write_text(
                "@echo off\r\n"
                ":loop\r\n"
                'if "%~1"=="" goto :eof\r\n'
                f'>> "{log_file}" echo %~1\r\n'
                "shift\r\n"
                "goto loop\r\n",
                encoding="utf-8",
            )

            android_sdk.run_sdkmanager(
                bat,
                android_dir,
                ["platform-tools", "platforms;android-36", "build-tools;36.1.0"],
                env=os.environ.copy(),
                accept_prompts=True,
            )

            recorded = log_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                recorded,
                [
                    f"--sdk_root={android_dir}",
                    "platform-tools",
                    "platforms;android-36",
                    "build-tools;36.1.0",
                ],
            )

    def test_android_sdk_reports_specific_missing_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            android_dir = root / "android-sdk"
            sdkmanager_bat = android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"
            sdkmanager_bat.parent.mkdir(parents=True, exist_ok=True)
            sdkmanager_bat.write_text("@echo off\r\n", encoding="utf-8")

            def fake_run_sdkmanager(bat, sdk_dir, args, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50):
                if args == ["--licenses"]:
                    (sdk_dir / "licenses").mkdir(parents=True, exist_ok=True)
                    (sdk_dir / "licenses" / "android-sdk-license").write_text("accepted\n", encoding="utf-8")
                else:
                    (sdk_dir / "platform-tools").mkdir(parents=True, exist_ok=True)
                    (sdk_dir / "platform-tools" / "adb.exe").write_text("", encoding="utf-8")

            with patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.android_sdk.select_latest_sdk_packages", return_value={
                     "platform_tools": "platform-tools",
                     "platform": "platforms;android-36",
                     "build_tools": "build-tools;36.1.0",
                 }), \
                 patch("installer.stages.android_sdk._run_sdkmanager", side_effect=fake_run_sdkmanager):
                res = android_sdk.run({"root_path": str(root), "configure_env": False})
                self.assertFalse(res["success"])
                self.assertEqual(
                    res["message"],
                    "Android SDK verification failed: missing platform, build-tools.",
                )

    def test_worker_and_mainwindow_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow()
            window.installation_path = tmp

            def ok_stage(cfg, on_progress=None):
                if on_progress:
                    on_progress("Working...", 50)
                return {"success": True, "message": "Done", "data": {"ok": True}}

            worker = InstallWorker(
                {"root_path": tmp},
                [("Stage A", ok_stage), ("Stage B", ok_stage)],
            )
            progress = []
            done = []
            worker.progress_changed.connect(lambda s, op, p: progress.append((s, op, p)))
            worker.finished_all.connect(lambda ok, msg: done.append((ok, msg)))
            worker.start()

            while worker.isRunning():
                QCoreApplication.processEvents()
            QCoreApplication.processEvents()

            self.assertEqual(done, [(True, "All selected installation stages completed successfully.")])
            self.assertEqual(progress[-1][2], 100)
            window.close()


if __name__ == "__main__":
    unittest.main()
