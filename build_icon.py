import sys
from pathlib import Path

from PIL import Image

from app_config import get_logo_path


ICON_SIZES = [
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
]


def create_application_icon(source_path: Path, destination_path: Path) -> Path:
    with Image.open(source_path) as source:
        logo = source.convert("RGBA")

    logo.thumbnail((224, 224), Image.Resampling.LANCZOS)
    icon = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    icon.alpha_composite(
        logo,
        ((256 - logo.width) // 2, (256 - logo.height) // 2),
    )

    destination_path.parent.mkdir(parents=True, exist_ok=True)
    icon.save(destination_path, format="ICO", sizes=ICON_SIZES)
    return destination_path


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: build_icon.py <output.ico>", file=sys.stderr)
        return 2

    try:
        output_path = create_application_icon(
            get_logo_path(),
            Path(sys.argv[1]),
        )
    except (OSError, ValueError) as error:
        print(f"Could not create application icon: {error}", file=sys.stderr)
        return 1

    print(f"Application icon: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
