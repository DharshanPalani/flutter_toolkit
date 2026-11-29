import unittest

from app_config import get_logo_path


class TestAppConfig(unittest.TestCase):
    def test_logo_path_resolves_from_application_configuration(self):
        logo_path = get_logo_path()

        self.assertTrue(logo_path.is_file())
        self.assertEqual(logo_path.name, "flutter_logo.png")


if __name__ == "__main__":
    unittest.main()
