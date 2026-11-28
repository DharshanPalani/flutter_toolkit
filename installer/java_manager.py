import os
import re
import shutil
import winreg
from dataclasses import dataclass
from pathlib import Path

from installer.env_manager import expand_windows_vars, normalize_win_path
from installer.logger import get_logger, run_logged_command

_JAVA_VER_RE = re.compile(r'version\s+"([^"]+)"')
_RELEASE_VER_RE = re.compile(r'^JAVA_VERSION="([^"]+)"', re.MULTILINE)
_GRADLE_DIST_RE = re.compile(r"gradle-([0-9]+(?:\.[0-9]+)+)")
_AGP_PLUGIN_RE = re.compile(
    r"""(?:id\s*\(?\s*["']com\.android\.(?:application|library)["']\s*\)?\s+version\s+["']([0-9]+(?:\.[0-9]+)+(?:-[^"']+)?)["']"""
    r"""|com\.android\.tools\.build:gradle:([0-9]+(?:\.[0-9]+)+(?:-[^"']+)?))"""
)


@dataclass
class JavaInstallation:
    """Detected Java installation metadata."""

    path: str
    version: str
    major_version: int
    is_jdk: bool
    source: str


def parse_java_version(version_text: str) -> tuple[str, int]:
    """Parse Java version string and major version from `java -version` output or version literal."""
    match = _JAVA_VER_RE.search(version_text)
    raw_ver = match.group(1) if match else version_text.strip()
    if not raw_ver:
        return "", 0

    parts = re.split(r"[._+-]", raw_ver)
    try:
        first = int(parts[0])
        if first == 1 and len(parts) > 1:
            return raw_ver, int(parts[1])
        return raw_ver, first
    except (ValueError, IndexError):
        return raw_ver, 0


def _parse_version_tuple(version_str: str) -> tuple[int, ...]:
    nums = []
    for part in version_str.split("-")[0].split("."):
        if part.isdigit():
            nums.append(int(part))
        else:
            break
    return tuple(nums)


def _probe_java_dir(java_home: Path, source: str) -> JavaInstallation | None:
    java_exe = java_home / "bin" / "java.exe"
    if not java_exe.is_file():
        return None

    is_jdk = (java_home / "bin" / "javac.exe").is_file()
    version_str = ""
    major = 0

    release_file = java_home / "release"
    if release_file.is_file():
        release_text = release_file.read_text(encoding="utf-8", errors="replace")
        rel_match = _RELEASE_VER_RE.search(release_text)
        if rel_match:
            version_str, major = parse_java_version(rel_match.group(1))

    if major == 0:
        try:
            res = run_logged_command(
                [str(java_exe), "-version"],
                timeout=15,
                label="java-version",
            )
            combined = res.combined_output
            version_str, major = parse_java_version(combined)
        except Exception:
            return None

    if major == 0:
        return None

    return JavaInstallation(
        path=str(java_home),
        version=version_str,
        major_version=major,
        is_jdk=is_jdk,
        source=source,
    )


def _iter_registry_java_homes() -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []
    reg_paths = [
        (r"SOFTWARE\JavaSoft\JDK", "registry:JavaSoft"),
        (r"SOFTWARE\JavaSoft\Java Development Kit", "registry:JavaSoft"),
        (r"SOFTWARE\Eclipse Adoptium\JDK", "registry:Adoptium"),
        (r"SOFTWARE\Microsoft\JDK", "registry:Microsoft"),
    ]
    for subkey, source in reg_paths:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey) as key:
                idx = 0
                while True:
                    try:
                        ver_name = winreg.EnumKey(key, idx)
                    except OSError:
                        break
                    idx += 1
                    try:
                        with winreg.OpenKey(key, ver_name) as ver_key:
                            java_home, _ = winreg.QueryValueEx(ver_key, "JavaHome")
                            if java_home:
                                found.append((Path(str(java_home)), source))
                    except OSError:
                        # Adoptium/Microsoft store Hotspot/MSI subkeys under version
                        try:
                            with winreg.OpenKey(key, rf"{ver_name}\hotspot\MSI") as msi_key:
                                path_val, _ = winreg.QueryValueEx(msi_key, "Path")
                                if path_val:
                                    found.append((Path(str(path_val)), source))
                        except OSError:
                            pass
        except OSError:
            continue
    return found


