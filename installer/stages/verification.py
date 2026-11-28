import os
import re
import subprocess
from pathlib import Path

from installer.common import merge_path_entries
from installer.stages import android_sdk, flutter, vscode

_FLUTTER_OK_RE = re.compile(r"^\s*\[[✓√]\]\s+Flutter\b", re.IGNORECASE | re.MULTILINE)
_ANDROID_OK_RE = re.compile(r"^\s*\[[✓√]\]\s+Android toolchain\b", re.IGNORECASE | re.MULTILINE)
_ANDROID_FAIL_RE = re.compile(r"^\s*\[[✗×X]\]\s+Android toolchain\b", re.IGNORECASE | re.MULTILINE)
_LICENSE_ISSUE_RE = re.compile(
    r"(Android license status unknown|Some Android licenses not accepted|licenses not accepted)",
    re.IGNORECASE,
)


def _run_cmd(args: list[str], env: dict, timeout: int = 180) -> subprocess.CompletedProcess:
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


def _build_env(config: dict, root: Path, flutter_dir: Path, android_dir: Path) -> dict:
    env = os.environ.copy()
    java_home = android_sdk.find_java_home()
    if java_home:
        env["JAVA_HOME"] = java_home

    env["ANDROID_HOME"] = str(android_dir)
    env["ANDROID_SDK_ROOT"] = str(android_dir)

    extra_paths = [
        str(flutter_dir / "bin"),
        str(android_dir / "platform-tools"),
        str(android_dir / "cmdline-tools" / "latest" / "bin"),
        str(android_dir / "emulator"),
    ]
    if java_home:
        extra_paths.append(str(Path(java_home) / "bin"))
    git_dir = flutter.find_git_dir()
    if git_dir:
        extra_paths.append(git_dir)
    code_cli = vscode.find_vscode_cli()
    if code_cli:
        extra_paths.append(str(code_cli.parent))

    env["PATH"] = merge_path_entries(env.get("PATH", ""), extra_paths)
    return env


def _has_accepted_licenses(android_dir: Path) -> bool:
    licenses_dir = android_dir / "licenses"
    return licenses_dir.is_dir() and any(licenses_dir.iterdir())


def _has_avd(emulator_exe: Path, env: dict) -> tuple[bool, str]:
    if not emulator_exe.is_file():
        return False, "Emulator binary not installed"
    res = _run_cmd([str(emulator_exe), "-list-avds"], env=env, timeout=30)
    if res.returncode == 0:
        avds = [line.strip() for line in res.stdout.splitlines() if line.strip()]
        if avds:
            return True, f"Available ({avds[0]})"
    return False, "No AVD found"


