from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QStackedWidget, QMessageBox
)

from ui.pages.welcome import WelcomePage
from ui.pages.directory import DirectoryPage, _default_install_path
from ui.pages.requirements import RequirementsPage
from ui.pages.installation import InstallationPage

from installer.stages import (
    system_check, prepare, android_tools, android_sdk,
    flutter, vscode, emulator, verification
)
from installer.worker import InstallWorker
from installer.install_state import (
    begin_install, is_installation_complete, mark_installation_complete
)


class MainWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Flutter Installer")
        self.setFixedSize(480, 410)

        self.installation_path = _default_install_path()
        self.system_check_data = {}
        self.recreate_on_migration_failure = False
        self.worker = None

        self.setup_ui()
        self.connect_signals()
        try:
            self.welcome_page.set_installation_complete(
                is_installation_complete()
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(
                self,
                "Could Not Read Installation State",
                f"The saved installation state could not be read: {error}",
            )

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
        self.system_check_data = report.get("data", {})

        self.requirements_page.update_results(
            report["results"]
        )
        conflicts = self.system_check_data.get("env_conflicts", [])
        if conflicts:
            self.requirements_page.set_notice(
                f"Note: {len(conflicts)} existing environment variable(s) point to another path and will be updated after confirmation."
            )
        else:
            self.requirements_page.set_notice("")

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
    def _build_env_conflict_dialog(self, conflicts: list[str]) -> QMessageBox:
        """Create a styled confirmation dialog for overwriting conflicting environment variables."""
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Icon.Question)
        msg_box.setWindowTitle("Update Existing Environment Variables?")
        msg_box.setText("Existing environment variables point to another location:")
        msg_box.setInformativeText(
            "\n".join(conflicts)
            + f"\n\nUpdate them to use '{self.installation_path}'?"
        )
        msg_box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        msg_box.setDefaultButton(QMessageBox.StandardButton.Yes)
        msg_box.setStyleSheet("""
            QMessageBox {
                background-color: #FFFFFF;
                color: #171717;
            }
            QMessageBox QLabel {
                background-color: transparent;
                color: #171717;
                font-size: 13px;
            }
            QMessageBox QPushButton {
                background-color: #2563EB;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                font-size: 13px;
                font-weight: bold;
                min-width: 78px;
                min-height: 32px;
                padding: 4px 14px;
            }
            QMessageBox QPushButton:hover {
                background-color: #1D4ED8;
            }
            QMessageBox QPushButton:pressed {
                background-color: #1E40AF;
            }
        """)
        no_btn = msg_box.button(QMessageBox.StandardButton.No)
        if no_btn is not None:
            no_btn.setStyleSheet("""
                QPushButton {
                    background-color: #F3F4F6;
                    color: #404040;
                }
                QPushButton:hover {
                    background-color: #E5E7EB;
                }
            """)
        return msg_box

    def _confirm_env_update(self, conflicts: list[str]) -> bool:
        msg_box = self._build_env_conflict_dialog(conflicts)
        return msg_box.exec() == QMessageBox.StandardButton.Yes

    def start_installation(self):
        if self.worker is not None and self.worker.isRunning():
            return

        conflicts = self.system_check_data.get("env_conflicts", [])
        if conflicts:
            if not self._confirm_env_update(conflicts):
                self.installation_page.set_status(
                    "Installation cancelled before modifying existing environment variables.",
                    success=False,
                )
                return

        page = self.installation_page
        page.start_button.setEnabled(False)
        page.start_button.setText("Installing...")
        page.clear_verification_results()
        page.set_status("")
        page.update_progress("Starting installation...", 0, "Initializing background worker...")

        config = {
            "root_path": self.installation_path,
            "configure_env": True,
            "check_registry_env": True,
            "run_test_build": True,
            "recreate_on_migration_failure": self.recreate_on_migration_failure,
        }
        try:
            begin_install(config["root_path"])
        except (OSError, ValueError, RuntimeError) as error:
            page.set_status(f"Could not record installation state: {error}", success=False)
            page.start_button.setEnabled(True)
            page.start_button.setText("Retry")
            return

        stages = [
            ("Preparing directories", prepare.run),
            ("Android command-line tools", android_tools.run),
            ("Flutter SDK", flutter.run),
            ("Android SDK packages", android_sdk.run),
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
            try:
                mark_installation_complete(self.installation_path)
            except (OSError, ValueError, RuntimeError) as error:
                page.set_status(
                    f"Installation succeeded, but its completion state could not be saved: {error}",
                    success=False,
                )
                page.start_button.setEnabled(True)
                page.start_button.setText("Retry")
                return

            self.recreate_on_migration_failure = False
            page.update_progress("Installation complete", 100, "All required checks verified.")
            page.set_status(message, success=True)
            page.start_button.setText("Installation Complete")
        else:
            page.set_status(message, success=False)
            page.start_button.setEnabled(True)
            page.start_button.setText("Retry")
            if "Could not safely migrate existing AVD(s)" in message:
                choice = QMessageBox.question(
                    self,
                    "Existing Emulator Could Not Be Migrated",
                    f"{message}\n\nCreate a new emulator in the selected directory instead? "
                    "The existing AVD will be left untouched.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if choice == QMessageBox.StandardButton.Yes:
                    self.recreate_on_migration_failure = True
                    page.start_button.setText("Retry (Create New Emulator)")

    def on_worker_cleanup(self):
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None