#!/bin/sh
set -eu
script_directory=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
. "$script_directory/../lib/vigil-terminal.sh"

startup_panel() {
    title=$1
    shift
    root="$script_directory/../.."
    python="$root/.venv/bin/python"
    [ -x "$python" ] || python=python3
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] &&
       [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
        if "$python" -c 'import sys; sys.path.insert(0, sys.argv[1]); from vigil.terminal_panels import session_panel; session_panel(sys.argv[2], sys.argv[3:])' "$root" "$title" "$@"; then
            return 0
        fi
    fi
    printf '%s\n' "$title" "$@"
}

if [ "${VIGIL_EMBEDDED_TERMINAL:-}" = 1 ]; then
    vigil_style '1;96' "$(vigil_text 'Protection USB' 'USB protection')"
    printf '%s\n' "$(vigil_text \
        'Autorisez sudo pour protéger les nouveaux disques en RO et bloquer leur automontage. La dernière fermeture restaure leur état.' \
        'Authorise sudo to protect new disks read-only and block automount. Closing the last session restores their state.')"
else
    vigil_logo
    startup_panel 'VIGIL / PROTECTION USB · NEW DISK PROTECTION' \
        'FR — Autorisez sudo pour protéger en lecture seule les disques branchés pendant cette session et empêcher leur montage automatique par UDisks.' \
        'Au départ, les disques déjà connectés gardent leur état. À la fermeture de la dernière session, Vigil rétablit les modes qu’il a modifiés lorsque le support est toujours présent et disponible.' \
        '' \
        'EN — Authorise sudo to make disks connected during this session read-only and prevent UDisks from mounting them automatically.' \
        'Disks already connected keep their state. When the last session closes, Vigil restores the modes it changed on devices that are still connected and available.' \
        '' \
        '[WARN] Saisissez votre mot de passe sudo, ou Ctrl+C pour laisser la protection inactive. / Enter your sudo password, or press Ctrl+C to leave protection inactive.'
fi
action=activate
[ "${2:-}" != "--reconcile-required" ] || action=activate-reconciled
if /usr/bin/sudo -- /usr/local/sbin/vigil-hotplug "$action" "$1"; then
    startup_panel 'VIGIL / USB' '[OK] Protection activée. / Protection enabled.'
else
    startup_panel 'VIGIL / USB' '[FAIL] Protection inactive. / Protection is inactive.'
    if [ "$action" = activate-reconciled ]; then
        printf '%s\n' "$(vigil_text "Si l’assistant installé est ancien, relancez scripts/post-install/install-hotplug.sh." \
            "If the installed helper is outdated, rerun scripts/post-install/install-hotplug.sh.")"
    fi
    if [ -t 0 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-}" != 1 ]; then
        printf '%s' 'Entrée pour fermer / Press Enter to close: '
        read -r ignored || true
    fi
    exit 1
fi
