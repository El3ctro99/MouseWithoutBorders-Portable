#!/usr/bin/env bash
set -euo pipefail

source /etc/os-release
printf 'Rendszer: %s\nMunkamenet: %s / %s\n' "$PRETTY_NAME" "${XDG_CURRENT_DESKTOP:-ismeretlen}" "${XDG_SESSION_TYPE:-ismeretlen}"
rpm -q powertoys-mouse-without-borders xdg-desktop-portal xdg-desktop-portal-kde
for interface in RemoteDesktop InputCapture; do
    printf '\n%s portál: ' "$interface"
    if ! gdbus call --session --dest org.freedesktop.portal.Desktop \
        --object-path /org/freedesktop/portal/desktop \
        --method org.freedesktop.DBus.Properties.Get \
        "org.freedesktop.portal.$interface" version; then
        printf 'A szükséges KDE-portál nem érhető el ebben a munkamenetben.\n'
    fi
done
