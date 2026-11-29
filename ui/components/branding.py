from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel

from app_config import get_logo_path


def create_logo_label(size: int) -> QLabel:
    logo_path = get_logo_path()
    pixmap = QPixmap(str(logo_path))
    if pixmap.isNull():
        raise ValueError(f"Could not load application logo: {logo_path}")

    label = QLabel()
    label.setObjectName("appLogo")
    label.setAccessibleName("Flutter Toolkit logo")
    label.setFixedSize(size, size)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setPixmap(
        pixmap.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )
    return label
