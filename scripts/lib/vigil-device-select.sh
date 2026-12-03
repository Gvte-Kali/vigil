#!/bin/bash
set -uo pipefail
here=$(dirname -- "${BASH_SOURCE[0]}")
. "$here/vigil-terminal.sh"
. "$here/vigil-device-triage.sh"
. "$here/vigil-device-ops.sh"

exec 3>&1 1>&2
print_banner() { vigil_logo "$here/../../data/icons/vigil.svg"; }
log_action() { :; }
# Release any local renderer before returning the selected value on FD 3.
trap 'vigil_render_release; vigil_render_service_close' EXIT
if [ "$1" = --mounted ]; then
    shift
    DEVICE_NUM=$#
    print_banner
    while true; do
        rows=()
        index=0
        for target in "$@"; do
            index=$((index + 1))
            rows+=("[$index]" "$target")
        done
        vigil_operation_result "$(vigil_text 'VIGIL / PÉRIPHÉRIQUES MONTÉS' 'VIGIL / MOUNTED RESOURCES')" "${rows[@]}"
        select_usb_device "$(vigil_text "à démonter" "to unmount")" && break
        case $? in 2) continue ;; *) exit 1 ;; esac
    done
    printf '%s\n' "$SELECTED_INDEX" >&3
    exit 0
fi
USB_WHITELIST_FILE="$1/usb/whitelist.txt"
USB_BLACKLIST_FILE="$1/usb/blacklist.txt"
TRIAGE_DIR=$(mktemp -d -t vigil-device-select-XXXXXXXX) || exit 1
trap 'vigil_render_release; vigil_render_service_close; rm -rf -- "$TRIAGE_DIR"' EXIT
run_usb_triage "$2" || exit "$?"
while true; do
    detect_usb_devices || exit 1
    if vigil_triage_live; then
        vigil_triage_render 5/7 "$(vigil_text 'Sélection du support' 'Media selection')" vigil_single_selection_panel "$(vigil_text 'Supports disponibles' 'Available media')"
        vigil_render_release
        VIGIL_SELECTION_MENU_SHOWN=1 select_usb_device "$(vigil_text 'à sélectionner' 'to select')" && break
        selection_status=$?
    else
        display_usb_devices
        select_usb_device "$(vigil_text 'à sélectionner' 'to select')" && break
        selection_status=$?
    fi
    case "$selection_status" in 2) continue ;; *) exit 1 ;; esac
done
IFS='|' read -r kind name _ <<< "${USB_DEVICES[$SELECTED_INDEX]}"
printf '/dev/%s\n' "$name" >&3
