import ctypes
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from installer import android_cli, env_manager
from installer.common import format_batch_command, get_total_ram_gib, merge_path_entries, set_user_env
from installer.logger import run_logged_command
from installer.stages import android_sdk

SYS_IMG_INDEX_URL = "https://dl.google.com/android/repository/sys-img/google_apis/sys-img2-3.xml"
DEFAULT_AVD_NAME = "flutter_emulator"
MIN_EMULATOR_RAM_GIB = 5.5

_SYS_IMG_RE = re.compile(r"^system-images;android-(\d+);google_apis;x86_64$")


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
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            xml_bytes = response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(f"Network error fetching system image metadata: {error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError("Timed out fetching Android system image metadata.") from error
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


def _get_avd_home(config: dict) -> Path:
    """Resolve AVD home strictly inside the centralized installation directory."""
    if config.get("avd_home"):
        return Path(config["avd_home"])
    paths = env_manager.resolve_install_paths(config["root_path"])
    return paths["avd_home"]


def get_default_windows_avd_home() -> Path:
    """Return the default Windows user profile AVD directory (%USERPROFILE%\\.android\\avd)."""
    user_profile = os.environ.get("USERPROFILE", "").strip()
    base = Path(user_profile) if user_profile else Path.home()
    return base / ".android" / "avd"


def _parse_ini_kv(ini_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not ini_path.is_file():
        return values
    for raw_line in ini_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip()
    return values


def _dir_size_bytes(directory: Path) -> tuple[int, bool]:
    total = 0
    try:
        for entry in directory.rglob("*"):
            if entry.is_file():
                total += entry.stat().st_size
        return total, True
    except OSError:
        return total, False


def _get_free_disk_bytes(target_path: Path) -> int | None:
    probe = target_path
    while not probe.exists():
        parent = probe.parent
        if parent == probe:
            break
        probe = parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None


def _sysdir_to_package_id(image_sysdir: str) -> str | None:
    cleaned = image_sysdir.replace("\\", "/").strip("/")
    parts = [p for p in cleaned.split("/") if p]
    if len(parts) == 4 and parts[0] == "system-images":
        return ";".join(parts)
    return None


def inspect_default_avds(
    target_avd_home: Path,
    default_avd_home: Path | None = None,
) -> dict:
    """Detect existing AVDs in the default Windows location and assess safe migration."""
    default_dir = default_avd_home or get_default_windows_avd_home()
    report = {
        "default_avd_home": str(default_dir),
        "target_avd_home": str(target_avd_home),
        "found": False,
        "avds": [],
        "migratable_count": 0,
        "blocked_count": 0,
        "total_size_bytes": 0,
        "has_enough_space": True,
    }

    if env_manager.normalize_win_path(str(default_dir)) == env_manager.normalize_win_path(str(target_avd_home)):
        return report
    if not default_dir.is_dir():
        return report

    avds: list[dict] = []
    migratable_bytes = 0

    for ini_file in sorted(default_dir.glob("*.ini")):
        if not ini_file.is_file():
            continue
        name = ini_file.stem
        ini_kv = _parse_ini_kv(ini_file)
        raw_path = ini_kv.get("path", "")
        avd_dir = Path(raw_path) if raw_path else (default_dir / f"{name}.avd")
        if not avd_dir.is_absolute():
            avd_dir = (default_dir / avd_dir).resolve()

        avd_dir_exists = avd_dir.is_dir()
        size_bytes, accessible = _dir_size_bytes(avd_dir) if avd_dir_exists else (0, False)
        locked = avd_dir_exists and any(avd_dir.glob("*.lock"))
        target_exists = (target_avd_home / ini_file.name).exists() or (target_avd_home / f"{name}.avd").exists()

        cfg_kv = _parse_ini_kv(avd_dir / "config.ini") if avd_dir_exists else {}
        image_sysdir = cfg_kv.get("image.sysdir.1", "")

        can_migrate = True
        reason = "Ready to migrate safely."
        if not avd_dir_exists:
            can_migrate = False
            reason = f"AVD data directory '{avd_dir}' is missing or incomplete."
        elif not accessible:
            can_migrate = False
            reason = f"AVD data directory '{avd_dir}' is not readable (permissions or file lock)."
        elif locked:
            can_migrate = False
            reason = "AVD has active lock files (emulator may be running). Close the emulator before migrating."
        elif target_exists:
            can_migrate = False
            reason = f"AVD '{name}' already exists in '{target_avd_home}'; will not overwrite."

        if can_migrate:
            migratable_bytes += size_bytes

        avds.append({
            "name": name,
            "ini_path": str(ini_file),
            "avd_dir": str(avd_dir),
            "size_bytes": size_bytes,
            "locked": locked,
            "target_exists": target_exists,
            "image_sysdir": image_sysdir,
            "target": ini_kv.get("target", ""),
            "can_migrate": can_migrate,
            "reason": reason,
        })

    if not avds:
        return report

    free_bytes = _get_free_disk_bytes(target_avd_home)
    safety_margin = 512 * 1024 * 1024
    has_enough_space = free_bytes is None or migratable_bytes == 0 or free_bytes >= (migratable_bytes + safety_margin)

    if not has_enough_space:
        needed_gb = (migratable_bytes + safety_margin) / (1024 ** 3)
        avail_gb = (free_bytes or 0) / (1024 ** 3)
        for item in avds:
            if item["can_migrate"]:
                item["can_migrate"] = False
                item["reason"] = (
                    f"Insufficient free disk space on target drive "
                    f"({avail_gb:.2f} GB available, {needed_gb:.2f} GB required)."
                )

    report["found"] = True
    report["avds"] = avds
    report["migratable_count"] = sum(1 for item in avds if item["can_migrate"])
    report["blocked_count"] = sum(1 for item in avds if not item["can_migrate"])
    report["total_size_bytes"] = sum(item["size_bytes"] for item in avds)
    report["has_enough_space"] = has_enough_space
    return report


def _rewrite_ini_paths(ini_path: Path, old_dir: Path, new_dir: Path):
    """Rewrite embedded references to the old AVD folder inside copied .ini files."""
    if not ini_path.is_file():
        return
    try:
        text = ini_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    old_variants = {str(old_dir), old_dir.as_posix()}
    new_str = str(new_dir)
    updated = text
    for old_val in old_variants:
        if old_val:
            updated = re.sub(re.escape(old_val), lambda _m: new_str, updated, flags=re.IGNORECASE)

    if updated != text:
        ini_path.write_text(updated, encoding="utf-8")


def _write_migrated_avd_ini(
    source_ini: Path,
    target_ini: Path,
    target_avd_dir: Path,
    target_android_user_home: Path | None = None,
):
    """Copy an AVD .ini descriptor while updating path= (and path.rel= if applicable)."""
    lines = source_ini.read_text(encoding="utf-8", errors="replace").splitlines()
    out_lines: list[str] = []
    saw_path = False

    rel_path_value: str | None = None
    if target_android_user_home is not None:
        try:
            rel_path_value = str(target_avd_dir.relative_to(target_android_user_home))
        except ValueError:
            rel_path_value = None

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("path="):
            out_lines.append(f"path={target_avd_dir}")
            saw_path = True
        elif stripped.startswith("path.rel="):
            if rel_path_value:
                out_lines.append(f"path.rel={rel_path_value}")
            # Omit stale path.rel when ANDROID_AVD_HOME is outside ANDROID_USER_HOME
        else:
            out_lines.append(line)

    if not saw_path:
        out_lines.append(f"path={target_avd_dir}")

    target_ini.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def migrate_avd(
    avd_info: dict,
    target_avd_home: Path,
    target_android_user_home: Path | None = None,
) -> dict:
    """Safely copy an AVD from the default Windows location to target_avd_home without deleting source."""
    name = avd_info["name"]
    source_ini = Path(avd_info["ini_path"])
    source_avd_dir = Path(avd_info["avd_dir"])

    if not source_ini.is_file() or not source_avd_dir.is_dir():
        raise RuntimeError(f"Cannot migrate AVD '{name}': source files are missing.")

    if any(source_avd_dir.glob("*.lock")):
        raise RuntimeError(f"Cannot migrate AVD '{name}': active lock file detected. Close the emulator first.")

    target_avd_home.mkdir(parents=True, exist_ok=True)
    target_ini = target_avd_home / f"{name}.ini"
    target_avd_dir = target_avd_home / f"{name}.avd"

    if target_ini.exists() or target_avd_dir.exists():
        raise RuntimeError(f"AVD '{name}' already exists at '{target_avd_home}'; refusing to overwrite.")

    size_bytes, accessible = _dir_size_bytes(source_avd_dir)
    if not accessible:
        raise RuntimeError(f"Cannot read AVD '{name}' directory '{source_avd_dir}'.")

    free_bytes = _get_free_disk_bytes(target_avd_home)
    if free_bytes is not None and free_bytes < size_bytes + (256 * 1024 * 1024):
        raise RuntimeError(
            f"Insufficient free disk space to migrate AVD '{name}' ({size_bytes / (1024 ** 3):.2f} GB needed)."
        )

    staging_root = Path(tempfile.mkdtemp(prefix=f".{name}.migration-", dir=target_avd_home))
    staging_dir = staging_root / f"{name}.avd"
    staging_ini = staging_root / f"{name}.ini"

    try:
        shutil.copytree(source_avd_dir, staging_dir)
        for ini_candidate in staging_dir.glob("*.ini"):
            _rewrite_ini_paths(ini_candidate, source_avd_dir, target_avd_dir)

        _write_migrated_avd_ini(
            source_ini,
            staging_ini,
            target_avd_dir,
            target_android_user_home=target_android_user_home,
        )
        staging_dir.rename(target_avd_dir)
        with target_ini.open("x", encoding="utf-8") as target_file:
            target_file.write(staging_ini.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)

    ok, verify_msg = verify_avd_location(target_avd_home, name)
    if not ok:
        raise RuntimeError(f"Migrated AVD '{name}' failed verification: {verify_msg}")

    return {
        "name": name,
        "ini_path": str(target_ini),
        "avd_dir": str(target_avd_dir),
        "source_ini": str(source_ini),
        "source_avd_dir": str(source_avd_dir),
        "image_sysdir": avd_info.get("image_sysdir", ""),
    }


def parse_avdmanager_list_output(output: str) -> dict[str, list[dict[str, str]]]:
    """Parse `avdmanager list avd` output into loaded AVDs and unloadable AVD errors."""
    avds: list[dict[str, str]] = []
    unloaded: list[dict[str, str]] = []
    in_unloaded = False
    current: dict[str, str] | None = None

    def _flush():
        nonlocal current
        if not current or not current.get("name"):
            current = None
            return
        if in_unloaded:
            unloaded.append(current)
        else:
            avds.append(current)
        current = None

    for raw_line in output.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("The following Android Virtual Devices could not be loaded"):
            _flush()
            in_unloaded = True
            continue
        if stripped.startswith("Available Android Virtual Devices"):
            _flush()
            in_unloaded = False
            continue
        if stripped.startswith("---"):
            _flush()
            continue
        if stripped.startswith("Name:"):
            _flush()
            current = {"name": stripped.split(":", 1)[1].strip()}
        elif current is not None:
            if stripped.startswith("Path:"):
                current["path"] = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("Error:"):
                current["error"] = stripped.split(":", 1)[1].strip()

    _flush()
    return {"avds": avds, "unloaded": unloaded}


def list_avds_via_avdmanager(avdmanager_bat: Path, env: dict[str, str]) -> dict[str, list[dict[str, str]]]:
    """Run `avdmanager list avd` with the configured environment and parse detected AVDs."""
    cmd = [str(avdmanager_bat), "list", "avd"]
    run_cmd: str | list[str] = (
        format_batch_command(cmd)
        if os.name == "nt" and avdmanager_bat.suffix.lower() in (".bat", ".cmd")
        else cmd
    )
    res = run_logged_command(
        run_cmd,
        env=env,
        timeout=60,
        label="avdmanager-list",
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"avdmanager list avd failed (exit {res.returncode}): {res.combined_output.strip()}"
        )
    return parse_avdmanager_list_output(res.stdout)


def _find_existing_avds(avd_home: Path) -> list[str]:
    if not avd_home.is_dir():
        return []
    avds = []
    for ini_file in sorted(avd_home.glob("*.ini")):
        if ini_file.is_file() and (avd_home / f"{ini_file.stem}.avd").is_dir():
            avds.append(ini_file.stem)
    return avds


def verify_avd_location(
    avd_home: Path,
    avd_name: str,
    require_config_ini: bool = False,
) -> tuple[bool, str]:
    """Verify that the AVD .ini and .avd directory actually reside under avd_home."""
    ini_file = avd_home / f"{avd_name}.ini"
    avd_dir = avd_home / f"{avd_name}.avd"

    if not ini_file.is_file():
        return False, f"AVD descriptor '{ini_file}' was not created under configured ANDROID_AVD_HOME."
    if not avd_dir.is_dir():
        return False, f"AVD data directory '{avd_dir}' was not created under configured ANDROID_AVD_HOME."
    if require_config_ini and not (avd_dir / "config.ini").is_file():
        return False, f"AVD configuration file '{avd_dir / 'config.ini'}' is missing."

    ini_text = ini_file.read_text(encoding="utf-8", errors="replace")
    norm_home = env_manager.normalize_win_path(str(avd_home)).rstrip("\\/")
    for line in ini_text.splitlines():
        if line.strip().startswith("path="):
            raw_target = line.split("=", 1)[1].strip()
            norm_target = env_manager.normalize_win_path(raw_target)
            if norm_target and not (
                norm_target == norm_home or norm_target.startswith(norm_home + os.sep)
            ):
                return (
                    False,
                    f"AVD '{avd_name}' path '{raw_target}' is outside configured ANDROID_AVD_HOME '{avd_home}'.",
                )
    return True, f"AVD '{avd_name}' verified under '{avd_home}'."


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
    """Create an AVD in the configured home, falling back if the pixel profile is absent."""
    avd_home_value = env.get("ANDROID_AVD_HOME", "").strip()
    if not avd_home_value:
        raise RuntimeError("ANDROID_AVD_HOME must be configured before creating an AVD.")

    avd_home = Path(avd_home_value)
    avd_dir = avd_home / f"{avd_name}.avd"
    avd_ini = avd_home / f"{avd_name}.ini"
    if avd_dir.exists() or avd_ini.exists():
        raise RuntimeError(
            f"Cannot create AVD '{avd_name}': existing files were found at "
            f"'{avd_dir}' or '{avd_ini}'. They were left untouched."
        )

    base_cmd = [
        str(avdmanager_bat),
        "create",
        "avd",
        "--name",
        avd_name,
        "--package",
        system_image_pkg,
        "--path",
        str(avd_dir),
    ]

    last_error = ""
    for extra in (["--device", "pixel"], []):
        cmd = base_cmd + extra
        run_cmd: str | list[str] = (
            format_batch_command(cmd)
            if os.name == "nt" and avdmanager_bat.suffix.lower() in (".bat", ".cmd")
            else cmd
        )
        res = run_logged_command(
            run_cmd,
            env=env,
            input_text="no\n",
            timeout=120,
            label="avdmanager-create",
        )
        if res.returncode == 0:
            return
        last_error = res.combined_output.strip() or f"Exit code {res.returncode}"

    raise RuntimeError(f"avdmanager failed to create AVD '{avd_name}': {last_error}")


def run(config: dict, on_progress=None) -> dict:
    """Install Android Emulator + lightweight system image and create a default AVD under root."""
    paths = env_manager.resolve_paths_from_config(config)
    android_dir = paths["android"]
    avd_home = paths["avd_home"]
    android_user_home = paths["android_user_home"]
    avd_home.mkdir(parents=True, exist_ok=True)
    android_user_home.mkdir(parents=True, exist_ok=True)

    # Critical: configure ANDROID_AVD_HOME and ANDROID_USER_HOME before running avdmanager or creating AVDs.
    if config.get("configure_env", True):
        if on_progress:
            on_progress("Configuring Android AVD storage environment variables...", 2)
        env_manager.configure_managed_env(
            paths,
            java_home=config.get("java_home"),
            persist=True,
        )

    default_avd_home = (
        Path(config["default_avd_home"])
        if config.get("default_avd_home")
        else get_default_windows_avd_home()
    )
    migration_policy = config.get("avd_migration_policy", "migrate")
    recreate_on_failure = bool(config.get("recreate_on_migration_failure", False))
    existing_avds = _find_existing_avds(avd_home)
    migrated_avds: list[dict] = []
    migration_issues: list[str] = []

    if migration_policy == "migrate":
        default_report = inspect_default_avds(avd_home, default_avd_home=default_avd_home)
        if default_report["found"]:
            if on_progress:
                on_progress("Inspecting existing AVDs in default Windows location...", 8)
            for item in default_report["avds"]:
                if not item["can_migrate"]:
                    migration_issues.append(f"{item['name']}: {item['reason']}")
                    continue
                try:
                    if on_progress:
                        on_progress(f"Migrating existing AVD '{item['name']}' to {avd_home}...", 10)
                    migrated = migrate_avd(
                        item,
                        avd_home,
                        target_android_user_home=android_user_home,
                    )
                    migrated_avds.append(migrated)
                except Exception as mig_err:
                    migration_issues.append(f"{item['name']}: {mig_err}")

            existing_avds = _find_existing_avds(avd_home)
            if not existing_avds and migration_issues and not recreate_on_failure:
                return {
                    "success": False,
                    "message": (
                        "Could not safely migrate existing AVD(s) from "
                        f"'{default_report['default_avd_home']}': " + "; ".join(migration_issues)
                    ),
                    "data": {
                        "migration_failed": True,
                        "migration_issues": migration_issues,
                        "avd_home": str(avd_home),
                        "android_user_home": str(android_user_home),
                    },
                }

    explicit_sdkman = Path(config["sdkmanager"]) if config.get("sdkmanager") else None
    cmdline_dir = Path(config["cmdline_tools"]) if config.get("cmdline_tools") else (
        explicit_sdkman.parent.parent if explicit_sdkman else android_dir / "cmdline-tools" / "latest"
    )
    avdmanager_bat = cmdline_dir / "bin" / "avdmanager.bat"

    if on_progress:
        on_progress("Checking virtualization and memory support for emulator...", 5)

    supported, support_reason = check_emulator_support()
    if not supported:
        if on_progress:
            on_progress(f"Skipping emulator: {support_reason}.", 100)
        skip_message = (
            f"Emulator setup skipped ({support_reason}). "
            "You can still develop using a physical Android device."
        )
        if migrated_avds:
            skip_message += f" Existing AVD(s) migrated: {', '.join(item['name'] for item in migrated_avds)}."
        if migration_issues:
            skip_message += " Existing AVD(s) were left unchanged: " + "; ".join(migration_issues)
        return {
            "success": True,
            "message": skip_message,
            "data": {
                "emulator_skipped": True,
                "emulator_available": False,
                "emulator_reason": support_reason,
                "avd_home": str(avd_home),
                "android_user_home": str(android_user_home),
                "migrated_avds": [item["name"] for item in migrated_avds],
                "migration_issues": migration_issues,
            },
        }

    java_home = config.get("java_home") or android_sdk.find_java_home()
    if not java_home:
        return {
            "success": False,
            "message": "Java JDK is required to run Android emulator tools.",
            "data": {},
        }

    env = env_manager.build_process_env(
        {
            **config,
            "java_home": java_home,
            "avd_home": str(avd_home),
            "android_user_home": str(android_user_home),
        },
        extra_paths=[str(Path(java_home) / "bin")],
    )

    try:
        cli_info = android_cli.detect_android_cli(android_dir, cmdline_tools_dir=cmdline_dir, env=env)
        if not avdmanager_bat.is_file():
            if cli_info.avdmanager_path and cli_info.avdmanager_path.is_file():
                avdmanager_bat = cli_info.avdmanager_path
            else:
                return {
                    "success": False,
                    "message": f"avdmanager.bat not found at '{avdmanager_bat}'.",
                    "data": {},
                }

        emulator_exe = android_dir / "emulator" / "emulator.exe"
        installed_img = _find_installed_system_image(android_dir)
        packages_to_install: list[str] = []

        if not emulator_exe.is_file():
            packages_to_install.append("emulator")

        # Ensure system images needed by any migrated AVD are present in the selected SDK.
        for mig in migrated_avds:
            req_pkg = _sysdir_to_package_id(mig.get("image_sysdir", ""))
            if req_pkg:
                rel_dir = Path(mig["image_sysdir"].replace("\\", "/").strip("/"))
                if not (android_dir / rel_dir).is_dir() and req_pkg not in packages_to_install:
                    packages_to_install.append(req_pkg)

        if installed_img:
            sys_img_pkg = installed_img
        elif existing_avds and packages_to_install:
            sys_img_pkg = next(
                (p for p in packages_to_install if p.startswith("system-images;")),
                "",
            )
        elif existing_avds:
            sys_img_pkg = ""
        else:
            if on_progress:
                on_progress("Selecting lightweight Android system image...", 12)
            preferred_api = _find_installed_platform_api(android_dir)
            sys_img_pkg = select_system_image_package(preferred_api=preferred_api)
            if sys_img_pkg not in packages_to_install:
                packages_to_install.append(sys_img_pkg)

        if packages_to_install:
            if on_progress:
                on_progress(f"Installing {', '.join(packages_to_install)}...", 20)
            if cli_info.mode == "sdkmanager":
                android_sdk.run_sdkmanager(
                    cli_info.executable,
                    android_dir,
                    packages_to_install,
                    env=env,
                    accept_prompts=True,
                    on_progress=on_progress,
                    base_pct=20,
                    span_pct=60,
                )
            else:
                android_cli.install_packages(
                    cli_info,
                    android_dir,
                    packages_to_install,
                    env=env,
                    on_progress=on_progress,
                    base_pct=20,
                    span_pct=60,
                )
        else:
            if on_progress:
                on_progress("Existing emulator and system image detected; reusing.", 80)

        if not emulator_exe.is_file():
            raise RuntimeError("Emulator installation failed: emulator.exe not found.")

        existing_avds = _find_existing_avds(avd_home)
        avd_name = existing_avds[0] if existing_avds else DEFAULT_AVD_NAME

        same_as_default = (
            env_manager.normalize_win_path(str(default_avd_home))
            == env_manager.normalize_win_path(str(avd_home))
        )
        default_before = set() if same_as_default else set(_find_existing_avds(default_avd_home))

        if existing_avds:
            if on_progress:
                msg_action = "Migrated" if migrated_avds else "Existing"
                on_progress(f"{msg_action} Android Virtual Device '{avd_name}' found; reusing.", 92)
        else:
            if not sys_img_pkg:
                preferred_api = _find_installed_platform_api(android_dir)
                sys_img_pkg = select_system_image_package(preferred_api=preferred_api)
            if on_progress:
                on_progress(f"Creating lightweight Android Virtual Device '{avd_name}'...", 85)
            _create_avd(avdmanager_bat, avd_name, sys_img_pkg, env)
            apply_lightweight_avd_config(avd_home / f"{avd_name}.avd" / "config.ini")

        if not same_as_default:
            default_after = set(_find_existing_avds(default_avd_home))
            unexpected = sorted(default_after - default_before)
            if unexpected:
                raise RuntimeError(
                    f"AVD(s) {', '.join(unexpected)} were accidentally created in default Windows location "
                    f"'{default_avd_home}' instead of '{avd_home}'."
                )

        avd_ok, avd_msg = verify_avd_location(avd_home, avd_name, require_config_ini=True)
        if not avd_ok:
            raise RuntimeError(avd_msg)

        if config.get("configure_env", True):
            if on_progress:
                on_progress("Configuring ANDROID_AVD_HOME and emulator PATH...", 96)
            env_manager.configure_managed_env(
                paths,
                java_home=config.get("java_home"),
                path_additions=[str(android_dir / "emulator")],
                persist=True,
            )

        if on_progress:
            on_progress("Android Emulator setup complete.", 100)

        result_message = f"Android Emulator ready (AVD: {avd_name} in {avd_home})."
        if migration_issues:
            result_message += (
                " Some existing AVDs were not migrated and were left unchanged: "
                + "; ".join(migration_issues)
            )

        return {
            "success": True,
            "message": result_message,
            "data": {
                "emulator_skipped": False,
                "emulator_available": True,
                "emulator_exe": str(emulator_exe),
                "avd_name": avd_name,
                "avd_home": str(avd_home),
                "android_user_home": str(android_user_home),
                "system_image": sys_img_pkg,
                "migrated_avds": [m["name"] for m in migrated_avds],
                "migration_issues": migration_issues,
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {},
        }
