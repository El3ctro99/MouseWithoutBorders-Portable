"""Download and install verified updates published as GitHub releases."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPOSITORY = "NaveDanan/Mouse-Without-Borders-for-Linux"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
NOBARA_REPOSITORY = "El3ctro99/MouseWithoutBorders-Portable"
NOBARA_RELEASES_URL = f"https://api.github.com/repos/{NOBARA_REPOSITORY}/releases"
NOBARA_TAG = re.compile(r"mwb-nobara-v([0-9]+\.[0-9]+\.[0-9]+)-test\.([1-9][0-9]*)")
NOBARA_VERSION = re.compile(r"([0-9]+\.[0-9]+\.[0-9]+)-0\.([1-9][0-9]*)\.nobara44")
RPM_MAGIC = bytes.fromhex("ed ab ee db")
RPM_QUERY_FORMAT = "%{NAME} %{VERSION}-%{RELEASE} %{ARCH}"
PACKAGE_NAME = "powertoys-mouse-without-borders"
REQUEST_TIMEOUT = 10.0
MAX_RELEASE_RESPONSE = 1024 * 1024
DOWNLOAD_CHUNK_SIZE = 128 * 1024
DEBIAN_ARCHIVE_MAGIC = b"!<arch>\n"


class UpdateError(RuntimeError):
    """An update could not be checked, downloaded, or installed safely."""


def _is_nobara44() -> bool:
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        return False
    return release.get("ID") == "nobara" and release.get("VERSION_ID") == "44"


def automatic_install_supported() -> bool:
    """Return whether the system has the tools for its supported package type."""
    if os.environ.get("APPIMAGE"):
        return False
    tools = ("dnf", "rpm", "pkexec") if _is_nobara44() else ("apt-get", "dpkg-query")
    return all(shutil.which(command) for command in tools)


def _rpm_identity(
    package: Path | None = None,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> tuple[str, str, str]:
    command = ["/usr/bin/rpm", "-q", "--queryformat", RPM_QUERY_FORMAT]
    command.extend(["-p", str(package)] if package else [PACKAGE_NAME])
    try:
        name, version, architecture = runner(
            command, capture_output=True, text=True, timeout=5, check=True
        ).stdout.split()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise UpdateError("could not read the RPM package identity") from exc
    return name, version, architecture


def installed_update_version(default_version: str) -> str:
    if _is_nobara44() and not os.environ.get("APPIMAGE"):
        return _rpm_identity()[1]
    return default_version


@dataclass(frozen=True, slots=True)
class UpdateRelease:
    """A newer GitHub release and its architecture-specific package."""

    version: str
    tag: str
    page_url: str
    asset_name: str
    asset_url: str
    asset_size: int
    sha256: str


def version_key(version: str) -> tuple[int, int, int]:
    """Return a comparable key for this project's stable semantic versions."""

    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    if match is None:
        raise UpdateError(f"unsupported release version: {version}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def system_architecture() -> str:
    """Return the Debian architecture used in release asset names."""

    try:
        result = subprocess.run(
            ["/usr/bin/dpkg", "--print-architecture"],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
        architecture = result.stdout.strip()
        if architecture:
            return architecture
    except (OSError, subprocess.SubprocessError):
        pass
    return {
        "x86_64": "amd64",
        "aarch64": "arm64",
    }.get(platform.machine().lower(), platform.machine().lower())


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{PACKAGE_NAME}-updater",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )


def _open(
    opener: Callable[..., object] | None,
    request: urllib.request.Request,
    *,
    timeout: float,
):
    return (opener or urllib.request.urlopen)(request, timeout=timeout)


def _release_from_payload(
    payload: object,
    current_version: str,
    architecture: str,
) -> UpdateRelease | None:
    if not isinstance(payload, dict):
        raise UpdateError("GitHub returned invalid release metadata")
    tag = str(payload.get("tag_name", ""))
    latest_version = tag.removeprefix("v")
    if version_key(latest_version) <= version_key(current_version):
        return None

    expected_name = f"{PACKAGE_NAME}_{latest_version}_{architecture}.deb"
    release = _package_from_release(payload, REPOSITORY, tag, latest_version, expected_name)
    if release is None:
        raise UpdateError(f"the release has no {architecture} package")
    return release


def _package_from_release(
    payload: dict, repository: str, tag: str, version: str, expected_name: str
) -> UpdateRelease | None:
    assets = payload.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("the release does not contain package assets")
    asset = next(
        (
            candidate
            for candidate in assets
            if isinstance(candidate, dict) and candidate.get("name") == expected_name
        ),
        None,
    )
    if asset is None:
        return None

    asset_url = str(asset.get("browser_download_url", ""))
    expected_url = f"https://github.com/{repository}/releases/download/{tag}/{expected_name}"
    if asset_url != expected_url:
        raise UpdateError("the release package has an untrusted download URL")
    digest = str(asset.get("digest", ""))
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise UpdateError("the release package does not have a SHA-256 digest")
    try:
        size = int(asset.get("size", 0))
    except (TypeError, ValueError) as exc:
        raise UpdateError("the release package has an invalid size") from exc
    if size <= len(RPM_MAGIC if expected_name.endswith(".rpm") else DEBIAN_ARCHIVE_MAGIC):
        raise UpdateError("the release package has an invalid size")

    return UpdateRelease(
        version=version,
        tag=tag,
        page_url=f"https://github.com/{repository}/releases/tag/{tag}",
        asset_name=expected_name,
        asset_url=asset_url,
        asset_size=size,
        sha256=digest.split(":", 1)[1].lower(),
    )


def _read_release_json(url: str, opener: Callable[..., object] | None, timeout: float):
    try:
        response = _open(opener, _request(url), timeout=timeout)
        with response:  # type: ignore[attr-defined]
            data = response.read(MAX_RELEASE_RESPONSE + 1)  # type: ignore[attr-defined]
    except (OSError, TimeoutError) as exc:
        raise UpdateError("could not contact GitHub") from exc
    if len(data) > MAX_RELEASE_RESPONSE:
        raise UpdateError("GitHub returned oversized release metadata")
    try:
        return json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("GitHub returned invalid release metadata") from exc


def _check_nobara_release(opener, timeout: float) -> UpdateRelease | None:
    name, installed, architecture = _rpm_identity()
    current = NOBARA_VERSION.fullmatch(installed)
    if name != PACKAGE_NAME or current is None or architecture not in ("x86_64", "aarch64"):
        raise UpdateError("the installed package is outside the Nobara 44 update channel")
    best_key = (*version_key(current[1]), int(current[2]))
    best = None
    for page in range(1, 11):
        releases = _read_release_json(
            f"{NOBARA_RELEASES_URL}?per_page=30&page={page}", opener, timeout
        )
        if not isinstance(releases, list):
            raise UpdateError("GitHub returned invalid release metadata")
        for payload in releases:
            if not isinstance(payload, dict) or payload.get("draft") or not payload.get("published_at"):
                continue
            tag = str(payload.get("tag_name", ""))
            match = NOBARA_TAG.fullmatch(tag)
            if match is None:
                continue
            key = (*version_key(match[1]), int(match[2]))
            if key <= best_key:
                continue
            version = f"{match[1]}-0.{match[2]}.nobara44"
            asset_name = f"{PACKAGE_NAME}-{version}.{architecture}.rpm"
            release = _package_from_release(payload, NOBARA_REPOSITORY, tag, version, asset_name)
            if release:
                best, best_key = release, key
        if len(releases) < 30:
            return best
    raise UpdateError("too many GitHub release pages")


def check_for_update(
    current_version: str,
    *,
    architecture: str | None = None,
    opener: Callable[..., object] | None = None,
    timeout: float = REQUEST_TIMEOUT,
) -> UpdateRelease | None:
    """Return the latest compatible release when it is newer."""

    if _is_nobara44() and not os.environ.get("APPIMAGE"):
        return _check_nobara_release(opener, timeout)
    payload = _read_release_json(LATEST_RELEASE_URL, opener, timeout)
    return _release_from_payload(payload, current_version, architecture or system_architecture())


def default_download_directory() -> Path:
    cache_home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return cache_home / "powertoys-mwb-linux" / "updates"


def download_release(
    release: UpdateRelease,
    *,
    directory: Path | None = None,
    opener: Callable[..., object] | None = None,
    timeout: float = REQUEST_TIMEOUT,
) -> Path:
    """Download a release package atomically and verify GitHub's digest."""

    destination_directory = directory or default_download_directory()
    destination_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destination_directory, 0o700)
    destination = destination_directory / release.asset_name
    temporary_fd, temporary_name = tempfile.mkstemp(
        prefix=f".{release.asset_name}.", suffix=".part", dir=destination_directory
    )
    digest = hashlib.sha256()
    downloaded = 0
    try:
        try:
            response = _open(opener, _request(release.asset_url), timeout=timeout)
            with response, os.fdopen(temporary_fd, "wb") as output:  # type: ignore[attr-defined]
                temporary_fd = -1
                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_SIZE)  # type: ignore[attr-defined]
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > release.asset_size:
                        raise UpdateError("the downloaded package is larger than expected")
                    digest.update(chunk)
                    output.write(chunk)
        except (OSError, TimeoutError) as exc:
            raise UpdateError("could not download the update") from exc
        if downloaded != release.asset_size:
            raise UpdateError("the downloaded package size does not match the release")
        if digest.hexdigest() != release.sha256:
            raise UpdateError("the downloaded package failed SHA-256 verification")
        temporary = Path(temporary_name)
        magic = RPM_MAGIC if release.asset_name.endswith(".rpm") else DEBIAN_ARCHIVE_MAGIC
        with temporary.open("rb") as package:
            if package.read(len(magic)) != magic:
                raise UpdateError("the downloaded file is not a valid package")
        os.chmod(temporary, 0o600)
        os.replace(temporary, destination)
        return destination
    finally:
        if temporary_fd >= 0:
            os.close(temporary_fd)
        try:
            Path(temporary_name).unlink()
        except FileNotFoundError:
            pass


