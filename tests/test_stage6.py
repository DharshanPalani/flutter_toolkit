import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from installer.logger import close_logging
from installer.stages import flutter, prepare


class TestStage6(unittest.TestCase):
    def tearDown(self):
        close_logging()
    def test_parse_flutter_metadata(self):
        payload = {
            "base_url": "https://storage.googleapis.com/flutter_infra_release/releases",
            "current_release": {"stable": "hash_stable", "beta": "hash_beta"},
            "releases": [
                {
                    "hash": "hash_beta",
                    "channel": "beta",
                    "version": "3.51.0-0.1.pre",
                    "archive": "beta/windows/flutter_windows_3.51.0-0.1.pre-beta.zip",
                    "sha256": "deadbeef",
                },
                {
                    "hash": "hash_stable",
                    "channel": "stable",
                    "version": "3.50.1",
                    "dart_sdk_version": "3.14.0",
                    "archive": "stable/windows/flutter_windows_3.50.1-stable.zip",
                    "sha256": "ABCD1234",
                },
            ],
        }
        meta = flutter.parse_flutter_metadata(payload)
        self.assertEqual(
            meta["url"],
            "https://storage.googleapis.com/flutter_infra_release/releases/stable/windows/flutter_windows_3.50.1-stable.zip",
        )
        self.assertEqual(meta["version"], "3.50.1")
        self.assertEqual(meta["checksum"], "abcd1234")
        self.assertEqual(meta["checksum_type"], "sha256")

    def test_live_flutter_metadata(self):
        meta = flutter.fetch_flutter_metadata()
        self.assertTrue(meta["url"].startswith("https://storage.googleapis.com/flutter_infra_release/releases/"))
        self.assertTrue(meta["filename"].endswith(".zip"))
        self.assertEqual(meta["checksum_type"], "sha256")
        self.assertEqual(len(meta["checksum"]), 64)
        self.assertTrue(meta["version"])

    def test_flutter_extracts_cached_zip_and_reuses_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare.run({"root_path": str(root)})

            zip_path = root / "cache" / "flutter_windows_test-stable.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("flutter/bin/flutter.bat", "@echo off\r\n")

            digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            fake_meta = {
                "url": "https://example.invalid/flutter_windows_test-stable.zip",
                "filename": zip_path.name,
                "version": "3.50.1",
                "dart_sdk_version": "3.14.0",
                "checksum": digest,
                "checksum_type": "sha256",
            }

            calls = []

            def fake_run_flutter(bat, args, env, on_progress=None, pct=90):
                calls.append((bat, args, env.get("ANDROID_HOME")))

            with patch("installer.stages.flutter.fetch_flutter_metadata", return_value=fake_meta), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"), \
                 patch("installer.stages.flutter._run_flutter_command", side_effect=fake_run_flutter):
                res = flutter.run({"root_path": str(root), "configure_env": False})
                self.assertTrue(res["success"], res["message"])
                self.assertTrue((root / "flutter" / "bin" / "flutter.bat").is_file())
                self.assertEqual(calls[0][1], ["config", "--android-sdk", str(root / "android-sdk")])

            # Second run reuses existing flutter/bin/flutter.bat without fetching metadata
            calls.clear()
            with patch("installer.stages.flutter.fetch_flutter_metadata", side_effect=AssertionError("Should reuse")), \
                 patch("installer.stages.flutter.find_git_dir", return_value=r"C:\Program Files\Git\cmd"), \
                 patch("installer.stages.flutter._run_flutter_command", side_effect=fake_run_flutter):
                res2 = flutter.run({"root_path": str(root), "configure_env": False})
                self.assertTrue(res2["success"])
                self.assertEqual(len(calls), 1)

    def test_flutter_fails_cleanly_on_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare.run({"root_path": str(root)})

            def fake_download(url, part_path, label, expected_size=0, on_progress=None, start_pct=10, span_pct=60):
                part_path.parent.mkdir(parents=True, exist_ok=True)
                part_path.write_bytes(b"corrupted zip bytes")

            fake_meta = {
                "url": "https://example.invalid/flutter.zip",
                "filename": "flutter_bad.zip",
                "version": "3.50.1",
                "dart_sdk_version": "3.14.0",
                "checksum": "0" * 64,
                "checksum_type": "sha256",
            }

            with patch("installer.stages.flutter.fetch_flutter_metadata", return_value=fake_meta), \
                 patch("installer.stages.flutter.download_file", side_effect=fake_download):
                res = flutter.run({"root_path": str(root), "configure_env": False})
                self.assertFalse(res["success"])
                self.assertIn("SHA-256", res["message"])
                self.assertFalse((root / "temp" / "flutter_bad.zip.part").exists())


if __name__ == "__main__":
    unittest.main()
