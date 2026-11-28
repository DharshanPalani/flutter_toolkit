import platform
import shutil
import socket
import sys
from pathlib import Path

from installer import env_manager, java_manager
from installer.common import get_system_memory_info


def run(installation_path: str) -> dict:
    results = []

    def add_result(name, passed, message):
        results.append({
            "name": name,
            "passed": passed,
            "message": message,
        })

    # Operating System
    is_windows = sys.platform == "win32"
    add_result("Operating System", is_windows, platform.platform())

    # Architecture
    architecture = platform.machine().lower()
    architecture_ok = architecture in ("amd64", "x86_64")
    add_result("System Architecture", architecture_ok, architecture)

    # Disk Space
    try:
        path = Path(installation_path)
        drive = path.anchor
        if not drive:
            raise ValueError("Invalid installation path")

        usage = shutil.disk_usage(drive)
        free_gb = usage.free / (1024 ** 3)
        disk_ok = free_gb >= 15

        add_result(
            "Disk Space",
            disk_ok,
            f"{free_gb:.2f} GB available (15 GB required)",
        )
    except (OSError, ValueError) as error:
        add_result("Disk Space", False, str(error))

    # Internet
    try:
        socket.create_connection(("dl.google.com", 443), timeout=5).close()
        add_result("Internet Connection", True, "Connection available")
    except OSError:
        add_result("Internet Connection", False, "Unable to connect to download server")

    # Installation Directory
    try:
        path = Path(installation_path)
        path.mkdir(parents=True, exist_ok=True)
        test_file = path / ".write_test"
        test_file.write_text("test", encoding="utf-8")
        test_file.unlink()
        add_result("Installation Directory", True, str(path))
    except OSError as error:
        add_result("Installation Directory", False, str(error))

    # PowerShell
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    add_result("PowerShell", powershell is not None, powershell or "PowerShell not found")

    # Java JDK detection & compatibility
    java_info = java_manager.select_compatible_java()
    add_result("Java JDK", bool(java_info["compatible"]), java_info["message"])

    # Collect environment and system context for downstream stages
    paths = env_manager.resolve_install_paths(installation_path)
    mem_info = get_system_memory_info()
    existing_env = env_manager.inspect_existing_environment(paths)
    existing_installs = env_manager.detect_existing_installations(paths)
    env_conflicts = [
        f"{var}: {info['effective_expanded']} -> {info['target']}"
        for var, info in existing_env.items()
        if info.get("conflicts")
    ]

    return {
        "success": all(item["passed"] for item in results),
        "results": results,
        "data": {
            "ram_total_gib": mem_info["total_gib"],
            "java_status": java_info,
            "existing_env": existing_env,
            "existing_installations": existing_installs,
            "env_conflicts": env_conflicts,
        },
    }