def install_package(
    package: Path,
    expected_version: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> None:
    """Install a downloaded package, asking PolicyKit for privilege if needed."""

    package = package.resolve(strict=True)
    rpm_update = package.suffix == ".rpm"
    if rpm_update:
        if not _is_nobara44():
            raise UpdateError("this RPM is only supported on Nobara 44")
        installed_name, installed_version, architecture = _rpm_identity(runner=runner)
        previous = NOBARA_VERSION.fullmatch(installed_version)
        target = NOBARA_VERSION.fullmatch(expected_version)
        if installed_name != PACKAGE_NAME or previous is None or target is None:
            raise UpdateError("the installed package is outside the Nobara 44 update channel")
        if (*version_key(target[1]), int(target[2])) <= (*version_key(previous[1]), int(previous[2])):
            raise UpdateError("the RPM is no longer newer than the installed package")
        expected_identity = PACKAGE_NAME, expected_version, architecture
        if _rpm_identity(package, runner=runner) != expected_identity:
            raise UpdateError("the downloaded RPM has an unexpected package identity")
        command = ["/usr/bin/dnf", "--assumeyes", "--setopt=install_weak_deps=False", "upgrade", str(package)]
    else:
        apt_get = shutil.which("apt-get")
        if not apt_get:
            raise UpdateError("apt-get is unavailable")
        command = [apt_get, "install", "--yes", str(package)]
    if os.geteuid() != 0:
        pkexec = "/usr/bin/pkexec" if rpm_update else shutil.which("pkexec")
        if not pkexec:
            raise UpdateError("pkexec is unavailable")
        command.insert(0, pkexec)
    try:
        result = runner(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=300,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError("the package installer could not run") from exc
    if result.returncode != 0:
        raise UpdateError("the update was not installed")

    if rpm_update:
        if _rpm_identity(runner=runner) != expected_identity:
            raise UpdateError("the installed RPM version could not be verified")
        return

    try:
        installed = runner(
            ["/usr/bin/dpkg-query", "--show", "--showformat=${Version}", PACKAGE_NAME],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError("the installed update could not be verified") from exc
    if installed != expected_version:
        raise UpdateError(
            f"the installed package is {installed or 'unknown'}, expected {expected_version}"
        )


def schedule_relaunch(command: list[str] | None = None) -> subprocess.Popen[bytes]:
    """Start a detached helper that relaunches after this process has exited."""

    executable = shutil.which(PACKAGE_NAME)
    if command:
        launch_command = command
    elif os.environ.get("APPIMAGE"):
        launch_command = [os.environ["APPIMAGE"]]
    else:
        launch_command = (
            [executable] if executable else [sys.executable, "-m", "mwb_linux"]
        )
    waiter = """\
import os
import select
import sys

parent = int(sys.argv[1])
pidfd = os.pidfd_open(parent)
poller = select.poll()
poller.register(pidfd, select.POLLIN)
poller.poll()
os.execvp(sys.argv[2], sys.argv[2:])
"""
    try:
        return subprocess.Popen(
            [sys.executable, "-c", waiter, str(os.getpid()), *launch_command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise UpdateError("the updated application could not be scheduled to relaunch") from exc
