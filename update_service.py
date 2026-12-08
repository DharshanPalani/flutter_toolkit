import hashlib
import json
import os
import re
import ssl
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


_REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_VERSION_PATTERN = re.compile(r"^v?(\d+(?:\.\d+){1,3})$", re.IGNORECASE)
_INSTALLER_PATTERN = re.compile(
    r"^FlutterToolkit-Setup-(\d+(?:\.\d+){1,3})\.exe$",
    re.IGNORECASE,
)
_MAX_INSTALLER_SIZE = 1024 * 1024 * 1024
_USER_AGENT = "FlutterToolkit-Updater"
_CERTIFICATE_ERROR_HELP = (
    "The HTTPS certificate for the update server could not be verified on this "
    "system. This usually means the CA certificate bundle or the Windows "
    "certificate store is not available to the application, or that a proxy, "
    "antivirus, or firewall is inspecting the connection. You can keep using "
    "Flutter Toolkit and download updates manually from the GitHub releases "
    "page."
)


@dataclass(frozen=True)
class ReleaseUpdate:
    version: str
    installer_name: str
    download_url: str
    sha256: str
    size: int
    release_url: str


class UpdateCancelled(Exception):
    pass


def _version_key(version: str) -> tuple[int, ...]:
    match = _VERSION_PATTERN.fullmatch(version.strip())
    if not match:
        raise ValueError(f"Unsupported version format: {version}")
    parts = tuple(int(part) for part in match.group(1).split("."))
    return parts + (0,) * (4 - len(parts))


def _certifi_bundle_path() -> str | None:
    """Return the certifi CA bundle path when that optional package is bundled."""
    try:
        import certifi
    except ImportError:
        return None

    bundle_path = Path(certifi.where())
    return str(bundle_path) if bundle_path.is_file() else None


def _ssl_contexts() -> list[ssl.SSLContext]:
    """Build the TLS contexts used for update requests, most trusted first.

    Windows machines -- and frozen builds in particular -- can end up with an
    OpenSSL that cannot read the Windows certificate store. That surfaces as
    ``CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate``. The
    system store is tried first, then the certifi bundle (bundled with the
    packaged app) so verification keeps working on those machines. Verification
    is never disabled.
    """
    contexts: list[ssl.SSLContext] = []

    system_context = ssl.create_default_context()
    try:
        # Explicitly (re)load the OS trust store; harmless when already loaded.
        system_context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    except (OSError, ssl.SSLError):
        pass
    contexts.append(system_context)

    bundle_path = _certifi_bundle_path()
    if bundle_path:
        try:
            contexts.append(ssl.create_default_context(cafile=bundle_path))
        except (OSError, ssl.SSLError):
            pass

    return contexts


def _urlopen(request: Request, timeout: float):
    """Open ``request`` retrying with the next trusted CA bundle on cert errors."""
    last_error: ssl.SSLCertVerificationError | None = None
    for context in _ssl_contexts():
        try:
            return urlopen(request, timeout=timeout, context=context)
        except ssl.SSLCertVerificationError as error:
            last_error = error
        except URLError as error:
            if isinstance(error.reason, ssl.SSLCertVerificationError):
                last_error = error.reason
                continue
            raise

    raise RuntimeError(_CERTIFICATE_ERROR_HELP) from last_error


def check_for_update(repository: str, current_version: str) -> ReleaseUpdate | None:
    if not _REPOSITORY_PATTERN.fullmatch(repository):
        raise ValueError("Update repository must use the owner/repository format.")

    current_key = _version_key(current_version)
    request = Request(
        f"https://api.github.com/repos/{repository}/releases/latest",
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": _USER_AGENT,
        },
    )
    with _urlopen(request, timeout=10) as response:
        release = json.load(response)

    if not isinstance(release, dict):
        raise ValueError("GitHub returned an invalid release response.")

    tag_name = release.get("tag_name")
    if not isinstance(tag_name, str):
        raise ValueError("The latest GitHub release has no version tag.")
    release_version = tag_name[1:] if tag_name[:1].casefold() == "v" else tag_name
    release_key = _version_key(release_version)
    if release_key <= current_key:
        return None

    assets = release.get("assets")
    if not isinstance(assets, list):
        raise ValueError("The latest GitHub release has no asset list.")

    expected_name = f"FlutterToolkit-Setup-{release_version}.exe"
    asset = next(
        (
            candidate
            for candidate in assets
            if isinstance(candidate, dict)
            and isinstance(candidate.get("name"), str)
            and candidate["name"].casefold() == expected_name.casefold()
        ),
        None,
    )
    if asset is None:
        raise ValueError(f"Release installer '{expected_name}' was not found.")

    download_url = asset.get("browser_download_url")
    parsed_url = urlparse(download_url if isinstance(download_url, str) else "")
    expected_release_path = f"/{repository}/releases/download/"
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != "github.com"
        or not parsed_url.path.startswith(expected_release_path)
    ):
        raise ValueError("The release installer URL is not a trusted GitHub release URL.")

    digest = asset.get("digest")
    digest_match = (
        re.fullmatch(r"sha256:([a-fA-F0-9]{64})", digest)
        if isinstance(digest, str)
        else None
    )
    if not digest_match:
        raise ValueError("GitHub did not provide a SHA-256 digest for the installer.")

    size = asset.get("size")
    if (
        not isinstance(size, int)
        or isinstance(size, bool)
        or size <= 0
        or size > _MAX_INSTALLER_SIZE
    ):
        raise ValueError("The release installer has an invalid file size.")

    release_url = release.get("html_url")
    parsed_release_url = urlparse(release_url if isinstance(release_url, str) else "")
    if (
        parsed_release_url.scheme != "https"
        or parsed_release_url.hostname != "github.com"
    ):
        raise ValueError("The latest release has an invalid page URL.")

    return ReleaseUpdate(
        version=release_version,
        installer_name=expected_name,
        download_url=download_url,
        sha256=digest_match.group(1).lower(),
        size=size,
        release_url=release_url,
    )


def download_installer(
    update: ReleaseUpdate,
    on_progress: Callable[[int], None],
    is_cancelled: Callable[[], bool],
) -> Path:
    request = Request(
        update.download_url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": _USER_AGENT,
        },
    )
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix="FlutterToolkit-Update-",
        suffix=".exe",
    )
    temporary_path = Path(temporary_name)
    complete = False

    try:
        digest = hashlib.sha256()
        downloaded = 0
        with os.fdopen(file_descriptor, "wb") as target:
            with _urlopen(request, timeout=30) as response:
                final_url = urlparse(response.geturl())
                if (
                    final_url.scheme != "https"
                    or not (
                        final_url.hostname == "github.com"
                        or (final_url.hostname or "").endswith(".githubusercontent.com")
                    )
                ):
                    raise ValueError("The installer download redirected to an untrusted host.")

                while True:
                    if is_cancelled():
                        raise UpdateCancelled()
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > update.size:
                        raise ValueError("The downloaded installer exceeded its expected size.")
                    target.write(chunk)
                    digest.update(chunk)
                    on_progress(min(100, downloaded * 100 // update.size))

        if downloaded != update.size:
            raise ValueError("The downloaded installer size does not match the release.")
        if digest.hexdigest() != update.sha256:
            raise ValueError("The downloaded installer failed SHA-256 verification.")

        complete = True
        return temporary_path
    finally:
        if not complete:
            temporary_path.unlink(missing_ok=True)
