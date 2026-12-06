import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from installer import emulator_manager
from installer.logger import CommandResult


def _result(command, stdout="", returncode=0):
    return CommandResult(command, returncode, stdout, "", 0.0)


def _make_avd(avd_home: Path, name: str) -> Path:
    (avd_home / f"{name}.ini").write_text(f"path={avd_home / (name + '.avd')}\n", encoding="utf-8")
    avd_dir = avd_home / f"{name}.avd"
    avd_dir.mkdir(parents=True, exist_ok=True)
    (avd_dir / "config.ini").write_text("hw.ramSize=2048\n", encoding="utf-8")
    return avd_dir


class TestEmulatorManager(unittest.TestCase):
    def test_parse_adb_devices_only_keeps_emulator_entries(self):
        output = (
            "List of devices attached\n"
            "emulator-5554\tdevice\n"
            "emulator-5556\toffline\n"
            "R58M12345\tdevice\n"
        )
        self.assertEqual(
            emulator_manager.parse_adb_devices(output),
            [("emulator-5554", "device"), ("emulator-5556", "offline")],
        )

    def test_require_avd_reports_missing_and_incomplete_emulators(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, "was not found"):
                emulator_manager.require_avd(avd_home, "missing")

            (avd_home / "broken.ini").write_text("path=C:\\somewhere\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "is incomplete"):
                emulator_manager.require_avd(avd_home, "broken")

            avd_dir = _make_avd(avd_home, "good")
            self.assertEqual(emulator_manager.require_avd(avd_home, "good"), avd_dir)

    def test_stale_locks_and_persisted_state_are_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_dir = _make_avd(Path(tmp), "flutter_emulator")
            (avd_dir / "multiinstance.lock").write_text("", encoding="utf-8")
            (avd_dir / "hardware-qemu.ini.lock").write_text("", encoding="utf-8")
            (avd_dir / "snapshots").mkdir()
            (avd_dir / "snapshots" / "ram.img").write_bytes(b"0" * 32)
            (avd_dir / "userdata-qemu.img.qcow2").write_bytes(b"0" * 16)

            self.assertEqual(
                sorted(path.name for path in emulator_manager.stale_lock_files(avd_dir)),
                ["hardware-qemu.ini.lock", "multiinstance.lock"],
            )
            self.assertEqual(
                sorted(path.name for path in emulator_manager.persisted_state_entries(avd_dir)),
                ["snapshots", "userdata-qemu.img.qcow2"],
            )

    def test_list_avd_statuses_reports_running_booting_and_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            for name in ("running_avd", "booting_avd", "stopped_avd"):
                _make_avd(avd_home, name)
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")

            def fake_run(command, env=None, cwd=None, input_text=None, timeout=300, label="command"):
                joined = " ".join(command)
                if joined.endswith("adb.exe devices"):
                    return _result(command, "List of devices attached\nemulator-5554\tdevice\n")
                if "emu avd name" in joined:
                    return _result(command, "running_avd\nOK\n")
                if "sys.boot_completed" in joined:
                    return _result(command, "1\n")
                return _result(command)

            with patch.object(emulator_manager, "run_logged_command", side_effect=fake_run):
                statuses = emulator_manager.list_avd_statuses(
                    avd_home, adb_exe, {"A": "1"}
                )

            by_name = {status["name"]: status for status in statuses}
            self.assertEqual(by_name["running_avd"]["state"], emulator_manager.AVD_STATE_RUNNING)
            self.assertEqual(by_name["running_avd"]["serial"], "emulator-5554")
            self.assertTrue(by_name["running_avd"]["boot_completed"])
            self.assertEqual(by_name["booting_avd"]["state"], emulator_manager.AVD_STATE_STOPPED)
            self.assertEqual(by_name["stopped_avd"]["state"], emulator_manager.AVD_STATE_STOPPED)
            self.assertIsNone(by_name["stopped_avd"]["serial"])

    def test_emu_avd_name_failure_keeps_avd_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            _make_avd(avd_home, "flutter_emulator")
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")

            def fake_run(command, env=None, cwd=None, input_text=None, timeout=300, label="command"):
                joined = " ".join(command)
                if joined.endswith("adb.exe devices"):
                    return _result(command, "List of devices attached\nemulator-5554\tdevice\n")
                return _result(command, "", returncode=1)

            with patch.object(emulator_manager, "run_logged_command", side_effect=fake_run):
                self.assertIsNone(
                    emulator_manager.adb_serial_for_avd("flutter_emulator", adb_exe, None)
                )

    def test_start_avd_clears_stale_locks_and_launches_detached(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            avd_dir = _make_avd(avd_home, "flutter_emulator")
            (avd_dir / "multiinstance.lock").write_text("", encoding="utf-8")
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")
            emulator_exe = avd_home / "emulator.exe"
            emulator_exe.write_text("", encoding="utf-8")

            class FakeProcess:
                pid = 4242
                returncode = None

                def wait(self, timeout=None):
                    raise emulator_manager.subprocess.TimeoutExpired("emulator", timeout)

            captured = {}

            def fake_popen(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                return FakeProcess()

            with patch.object(emulator_manager, "adb_serial_for_avd", return_value=None), \
                    patch.object(emulator_manager.subprocess, "Popen", side_effect=fake_popen):
                result = emulator_manager.start_avd(
                    "flutter_emulator",
                    avd_home,
                    emulator_exe,
                    adb_exe,
                    env={"ANDROID_AVD_HOME": str(avd_home)},
                    log_path=avd_home / "logs" / "emulator.log",
                )

            self.assertEqual(result["pid"], 4242)
            self.assertEqual(result["removed_locks"], ["multiinstance.lock"])
            self.assertFalse((avd_dir / "multiinstance.lock").exists())
            self.assertEqual(captured["command"], [str(emulator_exe), "-avd", "flutter_emulator"])
            self.assertEqual(captured["kwargs"]["env"], {"ANDROID_AVD_HOME": str(avd_home)})
            self.assertEqual(captured["kwargs"]["cwd"], str(emulator_exe.parent))
            self.assertTrue(result["log"].endswith("emulator.log"))

    def test_start_avd_refuses_when_already_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            _make_avd(avd_home, "flutter_emulator")
            emulator_exe = avd_home / "emulator.exe"
            emulator_exe.write_text("", encoding="utf-8")

            with patch.object(
                emulator_manager, "adb_serial_for_avd", return_value="emulator-5554"
            ):
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    emulator_manager.start_avd(
                        "flutter_emulator",
                        avd_home,
                        emulator_exe,
                        avd_home / "adb.exe",
                    )

    def test_start_avd_reports_immediate_exit_with_log_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            _make_avd(avd_home, "flutter_emulator")
            emulator_exe = avd_home / "emulator.exe"
            emulator_exe.write_text("", encoding="utf-8")
            log_path = avd_home / "emulator.log"

            class FailedProcess:
                pid = 11
                returncode = 3

                def wait(self, timeout=None):
                    return 3

            def fake_popen(command, **kwargs):
                log_path.write_text("PANIC: could not open AVD\n", encoding="utf-8")
                return FailedProcess()

            with patch.object(emulator_manager, "adb_serial_for_avd", return_value=None), \
                    patch.object(emulator_manager.subprocess, "Popen", side_effect=fake_popen):
                with self.assertRaisesRegex(RuntimeError, "PANIC: could not open AVD"):
                    emulator_manager.start_avd(
                        "flutter_emulator",
                        avd_home,
                        emulator_exe,
                        avd_home / "adb.exe",
                        log_path=log_path,
                    )

    def test_stop_avd_is_a_no_op_when_not_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")
            with patch.object(emulator_manager, "adb_serial_for_avd", return_value=None):
                result = emulator_manager.stop_avd("flutter_emulator", adb_exe)
            self.assertFalse(result["stopped"])
            self.assertIn("not running", result["message"])

    def test_stop_avd_kills_via_emulator_console_and_waits(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")
            calls = []

            def fake_run(command, env=None, cwd=None, input_text=None, timeout=300, label="command"):
                calls.append(" ".join(command))
                return _result(command, "OK: killing emulator, bye bye\n")

            with patch.object(
                emulator_manager, "adb_serial_for_avd", return_value="emulator-5554"
            ), patch.object(
                emulator_manager, "run_logged_command", side_effect=fake_run
            ), patch.object(
                emulator_manager, "_serial_present", side_effect=[True, False]
            ):
                result = emulator_manager.stop_avd(
                    "flutter_emulator", adb_exe, timeout=5, poll_interval=0
                )

            self.assertTrue(result["stopped"])
            self.assertIn("-s emulator-5554 emu kill", calls[0])

    def test_stop_avd_raises_when_console_kill_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")

            def fake_run(command, env=None, cwd=None, input_text=None, timeout=300, label="command"):
                return _result(command, "", returncode=1)

            with patch.object(
                emulator_manager, "adb_serial_for_avd", return_value="emulator-5554"
            ), patch.object(emulator_manager, "run_logged_command", side_effect=fake_run):
                with self.assertRaisesRegex(RuntimeError, "Could not stop"):
                    emulator_manager.stop_avd("flutter_emulator", adb_exe)

    def test_stop_avd_raises_when_emulator_never_disappears(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")

            with patch.object(
                emulator_manager, "adb_serial_for_avd", return_value="emulator-5554"
            ), patch.object(
                emulator_manager, "run_logged_command", return_value=_result([], "OK\n")
            ), patch.object(
                emulator_manager, "_serial_present", return_value=True
            ):
                with self.assertRaisesRegex(RuntimeError, "did not stop"):
                    emulator_manager.stop_avd(
                        "flutter_emulator", adb_exe, timeout=0, poll_interval=0
                    )

    def test_reset_avd_stops_emulator_and_clears_all_saved_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            avd_dir = _make_avd(avd_home, "flutter_emulator")
            (avd_dir / "multiinstance.lock").write_text("", encoding="utf-8")
            (avd_dir / "snapshots").mkdir()
            (avd_dir / "snapshots" / "ram.img").write_bytes(b"0" * 64)
            (avd_dir / "userdata-qemu.img.qcow2").write_bytes(b"0" * 128)
            (avd_dir / "cache.img").write_bytes(b"0" * 32)
            (avd_dir / "config.ini").write_text("hw.ramSize=2048\n", encoding="utf-8")
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")

            with patch.object(
                emulator_manager, "adb_serial_for_avd", return_value="emulator-5554"
            ), patch.object(
                emulator_manager, "stop_avd", return_value={"stopped": True}
            ) as stop_avd:
                result = emulator_manager.reset_avd(
                    "flutter_emulator", avd_home, adb_exe
                )

            stop_avd.assert_called_once()
            self.assertTrue(result["stopped"])
            self.assertEqual(
                sorted(result["removed"]),
                ["cache.img", "multiinstance.lock", "snapshots", "userdata-qemu.img.qcow2"],
            )
            self.assertGreaterEqual(result["freed_bytes"], 224)
            self.assertEqual(emulator_manager.stale_lock_files(avd_dir), [])
            self.assertEqual(emulator_manager.persisted_state_entries(avd_dir), [])
            self.assertTrue((avd_dir / "config.ini").is_file())
            self.assertTrue((avd_home / "flutter_emulator.ini").is_file())

    def test_reset_avd_raises_when_state_cannot_be_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            avd_home = Path(tmp)
            avd_dir = _make_avd(avd_home, "flutter_emulator")
            (avd_dir / "snapshots").mkdir()
            adb_exe = avd_home / "adb.exe"
            adb_exe.write_text("", encoding="utf-8")

            with patch.object(
                emulator_manager, "adb_serial_for_avd", return_value=None
            ), patch.object(emulator_manager, "_remove_entry"):
                with self.assertRaisesRegex(RuntimeError, "only partially reset"):
                    emulator_manager.reset_avd("flutter_emulator", avd_home, adb_exe)

