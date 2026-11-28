import json
import os
import shutil
from pathlib import Path

import winreg

STATE_DIRECTORY = "FlutterToolkit"
STATE_FILENAME = "install_state.json"
STATE_VERSION = 1


def get_state_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        appdata = str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / STATE_DIRECTORY / STATE_FILENAME


def _empty_state() -> dict:
    return {
        "version": STATE_VERSION,
        "installations": {},
        "active_installation": None,
        "environment": {
            "variables": {},
            "path_entries": {},
            "original_path": None,
            "process_path_original": None,
        },
    }


def _read_state(required: bool = False) -> dict:
    state_path = get_state_path()
    if not state_path.exists():
        if required:
            raise FileNotFoundError(f"No installer state file found at {state_path}.")
        return _empty_state()

    with state_path.open("r", encoding="utf-8") as handle:
        state = json.load(handle)
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION:
        raise ValueError(f"Unsupported installer state version in {state_path}.")
    installations = state.get("installations")
    active_installation = state.get("active_installation")
    environment = state.get("environment")
    if not isinstance(installations, dict) or not isinstance(environment, dict):
        raise ValueError(f"Invalid installer state structure in {state_path}.")
    if active_installation is not None and (
        not isinstance(active_installation, str)
        or active_installation not in installations
    ):
        raise ValueError(f"Invalid active installation in {state_path}.")
    for installation in installations.values():
        if (
            not isinstance(installation, dict)
            or not isinstance(installation.get("root_path"), str)
            or not isinstance(installation.get("paths"), dict)
            or any(
                not isinstance(name, str) or not isinstance(path, str)
                for name, path in installation["paths"].items()
            )
            or not isinstance(installation.get("created_directories"), list)
            or any(not isinstance(path, str) for path in installation["created_directories"])
            or (
                "completed" in installation
                and not isinstance(installation["completed"], bool)
            )
        ):
            raise ValueError(f"Invalid installation record in {state_path}.")
        known_paths = {
            _path_key(path)
            for path in installation["paths"].values()
            if isinstance(path, str)
        }
        if any(_path_key(path) not in known_paths for path in installation["created_directories"]):
            raise ValueError(f"Installation record contains an unrecognized directory in {state_path}.")
    if (
        not isinstance(environment.get("variables"), dict)
        or not isinstance(environment.get("path_entries"), dict)
    ):
        raise ValueError(f"Invalid environment record in {state_path}.")
    return state


def _write_state(state: dict):
    state_path = get_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = state_path.with_suffix(".tmp")
    with temporary_path.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2)
        handle.write("\n")
    os.replace(temporary_path, state_path)


