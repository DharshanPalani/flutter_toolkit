import hashlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch

from update_service import check_for_update, download_installer


class TestUpdateService(unittest.TestCase):
    def setUp(self):
        self.installer_bytes = b"test installer bytes"
        self.installer_digest = hashlib.sha256(self.installer_bytes).hexdigest()

    def _release_response(self, tag_name="v1.1.0"):
        release_version = tag_name.removeprefix("v")
        payload = {
            "tag_name": tag_name,
            "html_url": f"https://github.com/DharshanPalani/flutter_toolkit/releases/tag/{tag_name}",
            "assets": [{
                "name": f"FlutterToolkit-Setup-{release_version}.exe",
                "browser_download_url": (
                    "https://github.com/DharshanPalani/flutter_toolkit/"
                    f"releases/download/{tag_name}/FlutterToolkit-Setup-{release_version}.exe"
                ),
                "digest": f"sha256:{self.installer_digest}",
                "size": len(self.installer_bytes),
            }],
        }
        return io.BytesIO(json.dumps(payload).encode("utf-8"))

    def test_check_for_update_returns_new_version_and_ignores_current_version(self):
        with patch(
            "update_service.urlopen",
            return_value=self._release_response(),
        ):
            update = check_for_update(
                "DharshanPalani/flutter_toolkit",
                "1.0.0",
            )
        self.assertIsNotNone(update)
        self.assertEqual(update.version, "1.1.0")

        with patch(
            "update_service.urlopen",
            return_value=self._release_response(),
        ):
            no_update = check_for_update(
                "DharshanPalani/flutter_toolkit",
                "1.1.0",
            )
        self.assertIsNone(no_update)

    def test_download_verifies_digest_before_returning_installer(self):
        response = MagicMock()
        response.geturl.return_value = (
            "https://release-assets.githubusercontent.com/installer"
        )
        response.read.side_effect = [self.installer_bytes, b""]
        response.__enter__.return_value = response

        update = self._update()
        progress = []
        with patch("update_service.urlopen", return_value=response):
            installer_path = download_installer(
                update,
                progress.append,
                lambda: False,
            )
        try:
            with installer_path.open("rb") as installer:
                self.assertEqual(installer.read(), self.installer_bytes)
            self.assertEqual(progress, [100])
        finally:
            installer_path.unlink(missing_ok=True)

    def _update(self):
        with patch(
            "update_service.urlopen",
            return_value=self._release_response(),
        ):
            return check_for_update(
                "DharshanPalani/flutter_toolkit",
                "1.0.0",
            )


if __name__ == "__main__":
    unittest.main()
