"""Create native Android (Java) projects that build through their bundled Gradle Wrapper.

The bundled wrapper is the genuine ``gradle wrapper`` output for Gradle 9.5.0
(``gradle-wrapper.jar`` SHA-256 matches the JAR published by the Gradle project),
so no global Gradle installation is required: the wrapper downloads the
distribution into ``GRADLE_USER_HOME`` on the first build and reuses it afterwards.
"""

import hashlib
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

from installer.common import format_batch_command
from installer.env_manager import build_process_env
from installer.gradle_config import compute_gradle_jvmargs
from installer.logger import get_logger
from installer.project_manager import validate_project_name

# Toolchain versions pinned to the Flutter 3.50.1 template defaults so native
# projects and Flutter projects in this toolkit share one Gradle cache.
GRADLE_VERSION = "9.5.0"
ANDROID_GRADLE_PLUGIN_VERSION = "9.3.1"
COMPILE_SDK_VERSION = 36
TARGET_SDK_VERSION = 36
MIN_SDK_VERSION = 24
JAVA_COMPATIBILITY_VERSION = "17"

# SHA-256 of the official gradle-9.5.0-wrapper.jar published by Gradle.
GRADLE_WRAPPER_JAR_SHA256 = "497c8c2a7e5031f6aa847f88104aa80a93532ec32ee17bdb8d1d2f67a194a9c7"

TEMPLATE_DIRECTORY_NAME = Path("assets") / "templates" / "android_java"

TEMPLATE_ROOT = Path(__file__).resolve().parent.parent / TEMPLATE_DIRECTORY_NAME

MAIN_ACTIVITY = ".MainActivity"

WRAPPER_FILES = (
    "gradlew",
    "gradlew.bat",
    "gradle/wrapper/gradle-wrapper.jar",
    "gradle/wrapper/gradle-wrapper.properties",
)

WRAPPER_JAR_ENTRY = "org/gradle/wrapper/GradleWrapperMain.class"

# Only these suffixes are copied verbatim; every other template file is rendered
# as UTF-8 text so that placeholders can be substituted.
_BINARY_SUFFIXES = {".jar", ".zip", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".ttf", ".keystore", ".jks"}

_GRADLE_DIST_RE = re.compile(r"gradle-([0-9]+(?:\.[0-9]+)+)-")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")

# Java keywords cannot appear in a package declaration, so they cannot be used
# as an application id segment either (AGP writes the id into Java sources).
_JAVA_KEYWORDS = frozenset(
    (
        "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char", "class",
        "const", "continue", "default", "do", "double", "else", "enum", "extends", "final",
        "finally", "float", "for", "goto", "if", "implements", "import", "instanceof", "int",
        "interface", "long", "native", "new", "package", "private", "protected", "public",
        "return", "short", "static", "strictfp", "super", "switch", "synchronized", "this",
        "throw", "throws", "transient", "try", "void", "volatile", "while",
    )
)


def template_directory() -> Path:
    """Resolve the bundled template folder, including PyInstaller builds.

    An explicit FLUTTER_TOOLKIT_ANDROID_TEMPLATE override wins, then the
    PyInstaller extraction root (sys._MEIPASS), then the repository layout used
    when running from source.
    """
    candidates: list[Path] = []
    override = os.environ.get("FLUTTER_TOOLKIT_ANDROID_TEMPLATE")
    if override:
        candidates.append(Path(override).expanduser())

    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidates.append(Path(bundle_root) / TEMPLATE_DIRECTORY_NAME)

    candidates.append(TEMPLATE_ROOT)
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[-1]


def default_android_identifier(project_name: str) -> str:
    """Derive a valid Android application id from a validated project name."""
    name = validate_project_name(project_name)
    return f"com.example.{name}"


