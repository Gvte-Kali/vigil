# USB triage presentation only. No device discovery or authorization here.
# Repaint only a bounded, owned terminal region. Never erase security events.
vigil_triage_live() {
    [ -t 0 ] && [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] &&
        [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] &&
        [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ]
}
vigil_triage_release() {
    TRIAGE_UI_LINES=0
}
vigil_triage_erase() {
    local dimensions
    if vigil_triage_live && [ "${TRIAGE_UI_LINES:-0}" -gt 0 ]; then
        dimensions=$(stty size <&0 2>/dev/null) || dimensions=''
        if [ "$dimensions" = "${TRIAGE_UI_SIZE:-}" ]; then
            printf '\033[%dA\r\033[J' "$TRIAGE_UI_LINES"
        fi
    fi
    vigil_triage_release
}
vigil_triage_header() {
    local step=$1 title=$2
    vigil_menu_heading "VIGIL · $(vigil_text 'TRIAGE USB' 'USB TRIAGE') · $step"
    if [ -n "${VIGIL_WORKFLOW_PHASE:-}" ]; then
        vigil_menu_field "$(vigil_text 'Analyse globale' 'Overall workflow')" "$VIGIL_WORKFLOW_PHASE"
    fi
    vigil_menu_emphasis "$title"
    vigil_menu_end
}
vigil_triage_render() {
    local step=$1 title=$2
    shift 2
    local frame dimensions rows cols lines previous=${TRIAGE_UI_LINES:-0}
    if ! vigil_triage_live; then
        vigil_triage_header "$step" "$title"
        "$@" | sed '/^\x1eVIGIL_TRIAGE_/d'
        return
    fi
    # stdout inside command substitution is a pipe, not the terminal.
    dimensions=$(stty size <&0 2>/dev/null) || dimensions=''
    read -r rows cols <<< "$dimensions"
    if [[ ! "$rows" =~ ^[0-9]+$ || ! "$cols" =~ ^[0-9]+$ ]] ||
       (( rows < 18 || cols < 32 )); then
        vigil_triage_release
        vigil_triage_header "$step" "$title"
        "$@" | sed '/^\x1eVIGIL_TRIAGE_/d'
        return
    fi
    local root python
    root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
    python="$root/.venv/bin/python"
    [ -x "$python" ] || python=python3
    # Render one Rich panel with the same component as the antivirus dashboard.
    # The shell still owns input, device policy and all security decisions.
    frame=$(export _VIGIL_RENDER_COLOR=1 COLUMNS="$cols"
        "$@" | "$python" "$root/vigil/triage_view.py" "$step" "$title" "$cols") || {
        vigil_triage_release
        vigil_triage_header "$step" "$title"
        "$@" | sed '/^\x1eVIGIL_TRIAGE_/d'
        return
    }
    lines=$(printf '%s\n' "$frame" | wc -l)
    if [ "${TRIAGE_UI_SIZE:-}" != "$dimensions" ]; then
        previous=0
    fi
    if (( previous > 0 && previous < rows )); then
        printf '\033[%dA\r\033[J' "$previous"
    fi
    printf '%s\n' "$frame"
    TRIAGE_UI_LINES=$lines
    TRIAGE_UI_SIZE=$dimensions
    if (( lines + 3 >= rows )); then vigil_triage_release; fi
}
# Only call following a short, validated input (one echoed line).
vigil_triage_prompt_consumed() {
    if [ "${TRIAGE_UI_LINES:-0}" -gt 0 ]; then
        TRIAGE_UI_LINES=$((TRIAGE_UI_LINES + 1))
    fi
}
# A single owner consumes child diagnostics and refreshes the current frame.
# Callers must acquire interactive privileges before entering this noninteractive region.
# The caller drains and waits for its producer before proceeding to the next device.
vigil_triage_mount_stream() {
    local logfile=$1 line
    shift
    while IFS= read -r line || [ -n "$line" ]; do
        printf '%s\n' "$line" >> "$logfile"
        # Keep the latest activity on screen; the complete log remains available.
        mount_events+=("$line")
        if [ "${#mount_events[@]}" -gt 6 ]; then
            mount_events=("${mount_events[@]:1}")
        fi
        vigil_triage_render 6/7 "$(vigil_text 'Montage en lecture seule' 'Read-only mounting')" mount_stage_panel
    done
}
vigil_triage_wait_panel() {
    local elapsed=$1 total=$2 fill='' i
    for ((i=0; i<elapsed; i++)); do fill+="━"; done
    for ((i=elapsed; i<total; i++)); do fill+="─"; done
    vigil_menu_heading "$(vigil_text 'Détection par le noyau' 'Kernel detection')"
    vigil_menu_field "$(vigil_text 'Attente' 'Waiting')" "$fill · $elapsed / $total s"
    vigil_menu_end
}
vigil_triage_baseline_panel() {
    local role=$1 allow_internal=$2
    vigil_menu_heading "$(vigil_text 'Préparation de l’environnement' 'Environment preparation')${role:+ · $role}"
    vigil_menu_emphasis "$(vigil_text 'Débranchez les supports à examiner, puis appuyez sur Entrée.' 'Disconnect the media to examine, then press Enter.')"
    if [ "$allow_internal" = internal ]; then
        vigil_menu_field "$(vigil_text Alternative Alternative)" "$(vigil_text 'I : disque interne en lecture seule' 'I: read-only internal disk')"
    fi
    vigil_menu_end
}
vigil_triage_connect_panel() {
    vigil_menu_heading "$(vigil_text 'Branchement des supports' 'Connect media')"
    vigil_menu_field "$(vigil_text 'Périphériques au relevé initial' 'Devices at baseline')" "$1"
    vigil_menu_emphasis "$(vigil_text 'Branchez les supports, puis appuyez sur Entrée.' 'Connect the media, then press Enter.')"
    vigil_menu_end
}
vigil_triage_security_panel() {
    vigil_menu_heading "$(vigil_text 'Contrôles de sécurité USB' 'USB security checks')"
    vigil_menu_field "$(vigil_text 'Périphériques détectés' 'Detected devices')" "$1"
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "$2"
    vigil_menu_field "$(vigil_text 'Contrôles en cours' 'Checks running')" "$(vigil_text 'Interfaces HID · listes USB' 'HID interfaces · USB lists')"
    vigil_menu_end
}

