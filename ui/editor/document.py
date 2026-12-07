"""File IO for editor tabs.

The editor always works with ``\\n`` internally while the original newline style
of the file is preserved on save, so editing a Windows-encoded Gradle file does
not rewrite every line.
"""

from dataclasses import dataclass
from pathlib import Path

DEFAULT_ENCODING = "utf-8"
MAX_FILE_BYTES = 2 * 1024 * 1024

NEWLINE_LF = "\n"
NEWLINE_CRLF = "\r\n"

_BINARY_SNIFF_BYTES = 8192


def detect_newline(text: str) -> str:
    """Return the dominant newline style used by ``text``."""
    return NEWLINE_CRLF if NEWLINE_CRLF in text else NEWLINE_LF


def normalize_newlines(text: str, newline: str) -> str:
    """Rewrite every line break in ``text`` to ``newline``."""
    unified = text.replace(NEWLINE_CRLF, NEWLINE_LF).replace("\r", NEWLINE_LF)
    if newline == NEWLINE_LF:
        return unified
    return unified.replace(NEWLINE_LF, newline)


def is_binary_bytes(data: bytes) -> bool:
    """Return True when ``data`` looks like binary content."""
    return b"\x00" in data[:_BINARY_SNIFF_BYTES]


@dataclass
class FileDocument:
    """The on-disk backing store of a single editor tab."""

    path: Path
    text: str
    newline: str = NEWLINE_LF
    modified: bool = False

    @classmethod
    def load(cls, path: str | Path) -> "FileDocument":
        """Read ``path`` into a document, raising ValueError for binary/huge files."""
        file_path = Path(path)
        size = file_path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ValueError(
                f"{file_path.name} is larger than "
                f"{MAX_FILE_BYTES // (1024 * 1024)} MB and cannot be opened in the editor."
            )
        raw = file_path.read_bytes()
        if is_binary_bytes(raw):
            raise ValueError(f"{file_path.name} looks like a binary file.")
        decoded = raw.decode(DEFAULT_ENCODING, errors="replace")
        newline = detect_newline(decoded)
        return cls(
            path=file_path,
            text=normalize_newlines(decoded, NEWLINE_LF),
            newline=newline,
        )

    @property
    def file_name(self) -> str:
        return self.path.name

    @property
    def newline_label(self) -> str:
        """Human readable newline style shown in the editor status bar."""
        return "CRLF" if self.newline == NEWLINE_CRLF else "LF"

    def save(self, text: str | None = None) -> None:
        """Write ``text`` (or the stored text) back to disk using the saved newlines."""
        content = self.text if text is None else text
        payload = normalize_newlines(content, self.newline)
        self.path.write_text(payload, encoding=DEFAULT_ENCODING, newline="")
        self.text = normalize_newlines(payload, NEWLINE_LF)
        self.modified = False
