. "$(dirname -- "${BASH_SOURCE[0]}")/vigil-device-triage-ui.sh"

# --- Couleurs ---
RED='\e[91m'
GREEN='\e[92m'
YELLOW='\e[93m'
BLUE='\e[96m'
GREY='\e[90m'
BOLD='\e[1m'
NC='\e[0m'

# --- 0.5. Triage USB anti-Rubber Ducky (baseline -> branchement -> HID) ---
# Procedure en deux temps :
#   1. BASELINE : l'utilisateur DEBRANCHE les peripheriques USB, valide
#      avec Entree ; Vigil memorise l'etat USB du systeme ;
#   2. BRANCHEMENT : l'utilisateur BRANCHE les peripheriques a analyser,
#      valide avec Entree ; apres un delai de detection, Vigil compare.
# Tout peripherique APPARU entre les deux avec une interface HID clavier
# (bInterfaceClass=03, sous-classe 01) est signale, BLOQUE (deliaison du
# driver usbhid : les frappes ne sont plus transmises au systeme) et
# reference dans un rapport PDF dedie. Il apparaît dans la liste des
# périphériques comme NON MONTABLE.

usb_display_field() {
    LC_ALL=C tr -d '[:cntrl:]' | tr '|\\' '  '
}

usb_snapshot() {
    # Format : busnum:devnum|port|vid|pid|manufacturer|product|serial
    # "port" = chemin sysfs (ex. 1-2, 2-1.3) : STABLE au rebranchement sur
    # le meme port physique — utilise pour ne jamais bloquer un peripherique
    # de travail (clavier, souris) deja present a la baseline.
    local dir busnum devnum vid pid mfr prod ser safe_serial
    for dir in /sys/bus/usb/devices/*; do
        [ -d "$dir" ] || continue
        case "${dir##*/}" in *:*) continue ;; esac
        busnum=$(cat "$dir/busnum" 2>/dev/null)
        devnum=$(cat "$dir/devnum" 2>/dev/null)
        [ -z "$busnum" ] && continue
        vid=$(cat "$dir/idVendor" 2>/dev/null || echo "?")
        pid=$(cat "$dir/idProduct" 2>/dev/null || echo "?")
        mfr=$(cat "$dir/manufacturer" 2>/dev/null | usb_display_field || true)
        prod=$(cat "$dir/product" 2>/dev/null | usb_display_field || true)
        ser=$(cat "$dir/serial" 2>/dev/null || true)
        safe_serial=$(printf '%s' "$ser" | usb_display_field)
        [ "$ser" = "$safe_serial" ] || ser=""
        echo "${busnum}:${devnum}|${dir##*/}|${vid}|${pid}|${mfr}|${prod}|${ser}"
    done
}

# Interfaces HID clavier du peripherique : chemins d'interface
# bInterfaceClass=03 (HID) bInterfaceSubClass=01 (clavier).
usb_new_devices() {
    # Port and connection address identify an instance; serials are untrusted metadata.
    awk -F'|' 'FILENAME==ARGV[1] { seen[$1 FS $2 FS $3 FS $4]; next }
               !($1 FS $2 FS $3 FS $4 in seen) && $1 != ""' "$1" "$2"
}

