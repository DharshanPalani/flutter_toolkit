import ctypes
import os
import winreg
from pathlib import Path

from installer.logger import get_logger

_USER_ENV_SUBKEY = "Environment"
_SYSTEM_ENV_SUBKEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"

MANAGED_ENV_KEYS = (
    "ANDROID_HOME",
    "ANDROID_SDK_ROOT",
    "ANDROID_AVD_HOME",
    "ANDROID_USER_HOME",
    "GRADLE_USER_HOME",
    "PUB_CACHE",
    "JAVA_HOME",
)


def resolve_install_paths(root_path: str | Path) -> dict[str, Path]:
    """Build all centralized tool, SDK, cache, AVD, and log paths under root_path."""
    root = Path(os.path.abspath(os.path.expanduser(str(root_path))))
    cache_dir = root / "cache"
    return {
        "root": root,
        "flutter": root / "flutter",
        "android": root / "android-sdk",
        "avd_home": root / "android-avd",
        "android_user_home": root / "android-config",
        "cache": cache_dir,
        "gradle_home": cache_dir / "gradle",
        "pub_cache": cache_dir / "pub",
        "temp": root / "temp",
        "logs": root / "logs",
    }


def resolve_paths_from_config(config: dict) -> dict[str, Path]:
    """Resolve installation paths while honoring any explicit overrides in config."""
    paths = resolve_install_paths(config["root_path"])
    for key in ("flutter", "android", "avd_home", "android_user_home", "cache", "gradle_home", "pub_cache", "temp", "logs"):
        if config.get(key):
            paths[key] = Path(config[key])
    return paths


def build_managed_env_vars(
    paths: dict[str, Path],
    java_home: str | Path | None = None,
) -> dict[str, str]:
    """Build the managed Windows environment variable mapping for the resolved paths."""
    env_vars = {
        "ANDROID_HOME": str(paths["android"]),
        "ANDROID_SDK_ROOT": str(paths["android"]),
        "ANDROID_AVD_HOME": str(paths["avd_home"]),
        "ANDROID_USER_HOME": str(paths["android_user_home"]),
        "GRADLE_USER_HOME": str(paths["gradle_home"]),
        "PUB_CACHE": str(paths["pub_cache"]),
    }
    if java_home:
        env_vars["JAVA_HOME"] = str(Path(java_home))
    return env_vars


def configure_managed_env(
    paths: dict[str, Path],
    java_home: str | Path | None = None,
    path_additions: list[str] | None = None,
    persist: bool = True,
) -> dict[str, str]:
    """Ensure managed directories exist and configure persistent + process environment variables."""
    for key in ("android", "avd_home", "android_user_home", "gradle_home", "pub_cache"):
        paths[key].mkdir(parents=True, exist_ok=True)
    env_vars = build_managed_env_vars(paths, java_home=java_home)
    return set_user_env(env_vars=env_vars, path_additions=path_additions, persist=persist)


def expand_windows_vars(value: str, extra_env: dict[str, str] | None = None) -> str:
    """Expand %VAR% Windows environment variables using current environment plus overrides."""
    if not value:
        return ""
    if "%" not in value:
        return value

    lookup = {k.upper(): v for k, v in os.environ.items()}
    if extra_env:
        for k, v in extra_env.items():
            lookup[k.upper()] = v

    result = value
    # Resolve up to 3 nested passes for chained %VAR% references
    for _ in range(3):
        changed = False
        out = []
        i = 0
        while i < len(result):
            if result[i] == "%":
                end = result.find("%", i + 1)
                if end > i + 1:
                    var_name = result[i + 1 : end]
                    replacement = lookup.get(var_name.upper())
                    if replacement is not None:
                        out.append(replacement)
                        i = end + 1
                        changed = True
                        continue
            out.append(result[i])
            i += 1
        result = "".join(out)
        if not changed:
            break
    return result


def normalize_win_path(path_value: str) -> str:
    """Normalize a Windows path for duplicate comparison without altering drive case semantics."""
    expanded = expand_windows_vars(path_value.strip().strip('"'))
    if not expanded:
        return ""
    return os.path.normcase(os.path.normpath(expanded))


def merge_path_entries(existing_path: str, additions: list[str]) -> str:
    """Append missing directories to a Windows PATH string without duplicating expanded entries."""
    entries = [entry.strip() for entry in existing_path.split(";") if entry.strip()]
    normalized = {normalize_win_path(entry) for entry in entries if normalize_win_path(entry)}

    for item in additions:
        cleaned = item.strip()
        if not cleaned:
            continue
        norm_item = normalize_win_path(cleaned)
        if norm_item and norm_item not in normalized:
            entries.append(cleaned)
            normalized.add(norm_item)

    return ";".join(entries)


