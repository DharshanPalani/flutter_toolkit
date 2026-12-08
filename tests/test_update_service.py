import hashlib
import io
import json
import ssl
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from update_service import _ssl_contexts, check_for_update, download_installer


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

    def test_ssl_contexts_use_the_system_trust_store_first(self):
        contexts = _ssl_contexts()
        self.assertTrue(contexts)
        self.assertIsInstance(contexts[0], ssl.SSLContext)
        # Certificate verification must never be disabled.
        self.assertEqual(contexts[0].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(contexts[0].check_hostname)

    def test_check_for_update_retries_with_the_next_ca_bundle(self):
        certificate_error = ssl.SSLCertVerificationError(
            1,
            "certificate verify failed: unable to get local issuer certificate",
        )
        with patch(
            "update_service._ssl_contexts",
            return_value=[ssl.create_default_context(), ssl.create_default_context()],
        ), patch(
            "update_service.urlopen",
            side_effect=[certificate_error, self._release_response()],
        ) as mocked_urlopen:
            update = check_for_update(
                "DharshanPalani/flutter_toolkit",
                "1.0.0",
            )

        self.assertIsNotNone(update)
        self.assertEqual(update.version, "1.1.0")
        self.assertEqual(mocked_urlopen.call_count, 2)

    def test_check_for_update_retries_when_error_is_wrapped_in_urlerror(self):
        certificate_error = ssl.SSLCertVerificationError(
            1,
            "certificate verify failed: unable to get local issuer certificate",
        )
        with patch(
            "update_service._ssl_contexts",
            return_value=[ssl.create_default_context(), ssl.create_default_context()],
        ), patch(
            "update_service.urlopen",
            side_effect=[URLError(certificate_error), self._release_response()],
        ):
            update = check_for_update(
                "DharshanPalani/flutter_toolkit",
                "1.0.0",
            )

        self.assertIsNotNone(update)

    def test_check_for_update_reports_actionable_certificate_error(self):
        certificate_error = ssl.SSLCertVerificationError(
            1,
            "certificate verify failed: unable to get local issuer certificate",
        )
        with patch(
            "update_service._ssl_contexts",
            return_value=[ssl.create_default_context()],
        ), patch(
            "update_service.urlopen",
            side_effect=certificate_error,
        ):
            with self.assertRaises(RuntimeError) as context:
                check_for_update(
                    "DharshanPalani/flutter_toolkit",
                    "1.0.0",
                )

        message = str(context.exception)
        self.assertIn("certificate", message.lower())
        self.assertIn("GitHub releases", message)


if __name__ == "__main__":
    unittest.main()