def detect_java_installations() -> list[JavaInstallation]:
    """Discover installed Java runtime/JDK installations on Windows without hardcoding versions."""
    candidates: list[tuple[Path, str]] = []

    env_java = expand_windows_vars(os.environ.get("JAVA_HOME", ""))
    if env_java:
        candidates.append((Path(env_java), "JAVA_HOME"))

    for bin_name in ("javac", "java"):
        which_bin = shutil.which(bin_name)
        if which_bin:
            resolved_parent = Path(which_bin).resolve().parent.parent
            candidates.append((resolved_parent, f"PATH:{bin_name}"))

    candidates.extend(_iter_registry_java_homes())

    prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    prog_files_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))

    search_roots = [
        prog_files / "Java",
        prog_files / "Eclipse Adoptium",
        prog_files / "Microsoft",
        prog_files / "Amazon Corretto",
        prog_files / "Zulu",
        prog_files / "BellSoft",
        prog_files / "Semeru",
        prog_files_x86 / "Java",
    ]
    if str(local_app):
        search_roots.append(local_app / "Programs" / "Eclipse Adoptium")

    for root in search_roots:
        if root.is_dir():
            for child in sorted(root.iterdir(), reverse=True):
                if child.is_dir():
                    candidates.append((child, f"dir:{root.name}"))

    installations: list[JavaInstallation] = []
    seen_paths: set[str] = set()

    for candidate, source in candidates:
        norm = normalize_win_path(str(candidate))
        if not norm or norm in seen_paths or not candidate.is_dir():
            continue
        info = _probe_java_dir(candidate, source)
        if info:
            seen_paths.add(norm)
            installations.append(info)

    return installations


def inspect_project_java_requirements(
    project_dir: Path | None = None,
    flutter_dir: Path | None = None,
) -> dict[str, str]:
    """Extract Gradle and Android Gradle Plugin versions from a project or Flutter templates."""
    gradle_version = ""
    agp_version = ""

    search_roots = []
    if project_dir:
        search_roots.append(Path(project_dir) / "android")
    if flutter_dir:
        search_roots.append(Path(flutter_dir) / "packages" / "flutter_tools" / "templates" / "app" / "android.tmpl")

    for root in search_roots:
        if not root.is_dir():
            continue

        if not gradle_version:
            wrapper = root / "gradle" / "wrapper" / "gradle-wrapper.properties"
            if wrapper.is_file():
                text = wrapper.read_text(encoding="utf-8", errors="replace")
                match = _GRADLE_DIST_RE.search(text)
                if match:
                    gradle_version = match.group(1)

        if not agp_version:
            for filename in (
                "settings.gradle.kts",
                "settings.gradle",
                "settings.gradle.kts.tmpl",
                "settings.gradle.tmpl",
                "build.gradle.kts",
                "build.gradle",
                "build.gradle.kts.tmpl",
                "build.gradle.tmpl",
            ):
                candidate = root / filename
                if candidate.is_file():
                    text = candidate.read_text(encoding="utf-8", errors="replace")
                    match = _AGP_PLUGIN_RE.search(text)
                    if match:
                        agp_version = match.group(1) or match.group(2) or ""
                        if agp_version:
                            break

    return {
        "gradle_version": gradle_version,
        "agp_version": agp_version,
    }


def _gradle_java_bounds(gradle_version: str) -> tuple[int, int]:
    """Return (min_java, max_java) supported by a Gradle version."""
    ver = _parse_version_tuple(gradle_version)
    if not ver:
        return (17, 24)
    major = ver[0]
    minor = ver[1] if len(ver) > 1 else 0

    if major >= 9:
        return (17, 25)
    if major == 8:
        if minor >= 14:
            return (8, 24)
        if minor >= 10:
            return (8, 23)
        if minor >= 8:
            return (8, 22)
        if minor >= 5:
            return (8, 21)
        if minor >= 3:
            return (8, 20)
        return (8, 19)
    if major == 7:
        if minor >= 6:
            return (8, 19)
        if minor >= 3:
            return (8, 18)
        return (8, 17)
    return (8, 11)


def _agp_min_java(agp_version: str) -> int:
    """Return minimum Java major version required by an Android Gradle Plugin version."""
    ver = _parse_version_tuple(agp_version)
    if not ver:
        return 17
    if ver[0] >= 8:
        return 17
    if ver[0] == 7:
        return 11
    return 8


