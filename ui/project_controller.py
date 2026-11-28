import os
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from installer import env_manager
from installer.project_manager import (
    SUPPORTED_FLUTTER_PLATFORMS,
    flutter_create_command,
    flutter_run_command,
    validate_project_name,
    vscode_open_command,
)
from installer.stages import android_sdk, emulator, flutter, vscode


class ProjectController(QObject):
    status_changed = Signal(str, bool)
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
        self._emulator_process = None
        self._adb_process = None
        self._run_requested = False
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
    ):
        if self._create_process and self._create_process.state() != QProcess.ProcessState.NotRunning:
            self.status_changed.emit("A project is already being created.", False)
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
        self._boot_deadline = time.monotonic() + self.EMULATOR_BOOT_TIMEOUT_SECONDS
        self.run_state_changed.emit(True, False)
        self.status_changed.emit("Checking for a running Android emulator...", True)
        self._run_adb_command(["devices"], self._handle_initial_device_list)

    def stop_project(self):
        self._poll_timer.stop()
        if self._adb_process and self._adb_process.state() != QProcess.ProcessState.NotRunning:
            self._adb_process.kill()
        if self._flutter_process and self._flutter_process.state() != QProcess.ProcessState.NotRunning:
            self.status_changed.emit("Stopping the Flutter run session...", True)
            self._flutter_process.write(b"q\n")
            QTimer.singleShot(5000, self._kill_flutter_process)
            return

        if self._emulator_process and self._emulator_process.state() != QProcess.ProcessState.NotRunning:
            self._emulator_process.kill()
        self._run_requested = False
        self._avd_selector = None
        self.run_state_changed.emit(False, False)
        self.status_changed.emit("Project run cancelled.", True)

    def shutdown(self):
        self._poll_timer.stop()
        processes = (
            self._create_process,
            self._flutter_process,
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
        process = self._flutter_process
        if process is None or process.state() == QProcess.ProcessState.NotRunning:
            self.status_changed.emit("Run the project before requesting a hot reload.", False)
            return
        process.write(b"r\n")
        self.status_changed.emit("Hot reload requested.", True)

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
            self.status_changed.emit("Waiting for the running emulator to finish booting...", True)
            return
        self._start_selected_emulator()

    def _start_selected_emulator(self):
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
            self.status_changed.emit("Emulator selection cancelled.", True)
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
        process.errorOccurred.connect(
            lambda error, proc=process: self._handle_emulator_error(proc, error)
        )
        self._emulator_process = process
        self.status_changed.emit(f"Starting Android emulator '{avd_name}'...", True)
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
        if self._run_requested and self._flutter_process is None:
            if exit_status == QProcess.ExitStatus.CrashExit:
                self._fail_run("Android Emulator exited unexpectedly.")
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
            self.status_changed.emit(error or "Could not query Android devices; retrying...", False)
            return

        devices = self._parse_emulator_devices(output)
        serial = next((item for item, state in devices if state == "device"), None)
        if serial:
            self._check_emulator_boot(serial)

    def _check_emulator_boot(self, serial: str):
        self.status_changed.emit("Waiting for Android to finish booting...", True)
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
                self._start_flutter(serial)
            except (OSError, RuntimeError, ValueError) as error:
                self._fail_run(str(error))
            return
        if error:
            self.status_changed.emit(f"Waiting for Android to boot: {error}", True)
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
            lambda proc=process: self._append_process_output(proc)
        )
        process.started.connect(
            lambda: self.run_state_changed.emit(True, True)
        )
        process.finished.connect(
            lambda code, status, proc=process: self._finish_flutter(
                proc, code, status
            )
        )
        process.errorOccurred.connect(
            lambda error, proc=process: self._handle_flutter_error(proc, error)
        )

        self._flutter_process = process
        self.status_changed.emit("Starting Flutter on the Android emulator...", True)
        process.start()

    def _finish_flutter(
        self,
        process: QProcess,
        exit_code: int,
        exit_status: QProcess.ExitStatus,
    ):
        self._append_process_output(process)
        if process is not self._flutter_process:
            return
        self._flutter_process = None
        process.deleteLater()
        self._run_requested = False
        self._avd_selector = None
        self.run_state_changed.emit(False, False)
        successful_exit = (
            exit_status == QProcess.ExitStatus.NormalExit
            and exit_code == 0
        )
        if successful_exit:
            message = "Flutter run session stopped."
        elif exit_status == QProcess.ExitStatus.CrashExit:
            message = "Flutter run process crashed."
        else:
            message = f"Flutter run exited with code {exit_code}."
        self.status_changed.emit(message, successful_exit)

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

    def _fail_run(self, message: str):
        self._poll_timer.stop()
        self._run_requested = False
        self._avd_selector = None
        if self._emulator_process and self._emulator_process.state() != QProcess.ProcessState.NotRunning:
            self._emulator_process.kill()
        self.run_state_changed.emit(False, False)
        self.status_changed.emit(message, False)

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
            raise RuntimeError("Select or create a Flutter project first.")
        project_path = Path(self.project["path"])
        if not project_path.is_dir() or not (project_path / "pubspec.yaml").is_file():
            raise RuntimeError(f"The selected Flutter project is unavailable: {project_path}")
        return project_path
