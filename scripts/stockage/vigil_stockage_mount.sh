#!/bin/bash
export VIGIL_VISUAL_PANELS=1
set -uo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"

# --- Montage d'un peripherique de stockage dans /stockage (lecture/ecriture) ---
#
# Ce script monte un peripherique USB/Disque selectionne dans /stockage. Comme
# vigil_usb_mount.sh, il detecte les disques et leurs partitions et permet de
# monter un disque entier (toutes ses partitions) sous /stockage/<disk>/<part>.
# Il est destine au STOCKAGE de fichiers de travail, PAS a l'analyse forensique
# (montage en lecture/ecriture). Pour analyser un peripherique, utilisez plutot
# le menu "Analyse USB / Disque Dur / CD" (vigil_usb_mount.sh) qui monte en RO.

. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-terminal.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-triage.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-ops.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-storage-root.sh"
vigil_device_begin

print_banner() {
    vigil_logo
}

ERRORS=0
mounted_count=0

# --- Contexte actif (utilisateur + projet) : non bloquant pour le stockage ---
VIGIL_BASE="${VIGIL_BASE:-/opt/vigil}"
ACTIVE_USER_FILE="$VIGIL_BASE/data/active_user"
ACTIVE_PROJECT_FILE="$VIGIL_BASE/data/active_project"
PROJECTS_DIR="$VIGIL_BASE/data/projects"
VIGIL_DATA_DIR="${VIGIL_DATA_DIR:-$VIGIL_BASE/data}"
CONFIG_FILE="$VIGIL_DATA_DIR/config/system.json"

STOCKAGE_DIR="/stockage"

ACTIVE_USER="(no-user)"
[ -f "$ACTIVE_USER_FILE" ] && ACTIVE_USER=$(cat "$ACTIVE_USER_FILE" 2>/dev/null)
[ -z "$ACTIVE_USER" ] && ACTIVE_USER="(no-user)"

ACTIVE_PROJECT=$(cat "$ACTIVE_PROJECT_FILE" 2>/dev/null || echo "")
if [ -z "$ACTIVE_PROJECT" ] || [ "$ACTIVE_PROJECT" = "(no-project)" ]; then
    ACTIVE_PROJECT="(no-project)"
fi

ACTIVE_ENTITY="(non configuree)"
if [ -f "$CONFIG_FILE" ] && command -v jq >/dev/null 2>&1; then
    ACTIVE_ENTITY=$(jq -r '.entity_name // empty' "$CONFIG_FILE" 2>/dev/null || echo "")
    [ -z "$ACTIVE_ENTITY" ] && ACTIVE_ENTITY="(non configuree)"
fi

if [ "${VIGIL_QT_STORAGE:-}" = "1" ]; then
    ACTIVE_USER="${VIGIL_ACTIVE_USER:?opérateur Vigil requis}"
    ACTIVE_PROJECT="${VIGIL_LEGACY_PROJECT:?contexte Vigil requis}"
    LOG_WRITER=(tee)
else
    LOG_WRITER=(sudo tee)
fi

if [ "${VIGIL_QT_STORAGE:-}" = "1" ]; then
    PROJECT_LOG_DIR="${VIGIL_LEGACY_CASE_DIR:?dossier de journal Vigil requis}"
elif [ "$ACTIVE_PROJECT" = "(no-project)" ]; then
    PROJECT_LOG_DIR="/tmp"
else
    PROJECT_LOG_DIR="$PROJECTS_DIR/$ACTIVE_PROJECT"
fi

final_pause() {
    echo ""
    if [ "$ERRORS" -gt 0 ]; then
        [ "${VIGIL_QT_STORAGE:-}" = "1" ] && exit 1
        echo -e "$(vigil_text "${RED}❌ Script terminé avec $ERRORS erreur(s).${NC}" "${RED}❌ Script finished with $ERRORS error(s).${NC}")"
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        read -r
        exit 1
    else
        echo -e "$(vigil_text "${GREEN}✅ Script terminé sans erreur.${NC}" "${GREEN}✅ Script finished without errors.${NC}")"
    fi
}

fail() {
    echo -e "${RED}❌ $1${NC}"
    ERRORS=$((ERRORS + 1))
    final_pause
    exit 1
}