# Selection and result use the same presentation component as detection.
vigil_triage_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_INFO\n'
    vigil_menu_field "$(vigil_text 'Détectés après branchement' 'Detected after connection')" "${TRIAGE_AFTER_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "${TRIAGE_NEW_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Alertes HID' 'HID alerts')" "${HID_ALERT_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Échecs du blocage' 'Blocking failures')" "${TRIAGE_UNBLOCKABLE:-—}"
    vigil_menu_field "$(vigil_text 'Entrées admissibles' 'Eligible entries')" "${DEVICE_NUM:-—}"
    if [ -n "${TRIAGE_COMPATIBILITY:-}" ]; then vigil_menu_emphasis "$TRIAGE_COMPATIBILITY"; fi
    if [ -n "${TRIAGE_DEVICE_DETAILS:-}" ]; then
        while IFS= read -r entry; do
            [ -z "$entry" ] || vigil_menu_field "$(vigil_text USB USB)" "$entry"
        done <<< "$TRIAGE_DEVICE_DETAILS"
    fi
    if [ -n "${VIGIL_MOUNT_TRIAGE_JSON_OUT:-}" ]; then
        vigil_menu_field "$(vigil_text Rapport Report)" "$(vigil_text Consolidé Consolidated)"
    fi
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[1,2] Sélection multiple · [all] Tout sélectionner · [Q] Annuler' '[1,2] Multiple selection · [all] Select all · [Q] Cancel')"
}