def _path_key(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _is_within(path: Path, parent: Path) -> bool:
    try:
        common = os.path.commonpath((str(path), str(parent)))
        return os.path.normcase(common) == os.path.normcase(str(parent))
    except ValueError:
        return False


def begin_install(root_path: str | Path):
    """Persist install paths and the folders that did not exist before installation."""
    from installer import env_manager

    paths = env_manager.resolve_install_paths(root_path)
    root = paths["root"]
    root_key = _path_key(root)
    state = _read_state()
    prior = state["installations"].get(root_key, {})
    created_directories = list(prior.get("created_directories", []))
    tracked = [Path(path) for path in created_directories]

    for path in paths.values():
        if path.exists() or any(_is_within(path, existing) for existing in tracked):
            continue
        if path == Path(path.anchor):
            continue
        created_directories.append(str(path))
        tracked.append(path)

    state["installations"][root_key] = {
        "root_path": str(root),
        "paths": {name: str(path) for name, path in paths.items()},
        "created_directories": created_directories,
        "completed": False,
    }
    _write_state(state)


def mark_installation_complete(root_path: str | Path):
    """Persist that the final installation verification passed."""
    root_key = _path_key(root_path)
    state = _read_state(required=True)
    installation = state["installations"].get(root_key)
    if installation is None:
        raise ValueError(f"No installation record found for {root_path}.")

    installation["completed"] = True
    state["active_installation"] = root_key
    _write_state(state)


def is_installation_complete(root_path: str | Path | None = None) -> bool:
    """Check the recorded installation status and essential installed files."""
    state_path = get_state_path()
    if not state_path.is_file():
        return False

    state = _read_state(required=True)
    if root_path is None:
        installations = state["installations"].values()
    else:
        installation = state["installations"].get(_path_key(root_path))
        installations = [installation] if installation is not None else []

    return any(_installation_has_required_files(item) for item in installations)


def get_completed_installation() -> dict | None:
    """Return a completed installation record suitable for project tooling."""
    state_path = get_state_path()
    if not state_path.is_file():
        return None

    state = _read_state(required=True)
    active_installation = state.get("active_installation")
    if active_installation is not None:
        installation = state["installations"].get(active_installation)
        if installation and _installation_has_required_files(installation):
            return {
                **installation,
                "environment": state["environment"],
            }

    for installation in state["installations"].values():
        if _installation_has_required_files(installation):
            return {
                **installation,
                "environment": state["environment"],
            }
    return None


def _installation_has_required_files(installation: dict) -> bool:
    if "completed" in installation and not installation["completed"]:
        return False

    paths = installation["paths"]
    flutter_dir = Path(paths.get("flutter", Path(installation["root_path"]) / "flutter"))
    android_dir = Path(paths.get("android", Path(installation["root_path"]) / "android-sdk"))
    required_files = (
        flutter_dir / "bin" / "flutter.bat",
        android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat",
        android_dir / "platform-tools" / "adb.exe",
    )
    if not all(path.is_file() for path in required_files):
        return False

    for package_directory in ("platforms", "build-tools", "ndk"):
        directory = android_dir / package_directory
        if not directory.is_dir() or not any(directory.iterdir()):
            return False
    return True


def record_environment_changes(env_vars: dict[str, str], path_additions: list[str]):
    """Save original user environment values and the values/entries managed by the installer."""
    from installer import env_manager

    state_path = get_state_path()
    if not state_path.is_file():
        return

    state = _read_state(required=True)
    environment = state["environment"]
    registry_values = env_manager.read_registry_env("user")
    registry_lookup = {name.upper(): value for name, value in registry_values.items()}
    variables = environment["variables"]

    for name, value in env_vars.items():
        name_key = name.upper()
        if name_key not in variables:
            original = registry_lookup.get(name_key)
            variables[name_key] = {
                "name": name,
                "original": (
                    {"present": True, "value": original[0], "type": original[1]}
                    if original
                    else {"present": False}
                ),
                "process_original": {
                    "present": name in os.environ,
                    "value": os.environ.get(name, ""),
                },
            }
        variables[name_key]["installed"] = value

    if path_additions and environment["original_path"] is None:
        original_path = registry_lookup.get("PATH")
        environment["original_path"] = (
            {"present": True, "value": original_path[0], "type": original_path[1]}
            if original_path
            else {"present": False}
        )
        environment["process_path_original"] = {
            "present": "PATH" in os.environ,
            "value": os.environ.get("PATH", ""),
        }

    original_user_path = ""
    if environment["original_path"] and environment["original_path"]["present"]:
        original_user_path = environment["original_path"]["value"]
    original_entries = {
        env_manager.normalize_win_path(item)
        for item in original_user_path.split(";")
        if item.strip()
    }

    for entry in path_additions:
        entry_key = env_manager.normalize_win_path(entry)
        if entry_key and entry_key not in original_entries:
            environment["path_entries"].setdefault(entry_key, entry)

    _write_state(state)


def _matches_installed(current: str, installed: str) -> bool:
    from installer import env_manager

    return env_manager.normalize_win_path(current) == env_manager.normalize_win_path(installed)


def _restore_environment(environment: dict) -> list[str]:
    from installer import env_manager

    variables = environment["variables"]
    path_entries = environment["path_entries"]
    if not variables and not path_entries:
        return []

    restored = []
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        "Environment",
        0,
        winreg.KEY_READ | winreg.KEY_WRITE,
    ) as key:
        for record in variables.values():
            name = record["name"]
            installed = record.get("installed")
            try:
                current, _ = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                continue
            if installed is None or not _matches_installed(str(current), installed):
                continue

            original = record["original"]
            if original["present"]:
                winreg.SetValueEx(key, name, 0, original["type"], original["value"])
            else:
                winreg.DeleteValue(key, name)
            restored.append(name)

        if path_entries:
            try:
                current_path, current_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                current_path, current_type = "", winreg.REG_EXPAND_SZ

            owned_entries = set(path_entries)
            remaining = [
                item.strip()
                for item in str(current_path).split(";")
                if item.strip()
                and env_manager.normalize_win_path(item) not in owned_entries
            ]
            updated_path = ";".join(remaining)
            if updated_path != str(current_path):
                original_path = environment["original_path"] or {"present": False}
                if not updated_path and not original_path["present"]:
                    try:
                        winreg.DeleteValue(key, "Path")
                    except FileNotFoundError:
                        pass
                else:
                    value_type = current_type
                    if original_path["present"] and not remaining:
                        value_type = original_path["type"]
                    winreg.SetValueEx(key, "Path", 0, value_type, updated_path)
                restored.append("Path entries")

    for record in variables.values():
        name = record["name"]
        installed = record.get("installed")
        current = os.environ.get(name)
        if current is None or installed is None or not _matches_installed(current, installed):
            continue
        original = record["process_original"]
        if original["present"]:
            os.environ[name] = original["value"]
        else:
            os.environ.pop(name, None)

    if path_entries:
        current_path = os.environ.get("PATH", "")
        owned_entries = set(path_entries)
        remaining = [
            item.strip()
            for item in current_path.split(";")
            if item.strip()
            and env_manager.normalize_win_path(item) not in owned_entries
        ]
        process_path_original = environment["process_path_original"] or {"present": True}
        if not remaining and not process_path_original["present"]:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = ";".join(remaining)

    env_manager._broadcast_env_change()
    return restored


