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

FLUTTER_PROJECT_TYPE = "flutter"
ANDROID_PROJECT_TYPE = "android"
SUPPORTED_PROJECT_TYPES = (FLUTTER_PROJECT_TYPE, ANDROID_PROJECT_TYPE)
PROJECT_TYPE_LABELS = {
    FLUTTER_PROJECT_TYPE: "Flutter app",
    ANDROID_PROJECT_TYPE: "Native Android app (Java)",
}

_PROJECT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")

_ANDROID_SETTINGS_FILES = ("settings.gradle.kts", "settings.gradle")
_ANDROID_WRAPPER_FILES = ("gradlew.bat", "gradlew")
_ANDROID_BUILD_FILES = ("app/build.gradle.kts", "app/build.gradle")
_ANDROID_NAMESPACE_RE = re.compile(r"""namespace\s*=?\s*["']([A-Za-z][\w.]*)["']""")
_ANDROID_APPLICATION_ID_RE = re.compile(r"""applicationId\s*=?\s*["']([A-Za-z][\w.]*)["']""")


def validate_project_name(name: str) -> str:
    cleaned = name.strip()
    if not _PROJECT_NAME_RE.fullmatch(cleaned):
        raise ValueError(
            "Project names must start with a lowercase letter and contain only "
            "lowercase letters, numbers, and underscores."
        )
    return cleaned


def validate_project_type(project_type: str | None) -> str:
    """Normalize a project type, defaulting to a Flutter project."""
    cleaned = (project_type or FLUTTER_PROJECT_TYPE).strip().lower()
    if cleaned not in SUPPORTED_PROJECT_TYPES:
        raise ValueError(f"Unsupported project type: {project_type}")
    return cleaned


def is_flutter_project(project_path: str | Path) -> bool:
    return (Path(project_path) / "pubspec.yaml").is_file()


def is_native_android_project(project_path: str | Path) -> bool:
    """A native Android project has Gradle settings plus a bundled wrapper."""
    path = Path(project_path)
    has_settings = any((path / name).is_file() for name in _ANDROID_SETTINGS_FILES)
    has_wrapper = any((path / name).is_file() for name in _ANDROID_WRAPPER_FILES)
    return has_settings and has_wrapper


def detect_project_type(project_path: str | Path) -> str | None:
    """Return the toolkit project type for a folder, or None when unsupported."""
    if is_flutter_project(project_path):
        return FLUTTER_PROJECT_TYPE
    if is_native_android_project(project_path):
        return ANDROID_PROJECT_TYPE
    return None


def validate_project_folder(
    project_path: str | Path,
    project_type: str | None = None,
) -> str:
    """Validate that a folder holds the requested (or detected) project type."""
    path = Path(project_path)
    resolved = validate_project_type(project_type) if project_type else detect_project_type(path)
    if resolved == FLUTTER_PROJECT_TYPE and not is_flutter_project(path):
        raise ValueError(f"Not a Flutter project: {path}")
    if resolved == ANDROID_PROJECT_TYPE and not is_native_android_project(path):
        raise ValueError(f"Not a native Android project: {path}")
    if resolved not in SUPPORTED_PROJECT_TYPES:
        raise ValueError(f"Not a Flutter or native Android project: {path}")
    return resolved


def read_android_identifier(project_path: str | Path) -> str | None:
    """Read the Android application id (namespace) from the app build script."""
    path = Path(project_path)
    for relative in _ANDROID_BUILD_FILES:
        build_file = path / relative
        if not build_file.is_file():
            continue
        text = build_file.read_text(encoding="utf-8", errors="replace")
        for pattern in (_ANDROID_NAMESPACE_RE, _ANDROID_APPLICATION_ID_RE):
            match = pattern.search(text)
            if match:
                return match.group(1)
    return None


def detect_project_platforms(project_path: str | Path) -> list[str]:
    path = Path(project_path)
    platforms = [
        platform
        for platform in KNOWN_FLUTTER_PLATFORMS
        if (path / platform).is_dir()
    ]
    if not platforms and is_native_android_project(path):
        return ["android"]
    return platforms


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
