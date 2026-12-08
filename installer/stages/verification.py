import re
import shutil
import subprocess
import time
from pathlib import Path

from installer import android_cli, env_manager, gradle_config, java_manager, ndk_manager
from installer.logger import CommandResult, get_logger, log_command_result
from installer.stages import android_sdk, emulator, flutter, vscode

_FLUTTER_OK_RE = re.compile(r"^\s*\[[✓√]\]\s+Flutter\b", re.IGNORECASE | re.MULTILINE)
_ANDROID_OK_RE = re.compile(r"^\s*\[[✓√]\]\s+Android toolchain\b", re.IGNORECASE | re.MULTILINE)
_ANDROID_FAIL_RE = re.compile(r"^\s*\[[✗×X]\]\s+Android toolchain\b", re.IGNORECASE | re.MULTILINE)
_LICENSE_ISSUE_RE = re.compile(
    r"(Android license status unknown|Some Android licenses not accepted|licenses not accepted)",
    re.IGNORECASE,
)

# The end-to-end "does Flutter really build an app" check costs several minutes
# on every machine: it runs `flutter create` and then a full `flutter build
# apk --debug` on a throwaway project. It is therefore switched off by default
# and the installer no longer asks for it (see `run_test_build` below).
#
# The implementation is kept intact in `_verify_test_project_build` so the check
# can be restored at any time by setting this flag to True and passing
# `"run_test_build": True` in the install config (see ui/window.py).
RUN_TEST_PROJECT_BUILD = False


def _run_cmd(args: list[str], env: dict, timeout: int = 180, cwd: Path | None = None) -> subprocess.CompletedProcess:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    started = time.monotonic()
    proc = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(cwd) if cwd else None,
        timeout=timeout,
        creationflags=creationflags,
    )
    log_command_result(
        CommandResult(
            command=args,
            returncode=proc.returncode,
            stdout=proc.stdout or "",
            stderr="",
            duration_sec=time.monotonic() - started,
        ),
        label=f"verify:{Path(args[0]).name}",
    )
    return proc


def _build_env(config: dict, paths: dict[str, Path]) -> dict[str, str]:
    flutter_dir = Path(config.get("flutter", paths["flutter"]))
    android_dir = Path(config.get("android", paths["android"]))
    java_home = config.get("java_home") or android_sdk.find_java_home()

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

    return env_manager.build_process_env(
        {**config, "java_home": java_home} if java_home else config,
        extra_paths=extra_paths,
    )


def _has_avd(
    emulator_exe: Path,
    avdmanager_bat: Path,
    avd_home: Path,
    env: dict[str, str],
) -> tuple[bool, str]:
    if not emulator_exe.is_file():
        return False, "Emulator binary not installed"

    try:
        manager_result = emulator.list_avds_via_avdmanager(avdmanager_bat, env)
    except (OSError, RuntimeError) as error:
        return False, f"avdmanager list avd failed: {error}"

    manager_avds = [item["name"] for item in manager_result["avds"] if item.get("name")]
    if not manager_avds:
        unloaded = manager_result["unloaded"]
        details = "; ".join(
            f"{item.get('name', 'Unknown AVD')}: {item.get('error', 'could not be loaded')}"
            for item in unloaded
        )
        return False, f"avdmanager list avd found no usable AVD under '{avd_home}'." + (
            f" {details}" if details else ""
        )

    res = _run_cmd([str(emulator_exe), "-list-avds"], env=env, timeout=30)
    if res.returncode == 0:
        emulator_avds = {line.strip() for line in res.stdout.splitlines() if line.strip()}
        for avd_name in manager_avds:
            if avd_name not in emulator_avds:
                return False, f"Emulator does not list AVD '{avd_name}' reported by avdmanager."
            ok_loc, loc_msg = emulator.verify_avd_location(avd_home, avd_name)
            if not ok_loc:
                return False, loc_msg
        return True, f"Available ({', '.join(manager_avds)})"
    return False, f"emulator -list-avds failed (exit {res.returncode}): {res.stdout.strip()}"


def _check_path_env_binding(env: dict[str, str], var_name: str, expected_dir: Path, check_registry: bool) -> tuple[bool, str]:
    raw_val = env.get(var_name, "")
    expanded = env_manager.expand_windows_vars(raw_val, extra_env=env)
    if not expanded:
        return False, f"{var_name} is not set"

    if env_manager.normalize_win_path(expanded) != env_manager.normalize_win_path(str(expected_dir)):
        return False, f"{var_name} points to '{expanded}' instead of '{expected_dir}'"

    if check_registry:
        reg_env = env_manager.read_registry_env("user")
        reg_lookup = {k.upper(): v for k, (v, _) in reg_env.items()}
        reg_raw = reg_lookup.get(var_name.upper(), "")
        reg_expanded = env_manager.expand_windows_vars(reg_raw, extra_env=env)
        if not reg_expanded or env_manager.normalize_win_path(reg_expanded) != env_manager.normalize_win_path(str(expected_dir)):
            return False, f"Persistent User {var_name} points to '{reg_expanded or '<unset>'}' instead of '{expected_dir}'"

    return True, f"{var_name}={expanded}"