def reset_installation() -> dict:
    """Restore installer-managed user environment values and remove installer-created folders."""
    from installer import env_manager

    state = _read_state(required=True)
    restored_environment = _restore_environment(state["environment"])
    removed_directories = []
    errors = []

    installations = sorted(
        state["installations"].values(),
        key=lambda item: len(Path(item["root_path"]).parts),
    )
    targets = []
    for installation in installations:
        root = Path(os.path.abspath(installation["root_path"]))
        if root == Path(root.anchor):
            errors.append(f"Refusing to remove a filesystem root: {root}")
            continue
        for raw_path in installation["created_directories"]:
            target = Path(os.path.abspath(raw_path))
            if not _is_within(target, root):
                errors.append(f"Refusing to remove a path outside its installation root: {target}")
                continue
            targets.append((root, target))

    targets.sort(key=lambda item: len(item[1].parts))
    removed_keys = set()
    for root, target in targets:
        target_key = _path_key(target)
        if target_key in removed_keys or any(
            _is_within(target, Path(removed)) for removed in removed_keys
        ):
            continue
        if not target.exists() and not target.is_symlink():
            removed_keys.add(target_key)
            continue
        try:
            if target.is_symlink():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                errors.append(f"Expected a directory but found a file: {target}")
                continue
            removed_directories.append(str(target))
            removed_keys.add(target_key)
        except OSError as error:
            errors.append(f"Could not remove {target}: {error}")

    if errors:
        raise RuntimeError("Reset was incomplete:\n" + "\n".join(errors))

    state_path = get_state_path()
    state_path.unlink()
    if not any(state_path.parent.iterdir()):
        state_path.parent.rmdir()

    return {
        "environment": restored_environment,
        "directories": removed_directories,
    }
