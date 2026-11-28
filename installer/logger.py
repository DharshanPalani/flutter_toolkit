import logging
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

_LOGGER_NAME = "flutter_toolkit_installer"


@dataclass
class CommandResult:
    """Structured result of an executed subprocess command."""

    command: list[str] | str
    returncode: int
    stdout: str
    stderr: str
    duration_sec: float

    @property
    def combined_output(self) -> str:
        parts = [part for part in (self.stdout.strip(), self.stderr.strip()) if part]
        return "\n".join(parts)


class _AppendFileHandler(logging.Handler):
    """Logging handler that writes each record without holding a persistent Windows file lock."""

    def __init__(self, filename: Path, encoding: str = "utf-8"):
        super().__init__()
        self.baseFilename = str(filename)
        self.encoding = encoding

    def emit(self, record: logging.LogRecord):
        try:
            msg = self.format(record)
            Path(self.baseFilename).parent.mkdir(parents=True, exist_ok=True)
            with open(self.baseFilename, "a", encoding=self.encoding, errors="replace") as handle:
                handle.write(msg + "\n")
        except Exception:
            self.handleError(record)


def get_logger(log_file: Path | None = None) -> logging.Logger:
    """Return the shared installer logger, optionally attaching a file handler."""
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    if log_file is not None:
        resolved = log_file.resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        for handler in list(logger.handlers):
            if hasattr(handler, "baseFilename"):
                if Path(handler.baseFilename).resolve() == resolved:
                    return logger
                logger.removeHandler(handler)
                handler.close()

        file_handler = _AppendFileHandler(resolved, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def configure_logging(root_path: str | Path) -> Path:
    """Initialize logging to <root>/logs/installer.log and return the log path."""
    log_path = Path(root_path) / "logs" / "installer.log"
    logger = get_logger(log_path)
    logger.info("Installer logging initialized at %s", log_path)
    return log_path


def close_logging():
    """Flush and close all file handlers attached to the installer logger."""
    logger = logging.getLogger(_LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.flush()
            handler.close()
        except OSError:
            pass


def _format_cmd_for_log(cmd: list[str] | str) -> str:
    if isinstance(cmd, str):
        return cmd
    return " ".join(cmd)


def log_command_result(result: CommandResult, label: str = "command"):
    """Record command, exit code, stdout, and stderr to the installer log."""
    logger = get_logger()
    logger.info(
        "[%s] CMD: %s | EXIT: %s | DURATION: %.2fs",
        label,
        _format_cmd_for_log(result.command),
        result.returncode,
        result.duration_sec,
    )
    if result.stdout.strip():
        logger.debug("[%s] STDOUT:\n%s", label, result.stdout.strip())
    if result.stderr.strip():
        logger.debug("[%s] STDERR:\n%s", label, result.stderr.strip())


def run_logged_command(
    cmd: list[str] | str,
    env: dict[str, str] | None = None,
    cwd: Path | str | None = None,
    input_text: str | None = None,
    timeout: int = 300,
    label: str = "command",
) -> CommandResult:
    """Execute a subprocess, capturing stdout/stderr/exit code and logging details."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            stdin=None if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=str(cwd) if cwd else None,
            timeout=timeout,
            creationflags=creationflags,
        )
    except FileNotFoundError as error:
        msg = f"Executable not found while running {label}: {error.filename or _format_cmd_for_log(cmd)}"
        get_logger().error(msg)
        raise RuntimeError(msg) from error
    except PermissionError as error:
        msg = f"Permission denied while running {label}: {error}"
        get_logger().error(msg)
        raise RuntimeError(msg) from error
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout.decode("utf-8", errors="replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
        stderr = error.stderr.decode("utf-8", errors="replace") if isinstance(error.stderr, bytes) else (error.stderr or "")
        res = CommandResult(cmd, -1, stdout, stderr, time.monotonic() - started)
        log_command_result(res, label=f"{label}:timeout")
        raise RuntimeError(f"{label} timed out after {timeout}s.") from error
    except OSError as error:
        msg = f"OS error while running {label}: {error}"
        get_logger().error(msg)
        raise RuntimeError(msg) from error

    res = CommandResult(
        command=cmd,
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        duration_sec=time.monotonic() - started,
    )
    log_command_result(res, label=label)
    return res
