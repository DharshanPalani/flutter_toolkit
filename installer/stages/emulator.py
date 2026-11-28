import ctypes
import os
import re
import shutil
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from installer.common import format_batch_command, merge_path_entries, set_user_env
from installer.stages import android_sdk

SYS_IMG_INDEX_URL = "https://dl.google.com/android/repository/sys-img/google_apis/sys-img2-3.xml"
DEFAULT_AVD_NAME = "flutter_emulator"
MIN_EMULATOR_RAM_GIB = 5.5

_SYS_IMG_RE = re.compile(r"^system-images;android-(\d+);google_apis;x86_64$")


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_total_ram_gib() -> float:
    """Return total physical memory in GiB on Windows."""
    mem = _MemoryStatusEx(dwLength=ctypes.sizeof(_MemoryStatusEx))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
        return 0.0
    return mem.ullTotalPhys / (1024 ** 3)


def is_virtualization_supported() -> bool:
    """Detect whether hardware virtualization or a hypervisor is active on Windows."""
    if ctypes.windll.kernel32.IsProcessorFeaturePresent(21):
        return True

    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return False

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cmd = [
        ps,
        "-NoProfile",
        "-Command",
        "$hv = (Get-CimInstance Win32_ComputerSystem).HypervisorPresent; "
        "$vt = (Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled; "
        "if ($hv -or $vt) { 'true' } else { 'false' }",
    ]
    try:
        res = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
            creationflags=creationflags,
        )
        return res.returncode == 0 and res.stdout.strip().lower() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def check_emulator_support() -> tuple[bool, str]:
    """Verify RAM and virtualization support before setting up the Android Emulator."""
    ram_gib = get_total_ram_gib()
    if ram_gib < MIN_EMULATOR_RAM_GIB:
        return False, f"Insufficient RAM for emulator ({ram_gib:.1f} GiB available; >= 6 GiB recommended)"

    if not is_virtualization_supported():
        return False, "Hardware virtualization is disabled or unavailable"

    return True, "Machine supports Android Emulator"


def parse_system_image_package(xml_bytes: bytes, preferred_api: int | None = None) -> str:
    """Select an appropriate stable x86_64 google_apis system image package ID."""
    root = ET.fromstring(xml_bytes)
    candidates: dict[int, str] = {}

    for package in root.findall(".//remotePackage"):
        channel = package.find("channelRef")
        if channel is not None and channel.attrib.get("ref") != "channel-0":
            continue

        path = package.attrib.get("path", "")
        match = _SYS_IMG_RE.match(path)
        if match:
            api_level = int(match.group(1))
            candidates[api_level] = path

    if not candidates:
        raise RuntimeError("No stable x86_64 Google APIs system image found in repository metadata.")

    if preferred_api and preferred_api in candidates:
        return candidates[preferred_api]

    return candidates[max(candidates.keys())]