def check_java_compatibility(
    java_info: JavaInstallation,
    gradle_version: str = "",
    agp_version: str = "",
) -> tuple[bool, str]:
    """Verify whether a Java installation is a JDK compatible with Gradle and AGP."""
    if not java_info.is_jdk:
        return (
            False,
            f"Java {java_info.version} at '{java_info.path}' appears to be a JRE (javac.exe missing); a full JDK is required.",
        )

    min_java = _agp_min_java(agp_version) if agp_version else 17
    max_java = 25

    if gradle_version:
        g_min, g_max = _gradle_java_bounds(gradle_version)
        min_java = max(min_java, g_min)
        max_java = g_max

    if java_info.major_version < min_java:
        req_desc = f"AGP {agp_version}" if agp_version else "Android SDK & Flutter Gradle"
        return (
            False,
            f"Java {java_info.version} (major {java_info.major_version}) at '{java_info.path}' is too old for {req_desc} (requires Java {min_java}+).",
        )

    if java_info.major_version > max_java:
        gradle_desc = f"Gradle {gradle_version}" if gradle_version else "the configured Gradle version"
        return (
            False,
            f"Java {java_info.version} (major {java_info.major_version}) at '{java_info.path}' is newer than supported by {gradle_desc} (max Java {max_java}).",
        )

    return True, f"Java {java_info.version} (JDK) at '{java_info.path}' is compatible."


def select_compatible_java(
    gradle_version: str = "",
    agp_version: str = "",
    project_dir: Path | None = None,
    flutter_dir: Path | None = None,
) -> dict:
    """Select a compatible JDK and indicate whether JAVA_HOME needs configuration."""
    if not gradle_version and not agp_version and (project_dir or flutter_dir):
        reqs = inspect_project_java_requirements(project_dir=project_dir, flutter_dir=flutter_dir)
        gradle_version = reqs.get("gradle_version", "")
        agp_version = reqs.get("agp_version", "")

    installations = detect_java_installations()
    logger = get_logger()

    if not installations:
        return {
            "found": False,
            "compatible": False,
            "selected": None,
            "installations": [],
            "existing_java_home": os.environ.get("JAVA_HOME", ""),
            "should_configure_java_home": False,
            "gradle_version": gradle_version,
            "agp_version": agp_version,
            "message": (
                "No Java JDK installation was found. Please install a compatible JDK "
                "(for example Java 17 or 21) and retry."
            ),
        }

    existing_java_home = expand_windows_vars(os.environ.get("JAVA_HOME", ""))
    compatible_list: list[JavaInstallation] = []
    incompatible_reasons: list[str] = []

    for inst in installations:
        ok, reason = check_java_compatibility(inst, gradle_version=gradle_version, agp_version=agp_version)
        if ok:
            compatible_list.append(inst)
        else:
            incompatible_reasons.append(reason)
            logger.warning("Incompatible Java detected: %s", reason)

    if not compatible_list:
        return {
            "found": True,
            "compatible": False,
            "selected": None,
            "installations": installations,
            "existing_java_home": existing_java_home,
            "should_configure_java_home": False,
            "gradle_version": gradle_version,
            "agp_version": agp_version,
            "message": "Detected Java installations are incompatible: " + " | ".join(incompatible_reasons),
        }

    # Prefer existing JAVA_HOME if it is among the compatible JDKs so we never overwrite it.
    selected = None
    existing_is_compatible = False
    if existing_java_home:
        norm_existing = normalize_win_path(existing_java_home)
        for inst in compatible_list:
            if normalize_win_path(inst.path) == norm_existing:
                selected = inst
                existing_is_compatible = True
                break

    if selected is None:
        # Prefer PATH JDK if compatible, otherwise highest compatible JDK
        path_jdk = next((inst for inst in compatible_list if inst.source.startswith("PATH")), None)
        selected = path_jdk or max(
            compatible_list,
            key=lambda inst: (inst.major_version, _parse_version_tuple(inst.version)),
        )

    # Do not modify JAVA_HOME if existing JAVA_HOME already points to a valid compatible JDK.
    should_configure_java_home = not existing_is_compatible

    return {
        "found": True,
        "compatible": True,
        "selected": selected,
        "installations": installations,
        "existing_java_home": existing_java_home,
        "should_configure_java_home": should_configure_java_home,
        "gradle_version": gradle_version,
        "agp_version": agp_version,
        "incompatible_reasons": incompatible_reasons,
        "message": f"Using Java {selected.version} at {selected.path}.",
    }