def validate_android_identifier(identifier: str) -> str:
    """Validate an Android application id / Java package name."""
    cleaned = (identifier or "").strip()
    if not _IDENTIFIER_RE.match(cleaned):
        raise ValueError(
            f"'{identifier}' is not a valid Android application id. Use dot-separated "
            "segments such as 'com.example.my_app'."
        )
    keywords = [segment for segment in cleaned.split(".") if segment in _JAVA_KEYWORDS]
    if keywords:
        raise ValueError(
            f"'{identifier}' contains Java keyword segment(s) {', '.join(keywords)} "
            "that cannot be used in a package name."
        )
    return cleaned


def template_values(
    project_name: str,
    android_identifier: str | None = None,
    total_ram_gib: float | None = None,
) -> dict[str, str]:
    """Build the placeholder mapping used to render every template file."""
    name = validate_project_name(project_name)
    identifier = validate_android_identifier(android_identifier or default_android_identifier(name))
    return {
        "{{PROJECT_NAME}}": name,
        "{{ANDROID_IDENTIFIER}}": identifier,
        "{{PACKAGE_PATH}}": identifier.replace(".", "/"),
        "{{GRADLE_VERSION}}": GRADLE_VERSION,
        "{{AGP_VERSION}}": ANDROID_GRADLE_PLUGIN_VERSION,
        "{{COMPILE_SDK}}": str(COMPILE_SDK_VERSION),
        "{{TARGET_SDK}}": str(TARGET_SDK_VERSION),
        "{{MIN_SDK}}": str(MIN_SDK_VERSION),
        "{{JAVA_VERSION}}": JAVA_COMPATIBILITY_VERSION,
        "{{GRADLE_JVMARGS}}": compute_gradle_jvmargs(total_ram_gib),
    }


def _substitute(text: str, values: dict[str, str]) -> str:
    for placeholder, replacement in values.items():
        text = text.replace(placeholder, replacement)
    return text


def gradle_distribution_url(gradle_version: str = GRADLE_VERSION) -> str:
    """Return the wrapper distribution URL for the pinned Gradle version."""
    return f"https://services.gradle.org/distributions/gradle-{gradle_version}-all.zip"


def render_android_project(
    target_path: str | Path,
    project_name: str,
    android_identifier: str | None = None,
    template_dir: str | Path | None = None,
    android_sdk_path: str | Path | None = None,
    total_ram_gib: float | None = None,
) -> dict:
    """Copy the bundled Android template into target_path, rendering placeholders.

    Raises ValueError when the destination already contains files and RuntimeError
    when the template (or a required wrapper file) is missing.
    """
    logger = get_logger()
    template = Path(template_dir) if template_dir else template_directory()
    if not template.is_dir():
        raise RuntimeError(f"The Android project template is missing at {template}.")
    missing = [relative for relative in WRAPPER_FILES if not (template / relative).is_file()]
    if missing:
        raise RuntimeError(
            "The Android project template does not contain the Gradle Wrapper: " + ", ".join(missing)
        )

    target = Path(os.path.abspath(os.path.expanduser(str(target_path))))
    if target.exists() and not target.is_dir():
        raise ValueError(f"'{target}' already exists and is not a directory.")
    if target.is_dir() and any(target.iterdir()):
        raise ValueError(f"'{target}' already exists and is not empty.")

    values = template_values(project_name, android_identifier, total_ram_gib)
    created: list[Path] = []

    for source in sorted(template.rglob("*")):
        if source.is_dir() or "__pycache__" in source.parts:
            continue
        relative = source.relative_to(template).as_posix()
        parts = [part for part in _substitute(relative, values).split("/") if part]
        if not parts or any(part in (".", "..") for part in parts):
            raise RuntimeError(f"Unsafe template path '{relative}'.")

        destination = target.joinpath(*parts)
        destination.parent.mkdir(parents=True, exist_ok=True)

        if source.suffix.lower() in _BINARY_SUFFIXES:
            shutil.copyfile(source, destination)
        else:
            with source.open("r", encoding="utf-8", newline="") as handle:
                content = handle.read()
            with destination.open("w", encoding="utf-8", newline="") as handle:
                handle.write(_substitute(content, values))
        created.append(destination)

    for relative in WRAPPER_FILES:
        wrapper_file = target / Path(relative)
        if not wrapper_file.is_file():
            raise RuntimeError(f"The generated project is missing '{relative}'.")
        if relative == "gradlew":
            _make_executable(wrapper_file)

    local_properties = None
    if android_sdk_path:
        local_properties = write_local_properties(target, android_sdk_path)

    logger.info(
        "Created Android project '%s' at %s (Gradle %s, AGP %s)",
        values["{{PROJECT_NAME}}"],
        target,
        GRADLE_VERSION,
        ANDROID_GRADLE_PLUGIN_VERSION,
    )

    return {
        "path": str(target),
        "project_name": values["{{PROJECT_NAME}}"],
        "android_identifier": values["{{ANDROID_IDENTIFIER}}"],
        "files": [str(item) for item in created],
        "gradle_version": GRADLE_VERSION,
        "agp_version": ANDROID_GRADLE_PLUGIN_VERSION,
        "compile_sdk": COMPILE_SDK_VERSION,
        "min_sdk": MIN_SDK_VERSION,
        "target_sdk": TARGET_SDK_VERSION,
        "gradle_jvmargs": values["{{GRADLE_JVMARGS}}"],
        "local_properties": str(local_properties) if local_properties else None,
    }