def select_system_image_package(
    preferred_api: int | None = None,
    index_url: str = SYS_IMG_INDEX_URL,
    timeout: int = 30,
) -> str:
    """Fetch official Google APIs system-image repository metadata and pick a package."""
    request = urllib.request.Request(
        index_url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        xml_bytes = response.read()
    return parse_system_image_package(xml_bytes, preferred_api=preferred_api)


def _find_installed_platform_api(android_dir: Path) -> int | None:
    platforms_dir = android_dir / "platforms"
    if not platforms_dir.is_dir():
        return None
    apis = []
    for item in platforms_dir.iterdir():
        if item.is_dir() and item.name.startswith("android-"):
            suffix = item.name.removeprefix("android-")
            if suffix.isdigit():
                apis.append(int(suffix))
    return max(apis) if apis else None


def _find_installed_system_image(android_dir: Path) -> str | None:
    sys_img_root = android_dir / "system-images"
    if not sys_img_root.is_dir():
        return None

    for api_dir in sorted(sys_img_root.iterdir(), reverse=True):
        if not api_dir.is_dir():
            continue
        for tag_dir in api_dir.iterdir():
            if not tag_dir.is_dir():
                continue
            abi_dir = tag_dir / "x86_64"
            if abi_dir.is_dir() and any(abi_dir.iterdir()):
                return f"system-images;{api_dir.name};{tag_dir.name};x86_64"
    return None


def _get_avd_home() -> Path:
    env_home = os.environ.get("ANDROID_AVD_HOME")
    if env_home:
        return Path(env_home)
    return Path.home() / ".android" / "avd"


def _find_existing_avds(avd_home: Path) -> list[str]:
    if not avd_home.is_dir():
        return []
    return sorted(p.stem for p in avd_home.glob("*.ini") if p.is_file())


def apply_lightweight_avd_config(config_ini: Path):
    """Apply lightweight RAM, heap, storage, and GPU settings to an AVD config.ini."""
    if not config_ini.is_file():
        return

    overrides = {
        "hw.ramSize": "1536",
        "vm.heapSize": "256",
        "disk.dataPartition.size": "2048M",
        "hw.gpu.enabled": "yes",
        "hw.gpu.mode": "auto",
        "hw.keyboard": "yes",
    }

    lines = config_ini.read_text(encoding="utf-8", errors="replace").splitlines()
    seen = set()
    updated = []

    for line in lines:
        if "=" in line and not line.lstrip().startswith("#"):
            key = line.split("=", 1)[0].strip()
            if key in overrides:
                updated.append(f"{key}={overrides[key]}")
                seen.add(key)
                continue
        updated.append(line)

    for key, val in overrides.items():
        if key not in seen:
            updated.append(f"{key}={val}")

    config_ini.write_text("\n".join(updated) + "\n", encoding="utf-8")


def _create_avd(avdmanager_bat: Path, avd_name: str, system_image_pkg: str, env: dict):
    """Create a default AVD via avdmanager, falling back cleanly if the pixel device profile is absent."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    base_cmd = [
        str(avdmanager_bat),
        "create",
        "avd",
        "--name",
        avd_name,
        "--package",
        system_image_pkg,
        "--force",
    ]

    for extra in (["--device", "pixel"], []):
        cmd = base_cmd + extra
        run_cmd: str | list[str] = (
            format_batch_command(cmd)
            if os.name == "nt" and avdmanager_bat.suffix.lower() in (".bat", ".cmd")
            else cmd
        )
        res = subprocess.run(
            run_cmd,
            input="no\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=120,
            creationflags=creationflags,
        )
        if res.returncode == 0:
            return
        last_error = res.stdout.strip()

    raise RuntimeError(f"avdmanager failed to create AVD '{avd_name}': {last_error}")


def run(config: dict, on_progress=None) -> dict:
    """Install Android Emulator + lightweight system image and create a default AVD when supported."""
    root = Path(config["root_path"])
    android_dir = Path(config.get("android", root / "android-sdk"))
    sdkmanager_bat = Path(config.get("sdkmanager", android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat"))
    avdmanager_bat = android_dir / "cmdline-tools" / "latest" / "bin" / "avdmanager.bat"

    if on_progress:
        on_progress("Checking virtualization and memory support for emulator...", 5)

    supported, support_reason = check_emulator_support()
    if not supported:
        if on_progress:
            on_progress(f"Skipping emulator: {support_reason}.", 100)
        return {
            "success": True,
            "message": (
                f"Emulator setup skipped ({support_reason}). "
                "You can still develop using a physical Android device."
            ),
            "data": {
                "emulator_skipped": True,
                "emulator_available": False,
                "emulator_reason": support_reason,
            },
        }

    if not sdkmanager_bat.is_file() or not avdmanager_bat.is_file():
        return {
            "success": False,
            "message": "Android command-line tools (sdkmanager / avdmanager) are missing.",
            "data": {},
        }

    java_home = android_sdk.find_java_home()
    if not java_home:
        return {
            "success": False,
            "message": "Java JDK is required to run Android emulator tools.",
            "data": {},
        }

    env = os.environ.copy()
    env["JAVA_HOME"] = java_home
    env["ANDROID_HOME"] = str(android_dir)
    env["ANDROID_SDK_ROOT"] = str(android_dir)
    env["PATH"] = merge_path_entries(env.get("PATH", ""), [str(Path(java_home) / "bin")])

    try:
        emulator_exe = android_dir / "emulator" / "emulator.exe"
        installed_img = _find_installed_system_image(android_dir)
        packages_to_install = []

        if not emulator_exe.is_file():
            packages_to_install.append("emulator")

        if installed_img:
            sys_img_pkg = installed_img
        else:
            if on_progress:
                on_progress("Selecting lightweight Android system image...", 12)
            preferred_api = _find_installed_platform_api(android_dir)
            sys_img_pkg = select_system_image_package(preferred_api=preferred_api)
            packages_to_install.append(sys_img_pkg)

        if packages_to_install:
            if on_progress:
                on_progress(f"Installing {', '.join(packages_to_install)}...", 20)
            android_sdk.run_sdkmanager(
                sdkmanager_bat,
                android_dir,
                packages_to_install,
                env=env,
                accept_prompts=True,
                on_progress=on_progress,
                base_pct=20,
                span_pct=60,
            )
        else:
            if on_progress:
                on_progress("Existing emulator and system image detected; reusing.", 80)

        if not emulator_exe.is_file():
            raise RuntimeError("Emulator installation failed: emulator.exe not found.")

        avd_home = _get_avd_home()
        existing_avds = _find_existing_avds(avd_home)
        avd_name = existing_avds[0] if existing_avds else DEFAULT_AVD_NAME

        if existing_avds:
            if on_progress:
                on_progress(f"Existing Android Virtual Device '{avd_name}' found; reusing.", 92)
        else:
            if on_progress:
                on_progress(f"Creating lightweight Android Virtual Device '{avd_name}'...", 85)
            _create_avd(avdmanager_bat, avd_name, sys_img_pkg, env)
            apply_lightweight_avd_config(avd_home / f"{avd_name}.avd" / "config.ini")

        if config.get("configure_env", True):
            if on_progress:
                on_progress("Adding emulator directory to User PATH...", 96)
            set_user_env(path_additions=[str(android_dir / "emulator")])

        if on_progress:
            on_progress("Android Emulator setup complete.", 100)

        return {
            "success": True,
            "message": f"Android Emulator ready (AVD: {avd_name}).",
            "data": {
                "emulator_skipped": False,
                "emulator_available": True,
                "emulator_exe": str(emulator_exe),
                "avd_name": avd_name,
                "system_image": sys_img_pkg,
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {},
        }
