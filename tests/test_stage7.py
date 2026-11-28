import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from installer.logger import close_logging
from installer.stages import prepare, vscode


class TestStage7(unittest.TestCase):
    def tearDown(self):
        close_logging()
    def test_parse_vscode_metadata(self):
        payload = {
            "url": "https://vscode.download.prss.microsoft.com/dbazure/download/stable/abc/VSCodeUserSetup-x64-1.148.0.exe",
            "productVersion": "1.148.0",
            "sha256hash": "ABCDEF1234567890",
        }
        meta = vscode.parse_vscode_metadata(payload)
        self.assertEqual(meta["filename"], "VSCodeUserSetup-x64-1.148.0.exe")
        self.assertEqual(meta["version"], "1.148.0")
        self.assertEqual(meta["checksum"], "abcdef1234567890")
        self.assertEqual(meta["checksum_type"], "sha256")

    def test_live_vscode_metadata(self):
        meta = vscode.fetch_vscode_metadata()
        self.assertTrue(meta["url"].startswith("https://"))
        self.assertTrue(meta["filename"].endswith(".exe"))
        self.assertEqual(len(meta["checksum"]), 64)
        self.assertTrue(meta["version"])

    def test_vscode_reuses_existing_and_skips_installed_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_cli = Path(tmp) / "code.cmd"
            fake_cli.write_text("@echo off\r\n", encoding="utf-8")

            calls = []

            def fake_subproc(args, env=None, timeout=300):
                calls.append(args)
                return subprocess.CompletedProcess(
                    args,
                    0,
                    stdout="Dart-Code.dart-code\nDart-Code.flutter\n",
                )

            with patch("installer.stages.vscode.find_vscode_cli", return_value=fake_cli), \
                 patch("installer.stages.vscode._run_subprocess", side_effect=fake_subproc):
                res = vscode.run({"root_path": tmp})
                self.assertTrue(res["success"], res["message"])
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0], [str(fake_cli), "--list-extensions"])

    def test_vscode_installs_when_missing_and_adds_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare.run({"root_path": str(root)})

            cached_exe = root / "cache" / "VSCodeUserSetup-x64-1.148.0.exe"
            cached_exe.write_bytes(b"fake-installer-binary")
            sha256 = hashlib.sha256(cached_exe.read_bytes()).hexdigest()

            fake_meta = {
                "url": "https://example.invalid/VSCodeUserSetup-x64-1.148.0.exe",
                "filename": cached_exe.name,
                "version": "1.148.0",
                "checksum": sha256,
                "checksum_type": "sha256",
            }
            fake_cli = root / "ProgramFiles" / "code.cmd"
            fake_cli.parent.mkdir(parents=True, exist_ok=True)
            fake_cli.write_text("@echo off\r\n", encoding="utf-8")

            installed_exts = set()
            find_results = iter([None, fake_cli])

            def fake_subproc(args, env=None, timeout=300):
                if args[0] == str(cached_exe):
                    return subprocess.CompletedProcess(args, 0, stdout="")
                if "--list-extensions" in args:
                    return subprocess.CompletedProcess(args, 0, stdout="\n".join(sorted(installed_exts)))
                if "--install-extension" in args:
                    ext = args[-1]
                    installed_exts.add(ext)
                    if ext == "Dart-Code.flutter":
                        installed_exts.add("Dart-Code.dart-code")
                    return subprocess.CompletedProcess(args, 0, stdout="Installed")
                raise AssertionError(f"Unexpected command: {args}")

            with patch("installer.stages.vscode.find_vscode_cli", side_effect=lambda: next(find_results)), \
                 patch("installer.stages.vscode.fetch_vscode_metadata", return_value=fake_meta), \
                 patch("installer.stages.vscode._run_subprocess", side_effect=fake_subproc):
                res = vscode.run({"root_path": str(root)})
                self.assertTrue(res["success"], res["message"])
                self.assertIn("Dart-Code.flutter", installed_exts)
                self.assertIn("Dart-Code.dart-code", installed_exts)

    def test_vscode_checksum_mismatch_cleans_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare.run({"root_path": str(root)})

            def fake_download(url, part_path, label, expected_size=0, on_progress=None, start_pct=10, span_pct=60):
                part_path.parent.mkdir(parents=True, exist_ok=True)
                part_path.write_bytes(b"corrupted installer")

            fake_meta = {
                "url": "https://example.invalid/VSCode.exe",
                "filename": "VSCode_bad.exe",
                "version": "1.148.0",
                "checksum": "0" * 64,
                "checksum_type": "sha256",
            }

            with patch("installer.stages.vscode.find_vscode_cli", return_value=None), \
                 patch("installer.stages.vscode.fetch_vscode_metadata", return_value=fake_meta), \
                 patch("installer.stages.vscode.download_file", side_effect=fake_download):
                res = vscode.run({"root_path": str(root)})
                self.assertFalse(res["success"])
                self.assertIn("SHA-256", res["message"])
                self.assertFalse((root / "temp" / "VSCode_bad.exe.part").exists())


if __name__ == "__main__":
    unittest.main()
