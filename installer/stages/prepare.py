
from pathlib import Path


def run(config: dict, on_progress=None) -> dict:
    root = Path(config["root_path"])

    directories = {
        "root": root,
        "flutter": root / "flutter",
        "android": root / "android-sdk",
        "cache": root / "cache",
        "temp": root / "temp"
    }

    created = []

    try:
        total = len(directories)
        for index, (name, path) in enumerate(directories.items(), start=1):
            if on_progress:
                pct = int((index - 1) / total * 100)
                on_progress(f"Preparing {name} directory...", pct)

            path.mkdir(parents=True, exist_ok=True)

            if not path.is_dir():
                raise RuntimeError(
                    f"Invalid directory: {path}"
                )

            test_file = path / ".installer_write_test"
            test_file.write_text("test", encoding="utf-8")
            test_file.unlink()

            created.append(str(path))

        if on_progress:
            on_progress("Installation directories verified.", 100)

        return {
            "success": True,
            "message": "Installation directories are ready.",
            "data": {
                "root": str(root),
                "flutter": str(directories["flutter"]),
                "android": str(directories["android"]),
                "cache": str(directories["cache"]),
                "temp": str(directories["temp"])
            }
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {
                "directories": created
            }
        }
