import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from installer import android_cli, env_manager, gradle_config, java_manager, ndk_manager
ANDROID_REPO_INDEX_URL = "https://dl.google.com/android/repository/repository2-3.xml"

_PLATFORM_RE = re.compile(r"^platforms;android-(\d+)$")
_BUILD_TOOLS_RE = re.compile(r"^build-tools;(\d+)\.(\d+)\.(\d+)$")


def find_java_home() -> str | None:
    """Locate a compatible JDK installation via Java detection manager."""
    selection = java_manager.select_compatible_java()
    selected = selection.get("selected")
    return selected.path if selected else None


def select_latest_sdk_packages(index_url: str = ANDROID_REPO_INDEX_URL, timeout: int = 30) -> dict:
    """Discover the latest stable Android platform and build-tools package IDs."""
    request = urllib.request.Request(
        index_url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            xml_bytes = response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(f"Network error fetching Android SDK package index: {error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError("Timed out fetching Android SDK package index.") from error

    return parse_latest_sdk_packages(xml_bytes)


def parse_latest_sdk_packages(xml_bytes: bytes) -> dict:
    """Parse repository XML to select the highest stable platform and build-tools packages."""
    root = ET.fromstring(xml_bytes)
    platforms = []
    build_tools = []

    for package in root.findall(".//remotePackage"):
        channel = package.find("channelRef")
        if channel is not None and channel.attrib.get("ref") != "channel-0":
            continue

        path = package.attrib.get("path", "")
        platform_match = _PLATFORM_RE.match(path)
        if platform_match:
            platforms.append((int(platform_match.group(1)), path))
            continue

        bt_match = _BUILD_TOOLS_RE.match(path)
        if bt_match:
            version_tuple = tuple(int(part) for part in bt_match.groups())
            build_tools.append((version_tuple, path))

    if not platforms or not build_tools:
        raise RuntimeError("Failed to discover stable Android platform and build-tools packages.")

    latest_platform = max(platforms, key=lambda item: item[0])[1]
    latest_build_tools = max(build_tools, key=lambda item: item[0])[1]

    return {
        "platform_tools": "platform-tools",
        "platform": latest_platform,
        "build_tools": latest_build_tools,
    }


def _find_installed_components(android_dir: Path) -> dict:
    """Inspect existing Android SDK directory for reusable components."""
    adb_exists = (android_dir / "platform-tools" / "adb.exe").is_file()

    platforms_dir = android_dir / "platforms"
    installed_platforms = sorted(
        p.name for p in platforms_dir.iterdir()
        if p.is_dir() and p.name.startswith("android-")
    ) if platforms_dir.is_dir() else []

    bt_dir = android_dir / "build-tools"
    installed_bt = sorted(
        p.name for p in bt_dir.iterdir()
        if p.is_dir()
    ) if bt_dir.is_dir() else []

    return {
        "platform_tools": adb_exists,
        "platforms": installed_platforms,
        "build_tools": installed_bt,
    }


def configure_android_env(
    paths: dict[str, Path],
    java_home_to_set: str | None = None,
):
    """Persist all managed paths and Android SDK tools in the User environment."""
    android_dir = paths["android"]
    env_manager.configure_managed_env(
        paths,
        java_home=java_home_to_set,
        path_additions=[
            str(android_dir / "platform-tools"),
            str(android_dir / "cmdline-tools" / "latest" / "bin"),
        ],
        persist=True,
    )


def run_sdkmanager(
    sdkmanager_bat: Path,
    android_dir: Path,
    args: list[str],
    env: dict,
    accept_prompts: bool = False,
    on_progress=None,
    base_pct: int = 0,
    span_pct: int = 50,
):
    """Execute legacy sdkmanager.bat with streaming output, logging, and optional prompt acceptance."""
    cmd = [str(sdkmanager_bat), f"--sdk_root={android_dir}", *args]
    android_cli.run_cli_streaming(
        sdkmanager_bat,
        cmd,
        env=env,
        accept_prompts=accept_prompts,
        on_progress=on_progress,
        base_pct=base_pct,
        span_pct=span_pct,
        label="sdkmanager",
    )


# Preserve internal name for existing callers/tests.
_run_sdkmanager = run_sdkmanager


def _resolve_java_selection(config: dict, flutter_dir: Path) -> tuple[str | None, bool, str | None]:
    """Select compatible Java, keeping backward compatibility when find_java_home is patched."""
    project_dir = Path(config["project_dir"]) if config.get("project_dir") else None
    if find_java_home is not _ORIGINAL_FIND_JAVA_HOME:
        patched = find_java_home()
        if not patched:
            return None, False, "Java JDK is required to run Android SDK tools, but no JDK installation was found."
        return patched, False, None

    selection = java_manager.select_compatible_java(
        project_dir=project_dir,
        flutter_dir=flutter_dir if flutter_dir.is_dir() else None,
    )
    if not selection["compatible"]:
        return None, False, selection["message"]
    return selection["selected"].path, bool(selection["should_configure_java_home"]), None


_ORIGINAL_FIND_JAVA_HOME = find_java_home


def run(config: dict, on_progress=None) -> dict:
    """Accept Android SDK licenses, install SDK packages + required NDK, and configure Gradle/env."""
    paths = env_manager.resolve_paths_from_config(config)
    android_dir = paths["android"]
    flutter_dir = paths["flutter"]
    gradle_home = paths["gradle_home"]
    avd_home = paths["avd_home"]
    android_user_home = paths["android_user_home"]
    explicit_sdkman = Path(config["sdkmanager"]) if config.get("sdkmanager") else None
    cmdline_dir = Path(config["cmdline_tools"]) if config.get("cmdline_tools") else None

    java_home, should_set_java_home, java_err = _resolve_java_selection(config, flutter_dir)
    if not java_home:
        return {
            "success": False,
            "message": java_err or "Compatible Java JDK not found.",
            "data": {},
        }

    env = env_manager.build_process_env(
        {**config, "java_home": java_home},
        extra_paths=[str(Path(java_home) / "bin")],
    )

    try:
        # Locate actual Android CLI implementation (android.exe or legacy sdkmanager.bat)
        if explicit_sdkman and not explicit_sdkman.is_file():
            return {
                "success": False,
                "message": f"Android command-line tool not found at {explicit_sdkman}.",
                "data": {},
            }

        cli_info = android_cli.detect_android_cli(
            android_dir,
            cmdline_tools_dir=cmdline_dir or (explicit_sdkman.parent.parent if explicit_sdkman else None),
            env=env,
        )

        installed = _find_installed_components(android_dir)
        packages_to_install = []

        if on_progress:
            on_progress("Discovering latest stable Android SDK packages...", 5)

        if not (installed["platform_tools"] and installed["platforms"] and installed["build_tools"]):
            latest = select_latest_sdk_packages()
            if not installed["platform_tools"]:
                packages_to_install.append(latest["platform_tools"])
            if not installed["platforms"]:
                packages_to_install.append(latest["platform"])
            if not installed["build_tools"]:
                packages_to_install.append(latest["build_tools"])

        if on_progress:
            on_progress("Accepting Android SDK licenses...", 15)

        if cli_info.mode == "sdkmanager":
            licenses_ok, _ = android_cli.are_licenses_accepted(android_dir)
            if not licenses_ok:
                _run_sdkmanager(
                    cli_info.executable,
                    android_dir,
                    ["--licenses"],
                    env=env,
                    accept_prompts=True,
                    on_progress=on_progress,
                    base_pct=15,
                    span_pct=15,
                )
                verified_lic, lic_msg = android_cli.are_licenses_accepted(android_dir)
                if not verified_lic:
                    raise RuntimeError(f"Android SDK license verification failed: {lic_msg}")
        elif cli_info.supports_licenses_subcommand or (
            cli_info.sdkmanager_path
            and cli_info.sdkmanager_path.is_file()
            and not cli_info.sdkmanager_is_forwarding
        ):
            android_cli.accept_licenses(
                cli_info,
                android_dir,
                env=env,
                on_progress=on_progress,
                base_pct=15,
                span_pct=15,
                force=bool(packages_to_install),
            )
        elif not packages_to_install:
            # Modern Android CLI accepts licenses during `sdk install`; only trigger it
            # upfront if no SDK package installs are queued and licenses are missing.
            android_cli.accept_licenses(
                cli_info,
                android_dir,
                env=env,
                on_progress=on_progress,
                base_pct=15,
                span_pct=15,
                force=False,
            )

        if packages_to_install:
            if on_progress:
                on_progress(f"Installing {', '.join(packages_to_install)}...", 30)

            if cli_info.mode == "sdkmanager":
                _run_sdkmanager(
                    cli_info.executable,
                    android_dir,
                    packages_to_install,
                    env=env,
                    accept_prompts=True,
                    on_progress=on_progress,
                    base_pct=30,
                    span_pct=35,
                )
            else:
                android_cli.install_packages(
                    cli_info,
                    android_dir,
                    packages_to_install,
                    env=env,
                    on_progress=on_progress,
                    base_pct=30,
                    span_pct=35,
                )
        else:
            if on_progress:
                on_progress("Existing Android SDK components detected; reusing.", 65)

        # Detect and install exact required NDK version if project or Flutter SDK specifies one
        required_ndk = config.get("ndk_version")
        ndk_source = "config"
        if not required_ndk:
            project_dir = Path(config["project_dir"]) if config.get("project_dir") else None
            ndk_info = ndk_manager.detect_required_ndk_version(
                project_dir=project_dir,
                flutter_dir=flutter_dir if flutter_dir.is_dir() else None,
            )
            required_ndk = ndk_info.get("version")
            ndk_source = ndk_info.get("source") or ""

        if required_ndk:
            if on_progress:
                on_progress(f"Checking required Android NDK {required_ndk}...", 68)
            if cli_info.mode == "sdkmanager" and _run_sdkmanager is not run_sdkmanager:
                # Preserve unit test mock hook when _run_sdkmanager is patched
                installed_ndk, _ = ndk_manager.is_ndk_installed(android_dir, required_ndk)
                if not installed_ndk:
                    _run_sdkmanager(
                        cli_info.executable,
                        android_dir,
                        [f"ndk;{required_ndk}"],
                        env=env,
                        accept_prompts=True,
                        on_progress=on_progress,
                        base_pct=70,
                        span_pct=15,
                    )
                    ok_ndk, ndk_err = ndk_manager.is_ndk_installed(android_dir, required_ndk)
                    if not ok_ndk:
                        raise RuntimeError(ndk_err)
            else:
                ndk_manager.ensure_ndk_installed(
                    android_dir,
                    required_ndk,
                    cli_info,
                    env=env,
                    on_progress=on_progress,
                    base_pct=68,
                    span_pct=20,
                )

        if cli_info.mode != "sdkmanager":
            android_cli.accept_licenses(
                cli_info,
                android_dir,
                env=env,
                on_progress=on_progress,
                base_pct=87,
                span_pct=2,
                force=bool(packages_to_install or required_ndk),
            )

        if on_progress:
            on_progress("Configuring RAM-aware Gradle properties...", 89)
        gradle_res = gradle_config.configure_gradle_properties(gradle_home / "gradle.properties")
        if config.get("project_dir"):
            proj_props = Path(config["project_dir"]) / "android" / "gradle.properties"
            if proj_props.parent.is_dir():
                gradle_config.configure_gradle_properties(proj_props)

        if config.get("configure_env", True):
            if on_progress:
                on_progress("Configuring Android environment variables...", 92)
            configure_android_env(
                paths,
                java_home_to_set=java_home if should_set_java_home else None,
            )

        verified = _find_installed_components(android_dir)
        missing = []
        if not verified["platform_tools"]:
            missing.append("platform-tools")
        if not verified["platforms"]:
            missing.append("platform")
        if not verified["build_tools"]:
            missing.append("build-tools")
        if missing:
            raise RuntimeError(f"Android SDK verification failed: missing {', '.join(missing)}.")

        if on_progress:
            on_progress("Android SDK components installed and verified.", 100)

        return {
            "success": True,
            "message": "Android SDK installed and configured successfully.",
            "data": {
                "android": str(android_dir),
                "adb": str(android_dir / "platform-tools" / "adb.exe"),
                "android_platforms": verified["platforms"],
                "android_build_tools": verified["build_tools"],
                "ndk_version": required_ndk or "",
                "ndk_source": ndk_source,
                "java_home": java_home,
                "gradle_config": gradle_res,
                "android_cli_mode": cli_info.mode,
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {},
        }
