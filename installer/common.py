import ctypes
import hashlib
import shutil
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from installer.env_manager import merge_path_entries, set_user_env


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


def get_system_memory_info() -> dict[str, float]:
    """Return total and available physical memory in GiB on Windows."""
    mem = _MemoryStatusEx(dwLength=ctypes.sizeof(_MemoryStatusEx))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
        return {"total_gib": 0.0, "available_gib": 0.0}
    gib = 1024 ** 3
    return {
        "total_gib": mem.ullTotalPhys / gib,
        "available_gib": mem.ullAvailPhys / gib,
    }


def get_total_ram_gib() -> float:
    """Return total physical memory in GiB on Windows."""
    return get_system_memory_info()["total_gib"]


def verify_file_checksum(
    file_path: Path,
    expected_checksum: str,
    checksum_type: str = "sha256",
    expected_size: int = 0,
) -> bool:
    """Verify file existence, optional byte size, and cryptographic digest."""
    if not file_path.is_file():
        return False

    if expected_size and file_path.stat().st_size != expected_size:
        return False

    hasher = hashlib.new(checksum_type)
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)

    return hasher.hexdigest().lower() == expected_checksum.lower()


def download_file(
    url: str,
    part_path: Path,
    label: str,
    expected_size: int = 0,
    on_progress=None,
    start_pct: int = 10,
    span_pct: int = 60,
):
    """Download a file to a temporary .part path while reporting progress."""
    part_path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"},
    )

    downloaded = 0
    chunk_size = 256 * 1024

    try:
        with urllib.request.urlopen(request, timeout=60) as response, part_path.open("wb") as out:
            total = expected_size or int(response.headers.get("Content-Length") or 0)
            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)

                if on_progress:
                    mb_done = downloaded / (1024 * 1024)
                    if total > 0:
                        mb_total = total / (1024 * 1024)
                        pct = start_pct + int((downloaded / total) * span_pct)
                        on_progress(
                            f"Downloading {label} ({mb_done:.1f} / {mb_total:.1f} MB)...",
                            min(99, pct),
                        )
                    else:
                        on_progress(
                            f"Downloading {label} ({mb_done:.1f} MB)...",
                            start_pct + span_pct // 2,
                        )
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Download failed for {label} (HTTP {error.code}: {error.reason}).") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Network error while downloading {label}: {error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError(f"Download timed out for {label}.") from error


def safe_extract_zip(zip_path: Path, dest_dir: Path):
    """Extract a zip archive while guarding against path traversal."""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as archive:
        for member in archive.infolist():
            target = (dest_resolved / member.filename).resolve()
            if dest_resolved != target and dest_resolved not in target.parents:
                raise RuntimeError(f"Unsafe zip entry detected: {member.filename}")
        archive.extractall(dest_resolved)


def format_batch_command(args: list[str]) -> str:
    """Format a Windows batch (.bat/.cmd) command line, quoting delimiters like ';' and '='."""
    delimiters = (' ', '\t', '"', ';', '=', ',', '&', '|', '<', '>', '^', '(', ')')
    quoted = []
    for arg in args:
        if not arg or any(ch in arg for ch in delimiters):
            quoted.append('"' + arg.replace('"', '\\"') + '"')
        else:
            quoted.append(arg)
    return " ".join(quoted)


def move_directory_contents(source_dir: Path, target_dir: Path):
    """Move an extracted folder into target_dir, preserving unrelated files if target_dir is non-empty."""
    if target_dir.exists() and not any(target_dir.iterdir()):
        target_dir.rmdir()

    if not target_dir.exists():
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source_dir), str(target_dir))
        return

    for item in source_dir.iterdir():
        dest = target_dir / item.name
        if dest.exists():
            if dest.is_dir() and item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
                shutil.rmtree(item)
            else:
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
                shutil.move(str(item), str(dest))
        else:
            shutil.move(str(item), str(dest))
