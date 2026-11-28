import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import winreg

from installer import env_manager, install_state


class TestInstallState(unittest.TestCase):
    def test_begin_install_records_paths_and_original_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            root = Path(tmp) / "existing-root"
            root.mkdir()
            (root / "keep.txt").write_text("keep", encoding="utf-8")

            with patch.dict(os.environ, {"APPDATA": str(appdata), "ANDROID_HOME": r"C:\old"}, clear=False):
                install_state.begin_install(root)
                with patch.object(
                    env_manager,
                    "read_registry_env",
                    return_value={
                        "ANDROID_HOME": (r"C:\old", winreg.REG_SZ),
                        "Path": (r"C:\Windows;C:\Old", winreg.REG_EXPAND_SZ),
                    },
                ):
                    install_state.record_environment_changes(
                        {"ANDROID_HOME": r"C:\new\android-sdk"},
                        [r"C:\new\flutter\bin", r"C:\Old"],
                    )

                state_path = install_state.get_state_path()
                state = json.loads(state_path.read_text(encoding="utf-8"))
                installation = next(iter(state["installations"].values()))
                self.assertEqual(installation["root_path"], str(root))
                self.assertFalse(installation["completed"])
                self.assertEqual(installation["paths"]["android"], str(root / "android-sdk"))
                self.assertIn(str(root / "android-sdk"), installation["created_directories"])
                self.assertEqual(
                    state["environment"]["variables"]["ANDROID_HOME"]["original"],
                    {"present": True, "value": r"C:\old", "type": winreg.REG_SZ},
                )
                self.assertEqual(
                    list(state["environment"]["path_entries"].values()),
                    [r"C:\new\flutter\bin"],
                )

    def test_installation_completion_requires_verified_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            root = Path(tmp) / "install"

            with patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False):
                install_state.begin_install(root)
                paths = env_manager.resolve_install_paths(root)
                flutter_bat = paths["flutter"] / "bin" / "flutter.bat"
                sdkmanager = paths["android"] / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"
                adb = paths["android"] / "platform-tools" / "adb.exe"
                for file_path in (flutter_bat, sdkmanager, adb):
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    file_path.touch()
                for name in ("platforms", "build-tools", "ndk"):
                    package = paths["android"] / name / "installed"
                    package.mkdir(parents=True)

                self.assertFalse(install_state.is_installation_complete(root))
                install_state.mark_installation_complete(root)
                self.assertTrue(install_state.is_installation_complete(root))
                state = json.loads(install_state.get_state_path().read_text(encoding="utf-8"))
                self.assertEqual(state["active_installation"], os.path.normcase(os.path.abspath(root)))

                adb.unlink()
                self.assertFalse(install_state.is_installation_complete(root))

    def test_legacy_installation_state_detects_complete_sdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            root = Path(tmp) / "install"

            with patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False):
                install_state.begin_install(root)
                state_path = install_state.get_state_path()
                state = json.loads(state_path.read_text(encoding="utf-8"))
                installation = next(iter(state["installations"].values()))
                installation.pop("completed")
                state_path.write_text(json.dumps(state), encoding="utf-8")

                paths = env_manager.resolve_install_paths(root)
                for file_path in (
                    paths["flutter"] / "bin" / "flutter.bat",
                    paths["android"] / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat",
                    paths["android"] / "platform-tools" / "adb.exe",
                ):
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    file_path.touch()
                for name in ("platforms", "build-tools", "ndk"):
                    (paths["android"] / name / "installed").mkdir(parents=True)

                self.assertTrue(install_state.is_installation_complete(root))

    def test_environment_reset_restores_only_values_still_owned_by_installer(self):
        flutter_bin = r"C:\new\flutter\bin"
        environment = {
            "variables": {
                "ANDROID_HOME": {
                    "name": "ANDROID_HOME",
                    "original": {"present": True, "value": r"C:\old\android", "type": winreg.REG_SZ},
                    "process_original": {"present": True, "value": r"C:\old\android"},
                    "installed": r"C:\new\android",
                },
                "JAVA_HOME": {
                    "name": "JAVA_HOME",
                    "original": {"present": False},
                    "process_original": {"present": False, "value": ""},
                    "installed": r"C:\new\java",
                },
            },
            "path_entries": {env_manager.normalize_win_path(flutter_bin): flutter_bin},
            "original_path": {
                "present": True,
                "value": r"C:\Windows;C:\Old",
                "type": winreg.REG_EXPAND_SZ,
            },
            "process_path_original": {
                "present": True,
                "value": r"C:\Windows;C:\Old",
            },
        }
        registry = {
            "ANDROID_HOME": (r"C:\new\android", winreg.REG_SZ),
            "JAVA_HOME": (r"C:\user\changed-java", winreg.REG_SZ),
            "Path": (rf"C:\Windows;{flutter_bin};C:\Old", winreg.REG_EXPAND_SZ),
        }

        class RegistryKey:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def query_value(_key, name):
            if name not in registry:
                raise FileNotFoundError(name)
            return registry[name]

        def set_value(_key, name, _reserved, value_type, value):
            registry[name] = (value, value_type)

        def delete_value(_key, name):
            if name not in registry:
                raise FileNotFoundError(name)
            del registry[name]

        with patch.dict(
            os.environ,
            {
                "ANDROID_HOME": r"C:\new\android",
                "JAVA_HOME": r"C:\user\changed-java",
                "PATH": rf"C:\Windows;{flutter_bin};C:\Old",
            },
            clear=False,
        ), patch("installer.install_state.winreg.OpenKey", return_value=RegistryKey()), patch(
            "installer.install_state.winreg.QueryValueEx", side_effect=query_value
        ), patch("installer.install_state.winreg.SetValueEx", side_effect=set_value), patch(
            "installer.install_state.winreg.DeleteValue", side_effect=delete_value
        ), patch.object(env_manager, "_broadcast_env_change"):
            restored = install_state._restore_environment(environment)
            self.assertEqual(restored, ["ANDROID_HOME", "Path entries"])
            self.assertEqual(registry["ANDROID_HOME"][0], r"C:\old\android")
            self.assertEqual(registry["JAVA_HOME"][0], r"C:\user\changed-java")
            self.assertEqual(registry["Path"][0], r"C:\Windows;C:\Old")
            self.assertEqual(os.environ["ANDROID_HOME"], r"C:\old\android")
            self.assertEqual(os.environ["JAVA_HOME"], r"C:\user\changed-java")
            self.assertEqual(os.environ["PATH"], r"C:\Windows;C:\Old")

    def test_reset_removes_only_new_install_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            root = Path(tmp) / "existing-root"
            root.mkdir()
            keep_file = root / "keep.txt"
            keep_file.write_text("keep", encoding="utf-8")

            with patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False):
                install_state.begin_install(root)
                paths = env_manager.resolve_install_paths(root)
                for name, path in paths.items():
                    if name != "root":
                        path.mkdir(parents=True, exist_ok=True)
                        (path / "installer-file").write_text("remove", encoding="utf-8")

                with patch("installer.install_state._restore_environment", return_value=[]):
                    result = install_state.reset_installation()

                self.assertEqual(result["environment"], [])
                self.assertTrue(keep_file.is_file())
                self.assertFalse(paths["android"].exists())
                self.assertFalse(install_state.get_state_path().exists())


if __name__ == "__main__":
    unittest.main()
