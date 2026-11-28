import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from installer.stages import emulator


class TestStage8(unittest.TestCase):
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
            res = emulator.run({"root_path": tmp, "configure_env": False})
            self.assertTrue(res["success"])
            self.assertTrue(res["data"]["emulator_skipped"])
            self.assertFalse(res["data"]["emulator_available"])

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

    def test_installs_emulator_and_creates_lightweight_avd(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            android_dir = root / "android-sdk"
            bin_dir = android_dir / "cmdline-tools" / "latest" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            (bin_dir / "sdkmanager.bat").write_text("@echo off\r\n", encoding="utf-8")
            (bin_dir / "avdmanager.bat").write_text("@echo off\r\n", encoding="utf-8")
            (android_dir / "platforms" / "android-36").mkdir(parents=True, exist_ok=True)

            avd_home = root / "avd_home"

            def fake_sdkmanager(bat, sdk_dir, args, env, accept_prompts=False, on_progress=None, base_pct=0, span_pct=50):
                (sdk_dir / "emulator").mkdir(parents=True, exist_ok=True)
                (sdk_dir / "emulator" / "emulator.exe").write_text("", encoding="utf-8")
                img_dir = sdk_dir / "system-images" / "android-36" / "google_apis" / "x86_64"
                img_dir.mkdir(parents=True, exist_ok=True)
                (img_dir / "system.img").write_text("", encoding="utf-8")

            def fake_create_avd(avdmanager_bat, avd_name, sys_img, env):
                avd_home.mkdir(parents=True, exist_ok=True)
                (avd_home / f"{avd_name}.ini").write_text("path=...\n", encoding="utf-8")
                avd_dir = avd_home / f"{avd_name}.avd"
                avd_dir.mkdir(parents=True, exist_ok=True)
                (avd_dir / "config.ini").write_text("hw.ramSize=4096\n", encoding="utf-8")

            with patch.dict(os.environ, {"ANDROID_AVD_HOME": str(avd_home)}), \
                 patch("installer.stages.emulator.check_emulator_support", return_value=(True, "OK")), \
                 patch("installer.stages.android_sdk.find_java_home", return_value=r"C:\Program Files\Java\jdk-21"), \
                 patch("installer.stages.emulator.select_system_image_package", return_value="system-images;android-36;google_apis;x86_64"), \
                 patch("installer.stages.android_sdk.run_sdkmanager", side_effect=fake_sdkmanager), \
                 patch("installer.stages.emulator._create_avd", side_effect=fake_create_avd):
                res = emulator.run({"root_path": str(root), "configure_env": False})
                self.assertTrue(res["success"], res["message"])
                self.assertEqual(res["data"]["avd_name"], "flutter_emulator")
                cfg_text = (avd_home / "flutter_emulator.avd" / "config.ini").read_text(encoding="utf-8")
                self.assertIn("hw.ramSize=1536", cfg_text)


if __name__ == "__main__":
    unittest.main()
