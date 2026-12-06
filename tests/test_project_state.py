import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from installer import project_state


def create_native_android_project(root: Path, name: str = "sample_android") -> Path:
    """Create the minimal files that make a folder look like a native Android project."""
    project_path = root / name
    (project_path / "app").mkdir(parents=True)
    (project_path / "settings.gradle.kts").write_text(
        f'rootProject.name = "{name}"\n', encoding="utf-8"
    )
    (project_path / "gradlew.bat").write_text("@rem wrapper\n", encoding="utf-8")
    (project_path / "app" / "build.gradle.kts").write_text(
        "android {\n"
        f'    namespace = "com.example.{name}"\n'
        "    defaultConfig {\n"
        f'        applicationId = "com.example.{name}"\n'
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    return project_path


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
                self.assertEqual(saved["type"], "flutter")
                self.assertNotIn("android_identifier", saved)
                self.assertEqual(project_state.get_active_project(), saved)
                self.assertEqual(project_state.get_projects(), [saved])

                state = json.loads(project_state.get_project_state_path().read_text(encoding="utf-8"))
                self.assertEqual(state["active_project"], os.path.normcase(os.path.abspath(project_path)))
                self.assertEqual(list(state["projects"].values()), [saved])

    def test_saves_native_android_projects_with_their_application_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            project_path = create_native_android_project(Path(tmp))

            with patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False):
                saved = project_state.save_project(str(project_path), [])

                self.assertEqual(saved["name"], "sample_android")
                self.assertEqual(saved["type"], "android")
                self.assertEqual(saved["platforms"], ["android"])
                self.assertEqual(saved["android_identifier"], "com.example.sample_android")
                self.assertEqual(project_state.get_active_project(), saved)
                self.assertTrue(project_state.is_project_available(saved))

                (project_path / "gradlew.bat").unlink()

                self.assertFalse(project_state.is_project_available(saved))
                self.assertIsNone(project_state.get_active_project())
                self.assertEqual(project_state.get_projects(), [saved])

    def test_legacy_records_without_a_type_are_treated_as_flutter_projects(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = Path(tmp) / "appdata"
            project_path = Path(tmp) / "sample_app"
            project_path.mkdir()
            (project_path / "pubspec.yaml").write_text("name: sample_app\n", encoding="utf-8")
            state_path = appdata / "FlutterToolkit" / "projects.json"
            state_path.parent.mkdir(parents=True)
            state_path.write_text(
                json.dumps(
                    {
                        "version": project_state.PROJECT_STATE_VERSION,
                        "projects": {
                            os.path.normcase(str(project_path)): {
                                "name": "sample_app",
                                "path": str(project_path),
                                "platforms": ["android"],
                            }
                        },
                        "active_project": os.path.normcase(str(project_path)),
                    }
                ),
                encoding="utf-8",
            )

            with patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False):
                projects = project_state.get_projects()

                self.assertEqual([project["type"] for project in projects], ["flutter"])
                self.assertEqual(project_state.get_active_project(), projects[0])

    def test_rejects_non_flutter_project_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {"APPDATA": str(Path(tmp) / "appdata")},
                clear=False,
            ):
                with self.assertRaisesRegex(ValueError, "Not a Flutter or native Android project"):
                    project_state.save_project(tmp, ["android"])


if __name__ == "__main__":
    unittest.main()