log_action() {
    local action="$1"
    local device="$2"
    local file_path="$3"
    local status="$4"
    local message="$5"

    [ "$ACTIVE_USER" = "(no-user)" ] && return
    [ "${VIGIL_QT_STORAGE:-}" != "1" ] && [ "$ACTIVE_PROJECT" = "(no-project)" ] && return
    local timestamp=$(date +"%Y-%m-%dT%H:%M:%S.%6NZ")
    local log_entry="[$timestamp] User:$ACTIVE_USER | Entity:$ACTIVE_ENTITY | Project:$ACTIVE_PROJECT | Action:$action | Device:$device | File:$file_path | Status:$status | Message:$message"

    echo "$log_entry" | "${LOG_WRITER[@]}" -a "$PROJECT_LOG_DIR/chain_of_custody.log" > /dev/null 2>&1 || true

    if command -v jq >/dev/null 2>&1; then
        jq -n \
            --arg timestamp "$timestamp" \
            --arg user "$ACTIVE_USER" \
            --arg entity "$ACTIVE_ENTITY" \
            --arg project "$ACTIVE_PROJECT" \
            --arg action "$action" \
            --arg device "$device" \
            --arg file_path "$file_path" \
            --arg status "$status" \
            --arg message "$message" \
            '{timestamp: $timestamp, user: $user, entity: $entity, project: $project, action: $action, device: $device, file_path: $file_path, status: $status, message: $message}' \
        | "${LOG_WRITER[@]}" -a "$PROJECT_LOG_DIR/actions.log" > /dev/null 2>&1 || true
    fi
}

mkdir -p "$PROJECT_LOG_DIR" 2>/dev/null || true

# --- Lister les points de montage réels sous /stockage (récursif) ---
# Les montages multi-partitions sont imbriqués (/stockage/<disk>/<part>).
# /proc/mounts est la source de vérité du noyau ; fallback lsblk (lit /sys).
list_mounts_under_stockage() {
    vigil_mounts_in_zone /stockage
}