usb_hid_keyboard_ifaces() {
    # Les interfaces sont des sous-dossiers du peripherique, nommes
    # "<bus-port>:<config>.<interface>" (ex. 1-2:1.0 pour la 1re interface).
    local devdir="$1" iface cls sub
    for iface in "$devdir"/*/; do
        [ -d "$iface" ] || continue
        case "${iface%/}" in
            *:*) ;;
            *) continue ;;
        esac
        cls=$(cat "$iface/bInterfaceClass" 2>/dev/null)
        sub=$(cat "$iface/bInterfaceSubClass" 2>/dev/null)
        if [ "${cls:-}" = "03" ] && [ "${sub:-}" = "01" ]; then
            printf '%s\n' "$iface"
        fi
    done
}

triage_tee() {
    if [ "$EUID" -eq 0 ]; then
        /usr/bin/tee "$@"
    else
        /usr/bin/sudo /usr/bin/tee "$@"
    fi
}

run_usb_triage() {
    local role="${1:-}" allow_internal="${2:-}"
    local base_file after_file new_file hid_file
    local busdev port vid pid mfr prod ser devdir
    local baseline_count after_count new_count blocked unblockable protected HID_ANSWER
    base_file="$TRIAGE_DIR/usb_baseline.txt"
    after_file="$TRIAGE_DIR/usb_after.txt"
    new_file="$TRIAGE_DIR/usb_new.txt"
    hid_file="$TRIAGE_DIR/usb_hid.txt"
    prot_file="$TRIAGE_DIR/usb_protected.txt"

    vigil_triage_release
    vigil_triage_render 1/7 "$(vigil_text 'Relevé initial' 'Initial inventory')" vigil_triage_baseline_panel "$role" "$allow_internal"
    while true; do
        if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then read -rs HID_ANSWER || return 1; else read -r HID_ANSWER || return 1; fi
        case "$HID_ANSWER" in
            "") vigil_triage_prompt_consumed; break ;;
            [qQ]) return 1 ;;
            [iI]) [ "$allow_internal" != internal ] || return 3 ;;
        esac
        vigil_triage_release
        vigil_style '1;91' "$(vigil_text "Choix invalide." "Invalid choice.")"
    done
    usb_snapshot > "$base_file"
    baseline_count=$(grep -cve '^[[:space:]]*$' "$base_file" 2>/dev/null)
    baseline_count=${baseline_count:-0}
    log_action "usb_triage" "" "$base_file" "success" "Baseline USB : $baseline_count périphérique(s)"
    vigil_workflow_step 1 ok
    vigil_workflow_step 2 running
    vigil_triage_render 2/7 "$(vigil_text 'Attente du périphérique' 'Waiting for media')" vigil_triage_connect_panel "$baseline_count"
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then read -rs HID_ANSWER || return 1; else read -r HID_ANSWER || return 1; fi
    [[ "$HID_ANSWER" != [qQ] ]] || return 1
    if [ -z "$HID_ANSWER" ]; then vigil_triage_prompt_consumed; else vigil_triage_release; fi
    # Attente de la détection noyau : 10 s avec barre de progression.
    # Le tampon clavier est purgé pendant l'attente : des Entrées tapées
    # pendant le décompte ne doivent PAS être réutilisées plus tard comme
    # réponse à un prompt (bug des doubles Entrée).
    if ! vigil_triage_live; then vigil_style 96 "$(vigil_text 'Détection par le noyau (10 s)…' 'Waiting for kernel detection (10 s)…')"; fi
    local _total=10 _elapsed=0 _fill="" _k _stage=usb
    case "$role" in
        [Ss]ource) _stage=usb-source ;;
        [Dd]estination) _stage=usb-destination ;;
    esac
    while [ "$_elapsed" -lt "$_total" ]; do
        _fill=""
        for (( _k=0; _k<_elapsed; _k++ )); do _fill="${_fill}#"; done
        if [ "${VIGIL_EMBEDDED_TERMINAL:-}" = 1 ]; then
            vigil_progress_frame "$_stage" "$((_elapsed * 100 / _total))" "$_elapsed / $_total s"
        elif vigil_triage_live; then
            vigil_triage_render 3/7 "$(vigil_text 'Détection USB' 'USB detection')" vigil_triage_wait_panel "$_elapsed" "$_total"
        else
            # Redirected output gets only a final result, not eleven frames.
            :
        fi
        # Purge du tampon clavier (Entrées anticipées)
        if [ -t 0 ]; then
            while IFS= read -r -t 0.05 < /dev/tty 2>/dev/null; do :; done
        fi
        sleep 1
        _elapsed=$((_elapsed + 1))
    done
    if [ "${VIGIL_EMBEDDED_TERMINAL:-}" = 1 ]; then
        vigil_progress_frame "$_stage" 100 "$_total / $_total s" true
    elif vigil_triage_live; then
        vigil_triage_render 3/7 "$(vigil_text 'Détection USB' 'USB detection')" vigil_triage_wait_panel "$_total" "$_total"
    else
        printf "\r  [%-10s] %d s\n" "##########" "$_total"
    fi
    usb_snapshot > "$after_file"
    after_count=$(grep -cve '^[[:space:]]*$' "$after_file" 2>/dev/null)
    after_count=${after_count:-0}

    : > "$new_file"
    usb_new_devices "$base_file" "$after_file" > "$new_file"
    new_count=$(grep -cve '^[[:space:]]*$' "$new_file" 2>/dev/null)
    new_count=${new_count:-0}
    vigil_workflow_step 2 ok
    vigil_workflow_step 3 running
    vigil_triage_render 4/7 "$(vigil_text 'Contrôles de sécurité' 'Security checks')" vigil_triage_security_panel "$after_count" "$new_count"
    # Security notices must remain visible; release only when a notice is emitted.
    # The ordinary no-alert path retains the stage-4 frame until selection.
    HID_NEW_COUNT=$new_count
    HID_ALERT_COUNT=0
    HID_PROTECTED_COUNT=0
    HID_BLOCKED_PORTS=()
    HID_LISTING=()
    : > "$hid_file"

    # Detection HID clavier des nouveaux peripheriques NON whitelistes
    # + blocage des frappes. Les peripheriques whitelistes (baseline) ne
    # passent jamais ici. BLOCAGE PAR DÉFAUT : tout clavier HID apparu au
    # branchement est bloqué sans confirmation — les Entrées en tampon ne
    # peuvent plus déclencher un mauvais choix. Le clavier/souris de
    # travail restés branchés à la baseline sont whitelistés ; un clavier
    # débranché/rebranché doit être ajouté à la whitelist via la GUI USB
    # (bouton Configuration) APRÈS l'avoir identifié comme clavier de
    # travail lors d'un précédent montage.
    blocked=0
    unblockable=0
    protected=0
    BL_COUNT=0
    : > "$prot_file"
    while IFS='|' read -r busdev port vid pid mfr prod ser; do
        [ -z "$busdev" ] && continue
        devdir="/sys/bus/usb/devices/$port"
        [ -d "$devdir" ] || continue
        [ "$(cat "$devdir/busnum" 2>/dev/null):$(cat "$devdir/devnum" 2>/dev/null)" = "$busdev" ] || continue
        local iface ifname
        if usb_is_listed "$devdir" "$USB_BLACKLIST_FILE"; then
            # Blacklist : blocage total, quel que soit le type du périphérique.
            # Un périphérique HID blacklisté est déjà couvert par le blocage HID
            # par défaut plus bas ; ici on traite le cas général : déliaison des
            # éventuelles interfaces clavier puis authorized=0 (non montable,
            # invisible de lsblk). Le port est mémorisé pour l'exclusion du
            # comptage de stockage et le rapport PDF.
            while IFS= read -r iface; do
                [ -z "$iface" ] && continue
                ifname="${iface%/}"
                ifname="${ifname##*/}"
                echo "$ifname" | triage_tee "/sys/bus/usb/drivers/usbhid/unbind" >/dev/null 2>&1 || true
            done < <(usb_hid_keyboard_ifaces "$devdir")
            if echo 0 | triage_tee "$devdir/authorized" >/dev/null 2>&1; then
                vigil_triage_release
                vigil_menu_badge '1;93' '!' "$(vigil_text 'Périphérique bloqué · liste d’exclusion' 'Denylisted device blocked') · ${mfr:-?} ${prod:-?} · $vid:$pid"
            else
                unblockable=$((unblockable + 1))
                vigil_triage_release
                vigil_menu_badge '1;91' '!' "$(vigil_text 'Échec du blocage · débranchez le périphérique' 'Blocking failed · disconnect the device') · ${mfr:-?} ${prod:-?} · $vid:$pid"
            fi
            log_action "usb_triage_hid" "" "$devdir" "alert" "Périphérique blacklisté : ${mfr:-?} ${prod:-?} ($vid:$pid) — blocage appliqué"
            HID_BLOCKED_PORTS+=("$port")
            echo "${busdev}|${vid}|${pid}|${mfr}|${prod}|${ser}" >> "$hid_file"
            BL_COUNT=$((BL_COUNT + 1))
            continue
        fi
        if [ -n "$(usb_hid_keyboard_ifaces "$devdir")" ]; then
            if usb_is_listed "$devdir" "$USB_WHITELIST_FILE"; then
                protected=$((protected + 1))
                echo "$busdev" >> "$prot_file"
                vigil_triage_release
                vigil_menu_badge '1;92' '!' "$(vigil_text 'Clavier autorisé · frappes actives' 'Allowlisted keyboard · keystrokes enabled') · ${mfr:-?} ${prod:-?} · $vid:$pid"
                log_action "usb_triage_hid" "" "$devdir" "warning" "Clavier HID whitelisté (non bloqué) : ${mfr:-?} ${prod:-?} ($vid:$pid)"
                continue
            fi
            vigil_triage_release
            vigil_menu_heading "$(vigil_text 'Périphérique suspect' 'Suspicious device')"
            vigil_menu_emphasis "${mfr:-?} ${prod:-?} · $vid:$pid"
            vigil_triage_release
            vigil_menu_badge '1;93' HID "$(vigil_text 'Interface clavier détectée. Vigil tente de bloquer les frappes.' 'Keyboard interface detected. Vigil is attempting to block keystrokes.')"
            vigil_menu_end
            HID_ALERT_COUNT=$((HID_ALERT_COUNT + 1))
            echo "${busdev}|${vid}|${pid}|${mfr}|${prod}|${ser}" >> "$hid_file"
            HID_LISTING+=("${mfr:-?} ${prod:-?}|${vid}:${pid}|${ser:-}")
            HID_BLOCKED_PORTS+=("$port")
            # Blocage : delier le driver usbhid de chaque interface clavier
            local one_blocked=0 interface_failures=0
            while IFS= read -r iface; do
                [ -z "$iface" ] && continue
                ifname="${iface%/}"
                ifname="${ifname##*/}"
                if echo "$ifname" | triage_tee "/sys/bus/usb/drivers/usbhid/unbind" >/dev/null 2>&1; then
                    one_blocked=1
                else
                    interface_failures=$((interface_failures + 1))
                fi
            done < <(usb_hid_keyboard_ifaces "$devdir")
            if [ "$one_blocked" -gt 0 ] && [ "$interface_failures" -eq 0 ]; then
                blocked=$((blocked + 1))
                vigil_triage_release
                vigil_menu_badge '1;93' '!' "$(vigil_text 'Frappes bloquées · montage exclu' 'Keystrokes blocked · mounting excluded') · ${mfr:-?} ${prod:-?} · $vid:$pid"
                log_action "usb_triage_hid" "" "$devdir" "alert" "Clavier HID détecté et bloqué : ${mfr:-?} ${prod:-?} ($vid:$pid, série $ser)"
            else
                unblockable=$((unblockable + 1))
                vigil_triage_release
                vigil_menu_badge '1;91' '!' "$(vigil_text 'Échec du blocage · débranchez le clavier' 'Blocking failed · disconnect the keyboard') · ${mfr:-?} ${prod:-?} · $vid:$pid"
                log_action "usb_triage_hid" "" "$devdir" "alert" "Clavier HID détecté, ÉCHEC du blocage : ${mfr:-?} ${prod:-?} ($vid:$pid)"
            fi
        fi
    done < "$new_file"

    HID_PROTECTED_COUNT=$protected
    TRIAGE_AFTER_COUNT=$after_count
    TRIAGE_NEW_COUNT=$new_count
    TRIAGE_BLOCKED=$blocked
    TRIAGE_UNBLOCKABLE=$unblockable
    if ! vigil_triage_live || [ "$unblockable" -gt 0 ] || [ "$HID_ALERT_COUNT" -gt 0 ] || [ "$BL_COUNT" -gt 0 ] || [ "$protected" -gt 0 ]; then
    vigil_triage_release
    vigil_menu_heading "$(vigil_text 'Résumé du triage USB' 'USB triage summary')"
    vigil_menu_field "$(vigil_text 'Détectés après branchement' 'Detected after connection')" "$after_count"
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "$new_count"
    if [ "$unblockable" -gt 0 ]; then
        vigil_menu_badge '1;91' HID "$(vigil_text 'Échec du blocage' 'Blocking failed') · $unblockable"
    elif [ "$HID_ALERT_COUNT" -gt 0 ]; then
        vigil_menu_badge '1;93' HID "$(vigil_text 'Alertes clavier' 'Keyboard alerts') · $HID_ALERT_COUNT"
    else
        vigil_menu_badge '1;92' HID "$(vigil_text 'Aucun clavier suspect détecté' 'No suspicious keyboard detected')"
    fi
    if [ "$BL_COUNT" -gt 0 ] || [ "$protected" -gt 0 ] || [ "$blocked" -gt 0 ]; then
        vigil_menu_field "$(vigil_text 'Claviers bloqués / autorisés' 'Keyboards blocked / allowed')" "$blocked / $protected"
        vigil_menu_field "$(vigil_text 'Entrées sur liste d’exclusion' 'Denylisted entries')" "$BL_COUNT"
    fi
    if ! declare -F report_usb_triage >/dev/null; then
        vigil_menu_field "$(vigil_text Rapport Report)" "$(vigil_text 'Aucun rapport séparé pour cette opération' 'No separate report for this operation')"
    elif [ -n "${VIGIL_MOUNT_TRIAGE_JSON_OUT:-}" ]; then
        vigil_menu_field "$(vigil_text Rapport Report)" "$(vigil_text Consolidé Consolidated)"
    else
        vigil_menu_field "$(vigil_text Rapport Report)" "$(vigil_text 'PDF de triage' 'USB triage PDF')"
    fi
    vigil_menu_end
    fi
    if declare -F report_usb_triage >/dev/null; then
        vigil_triage_release
        report_usb_triage "$new_file" "$hid_file" "$prot_file" "$baseline_count" \
            "$after_count" "$new_count" "$protected" "$blocked" "$unblockable"
    fi
    log_action "usb_triage" "" "$after_file" "success" "Triage terminé : $new_count nouveau(x), $HID_ALERT_COUNT HID clavier, $protected protégé(s), $blocked bloqué(s)"
    if [ "$unblockable" -gt 0 ]; then vigil_workflow_step 3 partial; else vigil_workflow_step 3 ok; fi
}

