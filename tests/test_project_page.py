import os
import sys
import unittest

from PySide6.QtWidgets import QApplication

from ui.pages.projects import ProjectPage


class TestProjectPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_project_actions_appear_for_selected_project_and_reload_tracks_run(self):
        page = ProjectPage()
        self.assertTrue(page.action_container.isHidden())

        page.set_project({
            "name": "sample_app",
            "path": r"D:\projects\sample_app",
            "platforms": ["android"],
        })
        self.assertFalse(page.action_container.isHidden())
        self.assertFalse(page.reload_button.isEnabled())

        page.set_running(True, True)
        self.assertEqual(page.run_button.text(), "Stop Project")
        self.assertTrue(page.reload_button.isEnabled())
        self.assertFalse(page.create_button.isEnabled())
        self.assertFalse(page.choose_button.isEnabled())

        page.set_running(False, False)
        self.assertEqual(page.run_button.text(), "Run Project")
        self.assertFalse(page.reload_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
