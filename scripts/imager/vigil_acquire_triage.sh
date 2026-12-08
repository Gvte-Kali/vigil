#!/bin/bash
# Use the mount triage with the acquisition's role and eligible inventory.
set -uo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
. "$base/lib/vigil-terminal.sh"
. "$base/lib/vigil-device-triage.sh"

print_banner() {
    vigil_logo "$base/../data/icons/vigil.svg"
}

# Acquisition can be performed without a case or a custody log.
log_action() { :; }

# Preserve the role on every triage screen, including security and kernel wait.
# The shared implementation remains unchanged for all other callers.
eval "$(declare -f vigil_triage_render | sed '1s/vigil_triage_render/acquisition_base_render/')"
vigil_triage_render() {
    local step=$1 title=$2
    shift 2
    if [ -n "${ACQUISITION_ROLE_TITLE:-}" ]; then
        title="$ACQUISITION_ROLE_TITLE · $title"
    fi
    acquisition_base_render "$step" "$title" "$@"
}

# All terminal I/O stays attached to the operator's terminal. FD 3 carries
# only the triage result back to the Python caller.
exec 3>&1 1>&2
action="$1"
TRIAGE_DIR="$2"
shift 2
# Each bridge invocation owns its renderer. Finish it before returning to Python.
if [ "${VIGIL_RAW_WORKFLOW:-0}" != 1 ]; then
    trap 'vigil_render_release; vigil_render_service_close' EXIT
fi

acquisition_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[R] Actualiser · [Q] Annuler' '[R] Refresh · [Q] Cancel')"
}

acquisition_menu() {
    local title=$1
    shift
    if [ "${VIGIL_RAW_WORKFLOW:-0}" = 1 ]; then
        vigil_triage_render "${ACQUISITION_MENU_STEP:-5/7}" "$title" "$@"
        return
    fi
    if vigil_triage_live; then
        local dimensions rows cols root python frame
        dimensions=$(vigil_render_dimensions) || dimensions=''
        read -r rows cols <<< "$dimensions"
        if [[ "$cols" =~ ^[0-9]+$ ]] && (( cols >= 32 )); then
            root="$base/.."
            python="$root/.venv/bin/python"
            [ -x "$python" ] || python=python3
            # The common static panel has no live cursor during input.
            if frame=$(export _VIGIL_RENDER_COLOR=1 COLUMNS="$cols"
                "$@" | "$python" "$root/vigil/triage_view.py" "${ACQUISITION_MENU_STEP:-5/7}" "$title" "$cols"); then
                vigil_render_release
                printf '%s\n' "$frame"
                return 0
            fi
        fi
    fi
    return 1
}

destination_panel() {
    vigil_menu_heading "$(vigil_text 'Destination de l’image' 'Image destination')"
    vigil_menu_item 1 "$(vigil_text 'Dossier local' 'Local folder')"
    vigil_menu_item 2 "$(vigil_text 'Partition USB externe' 'External USB partition')"
    vigil_menu_item Q "$(vigil_text Annuler Cancel)"
    vigil_menu_end
}

case "$action" in
    triage)
        USB_BLACKLIST_FILE="$1/usb/blacklist.txt"
        USB_WHITELIST_FILE="$1/usb/whitelist.txt"
        case "$2" in
            "DISQUE SOURCE"*|"SOURCE DISK"*) ACQUISITION_ROLE_TITLE="$2" ;;
            "DISQUE CIBLE"*|"TARGET DISK"*) ACQUISITION_ROLE_TITLE="$2" ;;
        esac
        run_usb_triage "$2" "${3:-}" || exit "$?"
        if [ "$HID_ALERT_COUNT" -gt 0 ]; then
            printf '%s\n' "${HID_LISTING[@]}" > "$TRIAGE_DIR/alerts"
        fi
        while IFS='|' read -r busdev port _; do
            [[ "$busdev" =~ ^[0-9]+:[0-9]+$ ]] && [[ "$port" =~ ^[0-9]+-[0-9]+([.][0-9]+)*$ ]] || continue
            triage_port_blocked "$port" && continue
            printf '%s|%s\n' "$port" "$busdev" >&3
        done < "$TRIAGE_DIR/usb_new.txt"
        ;;
    select)
        title="$1"
        prompt="$2"
        shift 2
        declare -a USB_DEVICES=() HID_LISTING=()
        declare -A PARENT_SIZE=() PARENT_MODEL=() DEVICE_ACCESS=()
        if [ -f "$TRIAGE_DIR/alerts" ]; then
            mapfile -t HID_LISTING < "$TRIAGE_DIR/alerts"
        fi
        HID_ALERT_COUNT=${#HID_LISTING[@]}
        for record in "$@"; do
            IFS='|' read -r kind name size model fs label parttype parent mode parent_size parent_model <<< "$record"
            DEVICE_ACCESS["$name"]="$mode"
            parent=${parent:-$name}
            PARENT_SIZE["$parent"]="$parent_size"
            PARENT_MODEL["$parent"]="$parent_model"
            USB_DEVICES+=("${record%|*|*|*}")
        done
        DEVICE_NUM=${#USB_DEVICES[@]}
        if [ "$DEVICE_NUM" -eq 0 ]; then
            vigil_style 93 "$(vigil_text 'Aucun périphérique admissible.' 'No eligible device.')"
        fi
        if [ "${VIGIL_RAW_WORKFLOW:-0}" = 1 ]; then
            case "$title" in
                "DISQUE SOURCE"*|"SOURCE DISK"*|"DISQUE CIBLE"*|"TARGET DISK"*) ACQUISITION_ROLE_TITLE="$title" ;;
            esac
            VIGIL_SELECTION_MENU_SHOWN=1 VIGIL_SELECTION_SILENT=1 select_usb_device "$prompt" || exit "$?"
        elif acquisition_menu "$title" acquisition_selection_panel "$title"; then
            # Reuse the same input validation, but avoid the redundant legacy menu.
            VIGIL_SELECTION_MENU_SHOWN=1 select_usb_device "$prompt" || exit "$?"
        else
            display_usb_devices "$title"
            select_usb_device "$prompt" || exit "$?"
        fi
        printf '%s\n' "$SELECTED_INDEX" >&3
        ;;
    confirm)
        ACQUISITION_MENU_STEP=confirmation acquisition_menu "$1" vigil_confirmation_panel "$@" ||
            vigil_confirmation_panel "$1" "$2" "$3" "$4" "$5"
        ;;
    destinations)
        ACQUISITION_MENU_STEP=destination acquisition_menu "$(vigil_text 'Destination de l’image' 'Image destination')" destination_panel || destination_panel
        ;;
    *) exit 4 ;;
esac