# --- Verifications des privileges et dependances ---
if [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null; then
    echo -e "$(vigil_text "${YELLOW}⚠️  Ce script nécessite des privilèges root pour monter les périphériques.${NC}" "${YELLOW}⚠️  Root privileges are required to mount devices.${NC}")"
    echo -e "$(vigil_text "${YELLOW}    Vérifiez la configuration sudo de l'utilisateur courant.${NC}" "${YELLOW}    Check the current user's sudo configuration.${NC}")"
fi

echo -e "$(vigil_text "${BLUE}=== Vérification des dépendances ===${NC}" "${BLUE}=== Checking dependencies ===${NC}")"
MISSING_DEPS=0
for cmd in lsblk mount find; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo -e "$(vigil_text "${RED}❌ Outil requis absent : $cmd${NC}" "${RED}❌ Required tool missing: $cmd${NC}")"
        MISSING_DEPS=$((MISSING_DEPS + 1))
    fi
done
# Outils optionnels (avertissement seulement)
for cmd in jq cryptsetup blockdev; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo -e "$(vigil_text "${YELLOW}⚠️  Outil optionnel absent : $cmd (certaines fonctionnalités seront désactivées)${NC}" "${YELLOW}⚠️  Optional tool missing: $cmd (some features will be unavailable)${NC}")"
    fi
done
if [ "$MISSING_DEPS" -gt 0 ]; then
    fail "$(vigil_text "Dépendances obligatoires manquantes ($MISSING_DEPS)." "Required dependencies missing ($MISSING_DEPS).")"
fi

# --- Sélection de l'utilisateur (la custody en dépend) ---
# L'utilisateur est choisi parmi les profils de la GUI (data/users/).
# 'q' quitte proprement le script à tout moment.
select_active_user() {
    local USERS_DIR="$VIGIL_BASE/data/users"
    local choices=() name profile rank answer
    if [ -d "$USERS_DIR" ]; then
        for profile in "$USERS_DIR"/*/profile.json; do
            [ -f "$profile" ] || continue
            name="${profile#"$USERS_DIR"/}"
            name="${name%/profile.json}"
            [ -n "$name" ] && choices+=("$name")
        done
    fi
    if [ "${#choices[@]}" -eq 0 ]; then
        echo -e "$(vigil_text "${RED}❌ Aucun utilisateur configuré.${NC}" "${RED}❌ No configured operator.${NC}")"
        echo -e "$(vigil_text "${GREY}Créez-le dans la GUI : Accueil > Configuration > Utilisateurs.${NC}" "${GREY}Create one in the GUI: Home > Configuration > Operators.${NC}")"
        final_pause
        exit 1
    fi
    clear
    print_banner
    echo -e "$(vigil_text "${BLUE}=== Utilisateur ===${NC}" "${BLUE}=== Operator ===${NC}")"
    echo ""
    echo -e "$(vigil_text "Sélectionnez l'utilisateur qui effectue le montage :" "Select the operator performing the mount:")"
    echo ""
    rank=1
    for name in "${choices[@]}"; do
        echo -e "  ${BOLD}${BLUE}[$rank]${NC}  $name"
        rank=$((rank + 1))
    done
    echo ""
    echo -e "$(vigil_text "  ${BOLD}${BLUE}[q]${NC}  Quitter" "  ${BOLD}${BLUE}[q]${NC}  Quit")"
    echo ""
    while true; do
        echo -ne "$(vigil_text "${BOLD}${YELLOW}Entrez le numéro de l'utilisateur (ou 'q' pour quitter) : ${NC}" "${BOLD}${YELLOW}Enter the operator number (or 'q' to quit): ${NC}")"
        read -r answer
        if [ "$answer" = "q" ] || [ "$answer" = "Q" ]; then
            echo -e "$(vigil_text "${YELLOW}Quitter.${NC}" "${YELLOW}Quit.${NC}")"
            final_pause
            exit 0
        fi
        if [[ "$answer" =~ ^[0-9]+$ ]] && [ "$answer" -ge 1 ] && [ "$answer" -le "${#choices[@]}" ]; then
            ACTIVE_USER="${choices[$((answer - 1))]}"
            break
        fi
        echo -e "${RED}✗ $(vigil_text "Choix invalide." "Invalid choice.")${NC}"
    done
    printf '%s' "$ACTIVE_USER" > "$ACTIVE_USER_FILE" 2>/dev/null || true
}

[ "${VIGIL_QT_STORAGE:-}" = "1" ] || select_active_user

# --- Nettoyer l'ecran ---
if [ "${VIGIL_STEP_WORKFLOW:-0}" != 1 ]; then
    clear
    print_banner
fi
if [ "$ACTIVE_PROJECT" = "(no-project)" ]; then
    echo -e "${BLUE}$(vigil_text "Projet :" "Project:") $(vigil_text "(aucun)" "(none)")${NC}"
else
    echo -e "${BLUE}$(vigil_text "Projet :" "Project:") ${ACTIVE_PROJECT}${NC}"
fi
echo -e "${BLUE}$(vigil_text "Entité :" "Entity:") ${ACTIVE_ENTITY} | $(vigil_text "Utilisateur :" "Operator:") ${ACTIVE_USER}${NC}"
echo ""
echo -e "$(vigil_text "${YELLOW}⚠️  ATTENTION : montage en lecture/écriture.${NC}" "${YELLOW}⚠️  WARNING: mounting read/write.${NC}")"
echo ""

# Refuse an occupied storage zone instead of implicitly unmounting it.
existing_mounts=$(list_mounts_under_stockage) || fail "$(vigil_text 'État de /stockage non vérifiable.' 'Unable to verify /stockage mount state.')"
[ -z "$existing_mounts" ] || fail "$(vigil_text 'Un montage existe sous /stockage. Démontez le support d’abord.' 'A device is already mounted under /stockage. Unmount it first.')"
if [ ! -e "$STOCKAGE_DIR" ] && [ ! -L "$STOCKAGE_DIR" ]; then
    sudo install -d -o root -g root -m 0755 -- "$STOCKAGE_DIR" || fail "$(vigil_text "Impossible de créer $STOCKAGE_DIR." "Cannot create $STOCKAGE_DIR.")"
fi
if ! storage_error=$(vigil_storage_root_check "$STOCKAGE_DIR"); then
    printf '%s\n' "$storage_error"
    fail "$(vigil_text "Depuis un terminal, exécutez : sh $VIGIL_BASE/scripts/post-install/prepare-storage.sh"                        "From a terminal, run: sh $VIGIL_BASE/scripts/post-install/prepare-storage.sh")"
fi

# --- 0.4. Triage USB anti-Rubber Ducky (baseline + blocage HID par défaut) ---
# Même procédure que vigil_usb_mount.sh : détection des claviers HID apparus
# au branchement, blocage par défaut des frappes, whitelist/blacklist USB
# persistantes (data/usb) et rapport PDF de triage. Un stockage de travail ne
# se présente jamais en clavier : tout périphérique HID non whitelisté apparu
# après la baseline est bloqué.
VIGIL_DATA_DIR="${VIGIL_DATA_DIR:-$VIGIL_BASE/data}"
USB_LISTS_DIR="$VIGIL_DATA_DIR/usb"
USB_WHITELIST_FILE="$USB_LISTS_DIR/whitelist.txt"
USB_BLACKLIST_FILE="$USB_LISTS_DIR/blacklist.txt"
mkdir -p "$USB_LISTS_DIR" 2>/dev/null || true
touch "$USB_WHITELIST_FILE" "$USB_BLACKLIST_FILE" 2>/dev/null || true

TRIAGE_DIR=$(mktemp -d -t "vigil_triage_stockage_XXXXXXXX") || exit 1
trap 'vigil_render_release; vigil_render_service_close; rm -rf -- "$TRIAGE_DIR"' EXIT
HID_BLOCKED_PORTS=()
HID_LISTING=()
HID_ALERT_COUNT=0
if [ -z "${VIGIL_DEVICE_SELECTION:-}" ]; then
    run_usb_triage "$(vigil_text "Destination" "Destination")" || {
        if [ "${VIGIL_STEP_WORKFLOW:-0}" = 1 ]; then
            # The current triage step owns the cancellation status.
            exit 130
        fi
        exit 0
    }
else
    vigil_workflow_step 1 ok
    vigil_workflow_step 2 skipped
    vigil_workflow_step 3 skipped
fi

# --- Helper : détection chiffrement LUKS/BitLocker ---
_is_encrypted() {
    local dev="$1"
    if command -v cryptsetup >/dev/null 2>&1 && cryptsetup isLuks "$dev" 2>/dev/null; then
        echo "LUKS"
        return 0
    fi
    local sig sig_b64
    local bitlocker_signatures=("61iQLUZWRS1GUy0=" "61KQLUZWRS1GUy0=" "61iQTVNXSU40LjE=")
    sig_b64=$(dd if="$dev" bs=11 count=1 status=none 2>/dev/null | base64 || true)
    for sig in "${bitlocker_signatures[@]}"; do
        if [ "$sig_b64" = "$sig" ]; then
            echo "BitLocker"
            return 0
        fi
    done
    echo ""
    return 1
}

# --- Helper : montage RW d'un device dans un point de montage ---
_mount_single_rw() {
    local dev="$1" mnt="$2"
    local fstype mount_opts mount_status
    if [ "${VIGIL_QT_STORAGE:-}" = "1" ]; then
        [ ! -e "$mnt" ] && [ ! -L "$mnt" ] || return 1
        [ "$(realpath -m -- "$mnt")" = "$mnt" ] || return 1
    fi
    sudo mkdir -p "$mnt" 2>/dev/null || {
        echo -e "$(vigil_text "${RED}❌ Impossible de créer le point de montage $mnt.${NC}" "${RED}❌ Cannot create mountpoint $mnt.${NC}")"
        log_action "mkdir_mountpoint_stockage" "$dev" "$mnt" "failed" "Échec de la création du répertoire"
        return 1
    }
    # S'assurer que le block device n'est pas resté en lecture seule après un
    # montage forensique (vigil_usb_mount.sh fait blockdev --setro).
    if command -v blockdev >/dev/null 2>&1; then
        sudo blockdev --setrw "$dev" 2>/dev/null || true
    fi
    fstype=$(lsblk -no FSTYPE "$dev" 2>/dev/null || echo "")
    mount_opts="-o rw,nosuid,nodev"
    case "$fstype" in
        fat32|vfat) mount_opts="$mount_opts,utf8=true,flush,uid=$(id -u),gid=$(id -g)" ;;
        ext3|ext4)  mount_opts="$mount_opts" ;;
        ntfs|ntfs-3g)
            if command -v ntfs-3g >/dev/null 2>&1; then
                mount_opts="-t ntfs-3g -o rw,big_writes,nosuid,nodev,uid=$(id -u),gid=$(id -g)"
            else
                echo -e "$(vigil_text "${RED}❌ ntfs-3g absent : impossible d'écrire sur du NTFS.${NC}" "${RED}❌ ntfs-3g missing: NTFS cannot be mounted for writing.${NC}")"
                return 1
            fi
            ;;
        exfat)
            mount_opts="$mount_opts,uid=$(id -u),gid=$(id -g)"
            if command -v mount.exfat >/dev/null 2>&1; then
                mount_opts="-t exfat -o rw,nosuid,nodev,uid=$(id -u),gid=$(id -g)"
            fi
            ;;
    esac
    if [ "${VIGIL_QT_STORAGE:-}" = "1" ]; then
        mount_opts="$mount_opts,noexec"
    fi
    mount_status=0
    vigil_mount_volume /stockage "$dev" "$mnt" $mount_opts || mount_status=$?
    if [ "$mount_status" -ne 0 ]; then
        echo -e "$(vigil_text "${RED}❌ Échec du montage de $dev → $mnt${NC}" "${RED}❌ Failed to mount $dev → $mnt${NC}")"
        log_action "mount_stockage" "$dev" "$mnt" "failed" "Échec du montage"
        sudo rmdir "$mnt" 2>/dev/null || true
        return 1
    fi
    if [ "${VIGIL_QT_STORAGE:-}" = "1" ]; then
        if ! findmnt -n -o VFS-OPTIONS --mountpoint "$mnt" | grep -Eq '(^|,)rw(,|$)'; then
            sudo umount "$mnt" || true
            echo "$(vigil_text "Montage en lecture-écriture non confirmé : $mnt" "Read/write mount not confirmed: $mnt")"
            return 1
        fi
        case "$fstype" in
            ext2|ext3|ext4)
                if ! sudo chown "$(id -u):$(id -g)" "$mnt"; then
                    sudo umount "$mnt" || true
                    return 1
                fi
                ;;
        esac
    else
        sudo chown -R "$USER:$USER" "$mnt" 2>/dev/null || true
    fi
    echo -e "${GREEN}✅ ${NC}${BOLD}$dev${NC}${GREEN} → $mnt${NC}"
    log_action "mount_stockage" "$dev" "$mnt" "success" "Périphérique monté en lecture/écriture"
    return 0
}

# --- 1. Detection des peripheriques USB/Disques ---
vigil_workflow_step 4 running
detect_usb_devices || fail "$(vigil_text 'Impossible de relever les périphériques de stockage.' 'Unable to inventory storage devices.')"
if [ -n "${VIGIL_DEVICE_SELECTION:-}" ]; then
    select_device_path "$VIGIL_DEVICE_SELECTION" || fail "$(vigil_text 'Périphérique sélectionné indisponible.' 'Selected device unavailable.')"
else
    while true; do
        if [ "${VIGIL_STEP_WORKFLOW:-0}" = 1 ]; then
            if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then
                vigil_triage_render 5/7 "$(vigil_text 'Sélection du stockage' 'Storage selection')" vigil_single_selection_panel "$(vigil_text 'Supports disponibles' 'Available media')"
            fi
            VIGIL_SELECTION_MENU_SHOWN=1 VIGIL_SELECTION_SILENT=1 select_usb_device "$(vigil_text 'à monter' 'to mount')" && break
            selection_status=$?
        elif vigil_triage_live; then
            vigil_triage_render 5/7 "$(vigil_text 'Sélection du stockage' 'Storage selection')" vigil_single_selection_panel "$(vigil_text 'Supports disponibles' 'Available media')"
            vigil_render_release
            VIGIL_SELECTION_MENU_SHOWN=1 select_usb_device "$(vigil_text 'à monter' 'to mount')" && break
            selection_status=$?
        else
            display_usb_devices
            select_usb_device "$(vigil_text 'à monter' 'to mount')" && break
            selection_status=$?
        fi
        case "$selection_status" in
            2) detect_usb_devices || fail "$(vigil_text 'Impossible de relever les périphériques de stockage.' 'Unable to inventory storage devices.')" ;;
            *) vigil_workflow_step 4 cancelled; exit 0 ;;
        esac
    done
fi
IFS='|' read -r SELECTED_KIND SELECTED_DEVICE SELECTED_SIZE SELECTED_MODEL SELECTED_FSTYPE SELECTED_LABEL SELECTED_PARTTYPE SELECTED_PKNAME <<< "${USB_DEVICES[$SELECTED_INDEX]}"
vigil_workflow_step 4 ok
vigil_workflow_step 5 running
VIGIL_DEVICE_IDENTITY=$(vigil_device_check capture /stockage "/dev/$SELECTED_DEVICE") || exit 1
export VIGIL_DEVICE_IDENTITY

if [ "${VIGIL_DEVICE_NONINTERACTIVE:-}" != 1 ]; then
    confirmation_title="$(vigil_text 'Montage en lecture-écriture' 'Read-write mount')"
    if [ "${VIGIL_STEP_WORKFLOW:-0}" = 1 ]; then
        storage_confirmation_panel() {
            vigil_menu_field Source "/dev/$SELECTED_DEVICE"
            vigil_menu_field Destination /stockage
            vigil_menu_emphasis "$(vigil_text 'Support de travail uniquement · Saisissez OUI ou YES.' 'Work drive only · Type YES or OUI.')"
            printf '\036VIGIL_TRIAGE_ACTIONS\n'
            if [ -n "${TRIAGE_INPUT_TEXT:-}" ]; then printf '%s\n' "$TRIAGE_INPUT_TEXT"; fi
        }
        vigil_workflow_step 5 waiting
        if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
            vigil_triage_read_rw_confirmation confirmation || { vigil_workflow_step 5 cancelled; exit 0; }
        else
            vigil_triage_render storage-confirmation "$confirmation_title" storage_confirmation_panel
            read -rs confirmation || { vigil_workflow_step 5 cancelled; exit 0; }
        fi
    else
        vigil_operation_result "$confirmation_title" Source "/dev/$SELECTED_DEVICE" Destination /stockage \
            "$(vigil_text Attention Warning)" "$(vigil_text 'Confirmez que ce périphérique est un support de travail.' 'Confirm that this device is a work drive.')"
        vigil_prompt "$(vigil_text 'Saisissez OUI ou YES ›' 'Type YES or OUI ›')"
        read -r confirmation || exit 0
    fi
    case "$confirmation" in OUI|YES) vigil_workflow_step 5 running ;; *) vigil_workflow_step 5 cancelled; exit 0 ;; esac
else
    echo "$(vigil_text "Montage en lecture-écriture de /dev/$SELECTED_DEVICE." "Mounting /dev/$SELECTED_DEVICE read/write.")"
fi

selected="/dev/$SELECTED_DEVICE"
disk="$selected"
if [ "$SELECTED_KIND" = "part" ]; then
    parent=$(lsblk -dnro PKNAME -- "$selected") || fail "$(vigil_text 'Disque parent inaccessible.' 'Parent disk inaccessible.')"
    [ -n "$parent" ] && [ "$parent" = "$SELECTED_PKNAME" ] ||
        fail "$(vigil_text "Impossible de confirmer le disque parent de $selected." "Unable to confirm the parent disk for $selected.")"
    disk="/dev/$parent"
fi
disk_info=$(lsblk -dnro TYPE,TRAN,RM -- "$disk") || fail "$(vigil_text "Disque inaccessible : $disk." "Disk inaccessible: $disk.")"
[[ "$disk_info" =~ ^disk[[:space:]]+usb[[:space:]]+[01]$ ]] ||
    fail "$(vigil_text "$disk n’est pas un disque USB confirmé." "$disk is not a confirmed USB disk.")"
mounts=$(lsblk -nr -o MOUNTPOINTS -- "$disk") || fail "$(vigil_text "Montages non vérifiables pour $disk." "Unable to verify mounts for $disk.")"
[[ "$mounts" =~ [^[:space:]] ]] && fail "$(vigil_text "$disk contient déjà un montage. Aucun passage en écriture." "$disk has an active mount. Read/write mode refused.")"
vigil_device_check mount /stockage "$selected" || exit 1
vigil_workflow_step 5 ok
vigil_workflow_step 6 running
disk_ro=$(sudo blockdev --getro "$disk") || fail "$(vigil_text "État bloc non vérifiable pour $disk." "Unable to verify block read-only status for $disk.")"
case "$disk_ro" in
    0) ;;
    1) sudo blockdev --setrw "$disk" || fail "$(vigil_text "Impossible de rendre $disk inscriptible." "Unable to enable write access to $disk.")" ;;
    *) fail "$(vigil_text "État bloc inconnu pour $disk." "Unknown block-device state for $disk.")" ;;
esac

# --- 4. Montage selon le kind d'entrée sélectionnée ---
vigil_operation_result "$(vigil_text 'VIGIL / MONTAGE STOCKAGE' 'VIGIL / STORAGE MOUNT')" \
    Source "$selected" Destination /stockage \
    "$(vigil_text Statut Status)" "$(vigil_text 'Montage en cours' 'Mounting')"
if [ "$SELECTED_KIND" = "whole" ]; then
    # Monter toutes les partitions du disque sous /stockage/<disk>/<part>
    echo -e "$(vigil_text "${YELLOW}Montage de toutes les partitions de /dev/$SELECTED_DEVICE...${NC}" "${YELLOW}Mounting all partitions on /dev/$SELECTED_DEVICE...${NC}")"
    if command -v blockdev >/dev/null 2>&1; then
        sudo blockdev --setrw "/dev/$SELECTED_DEVICE" 2>/dev/null || true
    fi
    _ok=0; _fail=0
    _parts="${DISK_PARTS["$SELECTED_DEVICE"]:-}"
    for _part in $_parts; do
        _dev="/dev/$_part"; _mnt="/stockage/$SELECTED_DEVICE/$_part"
        vigil_device_phase "$(vigil_text 'VIGIL / MONTAGE STOCKAGE' 'VIGIL / STORAGE MOUNT')" \
            Source "$_dev" Destination "$_mnt" \
            "$(vigil_text 'Partitions montées' 'Mounted partitions')" "$_ok" \
            "$(vigil_text 'Échecs' 'Failures')" "$_fail"
        _enc=$(_is_encrypted "$_dev")
        if [ -n "$_enc" ]; then
            echo -e "$(vigil_text "${RED}❌ $_dev est chiffré ($_enc). Ignoré.${NC}" "${RED}❌ $_dev is encrypted ($_enc). Skipped.${NC}")"
            log_action "mount_attempt_stockage" "$_dev" "$_mnt" "failed" "Partition chiffrée ($_enc)"
            _fail=$((_fail + 1))
            continue
        fi
        if _mount_single_rw "$_dev" "$_mnt"; then
            _ok=$((_ok + 1))
        else
            _fail=$((_fail + 1))
        fi
    done
    echo ""
    echo -e "$(vigil_text "${GREEN}✅ $_ok partition(s) montée(s), $_fail échec(s) sous /stockage/$SELECTED_DEVICE/${NC}" "${GREEN}✅ $_ok partition(s) mounted, $_fail failure(s) under /stockage/$SELECTED_DEVICE/${NC}")"
    [ "${VIGIL_QT_STORAGE:-}" = "1" ] && [ "$_fail" -gt 0 ] && ERRORS=$((_fail + ERRORS))
    log_action "mount_whole_stockage" "/dev/$SELECTED_DEVICE" "/stockage/$SELECTED_DEVICE" "success" "$_ok partition(s) montée(s), $_fail échec(s)"
else
    # Montage d'un device unique (partition ou disque sans table)
    DEVICE_PATH="/dev/$SELECTED_DEVICE"
    _enc=$(_is_encrypted "$DEVICE_PATH")
    if [ -n "$_enc" ]; then
        echo -e "$(vigil_text "${RED}❌ Ce périphérique est chiffré ($_enc).${NC}" "${RED}❌ This device is encrypted ($_enc).${NC}")"
        echo -e "$(vigil_text "${YELLOW}Utilisez un outil de déchiffrement avant de continuer.${NC}" "${YELLOW}Use a decryption tool before continuing.${NC}")"
        log_action "mount_attempt_stockage" "$DEVICE_PATH" "/stockage" "failed" "Périphérique chiffré ($_enc)"
        ERRORS=$((ERRORS + 1))
        final_pause
        exit 1
    fi
    MOUNT_POINT="/stockage/$SELECTED_DEVICE"
    echo -e "$(vigil_text "${YELLOW}Montage de ${GREEN}$DEVICE_PATH${YELLOW} dans $MOUNT_POINT...${NC}" "${YELLOW}Mounting ${GREEN}$DEVICE_PATH${YELLOW} at $MOUNT_POINT...${NC}")"
    if ! _mount_single_rw "$DEVICE_PATH" "$MOUNT_POINT"; then
        ERRORS=$((ERRORS + 1))
        final_pause
        exit 1
    fi
    mounted_count=1
fi

# Vérifier le périphérique choisi, sans confondre état absent et RW.
RO_CHECK=$(lsblk -dno RO -- "$selected" 2>/dev/null) || RO_CHECK=
case "$RO_CHECK" in
    0)
        if [ "$mounted_count" -gt 0 ] && [ "$ERRORS" -eq 0 ]; then
            echo -e "$(vigil_text "${GREEN}✅ Montage confirmé en lecture/écriture.${NC}" "${GREEN}✅ Read/write mount verified.${NC}")"
        fi
        ;;
    1)
        echo -e "$(vigil_text "${RED}❌ Le périphérique est en lecture seule (RO=1).${NC}" "${RED}❌ The device is read-only (RO=1).${NC}")"
        log_action "mount_stockage_ro_warn" "$selected" "$STOCKAGE_DIR" "warning" "Montage en lecture seule malgré options rw"
        ;;
    *)
        echo "$(vigil_text 'État bloc final non vérifiable.' 'Final block-device state could not be verified.')" >&2
        log_action "mount_stockage_ro_warn" "$selected" "$STOCKAGE_DIR" "warning" "État bloc final non vérifiable"
        ;;
esac
if [ "$mounted_count" -eq 0 ]; then
    echo "$(vigil_text 'Aucun volume monté sous /stockage.' 'No volume mounted under /stockage.')" >&2
fi
if [ "${VIGIL_QT_STORAGE:-0}" = 1 ] && [ "$ERRORS" -eq 0 ] &&
   { [ "$RO_CHECK" != 0 ] || [ "$mounted_count" -eq 0 ]; }; then
    ERRORS=1
fi

if [ "${VIGIL_STEP_WORKFLOW:-0}" = 1 ]; then
    if [ "${RO_CHECK:-}" = 0 ] && [ "$mounted_count" -gt 0 ] && [ "$ERRORS" -eq 0 ]; then
        vigil_workflow_step 6 ok
    else
        vigil_workflow_step 6 partial
    fi
    storage_summary=$(jq -cn --argjson count "$mounted_count" --argjson errors "$ERRORS" \
        --arg label "$(vigil_text 'Supports montés' 'Media mounted')" --arg error_label "$(vigil_text Erreurs Errors)" \
        '{version:1,type:"workflow-summary",rows:[[$label,$count],[$error_label,$errors]]}') &&
        vigil_render_service_send "$storage_summary" || true
elif [ "${VIGIL_QT_STORAGE:-0}" != 1 ]; then
    vigil_operation_result "$(vigil_text 'VIGIL / BILAN STOCKAGE' 'VIGIL / STORAGE RESULT')" \
        Source "$selected" Destination /stockage \
        "$(vigil_text 'Échecs de partition' 'Partition failures')" "${_fail:-0}" \
        "$(vigil_text 'Indicateur bloc RO' 'Block RO flag')" "${RO_CHECK:-—}" \
        "$(vigil_text Erreurs Errors)" "$ERRORS"
fi
final_pause
exit 0