def evaluate_environment(config: dict, doctor_output: str, doctor_returncode: int, env: dict) -> list[dict]:
    """Build structured verification results from flutter doctor and tool checks."""
    root = Path(config["root_path"])
    flutter_dir = Path(config.get("flutter", root / "flutter"))
    android_dir = Path(config.get("android", root / "android-sdk"))

    flutter_bat = flutter_dir / "bin" / "flutter.bat"
    dart_bat = flutter_dir / "bin" / "dart.bat"
    dart_exe = flutter_dir / "bin" / "cache" / "dart-sdk" / "bin" / "dart.exe"
    adb_exe = android_dir / "platform-tools" / "adb.exe"
    emulator_exe = android_dir / "emulator" / "emulator.exe"

    results = []

    def add(name: str, passed: bool, message: str, optional: bool = False):
        results.append({
            "name": name,
            "passed": passed,
            "optional": optional,
            "message": message,
        })

    # 1. Flutter SDK
    flutter_ok = flutter_bat.is_file() and (doctor_returncode == 0 or bool(_FLUTTER_OK_RE.search(doctor_output)))
    add("Flutter SDK", flutter_ok, str(flutter_dir) if flutter_ok else "Flutter SDK check failed")

    # 2. Dart SDK
    dart_ok = dart_bat.is_file() or dart_exe.is_file()
    if dart_ok and dart_bat.is_file():
        dart_res = _run_cmd([str(dart_bat), "--version"], env=env, timeout=30)
        dart_ok = dart_res.returncode == 0
        dart_msg = dart_res.stdout.strip().splitlines()[0] if dart_ok and dart_res.stdout.strip() else "Dart SDK ready"
    else:
        dart_msg = "Dart SDK ready" if dart_ok else "Dart SDK not found"
    add("Dart SDK", dart_ok, dart_msg)

    # 3. Android SDK
    has_platforms = (android_dir / "platforms").is_dir() and any((android_dir / "platforms").iterdir())
    has_sdkman = (android_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat").is_file()
    android_doctor_bad = bool(_ANDROID_FAIL_RE.search(doctor_output))
    android_ok = has_sdkman and has_platforms and not android_doctor_bad
    add("Android SDK", android_ok, str(android_dir) if android_ok else "Android SDK incomplete")

    # 4. Android Licenses
    license_issue = bool(_LICENSE_ISSUE_RE.search(doctor_output))
    licenses_ok = (_has_accepted_licenses(android_dir) or bool(_ANDROID_OK_RE.search(doctor_output))) and not license_issue
    add("Android Licenses", licenses_ok, "Accepted" if licenses_ok else "Licenses not accepted")

    # 5. ADB
    adb_ok = False
    adb_msg = "adb.exe not found"
    if adb_exe.is_file():
        adb_res = _run_cmd([str(adb_exe), "version"], env=env, timeout=30)
        adb_ok = adb_res.returncode == 0
        adb_msg = adb_res.stdout.strip().splitlines()[0] if adb_ok and adb_res.stdout.strip() else "ADB ready"
    add("ADB", adb_ok, adb_msg)

    # 6. VS Code & Extensions
    code_cli = vscode.find_vscode_cli()
    vscode_ok = False
    vscode_msg = "VS Code not found"
    if code_cli:
        try:
            exts = vscode.list_installed_extensions(code_cli)
            missing = [ext for ext in vscode.REQUIRED_EXTENSIONS if ext.lower() not in exts]
            if not missing:
                vscode_ok = True
                vscode_msg = "Installed with Flutter & Dart extensions"
            else:
                vscode_msg = f"Missing extensions: {', '.join(missing)}"
        except Exception as err:
            vscode_msg = str(err)
    add("VS Code & Extensions", vscode_ok, vscode_msg)

    # 7. Android Emulator (optional when skipped due to hardware/RAM)
    if config.get("emulator_skipped"):
        add(
            "Android Emulator",
            True,
            "Skipped (optional — physical devices supported)",
            optional=True,
        )
    else:
        emu_ok, emu_msg = _has_avd(emulator_exe, env)
        add("Android Emulator", emu_ok, emu_msg)

    return results


def run(config: dict, on_progress=None) -> dict:
    """Run flutter doctor and verify all installed development environment components."""
    root = Path(config["root_path"])
    flutter_dir = Path(config.get("flutter", root / "flutter"))
    android_dir = Path(config.get("android", root / "android-sdk"))
    flutter_bat = flutter_dir / "bin" / "flutter.bat"

    if not flutter_bat.is_file():
        return {
            "success": False,
            "message": f"Verification failed: flutter.bat not found at {flutter_bat}.",
            "data": {"verification_results": []},
        }

    try:
        if on_progress:
            on_progress("Running flutter doctor...", 25)

        env = _build_env(config, root, flutter_dir, android_dir)
        doctor_res = _run_cmd([str(flutter_bat), "doctor"], env=env, timeout=240)

        if on_progress:
            on_progress("Verifying SDKs, tools, and IDE extensions...", 75)

        results = evaluate_environment(config, doctor_res.stdout, doctor_res.returncode, env)
        all_passed = all(item["passed"] for item in results)

        if on_progress:
            on_progress(
                "Environment verification complete." if all_passed else "Verification found issues.",
                100,
            )

        failed_names = [item["name"] for item in results if not item["passed"]]
        summary = (
            "All environment checks passed. You are ready to build Flutter apps."
            if all_passed
            else f"Verification failed for: {', '.join(failed_names)}."
        )

        return {
            "success": all_passed,
            "message": summary,
            "data": {
                "verification_results": results,
                "doctor_output": doctor_res.stdout,
            },
        }

    except Exception as error:
        return {
            "success": False,
            "message": f"Verification error: {error}",
            "data": {"verification_results": []},
        }