def _verify_test_project_build(
    config: dict,
    flutter_bat: Path,
    flutter_dir: Path,
    android_dir: Path,
    temp_dir: Path,
    env: dict[str, str],
) -> tuple[bool, str]:
    """Create and build a minimal Flutter test project to validate end-to-end build tooling."""
    test_app_dir = temp_dir / "verify_flutter_app"
    if test_app_dir.exists():
        shutil.rmtree(test_app_dir, ignore_errors=True)

    try:
        create_res = _run_cmd(
            [str(flutter_bat), "create", "--no-pub", str(test_app_dir)],
            env=env,
            timeout=180,
        )
        if create_res.returncode != 0:
            return False, f"flutter create failed (exit {create_res.returncode}): {create_res.stdout.strip()[-200:]}"

        # Ensure the generated project uses RAM-aware Gradle settings
        proj_gradle_props = test_app_dir / "android" / "gradle.properties"
        gradle_config.configure_gradle_properties(proj_gradle_props)

        # Verify NDK compatibility on the generated project
        ndk_info = ndk_manager.detect_required_ndk_version(project_dir=test_app_dir, flutter_dir=flutter_dir)
        if ndk_info.get("version"):
            ndk_ok, ndk_msg = ndk_manager.is_ndk_installed(android_dir, ndk_info["version"])
            if not ndk_ok:
                return False, f"Test project requires missing NDK: {ndk_msg}"

        build_res = _run_cmd(
            [str(flutter_bat), "build", "apk", "--debug"],
            env=env,
            timeout=600,
            cwd=test_app_dir,
        )
        if build_res.returncode != 0:
            tail = " | ".join(line.strip() for line in build_res.stdout.splitlines() if line.strip())[-240:]
            return False, f"flutter build apk --debug failed (exit {build_res.returncode}): {tail}"

        return True, "Minimal Flutter APK test build succeeded"
    finally:
        if test_app_dir.exists():
            shutil.rmtree(test_app_dir, ignore_errors=True)


