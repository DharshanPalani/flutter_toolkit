import re
from pathlib import Path

from installer.common import format_batch_command

SUPPORTED_FLUTTER_PLATFORMS = ("android",)
KNOWN_FLUTTER_PLATFORMS = (
    "android",
    "ios",
    "web",
    "windows",
    "macos",
    "linux",
)

_PROJECT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def validate_project_name(name: str) -> str:
    cleaned = name.strip()
    if not _PROJECT_NAME_RE.fullmatch(cleaned):
        raise ValueError(
            "Project names must start with a lowercase letter and contain only "
            "lowercase letters, numbers, and underscores."
        )
    return cleaned


def detect_project_platforms(project_path: str | Path) -> list[str]:
    path = Path(project_path)
    return [
        platform
        for platform in KNOWN_FLUTTER_PLATFORMS
        if (path / platform).is_dir()
    ]


def flutter_create_command(
    flutter_bat: str | Path,
    target_path: str | Path,
    project_name: str,
    platforms: tuple[str, ...] | list[str] = SUPPORTED_FLUTTER_PLATFORMS,
) -> tuple[str, str]:
    name = validate_project_name(project_name)
    selected_platforms = tuple(dict.fromkeys(platforms))
    if not selected_platforms or any(
        platform not in KNOWN_FLUTTER_PLATFORMS
        for platform in selected_platforms
    ):
        raise ValueError("Select one or more supported Flutter platforms.")

    command = format_batch_command([
        str(flutter_bat),
        "create",
        "--platforms",
        ",".join(selected_platforms),
        "--project-name",
        name,
        str(Path(target_path)),
    ])
    return "cmd.exe", f'/d /s /c "{command}"'


def flutter_run_command(
    flutter_bat: str | Path,
    device_id: str,
) -> tuple[str, str]:
    command = format_batch_command([
        str(flutter_bat),
        "run",
        "-d",
        device_id,
    ])
    return "cmd.exe", f'/d /s /c "{command}"'


def vscode_open_command(
    vscode_cmd: str | Path,
    project_path: str | Path,
) -> tuple[str, str]:
    command = format_batch_command([
        str(vscode_cmd),
        "--new-window",
        str(project_path),
    ])
    return "cmd.exe", f'/d /s /c "{command}"'
