import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from installer.common import format_batch_command
from installer.logger import CommandResult, get_logger, log_command_result, run_logged_command

_PCT_RE = re.compile(r"(\d{1,3})%")
_PKG_LINE_RE = re.compile(
    r"^\s*[│|]?\s*([a-zA-Z0-9_.-]+(?:[;/][a-zA-Z0-9_.+*-]+)*)\s*(?:\||│|$|\s)"
)
_DEPRECATION_RE = re.compile(r"(deprecated|forwarding to|will be removed)", re.IGNORECASE)
_FATAL_OUTPUT_RE = re.compile(
    r"(Failed to find package|Unknown command|Error:\s+|License not accepted|"
    r"is not recognized as an internal or external command|JAVA_HOME is not set|"
    r"UnsupportedClassVersionError)",
    re.IGNORECASE,
)


@dataclass
class AndroidCliInfo:
    """Detected Android SDK command-line tools implementation."""

    mode: str  # "android_cli" or "sdkmanager"
    executable: Path
    cmdline_tools_dir: Path
    version: str
    sdkmanager_path: Path | None = None
    avdmanager_path: Path | None = None
    supports_licenses_subcommand: bool = False
    sdkmanager_is_forwarding: bool = False


def _read_cmdline_tools_version(cmdline_tools_dir: Path) -> str:
    props_file = cmdline_tools_dir / "source.properties"
    if not props_file.is_file():
        return ""
    for line in props_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("Pkg.Revision="):
            return line.split("=", 1)[1].strip()
    return ""


def _resolve_cmdline_tools_dir(android_dir: Path, explicit_dir: Path | None = None) -> Path | None:
    if explicit_dir and explicit_dir.is_dir():
        return explicit_dir

    latest = android_dir / "cmdline-tools" / "latest"
    if latest.is_dir():
        return latest

    parent = android_dir / "cmdline-tools"
    if parent.is_dir():
        subdirs = sorted((d for d in parent.iterdir() if d.is_dir()), reverse=True)
        for sub in subdirs:
            if (sub / "bin").is_dir():
                return sub
    return None


def _is_forwarding_sdkmanager(sdkmanager_path: Path) -> bool:
    if not sdkmanager_path.is_file() or sdkmanager_path.suffix.lower() not in (".bat", ".cmd"):
        return False
    try:
        text = sdkmanager_path.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return (
        "android.exe" in text
        or "android.bat" in text
        or "forwarding to" in text
        or bool(re.search(r"\bandroid(?:\.exe|\.bat)?\s+sdk\b", text))
    )