def _make_executable(path: Path) -> None:
    """Grant the POSIX execute bit on gradlew; a no-op on Windows."""
    if os.name == "nt":
        return
    path.chmod(path.stat().st_mode | 0o111)


def _escape_property_value(value: str) -> str:
    """Escape a Java properties value (backslashes and drive colons must be escaped)."""
    return value.replace("\\", "\\\\").replace(":", "\\:")


def write_local_properties(target_path: str | Path, android_sdk_path: str | Path) -> Path:
    """Write local.properties so the Android Gradle Plugin finds the managed SDK directory."""
    target = Path(target_path)
    target.mkdir(parents=True, exist_ok=True)
    local_properties = target / "local.properties"
    sdk_dir = str(Path(os.path.abspath(os.path.expanduser(str(android_sdk_path)))))
    local_properties.write_text(
        "## This file is generated by the Flutter Toolkit and must not be committed.\n"
        f"sdk.dir={_escape_property_value(sdk_dir)}\n",
        encoding="utf-8",
    )
    return local_properties


def missing_wrapper_files(project_path: str | Path) -> list[str]:
    """Return the wrapper files that are absent from an existing project."""
    root = Path(project_path)
    return [relative for relative in WRAPPER_FILES if not (root / Path(relative)).is_file()]


def wrapper_jar_sha256(jar_path: str | Path) -> str:
    """Compute the SHA-256 digest of a gradle-wrapper.jar file."""
    digest = hashlib.sha256()
    with Path(jar_path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wrapper_jar_is_valid(jar_path: str | Path) -> bool:
    """Check that gradle-wrapper.jar is a readable archive containing GradleWrapperMain."""
    try:
        with zipfile.ZipFile(jar_path) as archive:
            return WRAPPER_JAR_ENTRY in archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def read_wrapper_gradle_version(project_path: str | Path) -> str | None:
    """Read the pinned Gradle version from gradle/wrapper/gradle-wrapper.properties."""
    properties = Path(project_path) / "gradle" / "wrapper" / "gradle-wrapper.properties"
    if not properties.is_file():
        return None
    text = properties.read_text(encoding="utf-8", errors="replace")
    match = _GRADLE_DIST_RE.search(text)
    return match.group(1) if match else None


def verify_android_wrapper(project_path: str | Path) -> dict:
    """Verify that a project carries a usable, genuine Gradle Wrapper."""
    root = Path(project_path)
    missing = missing_wrapper_files(root)
    jar_path = root / "gradle" / "wrapper" / "gradle-wrapper.jar"
    jar_valid = wrapper_jar_is_valid(jar_path) if jar_path.is_file() else False
    jar_sha256 = wrapper_jar_sha256(jar_path) if jar_path.is_file() else ""
    gradle_version = read_wrapper_gradle_version(root)
    return {
        "ok": not missing and jar_valid and gradle_version == GRADLE_VERSION,
        "missing": missing,
        "jar_valid": jar_valid,
        "jar_sha256": jar_sha256,
        "jar_genuine": jar_sha256 == GRADLE_WRAPPER_JAR_SHA256,
        "gradle_version": gradle_version,
        "distribution_url": gradle_distribution_url(gradle_version or GRADLE_VERSION),
    }


def create_android_project(
    parent_path: str | Path,
    project_name: str,
    android_identifier: str | None = None,
    template_dir: str | Path | None = None,
    android_sdk_path: str | Path | None = None,
    total_ram_gib: float | None = None,
) -> dict:
    """Create a new native Android project inside an existing parent folder."""
    parent = Path(os.path.abspath(os.path.expanduser(str(parent_path))))
    if not parent.is_dir():
        raise ValueError(f"The selected folder does not exist: {parent}")

    name = validate_project_name(project_name)
    target = parent / name
    if target.exists():
        raise ValueError(f"The project folder already exists: {target}")

    return render_android_project(
        target,
        name,
        android_identifier=android_identifier,
        template_dir=template_dir,
        android_sdk_path=android_sdk_path,
        total_ram_gib=total_ram_gib,
    )


def launch_component(android_identifier: str) -> str:
    """Return the `am start -n` component for the template's single activity."""
    return f"{validate_android_identifier(android_identifier)}/{MAIN_ACTIVITY}"


def debug_apk_path(project_path: str | Path) -> Path:
    """Return the debug APK path produced by the :app:assembleDebug task."""
    return Path(project_path) / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"


def android_gradle_command(
    project_path: str | Path,
    arguments: tuple[str, ...] | list[str] = ("assembleDebug",),
) -> tuple[str, str]:
    """Build the (program, native_arguments) pair that runs the project's Gradle Wrapper.

    Mirrors the Flutter command helpers so the UI can launch it with QProcess; the
    caller must set the working directory to the project root.
    """
    gradlew = Path(project_path) / "gradlew.bat"
    if not gradlew.is_file():
        raise RuntimeError(f"The Gradle Wrapper was not found at {gradlew}.")
    args = tuple(arguments) or ("assembleDebug",)
    command = format_batch_command([str(gradlew), *args])
    return "cmd.exe", f'/d /s /c "{command}"'


def android_build_environment(
    installation: dict,
    java_home: str | Path | None = None,
) -> dict[str, str]:
    """Build a subprocess environment that points the wrapper at the managed tool paths."""
    paths = installation.get("paths") or {}
    root_path = installation.get("root_path") or paths.get("root")
    if not root_path:
        raise ValueError("The installation record must include a root_path.")

    config: dict[str, str] = {"root_path": str(root_path)}
    for key in ("android", "gradle_home", "pub_cache", "avd_home", "android_user_home"):
        value = paths.get(key)
        if value:
            config[key] = str(value)

    resolved_java = str(java_home) if java_home else _saved_java_home(installation)
    if resolved_java:
        config["java_home"] = resolved_java

    extra_paths = [str(Path(resolved_java) / "bin")] if resolved_java else []
    return build_process_env(config, extra_paths=extra_paths or None)


def _saved_java_home(installation: dict) -> str | None:
    """Prefer the JAVA_HOME recorded by the installer, falling back to this process."""
    saved = ((installation.get("environment") or {}).get("variables") or {}).get("JAVA_HOME") or {}
    installed = saved.get("installed") or saved.get("target") or ""
    if installed and (Path(installed) / "bin").is_dir():
        return str(Path(installed))
    return os.environ.get("JAVA_HOME") or None
