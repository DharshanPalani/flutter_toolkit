import os
import re
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from installer import env_manager
from installer.android_project import (
    GRADLE_VERSION,
    android_gradle_command,
    create_android_project,
    debug_apk_path,
    launch_component,
)
from installer.project_manager import (
    ANDROID_PROJECT_TYPE,
    FLUTTER_PROJECT_TYPE,
    SUPPORTED_FLUTTER_PLATFORMS,
    detect_project_type,
    flutter_create_command,
    flutter_run_command,
    is_flutter_project,
    is_native_android_project,
    read_android_identifier,
    validate_project_name,
    validate_project_type,
    vscode_open_command,
)
from installer.stages import android_sdk, emulator, flutter, vscode


class ProjectController(QObject):
    status_changed = Signal(str, bool)
    run_status_changed = Signal(str, str)
    output_received = Signal(str)
    project_created = Signal(str, object)
    run_state_changed = Signal(bool, bool)

    EMULATOR_BOOT_TIMEOUT_SECONDS = 180

    def __init__(self, parent=None):
        super().__init__(parent)
        self.installation = None
        self._java_home = None
        self._java_home_resolved = False
        self.project = None
        self._create_process = None
        self._create_record = None
        self._flutter_process = None
        self._android_build_process = None
        self._android_build_serial = None
        self._android_serial = None
        self._android_reload_requested = False
        self._emulator_process = None
        self._adb_process = None
        self._run_requested = False
        self._run_phase = "idle"
        self._flutter_output_buffer = ""
        self._avd_selector = None
        self._boot_deadline = 0.0
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1500)
        self._poll_timer.timeout.connect(self._poll_emulator)

    def set_installation(self, installation: dict | None):
        self.installation = installation
        self._java_home = None
        self._java_home_resolved = False

    def set_project(self, project: dict | None):
        self.project = project

    def create_project(
        self,
        parent_path: str | Path,
        project_name: str,
        platforms: tuple[str, ...] = SUPPORTED_FLUTTER_PLATFORMS,
        project_type: str = FLUTTER_PROJECT_TYPE,
        android_identifier: str | None = None,
    ):
        project_type = validate_project_type(project_type)
        if self._create_process and self._create_process.state() != QProcess.ProcessState.NotRunning:
            self.status_changed.emit("A project is already being created.", False)
            return

        if project_type == ANDROID_PROJECT_TYPE:
            self._create_android_project(parent_path, project_name, android_identifier)
            return

        parent = Path(parent_path)
        project_name = validate_project_name(project_name)
        target = parent / project_name
        flutter_bat = self._flutter_executable()
        if not parent.is_dir():
            raise ValueError(f"Parent folder does not exist: {parent}")
        if target.exists():
            raise ValueError(f"The project folder already exists: {target}")
        program, native_arguments = flutter_create_command(
            flutter_bat,
            target,
            project_name,
            platforms,
        )

        process = QProcess(self)
        self._configure_process(process)
        process.setProgram(program)
        process.setNativeArguments(native_arguments)
        process.setWorkingDirectory(str(parent))
        process.readyReadStandardOutput.connect(
            lambda proc=process: self._append_process_output(proc)
        )
        process.finished.connect(
            lambda code, status, proc=process: self._finish_create(
                proc, code, status
            )
        )
        process.errorOccurred.connect(
            lambda error, proc=process: self._handle_create_error(proc, error)
        )

        self._create_process = process
        self._create_record = (target, tuple(platforms))
        self.output_received.emit("")
        self.status_changed.emit(f"Creating {project_name}...", True)
        process.start()

    def _create_android_project(
        self,
        parent_path: str | Path,
        project_name: str,
        android_identifier: str | None = None,
    ):
        """Render the bundled native Android template (no external CLI needed)."""
        parent = Path(parent_path)
        project_name = validate_project_name(project_name)
        target = parent / project_name
        if not parent.is_dir():
            raise ValueError(f"Parent folder does not exist: {parent}")
        if target.exists():
            raise ValueError(f"The project folder already exists: {target}")

        try:
            android_sdk_path = self._android_directory()
        except RuntimeError:
            android_sdk_path = None

        self.output_received.emit("")
        self.status_changed.emit(
            f"Creating {project_name} with the bundled Gradle Wrapper...",
            True,
        )
        try:
            result = create_android_project(
                parent,
                project_name,
                android_identifier=android_identifier,
                android_sdk_path=android_sdk_path,
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.status_changed.emit(
                f"Could not create the Android project: {error}",
                False,
            )
            return

        created_path = Path(result["path"])
        self.output_received.emit(
            f"Rendered {len(result['files'])} files with Gradle {result['gradle_version']} "
            f"and Android Gradle Plugin {result['agp_version']}.\n"
        )
        self.project_created.emit(str(created_path), (ANDROID_PROJECT_TYPE,))
        self.status_changed.emit(
            f"Created native Android project at {created_path}.",
            True,
        )

    def open_project_in_vscode(self):
        project_path = self._project_path()
        code_cli = vscode.find_vscode_cli()
        if not code_cli:
            raise RuntimeError("Visual Studio Code could not be found.")

        program, native_arguments = vscode_open_command(code_cli, project_path)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.Popen(
                f"{program} {native_arguments}",
                cwd=str(project_path),
                env=self._process_environment(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except OSError as error:
            raise RuntimeError(f"Could not open Visual Studio Code: {error}") from error
        self.status_changed.emit("Opening the project in Visual Studio Code.", True)

    def run_project(self, avd_selector):
        if self._run_requested:
            self.stop_project()
            return

        self._project_path()
        adb_exe = self._android_directory() / "platform-tools" / "adb.exe"
        if not adb_exe.is_file():
            raise RuntimeError(f"ADB was not found at {adb_exe}.")
        self._process_environment()

        self._avd_selector = avd_selector
        self._run_requested = True
        self._flutter_output_buffer = ""
        self._boot_deadline = time.monotonic() + self.EMULATOR_BOOT_TIMEOUT_SECONDS
        self.run_state_changed.emit(True, False)
        self._set_run_status("checking_device", "Checking for an Android emulator...")
        self._run_adb_command(["devices"], self._handle_initial_device_list)

    def stop_project(self):
        self._poll_timer.stop()
        if self._adb_process and self._adb_process.state() != QProcess.ProcessState.NotRunning:
            self._adb_process.kill()
        if self._flutter_process and self._flutter_process.state() != QProcess.ProcessState.NotRunning:
            self._set_run_status("stopping", "Stopping the Flutter run session...")
            self._flutter_process.write(b"q\n")
            QTimer.singleShot(5000, self._kill_flutter_process)
            return

        if (
            self._android_build_process
            and self._android_build_process.state() != QProcess.ProcessState.NotRunning
        ):
            self._android_build_process.kill()
            self._android_build_process = None

        if self._emulator_process and self._emulator_process.state() != QProcess.ProcessState.NotRunning:
            self._emulator_process.kill()
        was_running = self._run_phase == "running"
        self._run_requested = False
        self._avd_selector = None
        self._android_serial = None
        self._android_reload_requested = False
        self.run_state_changed.emit(False, False)
        if was_running:
            self._set_run_status("stopped", "Android run session stopped.")
        else:
            self._set_run_status("cancelled", "Run cancelled.")

    def shutdown(self):
        self._poll_timer.stop()
        processes = (
            self._create_process,
            self._flutter_process,
            self._android_build_process,
            self._adb_process,
            self._emulator_process,
        )
        if self._flutter_process and self._flutter_process.state() != QProcess.ProcessState.NotRunning:
            self._flutter_process.write(b"q\n")
        for process in processes:
            if process and process.state() != QProcess.ProcessState.NotRunning:
                if process is not self._flutter_process:
                    process.terminate()
                if not process.waitForFinished(3000):
                    process.kill()
                    process.waitForFinished(1000)

    def reload_project(self):
        if self._project_type() == ANDROID_PROJECT_TYPE:
            self._reload_android_project()
            return
        process = self._flutter_process
        if process is None or process.state() == QProcess.ProcessState.NotRunning:
            self.status_changed.emit("Run the project before requesting a hot reload.", False)
            return
        process.write(b"r\n")
        self._set_run_status("reloading", "Applying hot reload...")

    def _reload_android_project(self):
        """Stop the running app, rebuild the APK, and relaunch it."""
        if not self._run_requested or not self._android_serial:
            self.status_changed.emit("Run the project before reloading it.", False)
            return
        if (
            self._android_build_process
            and self._android_build_process.state() != QProcess.ProcessState.NotRunning
        ):
            self.status_changed.emit(
                "The app is still building; wait for the build to finish before reloading.",
                False,
            )
            return
        if self._adb_process and self._adb_process.state() != QProcess.ProcessState.NotRunning:
            self.status_changed.emit(
                "The emulator is busy; wait for the current action to finish before reloading.",
                False,
            )
            return

        try:
            application_id = self._android_application_id()
        except (OSError, RuntimeError, ValueError) as error:
            self._fail_run(str(error))
            return

        serial = self._android_serial
        self._android_reload_requested = True
        self.run_state_changed.emit(True, False)
        self._set_run_status("reloading", "Reloading the Android app...")
        self._run_adb_command(
            ["-s", serial, "shell", "am", "force-stop", application_id],
            lambda output, exit_code, error: self._continue_android_reload(
                serial, output, exit_code, error
            ),
        )

    def _continue_android_reload(
        self, serial: str, output: str, exit_code: int, error: str
    ):
        """Rebuild and reinstall the app once the running instance was stopped."""
        if not self._run_requested:
            return
        if exit_code != 0:
            self._append_run_detail(
                error
                or self._first_line(output)
                or f"Stopping the running app failed (exit code {exit_code})."
            )
        try:
            self._start_android_build(serial)
        except (OSError, RuntimeError, ValueError) as build_error:
            self._fail_run(str(build_error))

    def restart_project(self):
        if self._project_type() == ANDROID_PROJECT_TYPE:
            self.status_changed.emit(
                "Hot restart is only available for Flutter projects.",
                False,
            )
            return
        process = self._flutter_process
        if process is None or process.state() == QProcess.ProcessState.NotRunning:
            self.status_changed.emit("Run the project before requesting a hot restart.", False)
            return
        process.write(b"R\n")
        self._set_run_status("restarting", "Restarting the app...")

    def _finish_create(
        self,
        process: QProcess,
        exit_code: int,
        exit_status: QProcess.ExitStatus,
    ):
        self._append_process_output(process)
        if process is not self._create_process:
            return

        record = self._create_record
        self._create_process = None
        self._create_record = None
        process.deleteLater()
        if record is None:
            return

        target, platforms = record
        if (
            exit_status != QProcess.ExitStatus.NormalExit
            or exit_code != 0
            or not (target / "pubspec.yaml").is_file()
        ):
            message = (
                "Flutter project creation process crashed."
                if exit_status == QProcess.ExitStatus.CrashExit
                else f"Flutter project creation failed (exit code {exit_code})."
            )
            self.status_changed.emit(
                message,
                False,
            )
            return

        self.project_created.emit(str(target), platforms)
        self.status_changed.emit(f"Created Flutter project at {target}.", True)

    def _handle_create_error(self, process: QProcess, error):
        if process is not self._create_process or error != QProcess.ProcessError.FailedToStart:
            return
        message = process.errorString()
        self._create_process = None
        self._create_record = None
        process.deleteLater()
        self.status_changed.emit(f"Could not start Flutter project creation: {message}", False)

    def _handle_initial_device_list(self, output: str, exit_code: int, error: str):
        if not self._run_requested:
            return
        if exit_code != 0:
            self._fail_run(error or f"ADB devices check failed (exit code {exit_code}).")
            return

        devices = self._parse_emulator_devices(output)
        ready = next((serial for serial, state in devices if state == "device"), None)
        if ready:
            self._check_emulator_boot(ready)
            return
        if devices:
            self._poll_timer.start()
            self._set_run_status(
                "waiting_for_device",
                "Waiting for the Android emulator to become ready...",
            )
            return
        self._start_selected_emulator()

    def _start_selected_emulator(self):
        self._set_run_status(
            "selecting_emulator",
            "Select an Android emulator to start...",
        )
        avd_home = Path(self._installation_paths().get(
            "avd_home",
            self._android_directory().parent / "android-avd",
        ))
        try:
            avds = emulator.find_existing_avds(avd_home)
        except OSError as error:
            self._fail_run(f"Could not inspect Android emulators: {error}")
            return
        if not avds:
            self._fail_run(f"No Android emulators were found in {avd_home}.")
            return

        avd_name = self._avd_selector(avds)
        if not avd_name:
            self._run_requested = False
            self._avd_selector = None
            self.run_state_changed.emit(False, False)
            self._set_run_status("cancelled", "Emulator selection cancelled.")
            return
        if avd_name not in avds:
            self._fail_run(f"Selected Android emulator is unavailable: {avd_name}")
            return

        emulator_exe = self._android_directory() / "emulator" / "emulator.exe"
        if not emulator_exe.is_file():
            self._fail_run(f"Android Emulator was not found at {emulator_exe}.")
            return

        process = QProcess(self)
        self._configure_process(process)
        process.setProgram(str(emulator_exe))
        process.setArguments(["-avd", avd_name])
        process.setWorkingDirectory(str(emulator_exe.parent))
        process.readyReadStandardOutput.connect(
            lambda proc=process: self._append_process_output(proc)
        )
        process.finished.connect(
            lambda code, status, proc=process: self._finish_emulator(
                proc, code, status
            )
        )
        process.started.connect(
            lambda: self._set_run_status(
                "waiting_for_device",
                "Waiting for the Android emulator to become ready...",
            )
        )
        process.errorOccurred.connect(
            lambda error, proc=process: self._handle_emulator_error(proc, error)
        )
        self._emulator_process = process
        self._set_run_status(
            "starting_emulator",
            f"Starting Android emulator '{avd_name}'...",
        )
        process.start()
        self._poll_timer.start()

    def _finish_emulator(
        self,
        process: QProcess,
        exit_code: int,
        exit_status: QProcess.ExitStatus,
    ):
        self._append_process_output(process)
        if process is not self._emulator_process:
            return
        self._emulator_process = None
        process.deleteLater()
        if (
            self._run_requested
            and self._flutter_process is None
            and self._android_build_process is None
        ):
            if exit_status == QProcess.ExitStatus.CrashExit:
                self._fail_run("Android Emulator exited unexpectedly.")
            elif self._project_type() == ANDROID_PROJECT_TYPE:
                self._fail_run(
                    f"Android Emulator exited before the app could start (code {exit_code})."
                )
            else:
                self._fail_run(
                    f"Android Emulator exited before Flutter could start (code {exit_code})."
                )

    def _handle_emulator_error(self, process: QProcess, error):
        if process is not self._emulator_process or error != QProcess.ProcessError.FailedToStart:
            return
        self._emulator_process = None
        process.deleteLater()
        self._fail_run(f"Could not start Android Emulator: {process.errorString()}")

    def _poll_emulator(self):
        if not self._run_requested:
            self._poll_timer.stop()
            return
        if time.monotonic() >= self._boot_deadline:
            self._fail_run("Timed out waiting for the Android emulator to boot.")
            return
        self._run_adb_command(["devices"], self._handle_boot_device_list)

    def _handle_boot_device_list(self, output: str, exit_code: int, error: str):
        if not self._run_requested:
            return
        if exit_code != 0:
            self._append_run_detail(error or "Could not query Android devices; retrying.")
            return

        devices = self._parse_emulator_devices(output)
        serial = next((item for item, state in devices if state == "device"), None)
        if serial:
            self._check_emulator_boot(serial)

    def _check_emulator_boot(self, serial: str):
        self._set_run_status(
            "waiting_for_device",
            "Waiting for Android to finish starting...",
        )
        self._run_adb_command(
            ["-s", serial, "shell", "getprop", "sys.boot_completed"],
            lambda output, code, error: self._handle_boot_property(
                serial, output, code, error
            ),
        )

    def _handle_boot_property(self, serial: str, output: str, exit_code: int, error: str):
        if not self._run_requested:
            return
        if exit_code == 0 and output.strip() == "1":
            self._poll_timer.stop()
            try:
                if self._project_type() == ANDROID_PROJECT_TYPE:
                    self._start_android_build(serial)
                else:
                    self._start_flutter(serial)
            except (OSError, RuntimeError, ValueError) as error:
                self._fail_run(str(error))
            return
        if error:
            self._append_run_detail(f"Waiting for Android to boot: {error}")
        if not self._poll_timer.isActive():
            self._poll_timer.start()

    def _start_flutter(self, serial: str):
        project_path = self._project_path()
        program, native_arguments = flutter_run_command(
            self._flutter_executable(),
            serial,
        )
        process = QProcess(self)
        self._configure_process(process)
        process.setProgram(program)
        process.setNativeArguments(native_arguments)
        process.setWorkingDirectory(str(project_path))
        process.readyReadStandardOutput.connect(
            lambda proc=process: self._append_flutter_output(proc)
        )
        process.started.connect(lambda proc=process: self._on_flutter_started(proc))
        process.finished.connect(
            lambda code, status, proc=process: self._finish_flutter(
                proc, code, status
            )
        )
        process.errorOccurred.connect(
            lambda error, proc=process: self._handle_flutter_error(proc, error)
        )

        self._flutter_process = process
        self._set_run_status("checking_flutter", "Checking Flutter device...")
        process.start()

    def _on_flutter_started(self, process: QProcess):
        if process is not self._flutter_process:
            return
        self.run_state_changed.emit(True, True)
        self._set_run_status(
            "checking_flutter",
            "Flutter is preparing the app on the emulator...",
        )

    def _finish_flutter(
        self,
        process: QProcess,
        exit_code: int,
        exit_status: QProcess.ExitStatus,
    ):
        self._append_flutter_output(process, flush=True)
        if process is not self._flutter_process:
            return
        self._flutter_process = None
        process.deleteLater()
        successful_exit = (
            exit_status == QProcess.ExitStatus.NormalExit
            and exit_code == 0
        )
        if successful_exit:
            self._run_requested = False
            self._avd_selector = None
            self.run_state_changed.emit(False, False)
            self._set_run_status("stopped", "Flutter run session stopped.")
            return

        message = (
            "Flutter run process crashed."
            if exit_status == QProcess.ExitStatus.CrashExit
            else f"Flutter run exited with code {exit_code}."
        )
        self._fail_run(message)

    def _handle_flutter_error(self, process: QProcess, error):
        if process is not self._flutter_process or error != QProcess.ProcessError.FailedToStart:
            return
        message = process.errorString()
        self._flutter_process = None
        process.deleteLater()
        self._fail_run(f"Could not start Flutter: {message}")

    def _kill_flutter_process(self):
        process = self._flutter_process
        if process and process.state() != QProcess.ProcessState.NotRunning:
            process.kill()

    def _start_android_build(self, serial: str):
        """Build the APK with the project's bundled Gradle Wrapper, then install it."""
        project_path = self._project_path()
        program, native_arguments = android_gradle_command(project_path, ("assembleDebug",))
        process = QProcess(self)
        self._configure_process(process)
        process.setProgram(program)
        process.setNativeArguments(native_arguments)
        process.setWorkingDirectory(str(project_path))
        process.readyReadStandardOutput.connect(
            lambda proc=process: self._append_process_output(proc)
        )
        process.started.connect(
            lambda: self._set_run_status(
                "building",
                f"Building the APK with Gradle {GRADLE_VERSION}...",
            )
        )
        process.finished.connect(
            lambda code, status, proc=process: self._finish_android_build(
                proc, code, status
            )
        )
        process.errorOccurred.connect(
            lambda error, proc=process: self._handle_android_build_error(proc, error)
        )

        self._android_build_process = process
        self._android_build_serial = serial
        self._android_serial = serial
        self.run_state_changed.emit(True, False)
        self._set_run_status(
            "building",
            "Building the APK with the bundled Gradle Wrapper...",
        )
        process.start()

    def _finish_android_build(
        self,
        process: QProcess,
        exit_code: int,
        exit_status: QProcess.ExitStatus,
    ):
        self._append_process_output(process)
        if process is not self._android_build_process:
            return

        serial = self._android_build_serial
        self._android_build_process = None
        self._android_build_serial = None
        process.deleteLater()
        if not self._run_requested:
            return
        if exit_status != QProcess.ExitStatus.NormalExit:
            self._fail_run("The Gradle build process crashed.")
            return
        if exit_code != 0:
            self._fail_run(f"The Gradle build failed (exit code {exit_code}).")
            return

        try:
            apk_path = debug_apk_path(self._project_path())
        except RuntimeError as error:
            self._fail_run(str(error))
            return
        if not apk_path.is_file():
            self._fail_run(f"The Gradle build did not produce '{apk_path.name}'.")
            return

        self._set_run_status(
            "installing",
            "Installing the application on the emulator...",
        )
        self._run_adb_command(
            ["-s", serial, "install", "-r", str(apk_path)],
            lambda output, code, error: self._handle_android_install(
                serial, output, code, error
            ),
        )

    def _handle_android_build_error(self, process: QProcess, error):
        if process is not self._android_build_process or error != QProcess.ProcessError.FailedToStart:
            return
        message = process.errorString()
        self._android_build_process = None
        self._android_build_serial = None
        process.deleteLater()
        self._fail_run(f"Could not start the Gradle Wrapper: {message}")

    def _handle_android_install(self, serial: str, output: str, exit_code: int, error: str):
        if not self._run_requested:
            return
        if exit_code != 0 or "failure" in output.lower():
            self._fail_run(
                error
                or self._first_line(output)
                or f"Installing the application failed (exit code {exit_code})."
            )
            return

        try:
            component = self._android_launch_component()
        except (OSError, RuntimeError, ValueError) as error:
            self._fail_run(str(error))
            return

        self._set_run_status(
            "launching",
            "Launching the application on the emulator...",
        )
        self._run_adb_command(
            ["-s", serial, "shell", "am", "start", "-n", component],
            self._handle_android_launch,
        )

    def _handle_android_launch(self, output: str, exit_code: int, error: str):
        if not self._run_requested:
            return
        if exit_code != 0 or "error" in output.lower():
            self._fail_run(
                error
                or self._first_line(output)
                or f"Launching the application failed (exit code {exit_code})."
            )
            return
        reloaded = self._android_reload_requested
        self._android_reload_requested = False
        self.run_state_changed.emit(True, True)
        self._set_run_status(
            "running",
            "Application reloaded on emulator"
            if reloaded
            else "Application running on emulator",
        )

    def _android_application_id(self) -> str:
        identifier = (self.project or {}).get("android_identifier")
        if not identifier:
            identifier = read_android_identifier(self._project_path())
        if not identifier:
            raise RuntimeError(
                "The Android application id could not be determined for this project."
            )
        return identifier

    def _android_launch_component(self) -> str:
        return launch_component(self._android_application_id())

    @staticmethod
    def _first_line(output: str) -> str:
        for line in output.splitlines():
            stripped = line.strip()
            if stripped:
                return stripped
        return ""

    def _fail_run(self, message: str):
        phase = self._run_phase
        self._poll_timer.stop()
        self._run_requested = False
        self._avd_selector = None
        self._android_serial = None
        self._android_reload_requested = False
        if self._adb_process and self._adb_process.state() != QProcess.ProcessState.NotRunning:
            self._adb_process.kill()
        if (
            self._android_build_process
            and self._android_build_process.state() != QProcess.ProcessState.NotRunning
        ):
            self._android_build_process.kill()
        if self._emulator_process and self._emulator_process.state() != QProcess.ProcessState.NotRunning:
            self._emulator_process.kill()
        self._append_run_detail(message)
        self.run_state_changed.emit(False, False)
        self._set_run_status("failed", self._run_failure_message(phase))

    def _run_failure_message(self, phase: str) -> str:
        if phase in ("selecting_emulator", "starting_emulator", "waiting_for_device"):
            return "Failed to start emulator"
        if phase in ("resolving_dependencies", "building"):
            return "Build failed"
        if phase == "installing":
            return "Failed to install application"
        if phase == "launching":
            return "Failed to launch application"
        if phase == "checking_flutter":
            return "Failed to start Flutter"
        if phase == "reloading":
            return "Reload failed"
        return "Failed to run project"

    def _set_run_status(self, phase: str, message: str):
        self._run_phase = phase
        self.run_status_changed.emit(phase, message)

    def _append_run_detail(self, message: str):
        detail = message.strip()
        if detail:
            self.output_received.emit(f"\n[Run] {detail}\n")

    def _append_flutter_output(self, process: QProcess, flush: bool = False):
        output = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if output:
            self.output_received.emit(output)
            self._flutter_output_buffer += output

        lines = re.split(r"[\r\n]+", self._flutter_output_buffer)
        if flush:
            self._flutter_output_buffer = ""
        else:
            self._flutter_output_buffer = lines.pop()
        for line in lines:
            self._update_run_status_from_flutter_line(line)

    def _update_run_status_from_flutter_line(self, line: str):
        text = line.strip().lower()
        if not text:
            return
        if "performing hot restart" in text:
            self._set_run_status("restarting", "Restarting the app...")
        elif "performing hot reload" in text:
            self._set_run_status("reloading", "Applying hot reload...")
        elif "resolving dependencies" in text or "downloading packages" in text:
            self._set_run_status("resolving_dependencies", "Resolving project dependencies...")
        elif "running gradle task" in text:
            self._set_run_status("building", "Building Flutter project...")
        elif (
            "installing " in text
            or ("built " in text and ".apk" in text)
        ):
            self._set_run_status("installing", "Installing application on emulator...")
        elif "syncing files to device" in text:
            self._set_run_status("launching", "Launching application on emulator...")
        elif (
            "flutter run key commands" in text
            or "dart vm service" in text
            or text.startswith("reloaded ")
            or text.startswith("restarted application")
        ):
            self._set_run_status("running", "Application running on emulator")
        elif "launching " in text and " on " in text:
            self._set_run_status("checking_flutter", "Checking Flutter device...")

    def _run_adb_command(self, arguments: list[str], callback):
        if self._adb_process and self._adb_process.state() != QProcess.ProcessState.NotRunning:
            return

        process = QProcess(self)
        self._configure_process(process)
        process.setProgram(str(self._android_directory() / "platform-tools" / "adb.exe"))
        process.setArguments(arguments)
        process.setWorkingDirectory(str(self._android_directory()))
        finished = [False]

        def finish(exit_code: int, error: str = ""):
            if finished[0]:
                return
            finished[0] = True
            output = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace")
            if self._adb_process is process:
                self._adb_process = None
            process.deleteLater()
            callback(output, exit_code, error)

        process.finished.connect(
            lambda code, status: finish(
                code if status == QProcess.ExitStatus.NormalExit else -1,
                "" if status == QProcess.ExitStatus.NormalExit else "ADB process crashed.",
            )
        )
        process.errorOccurred.connect(
            lambda error: finish(-1, process.errorString())
            if error == QProcess.ProcessError.FailedToStart
            else None
        )
        self._adb_process = process
        process.start()

    @staticmethod
    def _parse_emulator_devices(output: str) -> list[tuple[str, str]]:
        devices = []
        for line in output.splitlines():
            columns = line.split()
            if len(columns) >= 2 and columns[0].startswith("emulator-"):
                devices.append((columns[0], columns[1]))
        return devices

    def _append_process_output(self, process: QProcess):
        output = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if output:
            self.output_received.emit(output)

    def _configure_process(self, process: QProcess):
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process_environment = process.processEnvironment()
        for name, value in self._process_environment().items():
            process_environment.insert(name, value)
        process.setProcessEnvironment(process_environment)

    def _process_environment(self) -> dict[str, str]:
        paths = self._installation_paths()
        root_path = self.installation["root_path"]
        flutter_dir = Path(paths.get("flutter", Path(root_path) / "flutter"))
        android_dir = Path(paths.get("android", Path(root_path) / "android-sdk"))
        if not self._java_home_resolved:
            java_home = os.environ.get("JAVA_HOME")
            if not java_home:
                saved_java = (
                    self.installation.get("environment", {})
                    .get("variables", {})
                    .get("JAVA_HOME", {})
                    .get("installed")
                )
                if saved_java and (Path(saved_java) / "bin" / "java.exe").is_file():
                    java_home = saved_java
            if not java_home:
                java_home = android_sdk.find_java_home()
            self._java_home = java_home
            self._java_home_resolved = True
        extra_paths = [
            str(flutter_dir / "bin"),
            str(android_dir / "platform-tools"),
            str(android_dir / "cmdline-tools" / "latest" / "bin"),
            str(android_dir / "emulator"),
        ]
        git_dir = flutter.find_git_dir()
        if git_dir:
            extra_paths.append(git_dir)
        if self._java_home:
            extra_paths.append(str(Path(self._java_home) / "bin"))
        return env_manager.build_process_env(
            {
                "root_path": root_path,
                **paths,
                "java_home": self._java_home,
            },
            extra_paths=extra_paths,
        )

    def _installation_paths(self) -> dict:
        if not self.installation:
            raise RuntimeError("Flutter is not installed.")
        return self.installation["paths"]

    def _flutter_executable(self) -> Path:
        paths = self._installation_paths()
        root_path = Path(self.installation["root_path"])
        flutter_bat = Path(paths.get("flutter", root_path / "flutter")) / "bin" / "flutter.bat"
        if not flutter_bat.is_file():
            raise RuntimeError(f"Flutter CLI was not found at {flutter_bat}.")
        return flutter_bat

    def _android_directory(self) -> Path:
        paths = self._installation_paths()
        root_path = Path(self.installation["root_path"])
        return Path(paths.get("android", root_path / "android-sdk"))

    def _project_path(self) -> Path:
        if not self.project:
            raise RuntimeError("Select or create a project first.")
        project_path = Path(self.project["path"])
        if not project_path.is_dir():
            raise RuntimeError(f"The selected project is unavailable: {project_path}")
        if self._project_type() == ANDROID_PROJECT_TYPE:
            if not is_native_android_project(project_path):
                raise RuntimeError(f"The selected project is unavailable: {project_path}")
        elif not is_flutter_project(project_path):
            raise RuntimeError(f"The selected project is unavailable: {project_path}")
        return project_path

    def _project_type(self) -> str:
        if not self.project:
            return FLUTTER_PROJECT_TYPE
        project_type = self.project.get("type")
        if project_type in (FLUTTER_PROJECT_TYPE, ANDROID_PROJECT_TYPE):
            return project_type
        detected = detect_project_type(self.project.get("path", ""))
        return detected or FLUTTER_PROJECT_TYPE
