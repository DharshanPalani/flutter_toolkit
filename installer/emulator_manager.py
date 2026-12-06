"""Start, stop and fully reset Android Virtual Devices outside a project run.

The settings page uses these helpers so an emulator can be managed directly:
start it without running a project, stop a stuck instance, or wipe the saved
state of an emulator that no longer boots after being closed improperly.
"""

import os
import shutil
import subprocess
import time
from pathlib import Path

from installer.logger import run_logged_command
from installer.stages import emulator as emulator_stage

AVD_STATE_STOPPED = "stopped"
AVD_STATE_BOOTING = "booting"
AVD_STATE_RUNNING = "running"

# Entries inside <name>.avd that hold guest state written while the emulator runs.
# Removing them is the equivalent of Android Studio's "Wipe Data" action.
PERSISTED_STATE_ENTRIES = (
    "userdata-qemu.img",
    "userdata-qemu.img.qcow2",
    "userdata.img",
    "cache.img",
    "cache.img.qcow2",
    "sdcard.img",
    "sdcard.img.qcow2",
    "hardware-qemu.ini",
    "emulator-user.ini",
    "snapshots",
    "quickbootChoice.ini",
)

LOCK_GLOBS = ("*.lock", "*.lock.d", "snapshot.lock")


def avd_descriptor_paths(avd_home: str | Path, avd_name: str) -> tuple[Path, Path]:
    """Return the (descriptor .ini, data .avd directory) pair for an AVD name."""
    home = Path(avd_home)
    return home / f"{avd_name}.ini", home / f"{avd_name}.avd"


def require_avd(avd_home: str | Path, avd_name: str) -> Path:
    """Validate that an AVD exists under ``avd_home`` and return its data directory."""
    ini_path, avd_dir = avd_descriptor_paths(avd_home, avd_name)
    if not ini_path.is_file():
        raise RuntimeError(f"The Android emulator '{avd_name}' was not found at '{ini_path}'.")
    if not avd_dir.is_dir():
        raise RuntimeError(
            f"The Android emulator '{avd_name}' is incomplete: '{avd_dir}' is missing."
        )
    return avd_dir


def _require_file(path: Path, label: str) -> Path:
    if not path.is_file():
        raise RuntimeError(f"{label} was not found at {path}.")
    return path


def parse_adb_devices(output: str) -> list[tuple[str, str]]:
    """Parse `adb devices` output into (serial, state) pairs."""
    devices: list[tuple[str, str]] = []
    for line in output.splitlines():
        columns = line.split()
        if len(columns) >= 2 and columns[0].startswith("emulator-"):
            devices.append((columns[0], columns[1]))
    return devices


def adb_serial_for_avd(
    avd_name: str,
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
) -> str | None:
    """Return the emulator serial currently running ``avd_name``, if any."""
    return _running_avd_map(adb_exe, env).get(avd_name)


