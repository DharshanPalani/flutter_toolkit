import ctypes
import hashlib
import os
import shutil
import urllib.request
import winreg
import zipfile
from pathlib import Path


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


def safe_extract_zip(zip_path: Path, dest_dir: Path):
    """Extract a zip archive while guarding against path traversal."""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as archive:
        for member in archive.infolist():
            target = (dest_resolved / member.filename).resolve()
            if dest_resolved != target and dest_resolved not in target.parents:
                raise RuntimeError(f"Unsafe zip entry detected: {member.filename}")
        archive.extractall(dest_resolved)


def merge_path_entries(existing_path: str, additions: list[str]) -> str:
    """Append missing directories to a Windows PATH string without clobbering existing entries."""
    entries = [entry for entry in existing_path.split(";") if entry.strip()]
    normalized = {os.path.normcase(os.path.normpath(entry.strip())) for entry in entries}

    for item in additions:
        norm_item = os.path.normcase(os.path.normpath(item))
        if norm_item not in normalized:
            entries.append(item)
            normalized.add(norm_item)

    return ";".join(entries)


def set_user_env(env_vars: dict[str, str] | None = None, path_additions: list[str] | None = None):
    """Persist User environment variables and append missing PATH entries safely."""
    env_vars = env_vars or {}
    path_additions = path_additions or []

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        "Environment",
        0,
        winreg.KEY_READ | winreg.KEY_WRITE,
    ) as key:
        for name, value in env_vars.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

        if path_additions:
            try:
                existing_path, value_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                existing_path, value_type = "", winreg.REG_EXPAND_SZ

            updated_path = merge_path_entries(existing_path, path_additions)
            reg_type = (
                value_type
                if value_type in (winreg.REG_SZ, winreg.REG_EXPAND_SZ)
                else winreg.REG_EXPAND_SZ
            )
            winreg.SetValueEx(key, "Path", 0, reg_type, updated_path)

    for name, value in env_vars.items():
        os.environ[name] = value

    if path_additions:
        os.environ["PATH"] = merge_path_entries(os.environ.get("PATH", ""), path_additions)

    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, None)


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
