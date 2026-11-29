import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app_config import get_logo_path
from build_icon import create_application_icon


class TestBuildIcon(unittest.TestCase):
    def test_application_icon_is_a_transparent_multisize_windows_icon(self):
        sizes = [16, 24, 32, 48, 64, 128, 256]
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_path = create_application_icon(
                get_logo_path(),
                Path(temporary_directory) / "FlutterToolkit.ico",
            )

            with Image.open(output_path) as icon:
                self.assertEqual(icon.format, "ICO")
                self.assertEqual(icon.size, (256, 256))
                self.assertEqual(icon.mode, "RGBA")
                self.assertEqual(
                    set(icon.ico.sizes()),
                    {(size, size) for size in sizes},
                )


if __name__ == "__main__":
    unittest.main()
