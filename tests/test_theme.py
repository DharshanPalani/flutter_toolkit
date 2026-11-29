import unittest

from ui.theme import dark_stylesheet


class TestTheme(unittest.TestCase):
    def test_dark_stylesheet_changes_surface_text_and_border_colors(self):
        stylesheet = """
            QWidget {
                background-color: #FFFFFF;
                color: #242424;
                border: 1px solid #E5E7EB;
                selection-background-color: #EAF2FF;
            }
            QPushButton {
                background-color: #2563EB;
                color: #FFFFFF;
            }
        """

        dark = dark_stylesheet(stylesheet)

        self.assertIn("background-color: #1F1F23;", dark)
        self.assertIn("color: #E4E4E7;", dark)
        self.assertIn("border: 1px solid #3F3F46;", dark)
        self.assertIn("selection-background-color: #24364F;", dark)
        self.assertIn("background-color: #2563EB;", dark)
        self.assertIn("color: #FFFFFF;", dark)


if __name__ == "__main__":
    unittest.main()
