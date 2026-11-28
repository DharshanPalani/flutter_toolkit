import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

from installer.common import (
    download_file,
    merge_path_entries,
    move_directory_contents,
    safe_extract_zip,
    set_user_env,
    verify_file_checksum,
)

FLUTTER_RELEASES_URL = (
    "https://storage.googleapis.com/flutter_infra_release/releases/releases_windows.json"
)


def parse_flutter_metadata(data: dict) -> dict:
    """Extract the current stable Windows Flutter SDK archive URL and SHA-256."""
    base_url = (data.get("base_url") or "").rstrip("/")
    stable_hash = (data.get("current_release") or {}).get("stable")

    if not base_url or not stable_hash:
        raise RuntimeError("Invalid Flutter release metadata: missing base_url or stable hash.")

    for release in data.get("releases", []):
        if release.get("hash") == stable_hash and release.get("channel") == "stable":
            archive = (release.get("archive") or "").lstrip("/")
            sha256 = (release.get("sha256") or "").strip().lower()
            if not archive or not sha256:
                continue

            return {
                "url": f"{base_url}/{archive}",
                "filename": Path(archive).name,
                "version": release.get("version", ""),
                "dart_sdk_version": release.get("dart_sdk_version", ""),
                "checksum": sha256,
                "checksum_type": "sha256",
            }

    raise RuntimeError("Could not find the current stable Windows Flutter release in metadata.")


def fetch_flutter_metadata(index_url: str = FLUTTER_RELEASES_URL, timeout: int = 30) -> dict:
    """Fetch official Windows Flutter release metadata dynamically."""
    request = urllib.request.Request(
        index_url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return parse_flutter_metadata(payload)


def find_git_dir() -> str | None:
    """Find Git for Windows bin/cmd directory if Git is installed."""
    git_exe = shutil.which("git")
    if git_exe:
        return str(Path(git_exe).resolve().parent)

    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "cmd",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Git" / "cmd",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Git" / "cmd",
    ]
    for candidate in candidates:
        if (candidate / "git.exe").is_file():
            return str(candidate)
    return None


def _run_flutter_command(flutter_bat: Path, args: list[str], env: dict, on_progress=None, pct: int = 90):
    """Run a Flutter CLI command without blocking output."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        [str(flutter_bat), *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=creationflags,
    )

    recent_lines = []
    if process.stdout:
        for raw_line in process.stdout:
            line = raw_line.strip()
            if not line:
                continue
            recent_lines.append(line)
            if len(recent_lines) > 15:
                recent_lines.pop(0)
            if on_progress:
                on_progress(line[:90], pct)

    return_code = process.wait()
    if return_code != 0:
        details = " | ".join(recent_lines[-5:]) if recent_lines else f"Exit code {return_code}"
        raise RuntimeError(f"flutter {' '.join(args)} failed: {details}")


def configure_flutter_env(flutter_dir: Path):
    """Add Flutter bin directory to User PATH without overwriting existing entries."""
    set_user_env(path_additions=[str(flutter_dir / "bin")])


def run(config: dict, on_progress=None) -> dict:
    """Download, verify, extract, and configure the stable Flutter SDK."""
    root = Path(config["root_path"])
    flutter_dir = Path(config.get("flutter", root / "flutter"))
    android_dir = Path(config.get("android", root / "android-sdk"))
    cache_dir = Path(config.get("cache", root / "cache"))
    temp_dir = Path(config.get("temp", root / "temp"))

    flutter_bat = flutter_dir / "bin" / "flutter.bat"
    extract_dir = temp_dir / "flutter_extract"
    part_path = None
    reused = flutter_bat.is_file()

    try:
        if reused:
            if on_progress:
                on_progress("Existing Flutter SDK found; reusing.", 80)
        else:
            if on_progress:
                on_progress("Fetching latest stable Flutter release metadata...", 5)

            meta = fetch_flutter_metadata()
            cached_zip = cache_dir / meta["filename"]
            part_path = temp_dir / f"{meta['filename']}.part"

            if verify_file_checksum(cached_zip, meta["checksum"], meta["checksum_type"]):
                if on_progress:
                    on_progress(f"Using verified cached Flutter {meta['version']} archive.", 70)
            else:
                download_file(
                    meta["url"],
                    part_path,
                    label=f"Flutter {meta['version']}",
                    on_progress=on_progress,
                )

                if on_progress:
                    on_progress("Verifying Flutter SDK archive checksum...", 75)

                if not verify_file_checksum(part_path, meta["checksum"], meta["checksum_type"]):
                    raise RuntimeError("Downloaded Flutter SDK archive failed SHA-256 verification.")

                cache_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(part_path), str(cached_zip))

            if on_progress:
                on_progress("Extracting Flutter SDK (this may take a moment)...", 80)

            if extract_dir.exists():
                shutil.rmtree(extract_dir, ignore_errors=True)
            extract_dir.mkdir(parents=True, exist_ok=True)

            safe_extract_zip(cached_zip, extract_dir)

            source_dir = extract_dir / "flutter"
            if not (source_dir / "bin" / "flutter.bat").is_file():
                raise RuntimeError("Extracted archive did not contain flutter/bin/flutter.bat.")

            move_directory_contents(source_dir, flutter_dir)

        if not flutter_bat.is_file():
            raise RuntimeError("Flutter installation verification failed: flutter.bat is missing.")

        if on_progress:
            on_progress("Configuring Flutter Android SDK path...", 90)

        env = os.environ.copy()
        path_extras = [str(flutter_dir / "bin")]
        git_dir = find_git_dir()
        if git_dir:
            path_extras.append(git_dir)
        env["PATH"] = merge_path_entries(env.get("PATH", ""), path_extras)
        env["ANDROID_HOME"] = str(android_dir)
        env["ANDROID_SDK_ROOT"] = str(android_dir)

        if not git_dir:
            raise RuntimeError("Git for Windows is required by Flutter CLI, but git.exe was not found.")

        _run_flutter_command(
            flutter_bat,
            ["config", "--android-sdk", str(android_dir)],
            env=env,
            on_progress=on_progress,
            pct=92,
        )

        if config.get("configure_env", True):
            if on_progress:
                on_progress("Adding Flutter to User PATH...", 96)
            configure_flutter_env(flutter_dir)

        if on_progress:
            on_progress("Flutter SDK installed and configured.", 100)

        return {
            "success": True,
            "message": (
                "Existing Flutter SDK configured successfully."
                if reused
                else "Flutter SDK installed and configured successfully."
            ),
            "data": {
                "flutter": str(flutter_dir),
                "flutter_bin": str(flutter_dir / "bin"),
                "flutter_bat": str(flutter_bat),
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {},
        }
    finally:
        if part_path and part_path.exists():
            part_path.unlink(missing_ok=True)
        if extract_dir.exists():
            shutil.rmtree(extract_dir, ignore_errors=True)