def read_registry_env(scope: str = "user") -> dict[str, tuple[str, int]]:
    """Read raw environment variables and their registry value types from HKCU or HKLM."""
    hive = winreg.HKEY_CURRENT_USER if scope == "user" else winreg.HKEY_LOCAL_MACHINE
    subkey = _USER_ENV_SUBKEY if scope == "user" else _SYSTEM_ENV_SUBKEY
    values: dict[str, tuple[str, int]] = {}
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
            index = 0
            while True:
                try:
                    name, val, val_type = winreg.EnumValue(key, index)
                except OSError:
                    break
                values[name] = (str(val), val_type)
                index += 1
    except OSError:
        pass
    return values


def inspect_existing_environment(paths: dict[str, Path] | None = None) -> dict[str, dict]:
    """Detect existing environment variable values and flag conflicts with target paths."""
    user_reg = read_registry_env("user")
    sys_reg = read_registry_env("system")
    user_lookup = {k.upper(): (k, v, t) for k, v in user_reg.items() for k, (v, t) in [(k, v)]}
    sys_lookup = {k.upper(): (k, v, t) for k, v in sys_reg.items() for k, (v, t) in [(k, v)]}

    target_map: dict[str, str] = {}
    if paths:
        target_map = {
            "ANDROID_HOME": str(paths["android"]),
            "ANDROID_SDK_ROOT": str(paths["android"]),
            "ANDROID_AVD_HOME": str(paths["avd_home"]),
            "ANDROID_USER_HOME": str(paths["android_user_home"]),
            "GRADLE_USER_HOME": str(paths["gradle_home"]),
            "PUB_CACHE": str(paths["pub_cache"]),
        }

    report: dict[str, dict] = {}
    for var in MANAGED_ENV_KEYS:
        proc_val = os.environ.get(var, "")
        user_entry = user_lookup.get(var.upper())
        sys_entry = sys_lookup.get(var.upper())
        raw_existing = user_entry[1] if user_entry else (sys_entry[1] if sys_entry else proc_val)
        expanded_existing = expand_windows_vars(raw_existing) if raw_existing else ""
        target_val = target_map.get(var, "")
        conflict = bool(
            expanded_existing
            and target_val
            and normalize_win_path(expanded_existing) != normalize_win_path(target_val)
        )
        report[var] = {
            "process": proc_val,
            "user_registry": user_entry[1] if user_entry else "",
            "system_registry": sys_entry[1] if sys_entry else "",
            "effective_expanded": expanded_existing,
            "target": target_val,
            "conflicts": conflict,
        }
    return report


def detect_existing_installations(paths: dict[str, Path]) -> dict[str, dict]:
    """Inspect existing tool/cache installations inside the selected root directory."""
    flutter_bat = paths["flutter"] / "bin" / "flutter.bat"
    sdk_dir = paths["android"]
    has_cmdline = (sdk_dir / "cmdline-tools" / "latest" / "bin" / "sdkmanager.bat").is_file() or (
        sdk_dir / "cmdline-tools" / "latest" / "bin" / "android.exe"
    ).is_file()
    has_platforms = (sdk_dir / "platforms").is_dir() and any((sdk_dir / "platforms").iterdir())
    has_ndk = (sdk_dir / "ndk").is_dir() and any((sdk_dir / "ndk").iterdir())
    has_avds = paths["avd_home"].is_dir() and any(paths["avd_home"].glob("*.ini"))
    has_gradle = (paths["gradle_home"] / "gradle.properties").is_file()
    has_pub_cache = paths["pub_cache"].is_dir() and any(paths["pub_cache"].iterdir())

    return {
        "flutter": {"exists": flutter_bat.is_file(), "path": str(paths["flutter"])},
        "cmdline_tools": {"exists": has_cmdline, "path": str(sdk_dir / "cmdline-tools" / "latest")},
        "android_platforms": {"exists": has_platforms, "path": str(sdk_dir / "platforms")},
        "ndk": {"exists": has_ndk, "path": str(sdk_dir / "ndk")},
        "avds": {"exists": has_avds, "path": str(paths["avd_home"])},
        "gradle_properties": {"exists": has_gradle, "path": str(paths["gradle_home"] / "gradle.properties")},
        "pub_cache": {"exists": has_pub_cache, "path": str(paths["pub_cache"])},
    }


def _broadcast_env_change():
    try:
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, None)
    except Exception:
        pass


