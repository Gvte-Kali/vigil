#!/bin/sh
set -eu
script_directory=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
. "$script_directory/../lib/vigil-terminal.sh"

# Acquire sudo on the real terminal before the renderer captures output.
# Keep the existing privileged helper and its exact arguments.
if [ -z "${VIGIL_STARTUP_CHILD:-}" ] && [ -t 0 ] && [ -t 1 ] &&
   [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
    root="$script_directory/../.."
    python="$root/.venv/bin/python"
    [ -x "$python" ] || python=python3
    if [ "${VIGIL_LANG:-fr}" = en ]; then
        steps='["Preparation","Activate USB protection","Result"]'
    else
        steps='["Préparation","Activation de la protection USB","Bilan"]'
    fi
    printf '%s\n' "$(vigil_text 'Autorisez sudo pour activer la protection USB des nouveaux disques.' 'Authorise sudo to protect newly connected USB disks.')"
    if /usr/bin/sudo -v; then
        export VIGIL_STARTUP_CHILD=1
        exec "$python" "$root/vigil/usb_workflow.py" --steps "$steps" -- /bin/sh "$0" "$@"
    fi
    printf '%s\n' "$(vigil_text 'Protection inactive : autorisation refusée.' 'Protection inactive: authorisation denied.')"
    exit 1
fi

startup_step() {
    [ -n "${VIGIL_RENDER_SOCKET:-}" ] || return 0
    python3 "$script_directory/../../vigil/render_client.py" <<EOF || true
{"type":"workflow-step","index":$1,"state":"$2"}
EOF
}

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
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then vigil_logo; fi
    startup_panel 'VIGIL / PROTECTION USB · NEW DISK PROTECTION' \
        'FR — Autorisez sudo pour protéger en lecture seule les disques branchés pendant cette session et empêcher leur montage automatique par UDisks.' \
        'Au départ, les disques déjà connectés gardent leur état. À la fermeture de la dernière session, Vigil rétablit les modes qu’il a modifiés lorsque le support est toujours présent et disponible.' \
        '' \
        'EN — Authorise sudo to make disks connected during this session read-only and prevent UDisks from mounting them automatically.' \
        'Disks already connected keep their state. When the last session closes, Vigil restores the modes it changed on devices that are still connected and available.' \
        '' \
        '[WARN] Saisissez votre mot de passe sudo, ou Ctrl+C pour laisser la protection inactive. / Enter your sudo password, or press Ctrl+C to leave protection inactive.'
fi
startup_step 1 ok
startup_step 2 running
action=activate
[ "${2:-}" != "--reconcile-required" ] || action=activate-reconciled
if /usr/bin/sudo -- /usr/local/sbin/vigil-hotplug "$action" "$1"; then
    startup_step 2 ok
    startup_step 3 running
    startup_panel 'VIGIL / USB' '[OK] Protection activée. / Protection enabled.'
    startup_step 3 ok
else
    startup_step 2 failed
    startup_step 3 running
    startup_panel 'VIGIL / USB' '[FAIL] Protection inactive. / Protection is inactive.'
    startup_step 3 ok
    if [ "$action" = activate-reconciled ]; then
        printf '%s\n' "$(vigil_text "Si l’assistant installé est ancien, relancez scripts/post-install/install-hotplug.sh." \
            "If the installed helper is outdated, rerun scripts/post-install/install-hotplug.sh.")"
    fi
    if [ -t 0 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-}" != 1 ] && [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then
        printf '%s' 'Entrée pour fermer / Press Enter to close: '
        read -r ignored || true
    fi
    exit 1
fi
