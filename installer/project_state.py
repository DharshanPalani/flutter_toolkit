import json
import os
from pathlib import Path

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


def save_project(path: str | Path, platforms: list[str]) -> dict:
    project_path = Path(os.path.abspath(str(path)))
    if not (project_path / "pubspec.yaml").is_file():
        raise ValueError(f"Not a Flutter project: {project_path}")

    project = {
        "name": project_path.name,
        "path": str(project_path),
        "platforms": list(dict.fromkeys(platforms)),
    }
    state = _read_state()
    key = _project_key(project_path)
    state["projects"][key] = project
    state["active_project"] = key
    _write_state(state)
    return project


def get_active_project() -> dict | None:
    state = _read_state()
    active_key = state["active_project"]
    if active_key is None:
        return None

    project = state["projects"][active_key]
    project_path = Path(project["path"])
    if not project_path.is_dir() or not (project_path / "pubspec.yaml").is_file():
        return None
    return project


def get_projects() -> list[dict]:
    state = _read_state()
    return list(reversed(list(state["projects"].values())))
