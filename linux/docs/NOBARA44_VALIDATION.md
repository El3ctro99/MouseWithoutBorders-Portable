# Nobara 44 KDE test build 0.8.1

This client is an adaptation of NaveDanan/Mouse-Without-Borders-for-Linux
v0.8.0, commit 2b0536791536c676b82d4c5f42a3ac9d7cd363d3. It targets the
El3ctro99 portable Windows fork's shared-key format and random-100k profile.
Its RPM package version is 0.8.1-0.1.nobara44 for x86-64.

## Verified on December 8, 2026

- The Python suite completed 260 checks on Ubuntu 24.04 and Fedora 44.
  Three child-only logind cases are skipped by the parent discovery process
  and executed by its isolated integration test. They also passed in a direct
  child-mode run. These exercise a simulated D-Bus service.
- The native portal bridge passed 60 library and 6 binary Rust tests.
  Clippy completed with warnings treated as errors on Rust 1.99.1.
- Real code from this repository's `App/Core/Encryption.cs` generated public
  test vectors for 4-, 12- and 16-character secrets. Linux reproduced its
  pairing hash and decrypted its random-salt AES stream. The source file's
  SHA-256 was
  `0CEF3966AA117213203424F11483724228677742BA18DB6EC16D2FB663AE6DCA`.
  Regenerate the vectors from the repository root with
  `dotnet run --project linux/tests/windows-interop/Interop.csproj -- linux/tests/windows-portable-vectors.json`.
- AppStream metadata validation passed. Shell syntax checks passed for the
  installer and diagnostics script.
- The RPM installed into Fedora 44 with its runtime dependencies. The package
  verification command `rpm -V powertoys-mouse-without-borders` succeeded.
  The installed launcher ran, Python imported the installed GTK UI, existing
  Windows-format keys validated, and the installed native bridge answered
  a ping and shut down normally.
- The installed settings window rendered under Xvfb on Fedora 44 with synthetic,
  disconnected settings. Its screenshot was inspected. The view and its
  synthetic computer names are recorded in `releases/v0.8.1/settings.png`.
- Fedora checks exposed and corrected a CRLF launcher and a missing explicit
  `gobject-introspection` dependency. The source carries LF checkout rules.

## Physical checks still required

The target Nobara machine uses KDE Wayland and has no SSH access configured.
Its installation, compositor permissions and interaction with the physical
Windows laptop have not been performed by the agent. The build remains a test
release pending these checks.

Check pointer and keyboard switching, text and image clipboard in both
directions, lock/unlock, reconnect, and suspend/resume on the real desktops.
Portals and monitor boundaries require real KDE validation. The synthetic
rendering and protocol vectors establish narrower properties.

The Windows fork uses a resumable file/folder drag protocol that the imported
Linux client does not implement. Cross-platform drag/drop requires additional
work. The Linux client's original single-file transfer implementation is
retained for its original peers.

## Build and installation

The RPM was built with Rust 1.99.1 on a Debian 12 build container and installed
and exercised on Fedora 44. Its native binary was built against an older glibc
than the target. For a native Fedora builder, install Cargo, GCC, Python 3 and
`rpm-build`, then run `sh packaging/build-rpm.sh` from `linux/`.

The distribution ZIP contains the RPM, `install.sh`, `check-nobara.sh`, the MIT
license, the Hungarian guide and `SHA256SUMS`. Run `bash install.sh` from the
extracted folder in the signed-in Nobara 44 KDE Wayland session. It installs
the RPM and KDE portal backend through DNF and launches the application.
The installer needs internet access for runtime dependencies.

## 0.8.2 Hungarian keyboard correction

Windows Hungarian scan-to-VK mappings were queried on the laptop. The Linux
sender now uses these mappings when windows_keyboard_layout is hu, the
default in this adaptation. Explicit us settings survive reload and Apply.
Regression checks cover key-down/up pairs, Y/Z, punctuation, the ISO key,
modifier flags and the normal packet-send entry point. The physical receiver
still needs the user's typing test.
