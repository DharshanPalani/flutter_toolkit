from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QStackedWidget
)

from ui.pages.welcome import WelcomePage
from ui.pages.directory import DirectoryPage
from ui.pages.requirements import RequirementsPage
from ui.pages.installation import InstallationPage

from installer.stages import (
    system_check, prepare, android_tools, android_sdk,
    flutter, vscode, emulator, verification
)
from installer.worker import InstallWorker


class MainWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Flutter Installer")
        self.setFixedSize(480, 410)

        self.installation_path = "D:/mobile_app_development"
        self.worker = None

        self.setup_ui()
        self.connect_signals()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 26, 30, 24)

        self.pages = QStackedWidget()

        self.welcome_page = WelcomePage()
        self.directory_page = DirectoryPage()
        self.requirements_page = RequirementsPage()
        self.installation_page = InstallationPage()

        self.pages.addWidget(self.welcome_page)
        self.pages.addWidget(self.directory_page)
        self.pages.addWidget(self.requirements_page)
        self.pages.addWidget(self.installation_page)

        layout.addWidget(self.pages)

    def connect_signals(self):
        self.welcome_page.install_clicked.connect(
            self.show_directory
        )

        self.directory_page.back_clicked.connect(
            self.show_welcome
        )

        self.directory_page.continue_clicked.connect(
            self.show_requirements
        )

        self.requirements_page.back_clicked.connect(
            self.show_directory
        )

        self.requirements_page.check_clicked.connect(
            self.run_system_check
        )

        self.installation_page.start_button.clicked.connect(
            self.start_installation
        )

    # Navigation

    def show_welcome(self):
        self.pages.setCurrentWidget(self.welcome_page)

    def show_directory(self):
        self.pages.setCurrentWidget(self.directory_page)

    def show_requirements(self, path):
        if path != self.installation_path:
            self.installation_path = path
            self.requirements_page.reset()
            try:
                self.requirements_page.check_clicked.disconnect(
                    self.show_installation
                )
            except RuntimeError:
                pass
            try:
                self.requirements_page.check_clicked.disconnect(
                    self.run_system_check
                )
            except RuntimeError:
                pass
            self.requirements_page.check_clicked.connect(
                self.run_system_check
            )
        self.pages.setCurrentWidget(self.requirements_page)

    def show_installation(self):
        self.pages.setCurrentWidget(self.installation_page)

    # System check

    def run_system_check(self):
        self.requirements_page.check_button.setEnabled(False)
        self.requirements_page.check_button.setText("Checking...")

        report = system_check.run(self.installation_path)

        self.requirements_page.update_results(
            report["results"]
        )

        self.requirements_page.check_button.setEnabled(True)

        if report["success"]:
            self.requirements_page.check_button.setText(
                "Continue →"
            )

            try:
                self.requirements_page.check_clicked.disconnect(
                    self.run_system_check
                )
            except RuntimeError:
                pass

            self.requirements_page.check_clicked.connect(
                self.show_installation
            )
        else:
            self.requirements_page.check_button.setText(
                "Retry Checks"
            )

    # Installation
    def start_installation(self):
        if self.worker is not None and self.worker.isRunning():
            return

        page = self.installation_page
        page.start_button.setEnabled(False)
        page.start_button.setText("Installing...")
        page.clear_verification_results()
        page.set_status("")
        page.update_progress("Starting installation...", 0, "Initializing background worker...")

        config = {
            "root_path": self.installation_path
        }
        stages = [
            ("Preparing directories", prepare.run),
            ("Android command-line tools", android_tools.run),
            ("Android SDK packages", android_sdk.run),
            ("Flutter SDK", flutter.run),
            ("Visual Studio Code", vscode.run),
            ("Android Emulator", emulator.run),
            ("Final Verification", verification.run),
        ]

        self.worker = InstallWorker(config, stages, parent=self)
        self.worker.progress_changed.connect(self.on_worker_progress)
        self.worker.finished_all.connect(self.on_installation_finished)
        self.worker.finished.connect(self.on_worker_cleanup)
        self.worker.start()

    def on_worker_progress(self, stage, operation, percentage):
        self.installation_page.update_progress(stage, percentage, operation)

    def on_installation_finished(self, success, message):
        page = self.installation_page
        results = self.worker.config.get("verification_results", []) if self.worker else []
        if results:
            page.show_verification_results(results)

        if success:
            page.update_progress("Installation complete", 100, "All required checks verified.")
            page.set_status(message, success=True)
            page.start_button.setText("Installation Complete")
        else:
            page.set_status(message, success=False)
            page.start_button.setEnabled(True)
            page.start_button.setText("Retry")

    def on_worker_cleanup(self):
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None