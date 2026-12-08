import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QStackedWidget, QMessageBox,
    QDialog, QDialogButtonBox, QLabel, QFileDialog, QInputDialog,
    QLineEdit, QProgressDialog, QComboBox, QHBoxLayout
)

from app_config import get_logo_path
from ui.theme import DARK_THEME, apply_theme, current_theme, set_widget_stylesheet
from ui.pages.welcome import WelcomePage
from ui.pages.directory import DirectoryPage, _default_install_path
from ui.pages.requirements import RequirementsPage
from ui.pages.installation import InstallationPage
from ui.pages.project_hub import ProjectHubPage
from ui.pages.settings import SettingsPage
from ui.project_controller import ProjectController
from ui.update_workers import InstallerDownloadWorker, UpdateCheckWorker
from ui.window_mode import EDITOR_MODE, WIZARD_MODE, apply_window_mode
from ui.editor.panel import TAB_TERMINAL, EditorPanel

# `vscode` is imported for the VS Code installation stage. That stage is
# currently disabled in `_build_install_stages()`; the import (and the stage
# module in installer/stages/vscode.py) is kept so it can be re-enabled.
from installer.stages import (
    system_check, prepare, android_tools, android_sdk,
    flutter, vscode, emulator, verification
)
from installer.worker import InstallWorker
from installer.install_state import (
    begin_install, get_completed_installation, mark_installation_complete
)
from installer import android_project, emulator_manager, project_manager, project_state


class MainWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Flutter Toolkit")
        self.setWindowIcon(QIcon(str(get_logo_path())))

        self.installation_path = _default_install_path()
        self.installed_environment = None
        self.system_check_data = {}
        self.recreate_on_migration_failure = False
        self.worker = None
        self._update_check_worker = None
        self._installer_download_worker = None
        self._update_progress = None
        self._pending_update_installer = None
        self._update_download_error = None
        self._update_download_cancelled = False
        self.project_controller = ProjectController(self)
        self.active_project: dict | None = None
        self._editor_page = None
        self._run_state: tuple[bool, bool] = (False, False)
        self.console = None

        self.setup_ui()
        self.connect_signals()
        try:
            self.installed_environment = get_completed_installation()
            self.welcome_page.set_installation_complete(
                self.installed_environment is not None
            )
            if self.installed_environment:
                self._show_project_manager()
        except (OSError, ValueError) as error:
            QMessageBox.warning(
                self,
                "Could Not Read Installation State",
                f"The saved installation state could not be read: {error}",
            )
        if getattr(sys, "frozen", False):
            QTimer.singleShot(1500, self.check_for_updates)

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.pages = QStackedWidget()

        self.welcome_page = WelcomePage()
        self.directory_page = DirectoryPage()
        self.requirements_page = RequirementsPage()
        self.installation_page = InstallationPage()
        self.project_hub_page = ProjectHubPage()
        self.settings_page = SettingsPage()

        self.pages.addWidget(self.welcome_page)
        self.pages.addWidget(self.directory_page)
        self.pages.addWidget(self.requirements_page)
        self.pages.addWidget(self.installation_page)
        self.pages.addWidget(self.project_hub_page)
        self.pages.addWidget(self.settings_page)

        layout.addWidget(self.pages)

        # Run and build details live in the panel docked at the bottom of the
        # editor; creating it here keeps the controller signals wired no matter
        # when the editor page itself is created. It is parented to the window
        # so theme switches reach it before the editor is ever opened.
        self.console = EditorPanel(self)
        apply_window_mode(self, WIZARD_MODE)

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
        self.project_hub_page.create_project_clicked.connect(
            self.create_project
        )
        self.project_hub_page.choose_project_clicked.connect(
            self.choose_project
        )
        self.project_hub_page.project_selected.connect(
            self.open_saved_project
        )
        self.project_hub_page.settings_clicked.connect(self.show_settings)
        self.settings_page.back_clicked.connect(self.show_project_hub)
        self.settings_page.theme_changed.connect(self._apply_theme)
        self.settings_page.refresh_emulators_clicked.connect(
            self.refresh_emulators
        )
        self.settings_page.start_emulator_requested.connect(
            self.start_emulator
        )
        self.settings_page.stop_emulator_requested.connect(
            self.stop_emulator
        )
        self.settings_page.reset_emulator_requested.connect(
            self.reset_emulator
        )
        self.project_controller.status_changed.connect(self._set_project_status)
        self.project_controller.run_status_changed.connect(
            self.console.set_execution_status
        )
        self.project_controller.output_received.connect(
            self.console.append_output
        )
        self.project_controller.project_created.connect(
            self.on_project_created
        )
        self.project_controller.run_state_changed.connect(
            self._on_run_state_changed
        )

        self.console.run_project_clicked.connect(self.run_project)
        self.console.reload_project_clicked.connect(
            self.project_controller.reload_project
        )
        self.console.restart_project_clicked.connect(
            self.project_controller.restart_project
        )
        self.console.open_project_clicked.connect(self.open_project)

    def _apply_theme(self, theme: str):
        application = QApplication.instance()
        if application:
            apply_theme(application, theme)
        self.console.refresh_theme(theme == DARK_THEME)
        if self._editor_page is not None:
            self._editor_page.refresh_theme(theme == DARK_THEME)

    # Editor

    def _ensure_editor_page(self):
        """Create the editor page on first use so startup stays unchanged."""
        if self._editor_page is not None:
            return self._editor_page
        from ui.pages.editor import EditorPage

        page = EditorPage(panel=self.console)
        page.back_clicked.connect(self.leave_editor)
        page.run_project_clicked.connect(self.run_project)
        page.reload_project_clicked.connect(
            self.project_controller.reload_project
        )
        running, can_reload = self._run_state
        page.set_running(running, can_reload)
        self.pages.addWidget(page)
        self._editor_page = page
        application = QApplication.instance()
        if application:
            application_theme = current_theme()
            page.refresh_theme(application_theme == DARK_THEME)
            apply_theme(application, application_theme, page)
        return page

    def show_editor(self):
        if not self.active_project:
            self.console.set_status(
                "Select a project before editing its files.",
                success=False,
            )
            return
        page = self._ensure_editor_page()
        page.set_project(self.active_project)
        self.pages.setCurrentWidget(page)
        apply_window_mode(self, EDITOR_MODE)
        current_tab = page.current_tab()
        if current_tab is not None:
            current_tab.focus_editor()
        else:
            page.file_tree.setFocus()

    def leave_editor(self):
        if self._editor_page is not None:
            if not self._editor_page.confirm_discard_changes("leave the editor"):
                return
        self.show_project_hub()
        apply_window_mode(self, WIZARD_MODE)

    def show_project_console(self):
        """Reveal the panel docked at the bottom of the editor."""
        if not self.active_project:
            self._set_project_status(
                "Select a project before opening the panel.", False
            )
            return self.console
        self.show_editor()
        page = self._ensure_editor_page()
        page.reveal_panel(TAB_TERMINAL)
        return self.console

    def _on_run_state_changed(self, running: bool, can_reload: bool):
        self._run_state = (running, can_reload)
        self.console.set_running(running, can_reload)
        if self._editor_page is not None:
            self._editor_page.set_running(running, can_reload)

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

    def show_project_hub(self):
        self.pages.setCurrentWidget(self.project_hub_page)

    def show_settings(self):
        self.refresh_emulators()
        self.pages.setCurrentWidget(self.settings_page)

    def refresh_emulators(self):
        try:
            context = self._emulator_context()
        except (OSError, RuntimeError, ValueError) as error:
            self.settings_page.set_error(str(error))
            return

        try:
            statuses = emulator_manager.list_avd_statuses(
                context["avd_home"], context["adb"], context["env"]
            )
        except (OSError, RuntimeError) as error:
            try:
                names = emulator.find_existing_avds(context["avd_home"])
            except OSError as list_error:
                self.settings_page.set_error(f"Could not list emulators: {list_error}")
                return
            self.settings_page.set_emulators(names, context["avd_home"])
            self.settings_page.set_status_message(
                f"Emulator status is unavailable: {error}", success=False
            )
            return

        self.settings_page.set_emulators(statuses, context["avd_home"])

    def _emulator_context(self) -> dict:
        """Resolve AVD home, emulator tools and process environment for management actions."""
        if not self.installed_environment:
            raise RuntimeError("Install Flutter Toolkit before managing emulators.")
        paths = self.installed_environment["paths"]
        root_path = Path(self.installed_environment["root_path"])
        android_dir = Path(paths.get("android", root_path / "android-sdk"))
        logs_dir = Path(paths.get("logs", root_path / "logs"))
        return {
            "avd_home": Path(paths.get("avd_home", root_path / "android-avd")),
            "adb": android_dir / "platform-tools" / "adb.exe",
            "emulator_exe": android_dir / "emulator" / "emulator.exe",
            "log_path": logs_dir / "emulator.log",
            "env": android_project.android_build_environment(self.installed_environment),
        }

    def start_emulator(self, avd_name: str):
        try:
            context = self._emulator_context()
        except (OSError, RuntimeError, ValueError) as error:
            self.settings_page.set_status_message(str(error), success=False)
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            emulator_manager.start_avd(
                avd_name,
                context["avd_home"],
                context["emulator_exe"],
                context["adb"],
                env=context["env"],
                log_path=context["log_path"],
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.refresh_emulators()
            self.settings_page.set_status_message(str(error), success=False)
            return
        finally:
            QApplication.restoreOverrideCursor()

        self.refresh_emulators()
        self.settings_page.set_status_message(
            f"Starting Android emulator '{avd_name}'...", success=True
        )
        QTimer.singleShot(5000, self.refresh_emulators)
        QTimer.singleShot(20000, self.refresh_emulators)

    def stop_emulator(self, avd_name: str):
        try:
            context = self._emulator_context()
        except (OSError, RuntimeError, ValueError) as error:
            self.settings_page.set_status_message(str(error), success=False)
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = emulator_manager.stop_avd(
                avd_name, context["adb"], env=context["env"]
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.refresh_emulators()
            self.settings_page.set_status_message(str(error), success=False)
            return
        finally:
            QApplication.restoreOverrideCursor()

        self.refresh_emulators()
        self.settings_page.set_status_message(
            f"Stopped Android emulator '{avd_name}'."
            if result.get("stopped")
            else f"Android emulator '{avd_name}' was not running.",
            success=True,
        )

    def reset_emulator(self, avd_name: str):
        confirmed = QMessageBox.question(
            self,
            "Reset Android Emulator",
            f"Reset '{avd_name}'?\n\n"
            "This stops the emulator and permanently deletes its saved data, "
            "snapshots and stale lock files so the next start boots a clean device.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return

        try:
            context = self._emulator_context()
        except (OSError, RuntimeError, ValueError) as error:
            self.settings_page.set_status_message(str(error), success=False)
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = emulator_manager.reset_avd(
                avd_name,
                context["avd_home"],
                context["adb"],
                env=context["env"],
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.refresh_emulators()
            self.settings_page.set_status_message(str(error), success=False)
            return
        finally:
            QApplication.restoreOverrideCursor()

        freed_mb = result.get("freed_bytes", 0) / (1024 * 1024)
        detail = (
            f" {freed_mb:.0f} MB of saved state cleared."
            if freed_mb >= 1
            else " Saved state cleared."
        )
        self.refresh_emulators()
        self.settings_page.set_status_message(
            f"Reset Android emulator '{avd_name}'.{detail}", success=True
        )

    def check_for_updates(self):
        if (
            self._update_check_worker
            and self._update_check_worker.isRunning()
        ):
            return

        worker = UpdateCheckWorker(self)
        worker.update_found.connect(self._prompt_to_update)
        worker.failed.connect(self._update_check_failed)
        worker.finished.connect(self._finish_update_check)
        self._update_check_worker = worker
        worker.start()

    def _prompt_to_update(self, update):
        answer = QMessageBox.question(
            self,
            "Update Available",
            (
                f"Flutter Toolkit {update.version} is available. "
                "Would you like to download and install it now?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._download_update(update)

    def _update_check_failed(self, message):
        QMessageBox.warning(
            self,
            "Could Not Check for Updates",
            f"The update check failed. You can continue using Flutter Toolkit.\n\n{message}",
        )

    def _finish_update_check(self):
        worker = self.sender()
        if worker is self._update_check_worker:
            self._update_check_worker = None
        if worker:
            worker.deleteLater()

    def _download_update(self, update):
        self._pending_update_installer = None
        self._update_download_error = None
        self._update_download_cancelled = False

        progress = QProgressDialog(
            f"Downloading Flutter Toolkit {update.version}...",
            "Cancel",
            0,
            100,
            self,
        )
        progress.setWindowTitle("Updating Flutter Toolkit")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)

        worker = InstallerDownloadWorker(update, self)
        worker.progress_changed.connect(progress.setValue)
        worker.downloaded.connect(self._update_downloaded)
        worker.failed.connect(self._update_download_failed)
        worker.cancelled.connect(self._update_download_cancelled_signal)
        worker.finished.connect(self._finish_update_download)
        progress.canceled.connect(worker.requestInterruption)

        self._update_progress = progress
        self._installer_download_worker = worker
        progress.show()
        worker.start()

    def _update_downloaded(self, installer_path):
        self._pending_update_installer = installer_path

    def _update_download_failed(self, message):
        self._update_download_error = message

    def _update_download_cancelled_signal(self):
        self._update_download_cancelled = True

    def _finish_update_download(self):
        if self._update_progress:
            self._update_progress.close()
            self._update_progress.deleteLater()
            self._update_progress = None

        worker = self.sender()
        if worker is self._installer_download_worker:
            self._installer_download_worker = None
        if worker:
            worker.deleteLater()

        if self._update_download_cancelled:
            return
        if self._update_download_error:
            QMessageBox.warning(
                self,
                "Update Download Failed",
                self._update_download_error,
            )
            return
        if not self._pending_update_installer:
            QMessageBox.warning(
                self,
                "Update Download Failed",
                "The installer download completed without a file.",
            )
            return

        try:
            subprocess.Popen([self._pending_update_installer], close_fds=True)
        except OSError as error:
            QMessageBox.warning(
                self,
                "Could Not Start Installer",
                f"The downloaded installer could not be started: {error}",
            )
            return

        application = QApplication.instance()
        if application:
            application.quit()

    def _show_project_manager(self):
        self.project_controller.set_installation(self.installed_environment)
        try:
            projects = project_state.get_projects()
        except (OSError, ValueError) as error:
            self.project_hub_page.set_status(
                f"Could not read saved project data: {error}",
                success=False,
            )
            projects = []
        self.project_controller.set_project(None)
        self.console.set_project(None)
        self.console.clear_output()
        self.active_project = None
        if self._editor_page is not None:
            self._editor_page.set_project(None)
        self.project_hub_page.set_projects(projects)
        self.pages.setCurrentWidget(self.project_hub_page)
        apply_window_mode(self, WIZARD_MODE)

    def _prompt_new_project(self) -> tuple[str, str, str | None] | None:
        dialog = QDialog(self)
        dialog.setObjectName("projectNameDialog")
        dialog.setWindowTitle("Create New Project")
        dialog.setFixedWidth(440)
        set_widget_stylesheet(dialog, """
            QDialog#projectNameDialog {
                background-color: #FFFFFF;
                color: #242424;
            }
            QLabel#projectNameTitle {
                color: #242424;
                font-size: 16px;
                font-weight: 600;
            }
            QLabel#projectNameHint {
                color: #77756F;
                font-size: 12px;
            }
            QLabel#projectTypeLabel {
                color: #242424;
                font-size: 12px;
                font-weight: 600;
            }
            QComboBox#projectTypeCombo {
                background-color: #F8FAFC;
                color: #242424;
                border: 1px solid #D4D4D4;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 12px;
                min-height: 22px;
            }
            QComboBox#projectTypeCombo:focus {
                border-color: #2563EB;
            }
            QComboBox#projectTypeCombo QAbstractItemView {
                background-color: #FFFFFF;
                color: #242424;
                selection-background-color: #DBEAFE;
                selection-color: #1E40AF;
            }
            QLineEdit#projectNameInput, QLineEdit#projectIdentifierInput {
                background-color: #F8FAFC;
                color: #242424;
                border: 1px solid #D4D4D4;
                border-radius: 6px;
                padding: 9px 11px;
                font-size: 13px;
                selection-background-color: #2563EB;
            }
            QLineEdit#projectNameInput:focus, QLineEdit#projectIdentifierInput:focus {
                border-color: #2563EB;
            }
            QPushButton {
                min-width: 76px;
                min-height: 34px;
                padding: 0 14px;
                border: 1px solid #D4D4D4;
                border-radius: 6px;
                background-color: #FFFFFF;
                color: #404040;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #F3F4F6;
            }
            QPushButton#projectNameCreateButton {
                background-color: #2563EB;
                border-color: #2563EB;
                color: #FFFFFF;
            }
            QPushButton#projectNameCreateButton:hover {
                background-color: #1D4ED8;
                border-color: #1D4ED8;
            }
        """)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)

        title = QLabel("Create a project")
        title.setObjectName("projectNameTitle")
        layout.addWidget(title)

        type_row = QHBoxLayout()
        type_label = QLabel("Project type")
        type_label.setObjectName("projectTypeLabel")
        type_row.addWidget(type_label, 1)

        type_combo = QComboBox()
        type_combo.setObjectName("projectTypeCombo")
        for project_type in project_manager.SUPPORTED_PROJECT_TYPES:
            type_combo.addItem(
                project_manager.PROJECT_TYPE_LABELS[project_type],
                project_type,
            )
        type_row.addWidget(type_combo, 2)
        layout.addLayout(type_row)

        hint = QLabel()
        hint.setObjectName("projectNameHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        name_input = QLineEdit()
        name_input.setObjectName("projectNameInput")
        layout.addWidget(name_input)

        identifier_row = QWidget()
        identifier_layout = QVBoxLayout(identifier_row)
        identifier_layout.setContentsMargins(0, 0, 0, 0)
        identifier_layout.setSpacing(6)
        identifier_label = QLabel("Application ID")
        identifier_label.setObjectName("projectTypeLabel")
        identifier_layout.addWidget(identifier_label)
        identifier_input = QLineEdit()
        identifier_input.setObjectName("projectIdentifierInput")
        identifier_input.setPlaceholderText("com.example.my_android_app")
        identifier_layout.addWidget(identifier_input)
        layout.addWidget(identifier_row)

        default_names = {
            project_manager.FLUTTER_PROJECT_TYPE: "my_flutter_app",
            project_manager.ANDROID_PROJECT_TYPE: "my_android_app",
        }
        hints = {
            project_manager.FLUTTER_PROJECT_TYPE: (
                "Creates a Flutter app with flutter create. Start with a lowercase "
                "letter; use lowercase letters, numbers, and underscores."
            ),
            project_manager.ANDROID_PROJECT_TYPE: (
                "Creates a native Android project (Java) that builds with its bundled "
                "Gradle Wrapper. Start with a lowercase letter; use lowercase letters, "
                "numbers, and underscores."
            ),
        }

        identifier_customized = [False]

        def sync_identifier():
            if identifier_customized[0]:
                return
            try:
                identifier_input.setText(
                    android_project.default_android_identifier(name_input.text())
                )
            except ValueError:
                identifier_input.clear()

        def mark_identifier_customized(_text: str):
            identifier_customized[0] = True

        identifier_input.textEdited.connect(mark_identifier_customized)
        name_input.textChanged.connect(lambda _text: sync_identifier())

        def apply_project_type():
            project_type = type_combo.currentData()
            hint.setText(hints.get(project_type, ""))
            identifier_customized[0] = False
            name_input.setText(default_names.get(project_type, "my_flutter_app"))
            name_input.selectAll()
            is_android = project_type == project_manager.ANDROID_PROJECT_TYPE
            identifier_row.setVisible(is_android)
            if is_android:
                sync_identifier()
            dialog.adjustSize()

        type_combo.currentIndexChanged.connect(
            lambda _index: apply_project_type()
        )
        apply_project_type()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Ok
        )
        cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_button.setObjectName("projectNameCancelButton")
        create_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        create_button.setObjectName("projectNameCreateButton")
        create_button.setText("Create")
        create_button.setDefault(True)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        name_input.setFocus()

        def accept_dialog():
            project_type = type_combo.currentData()
            if project_type == project_manager.ANDROID_PROJECT_TYPE:
                try:
                    android_project.validate_android_identifier(
                        identifier_input.text()
                    )
                except ValueError as error:
                    QMessageBox.warning(dialog, "Invalid application ID", str(error))
                    identifier_input.setFocus()
                    identifier_input.selectAll()
                    return
            dialog.accept()

        buttons.accepted.connect(accept_dialog)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        project_type = type_combo.currentData()
        android_identifier = None
        if project_type == project_manager.ANDROID_PROJECT_TYPE:
            android_identifier = identifier_input.text().strip() or None
        return name_input.text().strip(), project_type, android_identifier

    def create_project(self):
        parent_path = QFileDialog.getExistingDirectory(
            self,
            "Choose a Parent Folder for the New Project",
        )
        if not parent_path:
            return

        selection = self._prompt_new_project()
        if selection is None:
            return
        project_name, project_type, android_identifier = selection

        if project_type == project_manager.ANDROID_PROJECT_TYPE:
            self.project_hub_page.set_status(
                "Creating your native Android project..."
            )
        else:
            self.project_hub_page.set_status("Creating your Flutter project...")
        try:
            self.project_controller.create_project(
                parent_path,
                project_name,
                project_manager.SUPPORTED_FLUTTER_PLATFORMS,
                project_type=project_type,
                android_identifier=android_identifier,
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.project_hub_page.set_status(str(error), success=False)

    def on_project_created(self, path: str, platforms: tuple[str, ...]):
        try:
            project = project_state.save_project(path, list(platforms))
        except (OSError, ValueError) as error:
            self.project_hub_page.set_status(
                f"Project created, but its path could not be saved: {error}",
                success=False,
            )
            return
        self._select_project(project)

    def choose_project(self):
        project_path = QFileDialog.getExistingDirectory(
            self,
            "Choose an Existing Flutter or Android Project",
        )
        if not project_path:
            return
        try:
            project = project_state.save_project(
                project_path,
                project_manager.detect_project_platforms(project_path),
            )
        except (OSError, ValueError) as error:
            self.project_hub_page.set_status(str(error), success=False)
            return
        self._select_project(project)

    def open_saved_project(self, project: dict):
        try:
            project = project_state.save_project(
                project["path"],
                project["platforms"],
            )
        except (OSError, ValueError) as error:
            self.project_hub_page.set_status(str(error), success=False)
            return
        self._select_project(project)

    def _select_project(self, project: dict):
        self.active_project = project
        self.project_controller.set_project(project)
        self.console.set_project(project)
        self.console.clear_output()
        self.console.set_status("Project selected.", success=True)
        if self._editor_page is not None:
            self._editor_page.set_project(project)
        try:
            self.project_hub_page.set_projects(
                project_state.get_projects(),
                active_project=project,
            )
        except (OSError, ValueError) as error:
            self.console.set_status(
                f"Project opened, but the project list could not be refreshed: {error}",
                success=False,
            )
        # Opening a project drops straight into the editor; build and run
        # details appear in the panel at the bottom when a run starts.
        self.show_editor()

    def _set_project_status(self, message: str, success: bool):
        self.console.set_status(message, success)
        if self.pages.currentWidget() is self.project_hub_page:
            self.project_hub_page.set_status(message, success)

    def open_project(self):
        try:
            self.project_controller.open_project_in_vscode()
        except (OSError, RuntimeError, ValueError) as error:
            self.console.set_status(str(error), success=False)

    def run_project(self):
        if not self.active_project:
            self.console.set_status(
                "Select a project before running it.",
                success=False,
            )
            self.console.reveal()
            return
        self.console.reveal()
        try:
            self.project_controller.run_project(self._choose_avd)
        except (OSError, RuntimeError, ValueError) as error:
            self.console.append_output(f"\n[Run] {error}\n")
            self.console.set_execution_status(
                "failed",
                "Failed to run project",
            )
            self.console.set_running(False, False)

    def _choose_avd(self, avds: list[str]) -> str | None:
        if len(avds) == 1:
            return avds[0]
        selected, accepted = QInputDialog.getItem(
            self,
            "Choose Android Emulator",
            "Select an emulator to run:",
            avds,
            0,
            False,
        )
        return selected if accepted else None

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
        set_widget_stylesheet(msg_box, """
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
            set_widget_stylesheet(no_btn, """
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

    def _build_install_stages(self) -> list[tuple[str, object]]:
        """Return the ordered installation stages used by the installer.

        The Visual Studio Code stage is intentionally disabled: it downloads and
        silently installs VS Code plus the Flutter & Dart extensions, which
        takes a long time and most users already have an editor set up. The
        stage implementation is untouched in ``installer/stages/vscode.py`` --
        uncomment the entry below to run it again.
        """
        return [
            ("Preparing directories", prepare.run),
            ("Android command-line tools", android_tools.run),
            ("Flutter SDK", flutter.run),
            ("Android SDK packages", android_sdk.run),
            # ("Visual Studio Code", vscode.run),
            ("Android Emulator", emulator.run),
            ("Final Verification", verification.run),
        ]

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
            # The optional end-to-end test build is disabled to keep the
            # installation fast. Re-enable it by uncommenting the line below
            # after setting installer.stages.verification.RUN_TEST_PROJECT_BUILD
            # back to True.
            # "run_test_build": True,
            "recreate_on_migration_failure": self.recreate_on_migration_failure,
        }
        try:
            begin_install(config["root_path"])
        except (OSError, ValueError, RuntimeError) as error:
            page.set_status(f"Could not record installation state: {error}", success=False)
            page.start_button.setEnabled(True)
            page.start_button.setText("Retry")
            return

        stages = self._build_install_stages()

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
            try:
                self.installed_environment = get_completed_installation()
            except (OSError, ValueError) as error:
                page.set_status(
                    f"Installation completed, but its saved state could not be read: {error}",
                    success=False,
                )
                return
            self._show_project_manager()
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

    def closeEvent(self, event):
        if self._editor_page is not None and not self._editor_page.confirm_discard_changes(
            "close Flutter Toolkit"
        ):
            event.ignore()
            return
        self.project_controller.shutdown()
        super().closeEvent(event)