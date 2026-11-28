import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

from installer.common import download_file, merge_path_entries, verify_file_checksum

VSCODE_UPDATE_URL = "https://update.code.visualstudio.com/api/update/win32-x64-user/stable/latest"
REQUIRED_EXTENSIONS = ("Dart-Code.dart-code", "Dart-Code.flutter")


def parse_vscode_metadata(data: dict) -> dict:
    """Extract installer URL, version, and SHA-256 from Microsoft VS Code update metadata."""
    url = (data.get("url") or "").strip()
    sha256 = (data.get("sha256hash") or "").strip().lower()
    version = (data.get("productVersion") or data.get("name") or "").strip()

    if not url or not sha256:
        raise RuntimeError("Invalid VS Code release metadata: missing url or sha256hash.")

    filename = Path(urllib.request.urlparse(url).path).name or "VSCodeUserSetup-x64.exe"
    return {
        "url": url,
        "filename": filename,
        "version": version,
        "checksum": sha256,
        "checksum_type": "sha256",
    }


def fetch_vscode_metadata(index_url: str = VSCODE_UPDATE_URL, timeout: int = 30) -> dict:
    """Fetch official Windows 64-bit User Installer metadata for VS Code."""
    request = urllib.request.Request(
        index_url,
        headers={"User-Agent": "FlutterToolkitInstaller/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return parse_vscode_metadata(payload)


def find_vscode_cli() -> Path | None:
    """Locate VS Code CLI (code.cmd) via PATH or standard Windows install locations."""
    for cmd_name in ("code.cmd", "code"):
        found = shutil.which(cmd_name)
        if found:
            candidate = Path(found)
            if candidate.suffix.lower() == ".cmd" and candidate.is_file():
                return candidate
            cmd_sibling = candidate.with_suffix(".cmd")
            if cmd_sibling.is_file():
                return cmd_sibling

    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft VS Code" / "bin" / "code.cmd",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft VS Code" / "bin" / "code.cmd",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    return None


def _run_subprocess(args: list[str], env: dict | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
        creationflags=creationflags,
    )


def list_installed_extensions(code_cli: Path) -> set[str]:
    """Return lowercase IDs of currently installed VS Code extensions."""
    result = _run_subprocess([str(code_cli), "--list-extensions"], timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"Failed to query VS Code extensions: {result.stdout.strip()}")
    return {line.strip().lower() for line in result.stdout.splitlines() if line.strip()}


def run(config: dict, on_progress=None) -> dict:
    """Detect or install VS Code and ensure Flutter & Dart extensions are installed."""
    root = Path(config["root_path"])
    cache_dir = Path(config.get("cache", root / "cache"))
    temp_dir = Path(config.get("temp", root / "temp"))

    part_path = None

    try:
        if on_progress:
            on_progress("Checking for existing Visual Studio Code installation...", 5)

        code_cli = find_vscode_cli()
        installed_vscode = False

        if code_cli:
            if on_progress:
                on_progress("Existing Visual Studio Code detected; reusing.", 55)
        else:
            if on_progress:
                on_progress("Fetching official Visual Studio Code release metadata...", 10)

            meta = fetch_vscode_metadata()
            cached_exe = cache_dir / meta["filename"]
            part_path = temp_dir / f"{meta['filename']}.part"

            if verify_file_checksum(cached_exe, meta["checksum"], meta["checksum_type"]):
                if on_progress:
                    on_progress(f"Using verified cached VS Code {meta['version']} installer.", 40)
            else:
                download_file(
                    meta["url"],
                    part_path,
                    label=f"VS Code {meta['version']}",
                    on_progress=on_progress,
                    start_pct=15,
                    span_pct=30,
                )

                if on_progress:
                    on_progress("Verifying Visual Studio Code installer checksum...", 47)

                if not verify_file_checksum(part_path, meta["checksum"], meta["checksum_type"]):
                    raise RuntimeError("Downloaded VS Code installer failed SHA-256 verification.")

                cache_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(part_path), str(cached_exe))

            if on_progress:
                on_progress("Installing Visual Studio Code silently...", 50)

            install_res = _run_subprocess(
                [
                    str(cached_exe),
                    "/VERYSILENT",
                    "/NORESTART",
                    "/MERGETASKS=!runcode,addcontextmenufiles,addcontextmenufolders,associatewithfiles,addtopath",
                ],
                timeout=600,
            )
            if install_res.returncode != 0:
                raise RuntimeError(
                    f"VS Code installer exited with code {install_res.returncode}: {install_res.stdout.strip()}"
                )

            code_cli = find_vscode_cli()
            if not code_cli:
                raise RuntimeError("VS Code installation finished, but code.cmd could not be located.")

            os.environ["PATH"] = merge_path_entries(os.environ.get("PATH", ""), [str(code_cli.parent)])
            installed_vscode = True

        if on_progress:
            on_progress("Checking installed VS Code extensions...", 65)

        installed_exts = list_installed_extensions(code_cli)
        missing = [ext for ext in REQUIRED_EXTENSIONS if ext.lower() not in installed_exts]

        if missing:
            # Installing Dart-Code.flutter automatically installs Dart-Code.dart-code as a dependency,
            # so install Flutter first if both are missing, then re-check before installing Dart separately.
            if "Dart-Code.flutter" in missing:
                if on_progress:
                    on_progress("Installing VS Code extension: Dart-Code.flutter...", 75)
                ext_res = _run_subprocess([str(code_cli), "--install-extension", "Dart-Code.flutter"], timeout=180)
                if ext_res.returncode != 0:
                    raise RuntimeError(f"Failed to install Dart-Code.flutter: {ext_res.stdout.strip()}")
                installed_exts = list_installed_extensions(code_cli)
                missing = [ext for ext in REQUIRED_EXTENSIONS if ext.lower() not in installed_exts]

            for idx, ext in enumerate(missing, start=1):
                if on_progress:
                    pct = 85 + int((idx / max(1, len(missing))) * 10)
                    on_progress(f"Installing VS Code extension: {ext}...", pct)
                ext_res = _run_subprocess([str(code_cli), "--install-extension", ext], timeout=180)
                if ext_res.returncode != 0:
                    raise RuntimeError(f"Failed to install {ext}: {ext_res.stdout.strip()}")

            verified_exts = list_installed_extensions(code_cli)
            still_missing = [ext for ext in REQUIRED_EXTENSIONS if ext.lower() not in verified_exts]
            if still_missing:
                raise RuntimeError(f"VS Code extensions missing after installation: {', '.join(still_missing)}")

        if on_progress:
            on_progress("Visual Studio Code and Flutter extensions are ready.", 100)

        msg = (
            "Visual Studio Code installed and configured with Flutter extensions."
            if installed_vscode
            else "Visual Studio Code and Flutter extensions are ready."
        )

        return {
            "success": True,
            "message": msg,
            "data": {
                "vscode_cli": str(code_cli),
                "vscode_extensions": list(REQUIRED_EXTENSIONS),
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
