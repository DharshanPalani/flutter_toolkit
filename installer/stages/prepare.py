from pathlib import Path

from installer import env_manager, gradle_config
from installer.logger import configure_logging, get_logger


def run(config: dict, on_progress=None) -> dict:
    paths = env_manager.resolve_install_paths(config["root_path"])
    created = []

    try:
        # Ensure root and logs directories exist before initializing file logging
        paths["root"].mkdir(parents=True, exist_ok=True)
        paths["logs"].mkdir(parents=True, exist_ok=True)
        log_path = configure_logging(paths["root"])
        logger = get_logger()

        total = len(paths)
        for index, (name, path) in enumerate(paths.items(), start=1):
            if on_progress:
                pct = int((index - 1) / total * 70)
                on_progress(f"Preparing {name} directory...", pct)

            path.mkdir(parents=True, exist_ok=True)
            if not path.is_dir():
                raise RuntimeError(f"Invalid directory: {path}")

            test_file = path / ".installer_write_test"
            test_file.write_text("test", encoding="utf-8")
            test_file.unlink()
            created.append(str(path))

        if on_progress:
            on_progress("Inspecting existing environment and installations...", 75)

        existing_env = env_manager.inspect_existing_environment(paths)
        existing_installs = env_manager.detect_existing_installations(paths)
        conflicts = [
            f"{var}: '{info['effective_expanded']}' -> '{info['target']}'"
            for var, info in existing_env.items()
            if info.get("conflicts")
        ]
        if conflicts:
            logger.info("Existing environment variables differ from target root: %s", "; ".join(conflicts))

        # Apply RAM-aware Gradle user home defaults without overwriting safe existing config
        if on_progress:
            on_progress("Configuring RAM-aware Gradle User Home defaults...", 85)
        gradle_res = gradle_config.configure_gradle_properties(paths["gradle_home"] / "gradle.properties")

        if config.get("configure_env", False):
            if on_progress:
                on_progress("Configuring centralized environment variables...", 92)
            env_manager.configure_managed_env(paths, persist=True)

        if on_progress:
            on_progress("Installation directories verified.", 100)

        msg = "Installation directories are ready."
        if conflicts:
            msg = f"Installation directories ready (updating {len(conflicts)} existing env variable(s))."

        data = {key: str(val) for key, val in paths.items()}
        data.update({
            "log_file": str(log_path),
            "existing_env": existing_env,
            "existing_installations": existing_installs,
            "env_conflicts": conflicts,
            "gradle_config": gradle_res,
        })

        return {
            "success": True,
            "message": msg,
            "data": data,
        }

    except PermissionError as error:
        return {
            "success": False,
            "message": f"Permission denied preparing installation directories: {error}",
            "data": {"directories": created},
        }
    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {"directories": created},
        }
