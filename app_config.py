import json
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parent
APP_CONFIG_PATH = APP_ROOT / "config" / "settings.json"


def get_logo_path() -> Path:
    try:
        with APP_CONFIG_PATH.open("r", encoding="utf-8") as config_file:
            config = json.load(config_file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Could not read application configuration at {APP_CONFIG_PATH}: {error}"
        ) from error

    branding = config.get("branding") if isinstance(config, dict) else None
    logo_path = branding.get("logo_path") if isinstance(branding, dict) else None
    if not isinstance(logo_path, str) or not logo_path.strip():
        raise ValueError(
            f"Application configuration must define branding.logo_path in {APP_CONFIG_PATH}."
        )

    path = Path(logo_path)
    if not path.is_absolute():
        path = APP_ROOT / path
    if not path.is_file():
        raise FileNotFoundError(f"Configured application logo was not found: {path}")
    return path