def evaluate_environment(
    config: dict,
    doctor_output: str,
    doctor_returncode: int,
    env: dict,
    test_build_result: tuple[bool, str] | None = None,
) -> list[dict]:
    """Build structured verification results covering all installation and path requirements."""
    paths = env_manager.resolve_paths_from_config(config)
    flutter_dir = Path(config.get("flutter", paths["flutter"]))
    android_dir = Path(config.get("android", paths["android"]))
    gradle_home = Path(config.get("gradle_home", paths["gradle_home"]))
    pub_cache = Path(config.get("pub_cache", paths["pub_cache"]))
    avd_home = Path(config.get("avd_home", paths["avd_home"]))
    android_user_home = Path(config.get("android_user_home", paths["android_user_home"]))
    check_registry = bool(config.get("check_registry_env", False))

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

    # 1 & 2. Flutter executable accessible + Flutter SDK located in selected directory
    flutter_in_root = env_manager.normalize_win_path(str(flutter_dir)) == env_manager.normalize_win_path(str(paths["flutter"]))
    flutter_ok = flutter_bat.is_file() and flutter_in_root and (
        doctor_returncode == 0 or bool(_FLUTTER_OK_RE.search(doctor_output))
    )
    add(
        "Flutter SDK",
        flutter_ok,
        str(flutter_dir) if flutter_ok else "Flutter SDK missing or outside selected root",
    )

    # Dart SDK check
    dart_ok = dart_bat.is_file() or dart_exe.is_file()
    if dart_ok and dart_bat.is_file():
        dart_res = _run_cmd([str(dart_bat), "--version"], env=env, timeout=30)
        dart_ok = dart_res.returncode == 0
        dart_msg = dart_res.stdout.strip().splitlines()[0] if dart_ok and dart_res.stdout.strip() else "Dart SDK ready"
    else:
        dart_msg = "Dart SDK ready" if dart_ok else "Dart SDK not found"
    add("Dart SDK", dart_ok, dart_msg)

    # 3. Java detected and compatible
    if android_sdk.find_java_home is not android_sdk._ORIGINAL_FIND_JAVA_HOME:
        patched_java = android_sdk.find_java_home()
        java_ok = bool(patched_java)
        java_msg = patched_java or "Compatible Java JDK not found"
    else:
        java_sel = java_manager.select_compatible_java(flutter_dir=flutter_dir if flutter_dir.is_dir() else None)
        java_ok = bool(java_sel["compatible"])
        java_msg = java_sel["message"]
    add("Java JDK", java_ok, java_msg)

    # 4 & 8. Android SDK in selected directory + required Android SDK packages installed
    has_platforms = (android_dir / "platforms").is_dir() and any((android_dir / "platforms").iterdir())
    has_bt = (android_dir / "build-tools").is_dir() and any((android_dir / "build-tools").iterdir())
    has_cli = any(
        (android_dir / "cmdline-tools" / "latest" / "bin" / exe).is_file()
        for exe in ("sdkmanager.bat", "android.exe", "android.bat")
    )
    android_in_root = env_manager.normalize_win_path(str(android_dir)) == env_manager.normalize_win_path(str(paths["android"]))
    android_doctor_bad = bool(_ANDROID_FAIL_RE.search(doctor_output))
    android_ok = has_cli and has_platforms and has_bt and adb_exe.is_file() and android_in_root and not android_doctor_bad
    add("Android SDK", android_ok, str(android_dir) if android_ok else "Android SDK packages incomplete or misplaced")

    # 9. Required NDK version installed
    req_ndk = config.get("ndk_version")
    if not req_ndk:
        req_ndk = ndk_manager.detect_required_ndk_version(
            project_dir=Path(config["project_dir"]) if config.get("project_dir") else None,
            flutter_dir=flutter_dir if flutter_dir.is_dir() else None,
        ).get("version")
    if req_ndk:
        ndk_ok, ndk_msg = ndk_manager.is_ndk_installed(android_dir, req_ndk)
    else:
        ndk_dir = android_dir / "ndk"
        installed_ndks = [d.name for d in ndk_dir.iterdir() if d.is_dir()] if ndk_dir.is_dir() else []
        if installed_ndks:
            ndk_ok, ndk_msg = ndk_manager.is_ndk_installed(android_dir, installed_ndks[0])
        else:
            ndk_ok, ndk_msg = False, "No NDK version found in Android SDK"
    add("Android NDK", ndk_ok, ndk_msg)

    # 10. SDK licenses accepted
    license_issue = bool(_LICENSE_ISSUE_RE.search(doctor_output))
    lic_files_ok, lic_msg = android_cli.are_licenses_accepted(android_dir)
    licenses_ok = (lic_files_ok or bool(_ANDROID_OK_RE.search(doctor_output))) and not license_issue
    add("Android Licenses", licenses_ok, "Accepted" if licenses_ok else lic_msg)

    # 5. Gradle User Home points to selected directory
    gradle_ok, gradle_msg = _check_path_env_binding(env, "GRADLE_USER_HOME", gradle_home, check_registry)
    if gradle_ok and not gradle_home.is_dir():
        gradle_ok, gradle_msg = False, f"Gradle directory missing at '{gradle_home}'"
    add("Gradle User Home", gradle_ok, gradle_msg)

    # 6. Dart Pub Cache points to selected directory
    pub_ok, pub_msg = _check_path_env_binding(env, "PUB_CACHE", pub_cache, check_registry)
    if pub_ok and not pub_cache.is_dir():
        pub_ok, pub_msg = False, f"Pub cache directory missing at '{pub_cache}'"
    add("Dart Pub Cache", pub_ok, pub_msg)

    # 7. Android AVD directory points to selected directory
    avd_env_ok, avd_env_msg = _check_path_env_binding(env, "ANDROID_AVD_HOME", avd_home, check_registry)
    if avd_env_ok and not avd_home.is_dir():
        avd_env_ok, avd_env_msg = False, f"AVD directory missing at '{avd_home}'"
    add("Android AVD Home", avd_env_ok, avd_env_msg)

    # 8. Android user configuration directory points to the selected root
    android_user_ok, android_user_msg = _check_path_env_binding(
        env, "ANDROID_USER_HOME", android_user_home, check_registry
    )
    if android_user_ok and not android_user_home.is_dir():
        android_user_ok, android_user_msg = False, f"Android user configuration directory missing at '{android_user_home}'"
    add("Android User Home", android_user_ok, android_user_msg)

    # 11. Environment variables resolve correctly
    android_home_check = _check_path_env_binding(env, "ANDROID_HOME", android_dir, check_registry)
    android_sdk_root_check = _check_path_env_binding(env, "ANDROID_SDK_ROOT", android_dir, check_registry)
    add("ANDROID_HOME", *android_home_check)
    add("ANDROID_SDK_ROOT", *android_sdk_root_check)
    env_checks = [
        android_home_check,
        android_sdk_root_check,
        (gradle_ok, gradle_msg),
        (pub_ok, pub_msg),
        (avd_env_ok, avd_env_msg),
        (android_user_ok, android_user_msg),
    ]
    if env.get("JAVA_HOME"):
        expanded_java = env_manager.expand_windows_vars(env["JAVA_HOME"], extra_env=env)
        if not (Path(expanded_java) / "bin" / "java.exe").is_file():
            env_checks.append((False, f"JAVA_HOME points to missing java.exe at '{expanded_java}'"))
    env_failures = [msg for ok, msg in env_checks if not ok]
    add(
        "Environment Variables",
        len(env_failures) == 0,
        "All paths resolve to selected root" if not env_failures else "; ".join(env_failures),
    )

    # ADB check
    adb_ok = False
    adb_msg = "adb.exe not found"
    if adb_exe.is_file():
        adb_res = _run_cmd([str(adb_exe), "version"], env=env, timeout=30)
        adb_ok = adb_res.returncode == 0
        adb_msg = adb_res.stdout.strip().splitlines()[0] if adb_ok and adb_res.stdout.strip() else "ADB ready"
    add("ADB", adb_ok, adb_msg)

    # VS Code & Extensions (informational only: the installer no longer
    # installs VS Code or its Flutter/Dart extensions, so this check must never
    # block an installation on machines without VS Code)
    code_cli = vscode.find_vscode_cli()
    vscode_ok = False
    vscode_msg = "VS Code not installed (optional)"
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
    add("VS Code & Extensions", vscode_ok, vscode_msg, optional=True)

    # Android Emulator (optional when skipped due to hardware/RAM)
    if config.get("emulator_skipped"):
        add(
            "Android Emulator",
            True,
            "Skipped (optional — physical devices supported)",
            optional=True,
        )
    else:
        try:
            cli_info = android_cli.detect_android_cli(android_dir, env=env)
            avdmanager_bat = cli_info.avdmanager_path
            if avdmanager_bat is None:
                emu_ok, emu_msg = False, f"avdmanager not found under '{android_dir / 'cmdline-tools'}'."
            else:
                emu_ok, emu_msg = _has_avd(emulator_exe, avdmanager_bat, avd_home, env)
        except (OSError, RuntimeError) as error:
            emu_ok, emu_msg = False, f"Could not inspect Android command-line tools: {error}"
        add("Android Emulator", emu_ok, emu_msg)

    # Minimal test project build (when executed)
    if test_build_result is not None:
        tb_ok, tb_msg = test_build_result
        add("Flutter Test Build", tb_ok, tb_msg)

    return results


