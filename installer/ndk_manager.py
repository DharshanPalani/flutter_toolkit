import re
from pathlib import Path

from installer import android_cli
from installer.logger import get_logger

_NDK_VER_LITERAL_RE = re.compile(
    r"""ndkVersion\s*(?:=|\s)\s*["']([0-9]+(?:\.[0-9]+)+)["']"""
)
_FLUTTER_NDK_REF_RE = re.compile(r"""ndkVersion\s*(?:=|\s)\s*flutter\.ndkVersion\b""")
_FLUTTER_SDK_NDK_RE = re.compile(
    r"""(?:(?:static\s+final\s+|override\s+|private\s+|public\s+)?(?:val|var|def|String)\s+)?ndkVersion(?:\s*:\s*String\??)?\s*=\s*["']([0-9]+(?:\.[0-9]+)+)["']"""
)


def parse_source_properties(props_path: Path) -> dict[str, str]:
    """Parse Android SDK source.properties key=value pairs."""
    props: dict[str, str] = {}
    if not props_path.is_file():
        return props
    for raw_line in props_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        props[key.strip()] = val.strip()
    return props


def _find_ndk_in_flutter_sdk(flutter_dir: Path) -> tuple[str | None, str | None]:
    gradle_dir = flutter_dir / "packages" / "flutter_tools" / "gradle"
    candidates = [
        gradle_dir / "src" / "main" / "groovy" / "flutter.groovy",
        gradle_dir / "flutter.gradle",
        gradle_dir / "src" / "main" / "kotlin" / "FlutterExtension.kt",
        gradle_dir / "src" / "main" / "kotlin" / "FlutterPlugin.kt",
    ]
    if gradle_dir.is_dir():
        for extra in sorted(gradle_dir.rglob("*.groovy")) + sorted(gradle_dir.rglob("*.kt")):
            if extra not in candidates:
                candidates.append(extra)

    for file_path in candidates:
        if not file_path.is_file():
            continue
        text = file_path.read_text(encoding="utf-8", errors="replace")
        match = _FLUTTER_SDK_NDK_RE.search(text)
        if match:
            return match.group(1), str(file_path)
    return None, None


def detect_required_ndk_version(
    project_dir: Path | None = None,
    flutter_dir: Path | None = None,
) -> dict[str, str | None]:
    """Determine the exact NDK version required by a Flutter project or Flutter SDK."""
    if project_dir:
        android_root = Path(project_dir) / "android"
        gradle_files = [
            android_root / "app" / "build.gradle.kts",
            android_root / "app" / "build.gradle",
            android_root / "build.gradle.kts",
            android_root / "build.gradle",
        ]
        for gradle_file in gradle_files:
            if not gradle_file.is_file():
                continue
            text = gradle_file.read_text(encoding="utf-8", errors="replace")
            lit_match = _NDK_VER_LITERAL_RE.search(text)
            if lit_match:
                return {
                    "version": lit_match.group(1),
                    "source": str(gradle_file),
                }
            if _FLUTTER_NDK_REF_RE.search(text) and flutter_dir:
                sdk_ver, sdk_src = _find_ndk_in_flutter_sdk(Path(flutter_dir))
                if sdk_ver:
                    return {
                        "version": sdk_ver,
                        "source": f"{gradle_file} -> {sdk_src}",
                    }

    if flutter_dir:
        sdk_ver, sdk_src = _find_ndk_in_flutter_sdk(Path(flutter_dir))
        if sdk_ver:
            return {
                "version": sdk_ver,
                "source": sdk_src,
            }

    return {"version": None, "source": None}


def is_ndk_installed(android_dir: Path, required_version: str) -> tuple[bool, str]:
    """Verify exact NDK directory and Pkg.Revision in source.properties without substituting versions."""
    ndk_dir = android_dir / "ndk" / required_version
    if not ndk_dir.is_dir():
        return False, f"NDK directory not found at '{ndk_dir}'."

    props_path = ndk_dir / "source.properties"
    if not props_path.is_file():
        return False, f"NDK {required_version} is incomplete: missing '{props_path}'."

    props = parse_source_properties(props_path)
    revision = props.get("Pkg.Revision", "")
    if revision != required_version:
        return (
            False,
            f"NDK revision mismatch in '{props_path}': expected Pkg.Revision={required_version}, found '{revision}'.",
        )

    return True, f"NDK {required_version} verified at '{ndk_dir}'."


def ensure_ndk_installed(
    android_dir: Path,
    required_version: str,
    cli_info: android_cli.AndroidCliInfo,
    env: dict[str, str],
    on_progress=None,
    base_pct: int = 60,
    span_pct: int = 25,
) -> str:
    """Ensure the exact required NDK version is installed and verified."""
    logger = get_logger()
    installed, msg = is_ndk_installed(android_dir, required_version)
    if installed:
        logger.info("Reusing verified NDK: %s", msg)
        return msg

    if on_progress:
        on_progress(f"Querying available Android NDK packages for {required_version}...", base_pct)

    available = android_cli.list_packages(cli_info, android_dir, env=env, pattern="ndk*", include_all=True)
    if not available:
        available = android_cli.list_packages(cli_info, android_dir, env=env, pattern=None, include_all=True)
    legacy_pkg = f"ndk;{required_version}"
    cli_pkg = f"ndk/{required_version}"

    if not available or (legacy_pkg not in available and cli_pkg not in available):
        avail_ndk = sorted(p for p in available if p.startswith("ndk;") or p.startswith("ndk/"))
        raise RuntimeError(
            f"Required NDK version {required_version} was not found in available SDK packages. "
            f"Available NDK packages: {', '.join(avail_ndk[:8]) or 'none'}."
        )

    if on_progress:
        on_progress(f"Installing required NDK {required_version}...", base_pct + 5)

    android_cli.install_packages(
        cli_info,
        android_dir,
        [legacy_pkg],
        env=env,
        on_progress=on_progress,
        base_pct=base_pct + 5,
        span_pct=max(5, span_pct - 5),
    )

    verified, verify_msg = is_ndk_installed(android_dir, required_version)
    if not verified:
        raise RuntimeError(f"NDK {required_version} verification failed after installation: {verify_msg}")

    logger.info(verify_msg)
    return verify_msg
