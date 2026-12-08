# USB triage presentation only. No device discovery or authorization here.
# Repaint only a bounded, owned terminal region. Never erase security events.
. "$(dirname -- "${BASH_SOURCE[0]}")/vigil-render-session.sh"
vigil_triage_live() { vigil_render_open; }
vigil_triage_release() {
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then vigil_render_release; fi
}
vigil_triage_erase() { vigil_render_erase; }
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
    local frame dimensions rows cols body
    if ! vigil_triage_live; then
        vigil_triage_header "$step" "$title"
        "$@" | sed '/^\x1eVIGIL_TRIAGE_/d'
        return
    fi
    # stdout inside command substitution is a pipe, not the terminal.
    dimensions=$(vigil_render_dimensions) || dimensions=''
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
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        body=$(export _VIGIL_RENDER_COLOR=1 COLUMNS="$cols"; "$@")
        if vigil_render_service_triage "$step" "$title" "$body"; then return 0; fi
        vigil_triage_header "$step" "$title"
        "$@" | sed '/^\x1eVIGIL_TRIAGE_/d'
        return
    fi
    # Use one persistent Live during uninterrupted activities; preserve normal
    # echoed prompts at interactive stages and release before external notices.
    case "$step" in
        3/7|6/7|7/7)
            body=$(export _VIGIL_RENDER_COLOR=1 COLUMNS="$cols"; "$@")
            if vigil_render_service_triage "$step" "$title" "$body"; then return 0; fi
            ;;
        *) vigil_render_service_boundary erase ;;
    esac
    # Render one Rich panel with the same component as the antivirus dashboard.
    # The shell still owns input, device policy and all security decisions.
    frame=$(export _VIGIL_RENDER_COLOR=1 COLUMNS="$cols"
        "$@" | "$python" "$root/vigil/triage_view.py" "$step" "$title" "$cols") || {
        vigil_triage_release
        vigil_triage_header "$step" "$title"
        "$@" | sed '/^\x1eVIGIL_TRIAGE_/d'
        return
    }
    vigil_render_frame "$frame" "$dimensions" "$rows"
}
vigil_triage_prompt_consumed() { vigil_render_prompt_consumed; }
# A single owner consumes child diagnostics and refreshes the current frame.
# Callers must acquire interactive privileges before entering this noninteractive region.
# The caller drains and waits for its producer before proceeding to the next device.
vigil_triage_mount_stream() {
    local logfile=$1 line
    shift
    while IFS= read -r line || [ -n "$line" ]; do
        printf '%s\n' "$line" >> "$logfile"
        # Keep the latest activity on screen; the complete log remains available.
        case "$line" in
            "SHA-256 Calcul"*|"SHA-256 Hashing"*)
                # Replace the previous progress snapshot instead of accumulating it.
                local -a retained=()
                local event
                for event in "${mount_events[@]}"; do
                    case "$event" in "SHA-256 Calcul"*|"SHA-256 Hashing"*) ;; *) retained+=("$event");; esac
                done
                mount_events=("${retained[@]}")
                ;;
        esac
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
    if [ -n "${TRIAGE_INPUT_TEXT:-}" ]; then printf "%s\n" "$TRIAGE_INPUT_TEXT"; fi
}

# Echo selection within the renderer itself, never through an active Live cursor.
# This adapter is presentation-only; the existing selector validates the answer.
vigil_triage_read_selection() {
    local target=$1 key typed=""
    local TRIAGE_INPUT_TEXT=""
    while true; do
        TRIAGE_INPUT_TEXT="$(vigil_text 'Votre choix ›' 'Your choice ›') $typed"
        if ! vigil_triage_render 5/7 "$(vigil_text 'Sélection du support' 'Media selection')" vigil_triage_selection_panel "$(vigil_text 'Stockage compatible' 'Compatible storage')"; then
            return 1
        fi
        IFS= read -rsn1 key || return 1
        case "$key" in
            '') printf -v "$target" '%s' "$typed"; return 0 ;;
            $'\177'|$'\b') typed=${typed%?} ;;
            [0-9,aAlLqQ]) [ "${#typed}" -ge 1024 ] || typed+="$key" ;;
            *) ;;
        esac
    done
}

# Single-choice and confirmation use the same rendered input pattern as
# investigation. The caller still owns validation and authorization.
vigil_triage_read_single() {
    local target=$1 key typed=""
    local TRIAGE_INPUT_TEXT=""
    while true; do
        TRIAGE_INPUT_TEXT="$(vigil_text 'Votre choix ›' 'Your choice ›') $typed"
        vigil_triage_render 5/7 "$(vigil_text 'Sélection du stockage' 'Storage selection')" vigil_single_selection_panel "$(vigil_text 'Supports disponibles' 'Available media')" || return 1
        IFS= read -rsn1 key || return 1
        case "$key" in
            '') printf -v "$target" '%s' "$typed"; return 0 ;;
            
vigil_single_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[R] Actualiser · [Q] Annuler' '[R] Refresh · [Q] Cancel')"
    if [ -n "${TRIAGE_INPUT_TEXT:-}" ]; then printf '%s\n' "$TRIAGE_INPUT_TEXT"; fi
}
\177'|
vigil_single_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[R] Actualiser · [Q] Annuler' '[R] Refresh · [Q] Cancel')"
}
\b') typed=${typed%?} ;;
            [0-9rRqQ]) [ "${#typed}" -ge 8 ] || typed+="$key" ;;
            *) ;;
        esac
    done
}

vigil_triage_read_rw_confirmation() {
    local target=$1 key typed=""
    local TRIAGE_INPUT_TEXT=""
    while true; do
        TRIAGE_INPUT_TEXT="$(vigil_text 'Votre choix ›' 'Your choice ›') $typed"
        vigil_triage_render storage-confirmation "$(vigil_text 'Montage en lecture-écriture' 'Read-write mount')" storage_confirmation_panel || return 1
        IFS= read -rsn1 key || return 1
        case "$key" in
            '') printf -v "$target" '%s' "$typed"; return 0 ;;
            
vigil_single_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[R] Actualiser · [Q] Annuler' '[R] Refresh · [Q] Cancel')"
}
\177'|
vigil_single_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[R] Actualiser · [Q] Annuler' '[R] Refresh · [Q] Cancel')"
}
\b') typed=${typed%?} ;;
            *) [ "${#typed}" -ge 64 ] || typed+="$key" ;;
        esac
    done
}

# Single-choice inventory, with the existing validation and plain fallback.
vigil_single_selection_panel() {
    TRIAGE_COMPACT_SELECTION=1 display_usb_devices_body "$1"
    printf '\036VIGIL_TRIAGE_ACTIONS\n'
    printf '%s\n' "$(vigil_text '[R] Actualiser · [Q] Annuler' '[R] Refresh · [Q] Cancel')"
}