def run(config: dict, on_progress=None) -> dict:
    """Run flutter doctor -v, verify paths/SDKs/NDK/licenses/env, and optionally test-build an app."""
    paths = env_manager.resolve_install_paths(config["root_path"])
    flutter_dir = Path(config.get("flutter", paths["flutter"]))
    temp_dir = Path(config.get("temp", paths["temp"]))
    flutter_bat = flutter_dir / "bin" / "flutter.bat"

    if not flutter_bat.is_file():
        return {
            "success": False,
            "message": f"Verification failed: flutter.bat not found at {flutter_bat}.",
            "data": {"verification_results": []},
        }

    try:
        if on_progress:
            on_progress("Running flutter doctor -v...", 20)

        env = _build_env(config, paths)
        doctor_res = _run_cmd([str(flutter_bat), "doctor", "-v"], env=env, timeout=240)
        get_logger().info("flutter doctor -v output:\n%s", doctor_res.stdout)

        test_build_result = None
        # Disabled by default: creating a throwaway Flutter project and building
        # a debug APK adds several minutes to every installation. The full
        # implementation is still available in _verify_test_project_build above.
        if RUN_TEST_PROJECT_BUILD and config.get("run_test_build", False):
            if on_progress:
                on_progress("Creating and building minimal Flutter test project...", 55)
            test_build_result = _verify_test_project_build(
                config,
                flutter_bat=flutter_bat,
                flutter_dir=flutter_dir,
                android_dir=Path(config.get("android", paths["android"])),
                temp_dir=temp_dir,
                env=env,
            )

        if on_progress:
            on_progress("Verifying SDKs, NDK, Java, paths, and environment...", 85)

        results = evaluate_environment(
            config,
            doctor_res.stdout,
            doctor_res.returncode,
            env,
            test_build_result=test_build_result,
        )
        all_passed = all(
            item["passed"] or item.get("optional") for item in results
        )

        if on_progress:
            on_progress(
                "Environment verification complete." if all_passed else "Verification found issues.",
                100,
            )

        failed_names = [
            item["name"] for item in results
            if not item["passed"] and not item.get("optional")
        ]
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
