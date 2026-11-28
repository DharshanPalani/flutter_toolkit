import sys

from installer.install_state import reset_installation


def main() -> int:
    try:
        result = reset_installation()
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Reset failed: {error}", file=sys.stderr)
        return 1

    print("Restored environment settings: " + (", ".join(result["environment"]) or "none"))
    print("Removed installer-created directories: " + (", ".join(result["directories"]) or "none"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
