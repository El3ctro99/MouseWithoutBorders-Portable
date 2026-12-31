#!/usr/bin/env bash
set -euo pipefail

package_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
rpm_name=powertoys-mouse-without-borders-0.8.2-0.3.nobara44.x86_64.rpm

if [[ $(id -u) -eq 0 ]]; then
    echo 'A bejelentkezett asztali felhasználóként indítsd: bash install.sh' >&2
    exit 1
fi
source /etc/os-release
if [[ ${ID:-} != nobara || ${VERSION_ID:-} != 44 || $(uname -m) != x86_64 ]]; then
    echo 'Ez a tesztcsomag Nobara 44 x86_64 rendszerhez készült.' >&2
    exit 1
fi
if [[ ${XDG_CURRENT_DESKTOP:-} != *KDE* || ${XDG_SESSION_TYPE:-} != wayland ]]; then
    echo 'A telepítőt a KDE Wayland asztali munkamenetében indítsd.' >&2
    exit 1
fi
cd -- "$package_dir"
sha256sum --check SHA256SUMS
sudo dnf install -y --setopt=install_weak_deps=False "./$rpm_name" xdg-desktop-portal-kde
systemctl --user daemon-reload
systemctl --user try-restart app-io.github.NaveDanan.MouseWithoutBorders.service
echo
echo 'Telepítve. Ugyanazt a biztonsági kulcsot add meg, amelyet a Windows laptop használ.'
echo 'A titkosítási profil legyen random-100k. A KDE engedélykéréseit fogadd el.'
echo 'A gépkártyákat mindkét oldalon azonos sorrendbe rendezd.'
exec powertoys-mouse-without-borders
