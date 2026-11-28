import shutil
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from installer import android_cli, env_manager
from installer.common import (
    download_file,
    move_directory_contents,
    safe_extract_zip,
    verify_file_checksum,
)

ANDROID_REPO_BASE_URL = "https://dl.google.com/android/repository/"
ANDROID_REPO_INDEX_URL = f"{ANDROID_REPO_BASE_URL}repository2-3.xml"


def fetch_cmdline_tools_metadata(index_url: str = ANDROID_REPO_INDEX_URL, timeout: int = 30) -> dict:
    """Fetch download metadata for the latest Windows Android command-line tools."""
    request = urllib.request.Request(
        index_url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            xml_bytes = response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(f"Network error fetching Android command-line tools metadata: {error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError("Timed out fetching Android command-line tools metadata.") from error

    root = ET.fromstring(xml_bytes)

    for package in root.findall(".//remotePackage"):
        if package.attrib.get("path") != "cmdline-tools;latest":
            continue

        for archive in package.findall(".//archive"):
            if archive.findtext("host-os") != "windows":
                continue

            complete = archive.find("complete")
            if complete is None:
                continue

            rel_url = (complete.findtext("url") or "").strip()
            size_text = (complete.findtext("size") or "0").strip()
            checksum_elem = complete.find("checksum")

            if not rel_url or checksum_elem is None or not checksum_elem.text:
                continue

            full_url = rel_url if rel_url.startswith("http") else f"{ANDROID_REPO_BASE_URL}{rel_url}"
            filename = Path(rel_url).name

            return {
                "url": full_url,
                "filename": filename,
                "size": int(size_text),
                "checksum": checksum_elem.text.strip().lower(),
                "checksum_type": checksum_elem.attrib.get("type", "sha1").lower(),
            }

    raise RuntimeError("Could not find Windows cmdline-tools;latest in Google repository metadata.")


def _resolve_paths(config: dict) -> dict:
    paths = env_manager.resolve_install_paths(config["root_path"])
    return {
        "android": Path(config.get("android", paths["android"])),
        "cache": Path(config.get("cache", paths["cache"])),
        "temp": Path(config.get("temp", paths["temp"])),
    }


def _has_any_cli(bin_dir: Path) -> bool:
    return any(
        (bin_dir / name).is_file()
        for name in ("android.exe", "android.bat", "sdkmanager.bat", "sdkmanager.cmd")
    )


def run(config: dict, on_progress=None) -> dict:
    """Download, verify, and install Android command-line tools into cmdline-tools/latest."""
    paths = _resolve_paths(config)
    android_dir = paths["android"]
    cache_dir = paths["cache"]
    temp_dir = paths["temp"]

    latest_dir = android_dir / "cmdline-tools" / "latest"
    sdkmanager_bat = latest_dir / "bin" / "sdkmanager.bat"

    if _has_any_cli(latest_dir / "bin"):
        cli_info = android_cli.detect_android_cli(android_dir, latest_dir)
        if on_progress:
            on_progress("Existing Android command-line tools found; reusing.", 100)
        return {
            "success": True,
            "message": "Android command-line tools already installed.",
            "data": {
                "android": str(android_dir),
                "cmdline_tools": str(latest_dir),
                "sdkmanager": str(cli_info.sdkmanager_path or sdkmanager_bat),
                "android_cli_mode": cli_info.mode,
                "android_cli_exe": str(cli_info.executable),
                "cmdline_tools_version": cli_info.version,
            },
        }

    extract_dir = temp_dir / "cmdline_tools_extract"
    part_path = None

    try:
        if on_progress:
            on_progress("Fetching official Android command-line tools metadata...", 5)

        meta = fetch_cmdline_tools_metadata()
        cached_zip = cache_dir / meta["filename"]
        part_path = temp_dir / f"{meta['filename']}.part"

        if verify_file_checksum(cached_zip, meta["checksum"], meta["checksum_type"], meta["size"]):
            if on_progress:
                on_progress("Using verified cached command-line tools archive.", 70)
        else:
            download_file(
                meta["url"],
                part_path,
                label="command-line tools",
                expected_size=meta["size"],
                on_progress=on_progress,
            )

            if on_progress:
                on_progress("Verifying command-line tools download...", 75)

            if not verify_file_checksum(part_path, meta["checksum"], meta["checksum_type"], meta["size"]):
                raise RuntimeError("Downloaded command-line tools archive failed checksum verification.")

            cache_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(part_path), str(cached_zip))

        if on_progress:
            on_progress("Extracting Android command-line tools...", 85)

        if extract_dir.exists():
            shutil.rmtree(extract_dir, ignore_errors=True)
        extract_dir.mkdir(parents=True, exist_ok=True)

        safe_extract_zip(cached_zip, extract_dir)

        source_dir = extract_dir / "cmdline-tools"
        if not _has_any_cli(source_dir / "bin"):
            raise RuntimeError("Extracted archive did not contain cmdline-tools/bin CLI executables.")

        move_directory_contents(source_dir, latest_dir)

        if not _has_any_cli(latest_dir / "bin"):
            raise RuntimeError("Installation verification failed: Android command-line tools CLI is missing.")

        cli_info = android_cli.detect_android_cli(android_dir, latest_dir)

        if on_progress:
            on_progress("Android command-line tools installed.", 100)

        return {
            "success": True,
            "message": "Android command-line tools installed successfully.",
            "data": {
                "android": str(android_dir),
                "cmdline_tools": str(latest_dir),
                "sdkmanager": str(cli_info.sdkmanager_path or sdkmanager_bat),
                "android_cli_mode": cli_info.mode,
                "android_cli_exe": str(cli_info.executable),
                "cmdline_tools_version": cli_info.version,
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": str(error),
            "data": {},
        }
    finally:
        if part_path and part_path.exists():
            part_path.unlink(missing_ok=True)
        if extract_dir.exists():
            shutil.rmtree(extract_dir, ignore_errors=True)