def detect_android_cli(
    android_dir: Path,
    cmdline_tools_dir: Path | None = None,
    env: dict[str, str] | None = None,
) -> AndroidCliInfo:
    """Detect installed Android command-line tools and determine supported CLI syntax."""
    logger = get_logger()
    tools_dir = _resolve_cmdline_tools_dir(android_dir, cmdline_tools_dir)
    if not tools_dir:
        raise RuntimeError(f"Android command-line tools not found under '{android_dir / 'cmdline-tools'}'.")

    bin_dir = tools_dir / "bin"
    version = _read_cmdline_tools_version(tools_dir)

    android_exe = next(
        (p for p in (bin_dir / "android.exe", bin_dir / "android.bat", bin_dir / "android.cmd") if p.is_file()),
        None,
    )
    sdkmanager_path = next(
        (p for p in (bin_dir / "sdkmanager.bat", bin_dir / "sdkmanager.cmd", bin_dir / "sdkmanager") if p.is_file()),
        None,
    )
    avdmanager_path = next(
        (p for p in (bin_dir / "avdmanager.bat", bin_dir / "avdmanager.cmd", bin_dir / "avdmanager") if p.is_file()),
        None,
    )
    sdkmanager_forwards = _is_forwarding_sdkmanager(sdkmanager_path) if sdkmanager_path else False

    if android_exe is not None:
        sdk_help_text = ""
        supports_sdk = False
        supports_licenses = False
        try:
            probe_cmd: list[str] | str = [str(android_exe), "sdk", "--help"]
            if os.name == "nt" and android_exe.suffix.lower() in (".bat", ".cmd"):
                probe_cmd = format_batch_command(probe_cmd)
            res = run_logged_command(probe_cmd, env=env, timeout=120, label="android-cli-probe")
            sdk_help_text = res.combined_output
            supports_sdk = res.returncode == 0 or "install" in sdk_help_text.lower()
            supports_licenses = bool(
                re.search(r"\blicenses\b", sdk_help_text, re.IGNORECASE)
            )
        except Exception as err:
            logger.warning("Failed to probe android CLI help: %s", err)
            supports_sdk = True

        if supports_sdk:
            logger.info(
                "Detected newer Android CLI at %s (cmdline-tools version=%s, sdkmanager_forwards=%s)",
                android_exe,
                version or "unknown",
                sdkmanager_forwards,
            )
            return AndroidCliInfo(
                mode="android_cli",
                executable=android_exe,
                cmdline_tools_dir=tools_dir,
                version=version,
                sdkmanager_path=sdkmanager_path,
                avdmanager_path=avdmanager_path,
                supports_licenses_subcommand=supports_licenses,
                sdkmanager_is_forwarding=sdkmanager_forwards,
            )

    if sdkmanager_path is not None:
        if sdkmanager_forwards:
            raise RuntimeError(
                f"'{sdkmanager_path}' forwards to Android CLI, but android.exe was not found in '{bin_dir}'."
            )
        logger.info(
            "Detected legacy sdkmanager at %s (cmdline-tools version=%s)",
            sdkmanager_path,
            version or "unknown",
        )
        return AndroidCliInfo(
            mode="sdkmanager",
            executable=sdkmanager_path,
            cmdline_tools_dir=tools_dir,
            version=version,
            sdkmanager_path=sdkmanager_path,
            avdmanager_path=avdmanager_path,
            supports_licenses_subcommand=False,
            sdkmanager_is_forwarding=False,
        )

    raise RuntimeError(f"No Android SDK CLI executable (android.exe or sdkmanager.bat) found in '{bin_dir}'.")


def translate_package_id(package_id: str, mode: str) -> str:
    """Translate Android SDK package IDs between legacy ';' syntax and newer '/' syntax."""
    if mode == "android_cli":
        return package_id.replace(";", "/")
    return package_id.replace("/", ";")


def _prepare_popen_cmd(cmd: list[str], executable: Path) -> list[str] | str:
    if os.name == "nt" and executable.suffix.lower() in (".bat", ".cmd"):
        return format_batch_command(cmd)
    return cmd