def set_user_env(
    env_vars: dict[str, str] | None = None,
    path_additions: list[str] | None = None,
    persist: bool = True,
) -> dict[str, str]:
    """Set environment variables and PATH entries in current process and optionally HKCU\\Environment.

    Returns a dictionary of verified effective (expanded) values for the configured keys.
    """
    env_vars = env_vars or {}
    path_additions = path_additions or []
    logger = get_logger()

    if persist:
        from installer.install_state import record_environment_changes

        record_environment_changes(env_vars, path_additions)
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _USER_ENV_SUBKEY,
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        ) as key:
            for name, value in env_vars.items():
                reg_type = winreg.REG_EXPAND_SZ if "%" in value else winreg.REG_SZ
                winreg.SetValueEx(key, name, 0, reg_type, value)
                logger.info("Persisted HKCU\\Environment\\%s = %s", name, value)

            if path_additions:
                try:
                    existing_path, value_type = winreg.QueryValueEx(key, "Path")
                except FileNotFoundError:
                    existing_path, value_type = "", winreg.REG_EXPAND_SZ

                updated_path = merge_path_entries(str(existing_path), path_additions)
                if "%" in updated_path:
                    reg_type = winreg.REG_EXPAND_SZ
                else:
                    reg_type = (
                        value_type
                        if value_type in (winreg.REG_SZ, winreg.REG_EXPAND_SZ)
                        else winreg.REG_EXPAND_SZ
                    )
                winreg.SetValueEx(key, "Path", 0, reg_type, updated_path)
                logger.info("Updated HKCU\\Environment\\Path with %s", path_additions)

    # Update current process environment with expanded values so child commands see them immediately.
    for name, value in env_vars.items():
        os.environ[name] = expand_windows_vars(value)

    if path_additions:
        expanded_additions = [expand_windows_vars(p) for p in path_additions if p.strip()]
        os.environ["PATH"] = merge_path_entries(os.environ.get("PATH", ""), expanded_additions)

    if persist:
        _broadcast_env_change()

    return verify_configured_env(env_vars, path_additions, check_registry=persist)


def verify_configured_env(
    expected_vars: dict[str, str] | None = None,
    expected_path_entries: list[str] | None = None,
    check_registry: bool = True,
) -> dict[str, str]:
    """Verify that configured environment variables and PATH entries resolve as expected."""
    expected_vars = expected_vars or {}
    expected_path_entries = expected_path_entries or []
    verified: dict[str, str] = {}
    reg_env = read_registry_env("user") if check_registry else {}
    reg_lookup = {k.upper(): v for k, (v, _) in reg_env.items()}
    reg_expand_env = {k: v for k, (v, _) in reg_env.items()}
    for k, v in expected_vars.items():
        reg_expand_env.setdefault(k, expand_windows_vars(v))

    for name, expected_raw in expected_vars.items():
        expected_expanded = expand_windows_vars(expected_raw)
        proc_expanded = expand_windows_vars(os.environ.get(name, ""))
        if normalize_win_path(proc_expanded) != normalize_win_path(expected_expanded):
            raise RuntimeError(
                f"Process environment variable {name} did not resolve to '{expected_expanded}' "
                f"(got '{proc_expanded}')."
            )

        if check_registry:
            reg_raw = reg_lookup.get(name.upper(), "")
            reg_expanded = expand_windows_vars(reg_raw, extra_env=reg_expand_env)
            if normalize_win_path(reg_expanded) != normalize_win_path(expected_expanded):
                raise RuntimeError(
                    f"Persistent User environment variable {name} did not resolve to '{expected_expanded}' "
                    f"(got '{reg_expanded}')."
                )

        verified[name] = proc_expanded

    if expected_path_entries:
        proc_entries = {
            normalize_win_path(item)
            for item in os.environ.get("PATH", "").split(";")
            if item.strip()
        }
        for entry in expected_path_entries:
            norm_entry = normalize_win_path(entry)
            if norm_entry and norm_entry not in proc_entries:
                raise RuntimeError(f"PATH verification failed in current process for '{entry}'.")

        if check_registry:
            reg_path_raw = reg_lookup.get("PATH", "")
            reg_entries = {
                normalize_win_path(expand_windows_vars(item, extra_env=reg_expand_env))
                for item in reg_path_raw.split(";")
                if item.strip()
            }
            for entry in expected_path_entries:
                norm_entry = normalize_win_path(entry)
                if norm_entry and norm_entry not in reg_entries:
                    raise RuntimeError(f"PATH verification failed in User registry for '{entry}'.")

    return verified


def build_process_env(config: dict, extra_paths: list[str] | None = None) -> dict[str, str]:
    """Construct a complete subprocess environment rooted in the selected installation directory."""
    paths = resolve_install_paths(config["root_path"])
    env = os.environ.copy()

    env["ANDROID_HOME"] = str(Path(config.get("android", paths["android"])))
    env["ANDROID_SDK_ROOT"] = str(Path(config.get("android", paths["android"])))
    env["GRADLE_USER_HOME"] = str(Path(config.get("gradle_home", paths["gradle_home"])))
    env["PUB_CACHE"] = str(Path(config.get("pub_cache", paths["pub_cache"])))
    env["ANDROID_AVD_HOME"] = str(Path(config.get("avd_home", paths["avd_home"])))
    env["ANDROID_USER_HOME"] = str(Path(config.get("android_user_home", paths["android_user_home"])))

    java_home = config.get("java_home")
    if java_home:
        env["JAVA_HOME"] = str(java_home)

    if extra_paths:
        env["PATH"] = merge_path_entries(env.get("PATH", ""), extra_paths)

    return env
