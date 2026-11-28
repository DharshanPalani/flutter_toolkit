import os
import re
import shutil
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from installer.common import format_batch_command, merge_path_entries, set_user_env

ANDROID_REPO_INDEX_URL = "https://dl.google.com/android/repository/repository2-3.xml"

_PLATFORM_RE = re.compile(r"^platforms;android-(\d+)$")
_BUILD_TOOLS_RE = re.compile(r"^build-tools;(\d+)\.(\d+)\.(\d+)$")


def find_java_home() -> str | None:
    """Locate a usable JDK installation via JAVA_HOME, PATH, or standard directories."""
    env_java = os.environ.get("JAVA_HOME")
    if env_java and (Path(env_java) / "bin" / "java.exe").is_file():
        return str(Path(env_java))

    java_bin = shutil.which("java")
    if java_bin:
        candidate = Path(java_bin).resolve().parent.parent
        if (candidate / "bin" / "java.exe").is_file() and (candidate / "bin" / "javac.exe").is_file():
            return str(candidate)

    search_roots = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Java",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Eclipse Adoptium",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft",
    ]
    for root in search_roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir(), reverse=True):
            if (child / "bin" / "java.exe").is_file():
                return str(child)

    return None


def select_latest_sdk_packages(index_url: str = ANDROID_REPO_INDEX_URL, timeout: int = 30) -> dict:
    """Discover the latest stable Android platform and build-tools package IDs."""
    request = urllib.request.Request(
        index_url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        xml_bytes = response.read()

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


def configure_android_env(android_dir: Path):
    """Persist ANDROID_HOME, ANDROID_SDK_ROOT, and Android SDK tool paths in User environment."""
    sdk_str = str(android_dir)
    path_additions = [
        str(android_dir / "platform-tools"),
        str(android_dir / "cmdline-tools" / "latest" / "bin"),
    ]
    set_user_env(
        env_vars={
            "ANDROID_HOME": sdk_str,
            "ANDROID_SDK_ROOT": sdk_str,
        },
        path_additions=path_additions,
    )


def run_sdkmanager(sdkmanager_bat: Path, android_dir: Path, args: list[str], env: dict, accept_prompts: bool = False, on_progress=None, base_pct: int = 0, span_pct: int = 50):
    """Execute sdkmanager.bat with streaming output and optional license auto-acceptance."""
    cmd = [str(sdkmanager_bat), f"--sdk_root={android_dir}", *args]
    popen_cmd: str | list[str] = (
        format_batch_command(cmd)
        if os.name == "nt" and sdkmanager_bat.suffix.lower() in (".bat", ".cmd")
        else cmd
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    process = subprocess.Popen(
        popen_cmd,
        stdin=subprocess.PIPE if accept_prompts else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=creationflags,
    )

    if accept_prompts and process.stdin:
        try:
            process.stdin.write("y\n" * 60)
            process.stdin.flush()
            process.stdin.close()
        except OSError:
            pass

    recent_lines = []
    pct_pattern = re.compile(r"(\d{1,3})%")

    if process.stdout:
        for raw_line in process.stdout:
            line = raw_line.strip()
            if not line:
                continue
            recent_lines.append(line)
            if len(recent_lines) > 15:
                recent_lines.pop(0)

            if on_progress:
                match = pct_pattern.search(line)
                pct = base_pct + int((int(match.group(1)) / 100.0) * span_pct) if match else base_pct
                on_progress(line[:90], min(99, pct))

    return_code = process.wait()
    if return_code != 0:
        details = " | ".join(recent_lines[-5:]) if recent_lines else f"Exit code {return_code}"
        raise RuntimeError(f"sdkmanager failed ({' '.join(args)}): {details}")


# Preserve internal name for existing callers/tests.
_run_sdkmanager = run_sdkmanager


def run(config: dict, on_progress=None) -> dict:
    """Accept Android SDK licenses and install platform-tools, platform, and build-tools."""
    root = Path(config["root_path"])
    android_dir = Path(config.get("android", root / "android-sdk"))
    sdkmanager_bat = Path(config.get("sdkmanager", android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"))

    if not sdkmanager_bat.is_file():
        return {
            "success": False,
            "message": f"sdkmanager.bat not found at {sdkmanager_bat}.",
            "data": {},
        }

    java_home = find_java_home()
    if not java_home:
        return {
            "success": False,
            "message": "Java JDK is required to run Android sdkmanager, but no JDK installation was found.",
            "data": {},
        }

    env = os.environ.copy()
    env["JAVA_HOME"] = java_home
    env["ANDROID_HOME"] = str(android_dir)
    env["ANDROID_SDK_ROOT"] = str(android_dir)
    env["PATH"] = merge_path_entries(env.get("PATH", ""), [str(Path(java_home) / "bin")])

    try:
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

        _run_sdkmanager(
            sdkmanager_bat,
            android_dir,
            ["--licenses"],
            env=env,
            accept_prompts=True,
            on_progress=on_progress,
            base_pct=15,
            span_pct=20,
        )

        if packages_to_install:
            if on_progress:
                on_progress(f"Installing {', '.join(packages_to_install)}...", 35)

            _run_sdkmanager(
                sdkmanager_bat,
                android_dir,
                packages_to_install,
                env=env,
                accept_prompts=True,
                on_progress=on_progress,
                base_pct=35,
                span_pct=55,
            )
        else:
            if on_progress:
                on_progress("Existing Android SDK components detected; reusing.", 90)

        if config.get("configure_env", True):
            if on_progress:
                on_progress("Configuring Android environment variables...", 92)
            configure_android_env(android_dir)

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
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {},
        }
