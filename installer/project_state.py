import json
import os
from pathlib import Path

from installer.project_manager import (
    ANDROID_PROJECT_TYPE,
    FLUTTER_PROJECT_TYPE,
    SUPPORTED_PROJECT_TYPES,
    detect_project_platforms,
    is_flutter_project,
    is_native_android_project,
    read_android_identifier,
    validate_project_folder,
)

PROJECT_STATE_VERSION = 1
PROJECT_STATE_DIRECTORY = "FlutterToolkit"
PROJECT_STATE_FILENAME = "projects.json"


def get_project_state_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        appdata = str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / PROJECT_STATE_DIRECTORY / PROJECT_STATE_FILENAME


def _project_key(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _empty_state() -> dict:
    return {
        "version": PROJECT_STATE_VERSION,
        "projects": {},
        "active_project": None,
    }


def _read_state() -> dict:
    state_path = get_project_state_path()
    if not state_path.is_file():
        return _empty_state()

    with state_path.open("r", encoding="utf-8") as handle:
        state = json.load(handle)
    if not isinstance(state, dict) or state.get("version") != PROJECT_STATE_VERSION:
        raise ValueError(f"Unsupported project state version in {state_path}.")

    projects = state.get("projects")
    active_project = state.get("active_project")
    if not isinstance(projects, dict) or (
        active_project is not None and not isinstance(active_project, str)
    ):
        raise ValueError(f"Invalid project state structure in {state_path}.")

    for project in projects.values():
        if (
            not isinstance(project, dict)
            or not isinstance(project.get("path"), str)
            or not isinstance(project.get("name"), str)
            or not isinstance(project.get("platforms"), list)
            or any(not isinstance(platform, str) for platform in project["platforms"])
        ):
            raise ValueError(f"Invalid project record in {state_path}.")

        project_type = project.get("type", FLUTTER_PROJECT_TYPE)
        if not isinstance(project_type, str) or project_type not in SUPPORTED_PROJECT_TYPES:
            raise ValueError(f"Invalid project type in {state_path}.")
        project["type"] = project_type

        android_identifier = project.get("android_identifier")
        if android_identifier is not None and not isinstance(android_identifier, str):
            raise ValueError(f"Invalid Android application id in {state_path}.")
    if active_project is not None and active_project not in projects:
        raise ValueError(f"Active project is not present in {state_path}.")
    return state


def _write_state(state: dict):
    state_path = get_project_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = state_path.with_suffix(".tmp")
    with temporary_path.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2)
        handle.write("\n")
    os.replace(temporary_path, state_path)


def save_project(
    path: str | Path,
    platforms: list[str],
    project_type: str | None = None,
    android_identifier: str | None = None,
) -> dict:
    """Save a Flutter or native Android project and make it the active project."""
    project_path = Path(os.path.abspath(str(path)))
    resolved_type = validate_project_folder(project_path, project_type)

    project = {
        "name": project_path.name,
        "path": str(project_path),
        "type": resolved_type,
        "platforms": list(dict.fromkeys(platforms or detect_project_platforms(project_path))),
    }
    if resolved_type == ANDROID_PROJECT_TYPE:
        project["android_identifier"] = android_identifier or read_android_identifier(project_path)

    state = _read_state()
    key = _project_key(project_path)
    state["projects"][key] = project
    state["active_project"] = key
    _write_state(state)
    return project


def is_project_available(project: dict) -> bool:
    """Return True when the saved project folder still holds the expected files."""
    project_path = Path(project.get("path", ""))
    if not project_path.is_dir():
        return False
    if project.get("type", FLUTTER_PROJECT_TYPE) == ANDROID_PROJECT_TYPE:
        return is_native_android_project(project_path)
    return is_flutter_project(project_path)


def get_active_project() -> dict | None:
    state = _read_state()
    active_key = state["active_project"]
    if active_key is None:
        return None

    project = state["projects"][active_key]
    if not is_project_available(project):
        return None
    return project


def get_projects() -> list[dict]:
    state = _read_state()
    return list(reversed(list(state["projects"].values())))