def _running_avd_map(
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Return a mapping of running AVD name -> emulator serial."""
    adb = _require_file(Path(adb_exe), "ADB")
    result = run_logged_command([str(adb), "devices"], env=env, timeout=30, label="adb-devices")
    if result.returncode != 0:
        raise RuntimeError(
            f"Could not query Android devices: {result.combined_output.strip() or 'adb devices failed'}"
        )

    running: dict[str, str] = {}
    for serial, _state in parse_adb_devices(result.stdout):
        name_result = run_logged_command(
            [str(adb), "-s", serial, "emu", "avd", "name"],
            env=env,
            timeout=30,
            label="adb-emu-avd-name",
        )
        lines = [line.strip() for line in (name_result.stdout or "").splitlines() if line.strip()]
        if lines and lines[0].upper() == "OK":
            lines = lines[1:]
        if lines:
            running.setdefault(lines[0], serial)
    return running


def _boot_completed(
    serial: str,
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
) -> bool | None:
    """Return True/False for ``sys.boot_completed``, or None when it cannot be read."""
    adb = _require_file(Path(adb_exe), "ADB")
    result = run_logged_command(
        [str(adb), "-s", serial, "shell", "getprop", "sys.boot_completed"],
        env=env,
        timeout=30,
        label="adb-boot-completed",
    )
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip() == "1"


def list_avd_statuses(
    avd_home: str | Path,
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
) -> list[dict]:
    """Describe every AVD under ``avd_home`` with its running state and stale locks."""
    running = _running_avd_map(adb_exe, env)
    statuses: list[dict] = []
    for name in emulator_stage.find_existing_avds(Path(avd_home)):
        avd_dir = Path(avd_home) / f"{name}.avd"
        serial = running.get(name)
        boot_completed = _boot_completed(serial, adb_exe, env) if serial else None
        if not serial:
            state = AVD_STATE_STOPPED
        elif boot_completed:
            state = AVD_STATE_RUNNING
        else:
            state = AVD_STATE_BOOTING
        statuses.append(
            {
                "name": name,
                "state": state,
                "running": serial is not None,
                "serial": serial,
                "boot_completed": boot_completed,
                "locks": [path.name for path in stale_lock_files(avd_dir)],
            }
        )
    return statuses


def stale_lock_files(avd_dir: str | Path) -> list[Path]:
    """Return lock files/directories left behind by an improperly closed emulator."""
    directory = Path(avd_dir)
    if not directory.is_dir():
        return []
    found: list[Path] = []
    for pattern in LOCK_GLOBS:
        found.extend(sorted(directory.glob(pattern)))
    return found


def persisted_state_entries(avd_dir: str | Path) -> list[Path]:
    """Return existing guest-state entries that a full reset removes."""
    directory = Path(avd_dir)
    return [directory / name for name in PERSISTED_STATE_ENTRIES if (directory / name).exists()]


def clear_stale_locks(avd_dir: str | Path) -> list[str]:
    """Delete leftover lock entries that keep an improperly closed emulator from booting."""
    removed: list[str] = []
    for path in stale_lock_files(avd_dir):
        _remove_entry(path)
        removed.append(path.name)
    return removed


def _entry_size_bytes(path: Path) -> int:
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                continue
    return total


def _remove_entry(path: Path):
    """Remove a file or directory, reporting a clear error when it is still in use."""
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError as error:
        raise RuntimeError(
            f"Could not remove '{path}': {error}. Close the emulator if it is still running and try again."
        ) from error


def start_avd(
    avd_name: str,
    avd_home: str | Path,
    emulator_exe: str | Path,
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
    log_path: str | Path | None = None,
    extra_arguments: tuple[str, ...] | list[str] = (),
) -> dict:
    """Launch an AVD detached from the toolkit so it keeps running afterwards."""
    avd_dir = require_avd(avd_home, avd_name)
    exe = _require_file(Path(emulator_exe), "Android Emulator")

    running = adb_serial_for_avd(avd_name, adb_exe, env)
    if running:
        raise RuntimeError(f"The Android emulator '{avd_name}' is already running ({running}).")

    removed_locks = clear_stale_locks(avd_dir)
    command = [str(exe), "-avd", avd_name, *extra_arguments]

    log_handle = None
    if log_path is not None:
        target = Path(log_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        log_handle = target.open("a", encoding="utf-8", errors="replace")

    creationflags = 0
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

    try:
        process = subprocess.Popen(
            command,
            cwd=str(exe.parent),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_handle if log_handle is not None else subprocess.DEVNULL,
            stderr=subprocess.STDOUT if log_handle is not None else subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except OSError as error:
        raise RuntimeError(f"Could not start the Android emulator '{avd_name}': {error}") from error
    finally:
        if log_handle is not None:
            log_handle.close()

    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass
    else:
        detail = ""
        if log_path is not None and Path(log_path).is_file():
            tail = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
            detail = "\n".join(tail)
        raise RuntimeError(
            f"The Android emulator '{avd_name}' exited immediately (code {process.returncode})."
            + (f"\n{detail}" if detail else "")
        )

    return {
        "name": avd_name,
        "pid": process.pid,
        "removed_locks": removed_locks,
        "log": str(log_path) if log_path is not None else "",
    }


def _serial_present(serial: str, adb_exe: str | Path, env: dict[str, str] | None) -> bool:
    adb = _require_file(Path(adb_exe), "ADB")
    result = run_logged_command([str(adb), "devices"], env=env, timeout=30, label="adb-devices")
    return any(item == serial for item, _state in parse_adb_devices(result.stdout))


def stop_avd(
    avd_name: str,
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
    timeout: int = 90,
    poll_interval: float = 1.0,
) -> dict:
    """Stop a running emulator through the emulator console and wait for it to exit."""
    adb = _require_file(Path(adb_exe), "ADB")
    serial = adb_serial_for_avd(avd_name, adb, env)
    if not serial:
        return {"name": avd_name, "stopped": False, "message": "The emulator was not running."}

    result = run_logged_command(
        [str(adb), "-s", serial, "emu", "kill"],
        env=env,
        timeout=60,
        label="adb-emu-kill",
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Could not stop the Android emulator '{avd_name}': "
            f"{result.combined_output.strip() or 'adb emu kill failed'}"
        )

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _serial_present(serial, adb, env):
            return {"name": avd_name, "stopped": True, "serial": serial}
        time.sleep(poll_interval)
    raise RuntimeError(
        f"The Android emulator '{avd_name}' did not stop within {timeout} seconds."
    )


def reset_avd(
    avd_name: str,
    avd_home: str | Path,
    adb_exe: str | Path,
    env: dict[str, str] | None = None,
    timeout: int = 90,
) -> dict:
    """Fully reset an AVD: stop it, drop stale locks, and delete all saved guest state."""
    avd_dir = require_avd(avd_home, avd_name)
    serial = adb_serial_for_avd(avd_name, adb_exe, env)
    if serial:
        stop_avd(avd_name, adb_exe, env, timeout=timeout)

    removed: list[str] = clear_stale_locks(avd_dir)
    freed_bytes = 0
    for entry in persisted_state_entries(avd_dir):
        freed_bytes += _entry_size_bytes(entry)
        _remove_entry(entry)
        removed.append(entry.name)

    remaining = stale_lock_files(avd_dir) + persisted_state_entries(avd_dir)
    if remaining:
        raise RuntimeError(
            f"The Android emulator '{avd_name}' was only partially reset; "
            f"these entries remain: {', '.join(path.name for path in remaining)}."
        )

    return {
        "name": avd_name,
        "stopped": serial is not None,
        "removed": removed,
        "freed_bytes": freed_bytes,
    }