display_usb_devices() {
    # --- 3. Affichage des périphériques (regroupé par disque) ---
    vigil_triage_header 5/7 "$(vigil_text 'Sélection du support' 'Media selection')"
    display_usb_devices_body "$@"
}

display_usb_devices_body() {
    vigil_menu_heading "${1:-$(vigil_text "Périphériques disponibles" "Available devices")}"

    # Regrouper les entrées par disque parent pour un affichage lisible.
    # Les entrées whole|rawdisk se rapportent au disque lui-même ; les
    # entrées part se rapportent au disque indiqué dans le dernier champ.
    local -A _DISK_ORDER=()
    local -a _DISK_SEQ=()
    local i KIND DEVICE_NAME DEVICE_SIZE DEVICE_MODEL FSTYPE LABEL PARTTYPE PKNAME
    local _disk_key _dsize _dmodel _key mode _name _vidpid _ser
    if [ "${TRIAGE_COMPACT_SELECTION:-0}" != 1 ]; then
        vigil_menu_emphasis "$(vigil_text 'Entrées admissibles' 'Eligible entries') · ${#USB_DEVICES[@]}"
    fi
    for ((i=0; i<DEVICE_NUM; i++)); do
        IFS='|' read -r KIND DEVICE_NAME DEVICE_SIZE DEVICE_MODEL FSTYPE LABEL PARTTYPE PKNAME <<< "${USB_DEVICES[$i]}"
        if [ "$KIND" = "part" ]; then
            _disk_key="$PKNAME"
        else
            _disk_key="$DEVICE_NAME"
        fi
        if [ -z "${_DISK_ORDER[$_disk_key]:-}" ]; then
            _DISK_ORDER[$_disk_key]="${#_DISK_SEQ[@]}"
            _DISK_SEQ+=("$_disk_key")
        fi
    done

    # Afficher disque par disque (protection set -u si tableau vide)
    for _disk_key in ${_DISK_SEQ[@]+"${_DISK_SEQ[@]}"}; do
        _dsize=${PARENT_SIZE["$_disk_key"]:-?}
        _dmodel=${PARENT_MODEL["$_disk_key"]:-?}
        if [ "${TRIAGE_COMPACT_SELECTION:-0}" = 1 ]; then
            printf '\036VIGIL_TRIAGE_DISK\n'
        else
            vigil_menu_row 39 '' ''
        fi
        vigil_menu_emphasis "$(vigil_text Disque Disk) · /dev/$_disk_key"
        vigil_menu_field "$(vigil_text 'Capacité / modèle' 'Capacity / model')" "$_dsize · $_dmodel"
        for ((i=0; i<DEVICE_NUM; i++)); do
            IFS='|' read -r KIND DEVICE_NAME DEVICE_SIZE DEVICE_MODEL FSTYPE LABEL PARTTYPE PKNAME <<< "${USB_DEVICES[$i]}"
            if [ "$KIND" = "part" ]; then _key="$PKNAME"; else _key="$DEVICE_NAME"; fi
            [ "$_key" != "$_disk_key" ] && continue
            mode=${DEVICE_ACCESS[$DEVICE_NAME]:-?}
            if [ "${TRIAGE_COMPACT_SELECTION:-0}" = 1 ]; then
                printf '\036VIGIL_TRIAGE_ENTRY\n'
            fi
            if [ "$KIND" = "whole" ]; then
                vigil_device_choice "$((i+1))" "$(vigil_text "Monter tout le disque" "Mount entire disk") /dev/$DEVICE_NAME"
                vigil_menu_field "$(vigil_text Partitions Partitions)" "$FSTYPE"
            else
                vigil_device_choice "$((i+1))" "/dev/$DEVICE_NAME"
                vigil_menu_field "$(vigil_text 'Taille / FS' 'Size / FS')" "$DEVICE_SIZE · ${FSTYPE:-?}"
                [ -z "$LABEL" ] || vigil_menu_emphasis "$(vigil_text Volume Volume) · $LABEL"
                [ -z "$PARTTYPE" ] || vigil_menu_field "$(vigil_text Type Type)" "$PARTTYPE"
            fi
            case "$mode" in
                RO) vigil_menu_badge '1;92' RO "$(vigil_text 'Accès bloc · lecture seule' 'Block access · read-only')" ;;
                RW) vigil_menu_badge '1;39' RW "$(vigil_text 'Accès bloc · lecture/écriture' 'Block access · read/write')" ;;
                *) vigil_menu_badge '1;93' '?' "$(vigil_text 'Accès bloc non confirmé' 'Block access unconfirmed')" ;;
            esac
        done
    done
    vigil_menu_end
    if [ "${TRIAGE_COMPACT_SELECTION:-0}" = 1 ]; then printf '\036VIGIL_TRIAGE_END_DISKS\n'; fi
    # --- Périphériques HID détectés au triage (non montables) ---
    if [ "${HID_ALERT_COUNT:-0}" -gt 0 ]; then
        vigil_menu_heading "$(vigil_text 'Alertes HID · exclus de la sélection' 'HID alerts · excluded from selection')"
        local _hid
        for _hid in "${HID_LISTING[@]}"; do
            IFS='|' read -r _name _vidpid _ser <<< "$_hid"
            vigil_menu_badge '1;93' HID "$_name · $_vidpid"
            vigil_menu_field "$(vigil_text Série Serial)" "${_ser:-—}"
        done
        vigil_menu_end
    fi
}