def run_cli_streaming(
    executable: Path,
    cmd: list[str],
    env: dict[str, str],
    accept_prompts: bool = False,
    on_progress=None,
    base_pct: int = 0,
    span_pct: int = 50,
    label: str = "android-cli",
) -> CommandResult:
    """Run an Android CLI command, capturing stdout/stderr separately and logging everything."""
    popen_cmd = _prepare_popen_cmd(cmd, executable)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    logger = get_logger()
    started = time.monotonic()

    try:
        process = subprocess.Popen(
            popen_cmd,
            stdin=subprocess.PIPE if accept_prompts else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creationflags,
        )
    except FileNotFoundError as error:
        raise RuntimeError(f"Executable not found: {executable}") from error
    except PermissionError as error:
        raise RuntimeError(f"Permission denied executing {executable}: {error}") from error
    except OSError as error:
        raise RuntimeError(f"Failed to launch {executable}: {error}") from error

    try:
        if accept_prompts and process.stdin:
            try:
                process.stdin.write("y\n" * 60)
                process.stdin.flush()
                process.stdin.close()
            except OSError:
                pass

        stdout_lines: list[str] = []
        stderr_lines: list[str] = []

        def _drain(stream, bucket: list[str], report_progress: bool):
            if not stream:
                return
            for raw_line in stream:
                line = raw_line.rstrip("\r\n")
                bucket.append(line)
                stripped = line.strip()
                if not stripped:
                    continue
                if _DEPRECATION_RE.search(stripped):
                    logger.warning("[%s] Deprecation/forwarding notice: %s", label, stripped)
                if report_progress and on_progress:
                    match = _PCT_RE.search(stripped)
                    pct = base_pct + int((int(match.group(1)) / 100.0) * span_pct) if match else base_pct
                    on_progress(stripped[:90], min(99, pct))

        t_out = threading.Thread(target=_drain, args=(process.stdout, stdout_lines, True), daemon=True)
        t_err = threading.Thread(target=_drain, args=(process.stderr, stderr_lines, False), daemon=True)
        t_out.start()
        t_err.start()

        return_code = process.wait()
        t_out.join(timeout=5)
        t_err.join(timeout=5)
    finally:
        for pipe in (process.stdin, process.stdout, process.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass

    res = CommandResult(
        command=cmd,
        returncode=return_code,
        stdout="\n".join(stdout_lines),
        stderr="\n".join(stderr_lines),
        duration_sec=time.monotonic() - started,
    )
    log_command_result(res, label=label)

    if res.returncode != 0:
        tail = [line.strip() for line in (stderr_lines + stdout_lines) if line.strip()][-6:]
        details = " | ".join(tail) if tail else f"Exit code {res.returncode}"
        raise RuntimeError(f"{executable.name} failed (exit {res.returncode}): {details}")

    fatal_match = _FATAL_OUTPUT_RE.search(res.combined_output)
    if fatal_match:
        tail = [line.strip() for line in (stderr_lines + stdout_lines) if line.strip()][-5:]
        raise RuntimeError(f"{executable.name} reported an error: {' | '.join(tail)}")

    return res


def parse_package_list(output: str) -> list[str]:
    """Extract package identifiers from sdkmanager --list or android sdk list output."""
    packages: list[str] = []
    seen: set[str] = set()
    for raw_line in output.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("-") or stripped.startswith("="):
            continue
        lower = stripped.lower()
        if lower.startswith("path ") or lower.startswith("installed packages") or lower.startswith("available packages"):
            continue
        match = _PKG_LINE_RE.match(stripped)
        if not match:
            continue
        candidate = match.group(1).strip()
        # Ignore header/prose words that don't resemble SDK package IDs
        if "/" not in candidate and ";" not in candidate and "-" not in candidate and candidate != "emulator":
            continue
        if candidate not in seen:
            seen.add(candidate)
            packages.append(candidate)
    return packages


def list_packages(
    cli_info: AndroidCliInfo,
    android_dir: Path,
    env: dict[str, str],
    pattern: str | None = None,
    include_all: bool = True,
) -> list[str]:
    """Query installed or available Android SDK packages using the detected CLI."""
    if cli_info.mode == "android_cli":
        cmd = [str(cli_info.executable), f"--sdk={android_dir}", "sdk", "list"]
        if include_all:
            cmd.append("--all")
        if pattern:
            cmd.append(pattern)
    else:
        cmd = [
            str(cli_info.executable),
            f"--sdk_root={android_dir}",
            "--list" if include_all else "--list_installed",
        ]

    res = run_cli_streaming(
        cli_info.executable,
        cmd,
        env=env,
        accept_prompts=False,
        label=f"{cli_info.mode}-list",
    )
    return parse_package_list(res.combined_output)


def install_packages(
    cli_info: AndroidCliInfo,
    android_dir: Path,
    packages: list[str],
    env: dict[str, str],
    on_progress=None,
    base_pct: int = 35,
    span_pct: int = 50,
) -> CommandResult:
    """Install Android SDK packages using the detected CLI implementation."""
    translated = [translate_package_id(pkg, cli_info.mode) for pkg in packages]
    if cli_info.mode == "android_cli":
        cmd = [str(cli_info.executable), f"--sdk={android_dir}", "sdk", "install", *translated]
    else:
        cmd = [str(cli_info.executable), f"--sdk_root={android_dir}", "--install", *translated]

    return run_cli_streaming(
        cli_info.executable,
        cmd,
        env=env,
        accept_prompts=True,
        on_progress=on_progress,
        base_pct=base_pct,
        span_pct=span_pct,
        label=f"{cli_info.mode}-install",
    )


def are_licenses_accepted(android_dir: Path) -> tuple[bool, str]:
    """Verify whether required Android SDK license files exist and are non-empty."""
    licenses_dir = android_dir / "licenses"
    if not licenses_dir.is_dir():
        return False, f"Android SDK licenses directory missing at '{licenses_dir}'."

    main_license = licenses_dir / "android-sdk-license"
    if not main_license.is_file() or not main_license.read_text(encoding="utf-8", errors="replace").strip():
        return False, f"Primary SDK license file '{main_license}' is missing or empty."

    return True, f"Android SDK licenses accepted in '{licenses_dir}'."


def accept_licenses(
    cli_info: AndroidCliInfo,
    android_dir: Path,
    env: dict[str, str],
    on_progress=None,
    base_pct: int = 15,
    span_pct: int = 20,
    force: bool = False,
) -> str:
    """Accept required Android SDK licenses and verify license files exist afterward."""
    already_ok, msg = are_licenses_accepted(android_dir)
    if already_ok and not force:
        get_logger().info("Existing Android SDK licenses detected: %s", msg)
        return msg

    if cli_info.mode == "android_cli":
        if cli_info.supports_licenses_subcommand:
            cmd = [str(cli_info.executable), f"--sdk={android_dir}", "sdk", "licenses"]
            run_cli_streaming(
                cli_info.executable,
                cmd,
                env=env,
                accept_prompts=True,
                on_progress=on_progress,
                base_pct=base_pct,
                span_pct=span_pct,
                label="android-cli-licenses",
            )
        elif (
            cli_info.sdkmanager_path
            and cli_info.sdkmanager_path.is_file()
            and not cli_info.sdkmanager_is_forwarding
        ):
            cmd = [str(cli_info.sdkmanager_path), f"--sdk_root={android_dir}", "--licenses"]
            run_cli_streaming(
                cli_info.sdkmanager_path,
                cmd,
                env=env,
                accept_prompts=True,
                on_progress=on_progress,
                base_pct=base_pct,
                span_pct=span_pct,
                label="sdkmanager-licenses-fallback",
            )
        else:
            # Modern Android CLI (cmdline-tools >= 20/23) removed `sdkmanager --licenses`
            # and writes licenses/<name> automatically during `android sdk install`.
            if already_ok:
                get_logger().info("Android SDK licenses already verified under Android CLI: %s", msg)
                return msg
            get_logger().info(
                "Android CLI lacks a standalone licenses subcommand and sdkmanager.bat is a forwarding shim; "
                "ensuring platform-tools via `android sdk install` to materialize SDK licenses."
            )
            install_packages(
                cli_info,
                android_dir,
                ["platform-tools"],
                env=env,
                on_progress=on_progress,
                base_pct=base_pct,
                span_pct=span_pct,
            )
    else:
        cmd = [str(cli_info.executable), f"--sdk_root={android_dir}", "--licenses"]
        run_cli_streaming(
            cli_info.executable,
            cmd,
            env=env,
            accept_prompts=True,
            on_progress=on_progress,
            base_pct=base_pct,
            span_pct=span_pct,
            label="sdkmanager-licenses",
        )

    verified, verify_msg = are_licenses_accepted(android_dir)
    if not verified:
        raise RuntimeError(f"Android SDK license verification failed after acceptance: {verify_msg}")
    return verify_msg
