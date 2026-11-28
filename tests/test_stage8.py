import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from installer.logger import close_logging
from installer.stages import emulator


class TestStage8(unittest.TestCase):
    def tearDown(self):
        close_logging()
    def test_parse_system_image_package_prefers_installed_api(self):
        sample_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <sys-img-repository>
            <remotePackage path="system-images;android-35;google_apis;x86_64">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="system-images;android-36;google_apis;x86_64">
                <channelRef ref="channel-0"/>
            </remotePackage>
            <remotePackage path="system-images;android-37-ext1;google_apis;x86_64">
                <channelRef ref="channel-0"/>
            </remotePackage>
        </sys-img-repository>"""
        self.assertEqual(
            emulator.parse_system_image_package(sample_xml, preferred_api=35),
            "system-images;android-35;google_apis;x86_64",
        )
        self.assertEqual(
            emulator.parse_system_image_package(sample_xml),
            "system-images;android-36;google_apis;x86_64",
        )

    def test_live_system_image_discovery(self):
        pkg = emulator.select_system_image_package()
        self.assertRegex(pkg, r"^system-images;android-\d+;google_apis;x86_64$")

    def test_skips_gracefully_when_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch("installer.stages.emulator.check_emulator_support", return_value=(False, "Insufficient RAM")):
            res = emulator.run({
                "root_path": tmp,
                "configure_env": False,
                "default_avd_home": str(Path(tmp) / "default-avds"),
            })
            self.assertTrue(res["success"])
            self.assertTrue(res["data"]["emulator_skipped"])
            self.assertFalse(res["data"]["emulator_available"])

    def test_migrates_existing_avd_even_when_emulator_is_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            default_home = root / "default-avds"
            source_dir = default_home / "existing_device.avd"
            source_dir.mkdir(parents=True)
            (source_dir / "config.ini").write_text("hw.ramSize=2048\n", encoding="utf-8")
            source_ini = default_home / "existing_device.ini"
            source_ini.write_text(f"path={source_dir}\n", encoding="utf-8")

            with patch("installer.stages.emulator.check_emulator_support", return_value=(False, "Insufficient RAM")), \
                 patch("installer.stages.emulator._get_free_disk_bytes", return_value=1024 ** 3):
                res = emulator.run({
                    "root_path": str(root),
                    "configure_env": False,
                    "default_avd_home": str(default_home),
                })

            target_home = root / "android-avd"
            self.assertTrue(res["success"], res["message"])
            self.assertTrue(res["data"]["emulator_skipped"])
            self.assertEqual(res["data"]["migrated_avds"], ["existing_device"])
            self.assertTrue((target_home / "existing_device.avd" / "config.ini").is_file())
            self.assertTrue(source_dir.is_dir())

    def test_apply_lightweight_avd_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.ini"
            cfg.write_text("hw.ramSize=4096\nvm.heapSize=512\navd.ini.encoding=UTF-8\n", encoding="utf-8")
            emulator.apply_lightweight_avd_config(cfg)
            text = cfg.read_text(encoding="utf-8")
            self.assertIn("hw.ramSize=1536", text)
            self.assertIn("vm.heapSize=256", text)
            self.assertIn("disk.dataPartition.size=2048M", text)
            self.assertIn("avd.ini.encoding=UTF-8", text)

    def test_create_avd_uses_configured_path_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp) / "Flutter Development" / "android-avd"
            avd_home.mkdir(parents=True)
            manager = Path(tmp) / "avdmanager.bat"
            manager.write_text("", encoding="utf-8")
            result = SimpleNamespace(returncode=0, combined_output="")

            with patch("installer.stages.emulator.run_logged_command", return_value=result) as run_command:
                emulator._create_avd(
                    manager,
                    "flutter_emulator",
                    "system-images;android-36;google_apis;x86_64",
                    {"ANDROID_AVD_HOME": str(avd_home)},
                )

            command = run_command.call_args.args[0]
            self.assertIn("--path", command)
            self.assertNotIn("--force", command)
            expected_path = str(avd_home / "flutter_emulator.avd")
            if isinstance(command, str):
                self.assertIn(f'"{expected_path}"', command)
            else:
                self.assertIn(expected_path, command)

    def test_create_avd_refuses_partial_existing_avd_without_modifying_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp) / "android-avd"
            avd_home.mkdir()
            descriptor = avd_home / "flutter_emulator.ini"
            descriptor.write_text("existing descriptor\n", encoding="utf-8")
            manager = Path(tmp) / "avdmanager.exe"

            with patch("installer.stages.emulator.run_logged_command") as run_command:
                with self.assertRaisesRegex(RuntimeError, "left untouched"):
                    emulator._create_avd(
                        manager,
                        "flutter_emulator",
                        "system-images;android-36;google_apis;x86_64",
                        {"ANDROID_AVD_HOME": str(avd_home)},
                    )

            run_command.assert_not_called()
            self.assertEqual(descriptor.read_text(encoding="utf-8"), "existing descriptor\n")

    def test_migrate_avd_preserves_source_and_does_not_remove_existing_staging_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_home = root / "default-avds"
            source_dir = source_home / "test_device.avd"
            target_home = root / "selected-avds"
            source_dir.mkdir(parents=True)
            target_home.mkdir()
            source_config = source_dir / "config.ini"
            source_config.write_text("hw.ramSize=4096\n", encoding="utf-8")
            source_ini = source_home / "test_device.ini"
            source_ini.write_text(f"path={source_dir}\n", encoding="utf-8")

            old_staging_dir = target_home / ".test_device.avd.migrating"
            old_staging_dir.mkdir()
            sentinel = old_staging_dir / "keep.txt"
            sentinel.write_text("do not remove\n", encoding="utf-8")

            with patch("installer.stages.emulator._get_free_disk_bytes", return_value=1024 ** 3):
                migrated = emulator.migrate_avd(
                    {
                        "name": "test_device",
                        "ini_path": str(source_ini),
                        "avd_dir": str(source_dir),
                    },
                    target_home,
                )

            self.assertTrue(Path(migrated["avd_dir"]).is_dir())
            self.assertTrue(source_config.is_file())
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do not remove\n")
            self.assertIn(f"path={target_home / 'test_device.avd'}", Path(migrated["ini_path"]).read_text(encoding="utf-8"))

    def test_migrate_avd_refuses_to_overwrite_existing_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_home = root / "default-avds"
            source_dir = source_home / "test_device.avd"
            target_home = root / "selected-avds"
            source_dir.mkdir(parents=True)
            target_dir = target_home / "test_device.avd"
            target_dir.mkdir(parents=True)
            source_ini = source_home / "test_device.ini"
            source_ini.write_text(f"path={source_dir}\n", encoding="utf-8")
            source_data = source_dir / "userdata.img"
            source_data.write_text("source data\n", encoding="utf-8")
            target_data = target_dir / "userdata.img"
            target_data.write_text("existing target data\n", encoding="utf-8")

            with self.assertRaisesRegex(RuntimeError, "refusing to overwrite"):
                emulator.migrate_avd(
                    {
                        "name": "test_device",
                        "ini_path": str(source_ini),
                        "avd_dir": str(source_dir),
                    },
                    target_home,
                )

            self.assertEqual(source_data.read_text(encoding="utf-8"), "source data\n")
            self.assertEqual(target_data.read_text(encoding="utf-8"), "existing target data\n")

    def test_installs_emulator_and_creates_lightweight_avd(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            android_dir = root / "android-sdk"
            bin_dir = android_dir / "cmdline-tools" / "latest" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            (bin_dir / "sdkmanager.bat").write_text("@echo off\r\n", encoding="utf-8")
            (bin_dir / "avdmanager.bat").write_text("@echo off\r\n", encoding="utf-8")
            (android_dir / "platforms" / "android-36").mkdir(parents=True, exist_ok=True)

            avd_home = root / "android-avd"

            def fake_sdkmanager(bat, sdk_dir, args, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50):
                (sdk_dir / "emulator").mkdir(parents=True, exist_ok=True)
                (sdk_dir / "emulator" / "emulator.exe").write_text("", encoding="utf-8")
                img_dir = sdk_dir / "system-images" / "android-36" / "google_apis" / "x86_64"
                img_dir.mkdir(parents=True, exist_ok=True)
                (img_dir / "system.img").write_text("", encoding="utf-8")

            def fake_create_avd(avdmanager_bat, avd_name, sys_img, env):
                avd_home.mkdir(parents=True, exist_ok=True)
                avd_dir = avd_home / f"{avd_name}.avd"
                avd_dir.mkdir(parents=True, exist_ok=True)
                (avd_home / f"{avd_name}.ini").write_text(f"path={avd_dir}\n", encoding="utf-8")
                (avd_dir / "config.ini").write_text("hw.ramSize=4096\n", encoding="utf-8")

            with patch.dict(os.environ, {"ANDROID_AVD_HOME": str(avd_home)}), \
                 patch("installer.stages.emulator.check_emulator_support", return_value=(True, "OK")), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.emulator.select_system_image_package", return_value="system-images;android-36;google_apis;x86_64"), \
                 patch("installer.stages.android_sdk.run_sdkmanager", side_effect=fake_sdkmanager), \
                 patch("installer.stages.emulator._create_avd", side_effect=fake_create_avd):
                res = emulator.run({
                    "root_path": str(root),
                    "configure_env": False,
                    "default_avd_home": str(root / "legacy-avds"),
                })
                self.assertTrue(res["success"], res["message"])
                self.assertEqual(res["data"]["avd_name"], "flutter_emulator")
                cfg_text = (avd_home / "flutter_emulator.avd" / "config.ini").read_text(encoding="utf-8")
                self.assertIn("hw.ramSize=1536", cfg_text)


if __name__ == "__main__":
    unittest.main()
