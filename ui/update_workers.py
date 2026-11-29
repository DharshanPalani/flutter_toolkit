from PySide6.QtCore import QThread, Signal

from app_config import get_app_version, get_github_repository
from update_service import (
    ReleaseUpdate,
    UpdateCancelled,
    check_for_update,
    download_installer,
)


class UpdateCheckWorker(QThread):
    update_found = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            update = check_for_update(
                get_github_repository(),
                get_app_version(),
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.failed.emit(str(error))
            return

        if update is not None:
            self.update_found.emit(update)


class InstallerDownloadWorker(QThread):
    progress_changed = Signal(int)
    downloaded = Signal(str)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, update: ReleaseUpdate, parent=None):
        super().__init__(parent)
        self.update = update

    def run(self):
        try:
            installer_path = download_installer(
                self.update,
                self.progress_changed.emit,
                self.isInterruptionRequested,
            )
        except UpdateCancelled:
            self.cancelled.emit()
        except (OSError, RuntimeError, ValueError) as error:
            self.failed.emit(str(error))
        else:
            self.downloaded.emit(str(installer_path))
