import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from installer import project_state


class TestProjectState(unittest.TestCase):
    def test_saves_and_restores_active_project_under_appdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            project_path = Path(tmp) / "sample_app"
            project_path.mkdir()
            (project_path / "pubspec.yaml").write_text("name: sample_app\n", encoding="utf-8")

            with patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False):
                saved = project_state.save_project(str(project_path), ["android"])

                self.assertEqual(saved["name"], "sample_app")
                self.assertEqual(project_state.get_active_project(), saved)
                self.assertEqual(project_state.get_projects(), [saved])

                state = json.loads(project_state.get_project_state_path().read_text(encoding="utf-8"))
                self.assertEqual(state["active_project"], os.path.normcase(os.path.abspath(project_path)))
                self.assertEqual(list(state["projects"].values()), [saved])

    def test_rejects_non_flutter_project_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {"APPDATA": str(Path(tmp) / "appdata")},
                clear=False,
            ):
                with self.assertRaisesRegex(ValueError, "Not a Flutter project"):
                    project_state.save_project(tmp, ["android"])


if __name__ == "__main__":
    unittest.main()