# Return 2 for refresh and 1 for cancellation. The caller owns the inventory.
select_usb_device() {
    local number
    if [ "${VIGIL_SELECTION_MENU_SHOWN:-0}" != 1 ]; then
    vigil_menu_heading "$(vigil_text 'Sélection' 'Selection') · $1"
    if [ "$DEVICE_NUM" -gt 0 ]; then
        vigil_menu_item "1–$DEVICE_NUM" "$(vigil_text 'Choisir une entrée' 'Choose an entry')"
    fi
    vigil_menu_item R "$(vigil_text Actualiser Refresh)"
    vigil_menu_item Q "$(vigil_text Annuler Cancel)"
    vigil_menu_end
    fi
    while true; do
        local -a read_options=(-r)
        if [ "${VIGIL_SELECTION_SILENT:-0}" = 1 ]; then
            read_options+=(-s)
        else
            vigil_prompt "$(vigil_text 'Votre choix ›' 'Your choice ›')"
        fi
        if [ "${VIGIL_SELECTION_SILENT:-0}" = 1 ] && [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
            vigil_triage_read_single number || return 1
        else
            read "${read_options[@]}" number || return 1
        fi
        if [[ "$number" == [qQ] ]]; then
            vigil_style 93 "$(vigil_text 'Annulé.' 'Cancelled.')"
            return 1
        fi
        if [[ "$number" == [rR] ]]; then
            vigil_style 93 "$(vigil_text 'Rafraîchissement de la liste…' 'Refreshing device list…')"
            return 2
        fi
        if [[ "$number" =~ ^[0-9]{1,8}$ ]] && (( 10#$number >= 1 && 10#$number <= DEVICE_NUM )); then
            SELECTED_INDEX=$((10#$number - 1))
            return 0
        fi
        vigil_style 91 "$(vigil_text "Entrez un numéro entre 1 et $DEVICE_NUM." "Enter a number between 1 and $DEVICE_NUM.")"
    done
}

usb_is_listed() {
    local device="$1" list="$2" vid pid serial
    vid=$(cat "$device/idVendor" 2>/dev/null || true)
    pid=$(cat "$device/idProduct" 2>/dev/null || true)
    serial=$(cat "$device/serial" 2>/dev/null || true)
    grep -qxF -- "$vid:$pid" "$list" 2>/dev/null ||
        { [ -n "$serial" ] && grep -qxF -- "$serial" "$list" 2>/dev/null; }
}

triage_port_blocked() {
    local port
    for port in "${HID_BLOCKED_PORTS[@]}"; do
        [ "$1" = "$port" ] && return 0
    done
    return 1
}

usb_disk_port() {
    local path
    path=$(readlink -f "/sys/class/block/$1" 2>/dev/null) || return 1
    while [ "$path" != / ] && [ -n "$path" ]; do
        if [ -r "$path/idVendor" ] && [ -r "$path/idProduct" ]; then
            printf '%s\n' "${path##*/}"
            return 0
        fi
        path=${path%/*}
    done
    return 1
}

triage_disk_is_new() {
    local port directory busdev vid pid
    port=$(usb_disk_port "$1") || return 1
    directory="/sys/bus/usb/devices/$port"
    busdev="$(cat "$directory/busnum" 2>/dev/null):$(cat "$directory/devnum" 2>/dev/null)"
    vid=$(cat "$directory/idVendor" 2>/dev/null) || return 1
    pid=$(cat "$directory/idProduct" 2>/dev/null) || return 1
    awk -F'|' -v port="$port" -v busdev="$busdev" -v vid="$vid" -v pid="$pid" '
         $1==busdev && $2==port && $3==vid && $4==pid {found=1}
         END {exit !found}' "$TRIAGE_DIR/usb_new.txt" &&
        [ "$(cat "$directory/authorized" 2>/dev/null)" = 1 ] &&
        ! triage_disk_blocked "$1" &&
        { [ -z "$(usb_hid_keyboard_ifaces "$directory")" ] ||
          usb_is_listed "$directory" "$USB_WHITELIST_FILE"; }
}

select_usb_devices() {
    local answer number index kind name size model parent
    local -a choices
    local -A selected whole
    if [ "${TRIAGE_SELECTION_RENDERED:-0}" != 1 ]; then
        vigil_menu_heading "$(vigil_text 'Sélection multiple' 'Multiple selection')"
        vigil_menu_item '1,2' "$(vigil_text 'Choisir plusieurs entrées' 'Choose multiple entries')"
        vigil_menu_item all "$(vigil_text 'Tout sélectionner' 'Select all')"
        vigil_menu_item Q "$(vigil_text Annuler Cancel)"
        vigil_menu_end
    fi
    while true; do
        if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
            vigil_triage_read_selection answer || return 1
        else
            vigil_prompt "$(vigil_text 'Votre choix ›' 'Your choice ›')"
            read -r answer || return 1
        fi
        case "$answer" in q|Q) return 1 ;; esac
        selected=(); whole=()
        if [[ "$answer" == all ]]; then
            for (( index=0; index<DEVICE_NUM; index++ )); do selected[$index]=1; done
        elif [[ "$answer" =~ ^[0-9]{1,6}(,[0-9]{1,6})*$ ]]; then
            IFS=',' read -r -a choices <<< "$answer"
            for number in "${choices[@]}"; do
                index=$((10#$number - 1))
                if (( index < 0 || index >= DEVICE_NUM )); then selected=(); break; fi
                selected[$index]=1
            done
        fi
        if [ "${#selected[@]}" -eq 0 ]; then
            if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then vigil_triage_release; fi
            vigil_style 91 "$(vigil_text 'Sélection invalide.' 'Invalid selection.')"
            continue
        fi
        for index in "${!selected[@]}"; do
            IFS='|' read -r kind name _ <<< "${USB_DEVICES[$index]}"
            if [ "$kind" = whole ]; then whole[$name]=1; fi
        done
        SELECTED_INDICES=()
        for (( index=0; index<DEVICE_NUM; index++ )); do
            [ -n "${selected[$index]:-}" ] || continue
            IFS='|' read -r kind name size model _ _ _ parent <<< "${USB_DEVICES[$index]}"
            if [ "$kind" = part ] && [ -n "${whole[$parent]:-}" ]; then continue; fi
            SELECTED_INDICES+=("$index")
        done
        vigil_triage_prompt_consumed
        return 0
    done
}

triage_disk_blocked() {
    local path port
    path=$(readlink -f "/sys/block/$1" 2>/dev/null) || return 1
    while [ "$path" != / ]; do
        if [ -r "$path/idVendor" ] && [ -r "$path/idProduct" ]; then
            port=${path##*/}
            triage_port_blocked "$port" && return 0
            usb_is_listed "$path" "$USB_BLACKLIST_FILE" && return 0
        fi
        path=${path%/*}
        [ -n "$path" ] || break
    done
    return 1
}
