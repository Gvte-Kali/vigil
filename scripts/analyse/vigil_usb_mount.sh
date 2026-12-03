#!/bin/bash
export VIGIL_VISUAL_PANELS=1
set -uo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"

. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-terminal.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-triage.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-ops.sh"
vigil_device_begin

print_banner() {
    vigil_logo
}
# --- Vérifier qu'un utilisateur (obligatoire) et un projet sont actifs ---
# --- Contexte actif (utilisateur + projet) : non bloquant pour le montage ---
# Le montage est une opération matérielle utilitaire : elle doit rester
# possible même sans utilisateur/projet actifs. Si un contexte existe, on
# l'utilise pour tracer l'action dans la chaîne de custody ; sinon, on monte
# quand même et on n'écrit pas de log.
VIGIL_BASE="${VIGIL_BASE:-/opt/vigil}"
VIGIL_DATA_DIR="${VIGIL_DATA_DIR:-$VIGIL_BASE/data}"
USB_LISTS_DIR="$VIGIL_DATA_DIR/usb"
USB_WHITELIST_FILE="$USB_LISTS_DIR/whitelist.txt"
USB_BLACKLIST_FILE="$USB_LISTS_DIR/blacklist.txt"
mkdir -p "$USB_LISTS_DIR" 2>/dev/null || true
touch "$USB_WHITELIST_FILE" "$USB_BLACKLIST_FILE" 2>/dev/null || true
ACTIVE_PROJECT_FILE="$VIGIL_BASE/data/active_project"
ACTIVE_USER_FILE="$VIGIL_BASE/data/active_user"
PROJECTS_DIR="$VIGIL_BASE/data/projects"
CONFIG_FILE="${VIGIL_DATA_DIR:-$VIGIL_BASE/data}/config/system.json"

ERRORS=0
TRIAGE_STARTED=$SECONDS

ACTIVE_USER="(no-user)"
[ -f "$ACTIVE_USER_FILE" ] && ACTIVE_USER=$(cat "$ACTIVE_USER_FILE" 2>/dev/null)
[ -n "${VIGIL_LEGACY_CASE_DIR:-}" ] && ACTIVE_USER="${VIGIL_ACTIVE_USER:-}"
[ -z "$ACTIVE_USER" ] && ACTIVE_USER="(no-user)"

ACTIVE_PROJECT="(no-project)"
[ -f "$ACTIVE_PROJECT_FILE" ] && ACTIVE_PROJECT=$(cat "$ACTIVE_PROJECT_FILE" 2>/dev/null || echo "")
[ -n "${VIGIL_LEGACY_CASE_DIR:-}" ] && ACTIVE_PROJECT="${VIGIL_LEGACY_PROJECT:-}"
[ -z "$ACTIVE_PROJECT" ] && ACTIVE_PROJECT="(no-project)"

ACTIVE_ENTITY="(non configuree)"
if [ -f "$CONFIG_FILE" ] && command -v jq >/dev/null 2>&1; then
    ACTIVE_ENTITY=$(jq -r '.entity_name // empty' "$CONFIG_FILE" 2>/dev/null || echo "")
    [ -z "$ACTIVE_ENTITY" ] && ACTIVE_ENTITY="(non configuree)"
fi

PROJECT_TEE=(sudo tee)
if [ -n "${VIGIL_LEGACY_CASE_DIR:-}" ]; then
    PROJECT_TEE=(tee)
    PROJECT_LOG_DIR="$VIGIL_LEGACY_CASE_DIR"
elif [ "$ACTIVE_PROJECT" = "(no-project)" ]; then
    PROJECT_LOG_DIR="/tmp"
else
    PROJECT_LOG_DIR="$PROJECTS_DIR/$ACTIVE_PROJECT"
fi
INTEGRITY_DIR="${VIGIL_INTEGRITY_DIR:-$PROJECT_LOG_DIR}"
mkdir -p -m 0700 -- "$INTEGRITY_DIR" || exit 1


# --- Compteur d'erreurs global et pause finale ---
# final_pause() s'assure que le terminal (Konsole) ne se ferme jamais sans
# que l'utilisateur ait lu le message d'erreur final.
final_pause() {
    echo ""
    if [ "$ERRORS" -gt 0 ]; then
        echo -e "$(vigil_text "${RED}❌ Script terminé avec $ERRORS erreur(s).${NC}" "${RED}❌ Script finished with $ERRORS error(s).${NC}")"
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        read -r
        exit 1
    else
        echo -e "$(vigil_text "${GREEN}✅ Script terminé sans erreur.${NC}" "${GREEN}✅ Script finished without errors.${NC}")"
    fi
}

# error_exit : affiche un message d'erreur, incrémente le compteur et pause.
# Ne quitte PAS brutalement : l'utilisateur garde la main sur le terminal.
fail() {
    echo -e "${RED}❌ $1${NC}"
    ERRORS=$((ERRORS + 1))
    final_pause
    exit 1
}

# --- Fonction pour logger ---
log_action() {
    local action="$1"
    local device="$2"
    local file_path="$3"
    local status="$4"
    local message="$5"

    # Chasse (recherche de menaces) : chaque evenement est journalise dans
    # hunt/chain_of_custody.json (section custody du rapport consolide),
    # meme sans projet. VIGIL_HUNT_CUSTODY est exporte par la chasse.
    if [ -n "${VIGIL_HUNT_CUSTODY:-}" ]; then
        local timestamp
        timestamp=$(date +"%Y-%m-%dT%H:%M:%S.%6NZ")
        local _user="$ACTIVE_USER"
        [ -n "${VIGIL_ACTIVE_USER:-}" ] && _user="$VIGIL_ACTIVE_USER"
        if command -v jq >/dev/null 2>&1; then
            jq -c -n \
                --arg timestamp "$timestamp" \
                --arg user "$_user" \
                --arg action "$action" \
                --arg status "$status" \
                --arg message "$message" \
                --arg device "$device" \
                '{timestamp: $timestamp, user: $user, action: $action,
                  status: $status, message: $message, device: $device}' \
                >> "$VIGIL_HUNT_CUSTODY" 2>/dev/null || true
        else
            printf '{"timestamp":"%s","user":"%s","action":"%s","status":"%s","message":"%s"}\n' \
                "$timestamp" "$_user" "$action" "$status" "$message" \
                >> "$VIGIL_HUNT_CUSTODY" 2>/dev/null || true
        fi
    fi
    # Sans utilisateur ni projet actif, pas de chaîne de custody projet.
    [ "$ACTIVE_USER" = "(no-user)" ] && return
    [ "$ACTIVE_PROJECT" = "(no-project)" ] && return

    local timestamp=$(date +"%Y-%m-%dT%H:%M:%S.%6NZ")
    local log_entry="[$timestamp] User:$ACTIVE_USER | Entity:$ACTIVE_ENTITY | Project:$ACTIVE_PROJECT | Action:$action | Device:$device | File:$file_path | Status:$status | Message:$message"

    echo "$log_entry" | "${PROJECT_TEE[@]}" -a "$PROJECT_LOG_DIR/chain_of_custody.log" > /dev/null 2>&1 || true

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
        | "${PROJECT_TEE[@]}" -a "$PROJECT_LOG_DIR/actions.log" > /dev/null 2>&1 || true
    fi
}

# --- Lister les points de montage réels sous /investigation (récursif) ---
# Les montages multi-partitions sont imbriqués (/investigation/<disk>/<part>),
# donc un simple `find -maxdepth 1` ne les détecte pas. /proc/mounts est la
# source de vérité du noyau : fichier texte listant tous les montages du
# namespace courant, sans dépendre d'aucune commande externe. On lit le
# 2e champ (point de montage) des lignes sous /investigation, puis on trie
# du plus profond au moins profond afin de démonter les enfants avant les
# parents (sinon umount renvoie "target busy"). Fallback lsblk (qui lit
# /sys) si /proc/mounts est vide pour une raison inattendue.
list_mounts_under_investigation() {
    vigil_mounts_in_zone /investigation
}

# Créer les dossiers de logs et d'investigation s'ils n'existent pas
mkdir -p "$PROJECT_LOG_DIR" 2>/dev/null || {
    echo -e "$(vigil_text "${RED}❌ Impossible de créer $PROJECT_LOG_DIR${NC}" "${RED}❌ Unable to create $PROJECT_LOG_DIR${NC}")"
    echo -e "$(vigil_text "${YELLOW}    Vérifiez les droits d'écriture sur $VIGIL_BASE/data/projects/${NC}" "${YELLOW}    Check write permissions on $VIGIL_BASE/data/projects/${NC}")"
    ERRORS=$((ERRORS + 1))
    final_pause
    exit 1
}
if [ ! -e /investigation ] && [ ! -L /investigation ]; then
    sudo mkdir -m 0755 -- /investigation || fail "$(vigil_text "Impossible de créer /investigation." "Unable to create /investigation.")"
fi
[ "$(realpath -e -- /investigation)" = /investigation ] &&
    [ "$(stat -c '%u:%a' -- /investigation)" = 0:755 ] ||
    fail "$(vigil_text "/investigation doit être un répertoire réel root:root 0755." "/investigation must be a real root:root 0755 directory.")"

# --- Vérifications des privilèges et dépendances ---
if [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null; then
    echo -e "$(vigil_text "${YELLOW}⚠️  Ce script nécessite des privilèges root pour monter les périphériques.${NC}" "${YELLOW}⚠️  Root privileges are required to mount devices.${NC}")"
    echo -e "$(vigil_text "${YELLOW}    Vérifiez la configuration sudo de l'utilisateur courant.${NC}" "${YELLOW}    Check the current user's sudo configuration.${NC}")"
fi

echo -e "$(vigil_text "${BLUE}=== Vérification des dépendances ===${NC}" "${BLUE}=== Checking dependencies ===${NC}")"
MISSING_DEPS=0
for cmd in lsblk mount find sha256sum; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo -e "$(vigil_text "${RED}❌ Outil requis absent : $cmd${NC}" "${RED}❌ Required tool missing: $cmd${NC}")"
        MISSING_DEPS=$((MISSING_DEPS + 1))
    fi
done
# Outils optionnels (avertissement seulement)
for cmd in jq cryptsetup clamscan jmtpfs eject blockdev; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo -e "$(vigil_text "${YELLOW}⚠️  Outil optionnel absent : $cmd (certaines fonctionnalités seront désactivées)${NC}" "${YELLOW}⚠️  Optional tool missing: $cmd (some features will be unavailable)${NC}")"
    fi
done

if [ "$MISSING_DEPS" -gt 0 ]; then
    fail "$(vigil_text "Dépendances obligatoires manquantes ($MISSING_DEPS). Installez-les avant de continuer." "Required dependencies missing ($MISSING_DEPS). Install them before continuing.")"
fi


# --- Nettoyer l'écran ---
clear
print_banner
# L’opérateur transmis par la GUI ou la chasse est prioritaire.
ACTIVE_USER="${VIGIL_ACTIVE_USER:-$ACTIVE_USER}"
printf '%b%s%b\n' "$BLUE" "$(vigil_text "Projet :" "Project:") $ACTIVE_PROJECT | $(vigil_text "Entité :" "Entity:") $ACTIVE_ENTITY | $(vigil_text "Utilisateur :" "Operator:") $ACTIVE_USER" "$NC"
echo ""

# Never replace a mounted resource implicitly.
existing_mounts=$(list_mounts_under_investigation) || fail "$(vigil_text "État de /investigation non vérifiable." "Unable to verify /investigation mount status.")"
[ -z "$existing_mounts" ] || fail "$(vigil_text "Démontez d’abord les supports déjà présents dans /investigation." "Unmount existing media under /investigation first.")"

# Nettoyage des dossiers vides résiduels
while IFS= read -r -d '' dir; do
    [ -d "$dir" ] && [ -z "$(ls -A "$dir" 2>/dev/null)" ] && sudo rmdir "$dir" 2>/dev/null
done < <(find /investigation -mindepth 1 -depth -type d -print0 2>/dev/null)

echo -e "${GREEN}✅ $(vigil_text "Nettoyage initial terminé." "Initial cleanup complete.")${NC}"
# --- Triage USB commun ---
TRIAGE_DIR=$(mktemp -d -t "vigil_triage_XXXXXXXX") || exit 1
trap 'rm -rf -- "$TRIAGE_DIR"' EXIT

finish_mount_triage() {
    local new_count=$TRIAGE_NEW_COUNT blocked=$TRIAGE_BLOCKED unblockable=$TRIAGE_UNBLOCKABLE
    local _dsk _usb_storage_count
    # Si le SEUL périphérique apparu est un clavier suspect bloqué, il n'y a
    # rien à monter : le rapport PDF de triage vient d'être généré, on
    # termine proprement le script. Garde : si un périphérique de stockage
    # est par ailleurs présent (ex. clé restée branchée pendant la
    # baseline), on continue normalement.
    # Compter les disques de stockage USB en excluant les périphériques
    # bloqués au triage (un ducky peut exposer une partition stockage :
    # elle ne doit pas justifier la poursuite du script). Le port USB de
    # chaque disque est résolu via /sys/block/<nom>.
    _usb_storage_count=0
    while IFS= read -r _dsk; do
        [ -z "$_dsk" ] && continue
        triage_disk_blocked "${_dsk##*/}" && continue
        _usb_storage_count=$((_usb_storage_count + 1))
    done < <(lsblk -rpn -o NAME,TYPE,TRAN,RM 2>/dev/null \
        | awk '$2=="disk" && ($3=="usb" || $4=="1") {print $1}')
    _usb_storage_count=${_usb_storage_count:-0}
    if [ "$HID_ALERT_COUNT" -gt 0 ] \
       && [ "$new_count" -eq "$HID_ALERT_COUNT" ] \
       && [ "$blocked" -gt 0 ] \
       && [ "$unblockable" -eq 0 ] \
       && [ "$_usb_storage_count" -eq 0 ]; then
        echo ""
        echo -e "$(vigil_text "${RED}${BOLD}🚨 Le seul périphérique détecté est un clavier suspect (bloqué).${NC}" "${RED}${BOLD}🚨 The only detected device is a suspicious keyboard (blocked).${NC}")"
        echo -e "$(vigil_text "${RED}Il ne peut pas être monté ni analysé : débranchez-le et jugez ${NC}" "${RED}It cannot be mounted or analyzed: disconnect it and decide${NC}")"
        echo -e "$(vigil_text "${RED}s'il s'agit d'un clavier de travail (relancez alors le script).${NC}" "${RED}whether this is a trusted work keyboard (then restart the script).${NC}")"
        if [ -n "${VIGIL_MOUNT_TRIAGE_JSON_OUT:-}" ]; then
            echo -e "$(vigil_text "${GREEN}Le triage est consolidé dans le rapport final (recherche de menaces).${NC}" "${GREEN}Triage is included in the final threat-hunting report.${NC}")"
        else
            echo -e "$(vigil_text "${GREEN}Le rapport PDF de triage a été généré (rapport_usbhid_*).${NC}" "${GREEN}The USB triage PDF has been generated (rapport_usbhid_*).${NC}")"
        fi
        log_action "usb_triage_end" "" "$after_file" "alert" "Fin du montage : seul périphérique détecté = clavier suspect bloqué"
        END_AFTER_TRIAGE=1
        return 0
    fi
    # Même logique pour un périphérique BLACKLISTÉ : bloqué (authorized=0),
    # il n'apparaît plus dans lsblk — rien à monter ni analyser.
    if [ "$BL_COUNT" -gt 0 ] \
       && [ "$new_count" -eq "$BL_COUNT" ] \
       && [ "$_usb_storage_count" -eq 0 ]; then
        echo ""
        echo -e "$(vigil_text "${RED}${BOLD}🚨 Le seul périphérique détecté est BLACKLISTÉ (bloqué).${NC}" "${RED}${BOLD}🚨 The only detected device is DENYLISTED (blocked).${NC}")"
        echo -e "$(vigil_text "${RED}Il ne peut pas être monté ni analysé. Pour l'autoriser à nouveau,${NC}" "${RED}It cannot be mounted or analyzed. To allow it again,${NC}")"
        echo -e "$(vigil_text "${RED}retirez-le de la blacklist (Accueil > Configuration > Périphériques USB).${NC}" "${RED}remove it from the denylist (Home > Configuration > USB devices).${NC}")"
        if [ -n "${VIGIL_MOUNT_TRIAGE_JSON_OUT:-}" ]; then
            echo -e "$(vigil_text "${GREEN}Le triage est consolidé dans le rapport final (recherche de menaces).${NC}" "${GREEN}Triage is included in the final threat-hunting report.${NC}")"
        else
            echo -e "$(vigil_text "${GREEN}Le rapport PDF de triage a été généré (rapport_usbhid_*).${NC}" "${GREEN}The USB triage PDF has been generated (rapport_usbhid_*).${NC}")"
        fi
        log_action "usb_triage_end" "" "$after_file" "alert" "Fin du montage : seul périphérique détecté = blacklisté bloqué"
        END_AFTER_TRIAGE=1
        return 0
    fi
}

END_AFTER_TRIAGE=0
if [ -n "${VIGIL_DEVICE_SELECTION:-}" ]; then
    HID_BLOCKED_PORTS=()
    HID_LISTING=()
    HID_ALERT_COUNT=0
    HID_PROTECTED_COUNT=0
else
if ! run_usb_triage; then
    echo -e "${YELLOW}$(vigil_text "Annulé." "Cancelled.")${NC}"
    exit 0
fi
finish_mount_triage
if [ "$END_AFTER_TRIAGE" -eq 1 ]; then
    final_pause
    exit 0
fi


# The inventory follows USB triage directly. Only newly connected, validated
# USB block devices are mountable in interactive mode.
VIGIL_TRIAGE_REQUIRE_NEW=1
fi

detect_usb_devices || fail "$(vigil_text 'Impossible de relever les périphériques de stockage.' 'Unable to inventory storage devices.')"
record_triage_choice() {
    local output="${VIGIL_MOUNT_TRIAGE_JSON_OUT:-}"
    [ -n "$output" ] && [ -f "$output" ] || return 0
    jq --arg port "$1" --arg state "$2" --arg access "$3" '
        .selection_version = 1 |
        (.devices[] | select(.port == $port)) |= (
            if $state == "mounted" or $state == "incomplete" then
                .operations = ((.operations // []) + [{device: $access, result: $state}]) |
                .selection_state = (if any(.operations[]; .result == "incomplete") then "incomplete" else "mounted" end)
            else .selection_state = $state end |
            if $access == "" then . else .access = ((.access // []) + [$access] | unique) end
        )
    ' "$output" > "$TRIAGE_DIR/selection.json" &&
        mv -- "$TRIAGE_DIR/selection.json" "$output"
}
if [ "${VIGIL_TRIAGE_REQUIRE_NEW:-0}" = 1 ]; then
    declare -A eligible_ports=() supported_paths=()
    unsupported_count=0
    blocked_count=0
    for entry in "${USB_DEVICES[@]}"; do
        IFS='|' read -r kind name size model _ _ _ parent <<< "$entry"
        if port=$(usb_disk_port "${parent:-$name}"); then
            eligible_ports[$port]=1
            supported_paths[$port]="${supported_paths[$port]:-} /dev/$name"
            record_triage_choice "$port" available "/dev/$name"
        fi
    done
    TRIAGE_DEVICE_DETAILS=""
    if ! vigil_triage_live; then printf '\n%s\n' "$(vigil_text 'Nouveaux périphériques USB' 'New USB devices')"; fi
    while IFS='|' read -r busdev port vid pid mfr prod ser; do
        if [ -n "${eligible_ports[$port]:-}" ]; then
            detail="$port · $mfr $prod · ${ser:-—} · ${supported_paths[$port]}"
            TRIAGE_DEVICE_DETAILS+="$detail"
            continue
        fi
        reason=$(vigil_text 'Accès compatible non confirmé' 'No verified supported access')
        state=unsupported
        if triage_port_blocked "$port"; then
            reason=$(vigil_text 'Bloqué par le triage' 'Blocked by triage')
            state=blocked
        elif grep -qlx 06 "/sys/bus/usb/devices/$port"/"$port":*/bInterfaceClass 2>/dev/null; then
            reason=$(vigil_text 'Interface image : accès MTP/PTP non vérifié' 'Still-image interface: MTP/PTP access not verified')
        fi
        if [ "$state" = blocked ]; then
            blocked_count=$((blocked_count + 1))
        else
            unsupported_count=$((unsupported_count + 1))
        fi
        detail="$port · $mfr $prod · ${ser:-—} · $reason"
        TRIAGE_DEVICE_DETAILS+="$detail"
        record_triage_choice "$port" "$state" ""
        log_action "usb_selection" "" "$port" "excluded" "$reason"
    done < "$TRIAGE_DIR/usb_new.txt"
    TRIAGE_COMPATIBILITY="$(vigil_text Compatibles Compatible): ${#eligible_ports[@]} · $(vigil_text Bloqués Blocked): $blocked_count · $(vigil_text 'Non pris en charge' Unsupported): $unsupported_count"
    if ! vigil_triage_live; then printf '%s\n' "$TRIAGE_COMPATIBILITY"; fi
fi

    _case_lock_block_ro() {
        local dev="$1"
        if ! sudo blockdev --setro "$dev" ||
           [ "$(sudo blockdev --getro "$dev")" != "1" ]; then
            echo "$(vigil_text "Montage refusé : lecture seule au niveau bloc non confirmée pour $dev." "Mount refused: block-level read-only mode could not be confirmed for $dev.")"
            log_action "set_ro" "$dev" "" "failed" "Protection bloc RO non confirmée"
            return 1
        fi
        echo "$(vigil_text "Lecture seule au niveau bloc confirmée : $dev" "Block-level read-only mode confirmed: $dev")"
        log_action "set_ro" "$dev" "" "success" "Protection bloc RO confirmée"
    }

    _case_lock_disk_ro() {
        local disk="$1" mountpoints
        if [ "$(lsblk -dnro TYPE -- "$disk")" != "disk" ] ||
           ! mountpoints=$(lsblk -nr -o MOUNTPOINTS -- "$disk") ||
           [[ "$mountpoints" =~ [^[:space:]] ]]; then
            echo "$(vigil_text "Montage refusé : disque $disk déjà utilisé ou absence de montage non vérifiable." "Mount refused: disk $disk is already in use or its mount status cannot be verified.")"
            log_action "set_ro" "$disk" "" "failed" "Disque parent non vérifié ou déjà monté"
            return 1
        fi
        _case_lock_block_ro "$disk"
    }

    # --- Helper : montage lecture seule d'un device dans un point de montage ---
    # Renvoie 0 si OK, 1 si échec. Affiche le détail et log la custody.
    _mount_single_ro() {
        local dev="$1" mnt="$2"
        local fstype mount_opts ro_check

        [ ! -e "$mnt" ] && [ ! -L "$mnt" ] || return 1
        sudo mkdir -p "$mnt" 2>/dev/null || {
            echo -e "$(vigil_text "${RED}❌ Impossible de créer le point de montage $mnt.${NC}" "${RED}❌ Cannot create mountpoint $mnt.${NC}")"
            log_action "mkdir_mountpoint" "$dev" "$mnt" "failed" "Échec de la création du répertoire"
            return 1
        }

        if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
            _case_lock_block_ro "$dev" || {
                sudo rmdir "$mnt" 2>/dev/null || true
                return 1
            }
        elif command -v blockdev >/dev/null 2>&1; then
            sudo blockdev --setro "$dev" 2>/dev/null || true
        fi

        fstype=$(lsblk -no FSTYPE "$dev" 2>/dev/null || echo "")
        mount_opts="-o ro,noexec,nosuid,nodev,noatime"
        case "$fstype" in
            fat32|vfat) mount_opts="$mount_opts,utf8=true" ;;
            ext3|ext4)  mount_opts="$mount_opts,noload" ;;
            ufs)        mount_opts="$mount_opts,ufstype=ufs2" ;;
            iso9660)    mount_opts="$mount_opts,unhide" ;;
            btrfs)      mount_opts="$mount_opts,subvolid=0" ;;
        esac

        local mount_rc=0
        vigil_mount_volume /investigation "$dev" "$mnt" $mount_opts || mount_rc=$?
        if [ "$mount_rc" -ne 0 ]; then
            echo -e "$(vigil_text "${RED}❌ Échec du montage de $dev → $mnt${NC}" "${RED}❌ Failed to mount $dev → $mnt${NC}")"
            log_action "mount" "$dev" "$mnt" "failed" "Échec du montage"
            sudo rmdir "$mnt" 2>/dev/null || true
            return 1
        fi

        ro_check=$(lsblk -o RO "$dev" 2>/dev/null | tail -n 1 | awk '{print $1}' || echo "")
        if [ "$ro_check" != "1" ]; then
            echo -e "$(vigil_text "${RED}❌ $dev n'est pas monté en lecture seule !${NC}" "${RED}❌ $dev is not mounted read-only!${NC}")"
            sudo umount "$mnt" 2>/dev/null || true
            sudo rmdir "$mnt" 2>/dev/null || true
            if [ "${VIGIL_CASE_CENSUS:-0}" != "1" ]; then
                command -v blockdev >/dev/null 2>&1 && sudo blockdev --setrw "$dev" 2>/dev/null || true
            fi
            log_action "mount" "$dev" "$mnt" "failed" "Périphérique non monté en lecture seule"
            return 1
        fi

        echo -e "${GREEN}✅ ${NC}${BOLD}$dev${NC}${GREEN} → $mnt${NC}"
        log_action "mount" "$dev" "$mnt" "success" "Périphérique monté en lecture seule"
        return 0
    }

    # --- Helper : vérification chiffrement LUKS/BitLocker sur un device ---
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

    # --- Helper : calcul du hash SHA-256 d'un point de montage ---
    _compute_hash() {
        local dev="$1" mnt="$2" tag="$3"
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
            python3 "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" defer "$mnt" "$INTEGRITY_DIR" || return 1
            echo "$(vigil_text "SHA-256 global différé : montage rapide, sans empreinte complète." "Whole-volume SHA-256 deferred: fast mount without full fingerprint.")"
            log_action "hash_calculation" "$dev" "$mnt" "skipped" "Empreinte complète non calculée (mode rapide)"
            return 0
        fi
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ]; then
            local result
            echo "$(vigil_text "SHA-256 complet : progression dans ce terminal." "Full SHA-256: progress displayed in this terminal.")"
            local progress_log status=0
            progress_log=$(mktemp) || return 1
            local python="$VIGIL_BASE/.venv/bin/python"
            [ -x "$python" ] || python=python3
            # Keep live stderr on the terminal; preserve the result separately for custody.
            if [ -t 2 ] && [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" > "$progress_log" || status=$?
                cat -- "$progress_log"
            else
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" 2>&1 | tee "$progress_log"
                status=${PIPESTATUS[0]}
            fi
            result=$(tail -n 1 "$progress_log")
            rm -f -- "$progress_log"
            if [ "$status" -eq 0 ]; then
                log_action "hash_calculation" "$dev" "$mnt" "success" "$result"
            else
                log_action "hash_calculation" "$dev" "$mnt" "warning" "$result"
                return 1
            fi
            return 0
        fi
        echo "Invalid integrity policy" >&2
        return 1
    }

    if [ "$DEVICE_NUM" -eq 0 ]; then
        fail "$(vigil_text 'Aucun stockage USB compatible.' 'No compatible USB storage found.')"
    fi
    if [ -n "${VIGIL_DEVICE_SELECTION:-}" ]; then
        select_device_path "$VIGIL_DEVICE_SELECTION" || fail "$(vigil_text "Périphérique sélectionné indisponible." "Selected device is unavailable.")"
        SELECTED_INDICES=("$SELECTED_INDEX")
    else
        vigil_triage_render 5/7 "$(vigil_text 'Sélection du support' 'Media selection')" vigil_triage_selection_panel "$(vigil_text 'Stockage compatible' 'Compatible storage')"
        TRIAGE_SELECTION_RENDERED=1 select_usb_devices || { final_pause; exit 0; }
        vigil_triage_erase
    fi

    declare -A selected_identities=()
    for index in "${SELECTED_INDICES[@]}"; do
        IFS='|' read -r kind name _ <<< "${USB_DEVICES[$index]}"
        if identity=$(vigil_device_check capture /investigation "/dev/$name"); then
            selected_identities[$index]=$identity
        fi
    done
    mount_status=0
    mounted_any=0
    mount_results=()
    for SELECTED_INDEX in "${SELECTED_INDICES[@]}"; do
    (
        IFS='|' read -r SELECTED_KIND SELECTED_DEVICE SELECTED_SIZE SELECTED_MODEL SELECTED_FSTYPE SELECTED_LABEL SELECTED_PARTTYPE SELECTED_PKNAME <<< "${USB_DEVICES[$SELECTED_INDEX]}"

        if triage_disk_blocked "${SELECTED_PKNAME:-$SELECTED_DEVICE}"; then
            fail "$(vigil_text "Montage refusé : périphérique exclu du triage." "Mount refused: device excluded during triage.")"
        fi

        [ -n "${selected_identities[$SELECTED_INDEX]:-}" ] || exit 1
        if [ "${VIGIL_TRIAGE_REQUIRE_NEW:-0}" = 1 ]; then
            triage_disk_is_new "${SELECTED_PKNAME:-$SELECTED_DEVICE}" || exit 1
        fi
        export VIGIL_DEVICE_IDENTITY="${selected_identities[$SELECTED_INDEX]}"
        vigil_device_check mount /investigation "/dev/$SELECTED_DEVICE" || exit 1

        # --- 5/6. Montage selon le kind d'entrée sélectionnée ---
        mount_stage_panel() {
            vigil_menu_heading "$(vigil_text 'Montage du support' 'Mounting media')"
            vigil_menu_emphasis "/dev/$SELECTED_DEVICE"
            vigil_menu_field "$(vigil_text Destination Destination)" /investigation
            vigil_menu_field "$(vigil_text Intégrité Integrity)" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text "SHA-256 complet" "Full SHA-256")"
            vigil_menu_end
        }
        vigil_triage_render 6/7 "$(vigil_text 'Montage en lecture seule' 'Read-only mounting')" mount_stage_panel
        # Mount diagnostics are not transient: preserve errors and RO verification.
        vigil_triage_release

        if [ "$SELECTED_KIND" = "whole" ]; then
            # Monter toutes les partitions du disque sous /investigation/<disk>/<part>
            echo -e "$(vigil_text "${YELLOW}Montage de toutes les partitions de /dev/$SELECTED_DEVICE...${NC}" "${YELLOW}Mounting all partitions on /dev/$SELECTED_DEVICE...${NC}")"
            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _case_lock_disk_ro "/dev/$SELECTED_DEVICE" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "/dev/$SELECTED_DEVICE" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device (/dev/$SELECTED_DEVICE).${NC}" "${GREEN}✅ Enforced block-device read-only mode (/dev/$SELECTED_DEVICE).${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            fi

            _ok=0; _fail=0
            _parts="${DISK_PARTS["$SELECTED_DEVICE"]:-}"
            for _part in $_parts; do
                _dev="/dev/$_part"; _mnt="/investigation/$SELECTED_DEVICE/$_part"
                _enc=$(_is_encrypted "$_dev")
                if [ -n "$_enc" ]; then
                    echo -e "$(vigil_text "${RED}❌ $_dev est chiffré ($_enc). Ignoré.${NC}" "${RED}❌ $_dev is encrypted ($_enc). Skipped.${NC}")"
                    log_action "mount_attempt" "$_dev" "$_mnt" "failed" "Partition chiffrée ($_enc)"
                    _fail=$((_fail + 1))
                    continue
                fi
                if _mount_single_ro "$_dev" "$_mnt"; then
                    _ok=$((_ok + 1))
                    if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ] || [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
                        _compute_hash "$_dev" "$_mnt" "$_part" || _fail=$((_fail + 1))
                    fi
                else
                    _fail=$((_fail + 1))
                fi
            done

            echo ""
            echo -e "$(vigil_text "${GREEN}✅ $_ok partition(s) montée(s), $_fail échec(s) sous /investigation/$SELECTED_DEVICE/${NC}" "${GREEN}✅ $_ok partition(s) mounted, $_fail failure(s) under /investigation/$SELECTED_DEVICE/${NC}")"
            log_action "mount_whole" "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "success" "$_ok partition(s) montée(s), $_fail échec(s)"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ] && [ "$_ok" -eq 0 ]; then
                exit 1
            fi

            # Hash global du disque (union de toutes les partitions montées)
            if [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "1" ] && [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "deferred" ]; then
                _compute_hash "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "$SELECTED_DEVICE"
            fi

        else
            # Montage d'un device unique (partition ou disque sans table)
            DEVICE_PATH="/dev/$SELECTED_DEVICE"
            _enc=$(_is_encrypted "$DEVICE_PATH")
            if [ -n "$_enc" ]; then
                echo -e "$(vigil_text "${RED}❌ Ce périphérique est chiffré ($_enc).${NC}" "${RED}❌ This device is encrypted ($_enc).${NC}")"
                echo -e "$(vigil_text "${YELLOW}Utilisez un outil de déchiffrement avant de continuer.${NC}" "${YELLOW}Use a decryption tool before continuing.${NC}")"
                log_action "mount_attempt" "$DEVICE_PATH" "/investigation" "failed" "Périphérique chiffré ($_enc)"
                exit 1
            fi

            MOUNT_POINT="/investigation/$SELECTED_DEVICE"
            echo -e "$(vigil_text "${YELLOW}Montage de ${GREEN}$DEVICE_PATH${YELLOW} dans $MOUNT_POINT...${NC}" "${YELLOW}Mounting ${GREEN}$DEVICE_PATH${YELLOW} at $MOUNT_POINT...${NC}")"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _disk="$DEVICE_PATH"
                if [ "$SELECTED_KIND" = "part" ]; then
                    _parent=$(lsblk -dnro PKNAME -- "$DEVICE_PATH")
                    if [ -z "$_parent" ] || [ "$_parent" != "$SELECTED_PKNAME" ]; then
                        echo "$(vigil_text "Montage refusé : disque parent non confirmé pour $DEVICE_PATH." "Mount refused: parent disk could not be confirmed for $DEVICE_PATH.")"
                        exit 1
                    fi
                    _disk="/dev/$_parent"
                fi
                _case_lock_disk_ro "$_disk" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "$DEVICE_PATH" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device.${NC}" "${GREEN}✅ Enforced block-device read-only mode.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            else
                echo -e "$(vigil_text "${YELLOW}⚠️  blockdev non disponible. Montage read-only standard uniquement.${NC}" "${YELLOW}⚠️  blockdev unavailable. Only standard read-only mounting is possible.${NC}")"
            fi

            if ! _mount_single_ro "$DEVICE_PATH" "$MOUNT_POINT"; then
                exit 1
            fi

            _compute_hash "$DEVICE_PATH" "$MOUNT_POINT" "$SELECTED_DEVICE" || exit 3
        fi

        if [ "$SELECTED_KIND" = "whole" ] && [ "$_fail" -ne 0 ]; then
            if [ "$_ok" -gt 0 ]; then exit 3; fi
            exit 1
        fi
        exit 0
    )
    result=$?
    IFS='|' read -r kind name size model _ _ _ parent <<< "${USB_DEVICES[$SELECTED_INDEX]}"
    port=$(usb_disk_port "${parent:-$name}") || port=
    case "$result" in
        0) mount_results+=("/dev/$name · $(vigil_text 'Montage RO confirmé' 'RO mount confirmed')") ;;
        3) mount_results+=("/dev/$name · $(vigil_text 'Montage ou intégrité partiels' 'Partial mount or integrity')") ;;
        *) mount_results+=("/dev/$name · $(vigil_text 'Échec ou refus' 'Failed or refused')") ;;
    esac
    if [ "$result" -eq 0 ]; then
        mounted_any=1
        [ -z "$port" ] || record_triage_choice "$port" mounted "/dev/$name"
        log_action "usb_selection" "/dev/$name" "/investigation" "success" "Montage RO confirmé"
    else
        log_action "usb_selection" "/dev/$name" "/investigation" "failed" "Montage RO incomplet ou refusé"
        mount_status=1
        if [ "$result" -eq 3 ]; then mounted_any=1; fi
        [ -z "$port" ] || record_triage_choice "$port" incomplete "/dev/$name"
    fi
    done
    if [ "$mount_status" -ne 0 ] && [ "$mounted_any" -eq 1 ]; then mount_status=3; fi
    mount_result_panel() {
    vigil_menu_heading "$(vigil_text 'Résumé du triage et du montage' 'Triage and mount summary')"
    if [ "$mount_status" -eq 0 ] && [ "$mounted_any" -eq 1 ]; then
        vigil_menu_badge '1;92' RO "$(vigil_text 'Montage terminé' 'Mount completed')"
    else
        vigil_menu_badge '1;93' '!' "$(vigil_text 'Montage incomplet ou refusé' 'Mount incomplete or refused')"
    fi
    for entry in "${mount_results[@]}"; do
        vigil_menu_row '1;39' '' "$entry"
    done
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "${TRIAGE_NEW_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Alertes HID' 'HID alerts')" "${HID_ALERT_COUNT:-0}"
    vigil_menu_field "$(vigil_text 'Échecs du blocage' 'Blocking failures')" "${TRIAGE_UNBLOCKABLE:-—}"
    vigil_menu_field "$(vigil_text 'Politique d’intégrité' 'Integrity policy')" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text 'SHA-256 complet' 'Full SHA-256')"
    vigil_menu_field "$(vigil_text Durée Duration)" "$((SECONDS-TRIAGE_STARTED)) s"
    vigil_menu_end
    }
    vigil_triage_render 7/7 "$(vigil_text 'Résultat du montage' 'Mount result')" mount_result_panel
    vigil_triage_release
    final_pause
    exit "$mount_status"
\n'
            if ! vigil_triage_live; then printf '%s\n' "$detail"; fi
            continue
        fi
        reason=$(vigil_text 'Accès compatible non confirmé' 'No verified supported access')
        state=unsupported
        if triage_port_blocked "$port"; then
            reason=$(vigil_text 'Bloqué par le triage' 'Blocked by triage')
            state=blocked
        elif grep -qlx 06 "/sys/bus/usb/devices/$port"/"$port":*/bInterfaceClass 2>/dev/null; then
            reason=$(vigil_text 'Interface image : accès MTP/PTP non vérifié' 'Still-image interface: MTP/PTP access not verified')
        fi
        if [ "$state" = blocked ]; then
            blocked_count=$((blocked_count + 1))
        else
            unsupported_count=$((unsupported_count + 1))
        fi
        printf '%s · %s %s · %s · %s\n' "$port" "$mfr" "$prod" "${ser:-—}" "$reason"
        record_triage_choice "$port" "$state" ""
        log_action "usb_selection" "" "$port" "excluded" "$reason"
    done < "$TRIAGE_DIR/usb_new.txt"
    printf '%s: %s · %s: %s · %s: %s\n' "$(vigil_text 'Compatibles' 'Compatible')" "${#eligible_ports[@]}" \
        "$(vigil_text 'Bloqués' 'Blocked')" "$blocked_count" \
        "$(vigil_text 'Non pris en charge' 'Unsupported')" "$unsupported_count"
fi

    _case_lock_block_ro() {
        local dev="$1"
        if ! sudo blockdev --setro "$dev" ||
           [ "$(sudo blockdev --getro "$dev")" != "1" ]; then
            echo "$(vigil_text "Montage refusé : lecture seule au niveau bloc non confirmée pour $dev." "Mount refused: block-level read-only mode could not be confirmed for $dev.")"
            log_action "set_ro" "$dev" "" "failed" "Protection bloc RO non confirmée"
            return 1
        fi
        echo "$(vigil_text "Lecture seule au niveau bloc confirmée : $dev" "Block-level read-only mode confirmed: $dev")"
        log_action "set_ro" "$dev" "" "success" "Protection bloc RO confirmée"
    }

    _case_lock_disk_ro() {
        local disk="$1" mountpoints
        if [ "$(lsblk -dnro TYPE -- "$disk")" != "disk" ] ||
           ! mountpoints=$(lsblk -nr -o MOUNTPOINTS -- "$disk") ||
           [[ "$mountpoints" =~ [^[:space:]] ]]; then
            echo "$(vigil_text "Montage refusé : disque $disk déjà utilisé ou absence de montage non vérifiable." "Mount refused: disk $disk is already in use or its mount status cannot be verified.")"
            log_action "set_ro" "$disk" "" "failed" "Disque parent non vérifié ou déjà monté"
            return 1
        fi
        _case_lock_block_ro "$disk"
    }

    # --- Helper : montage lecture seule d'un device dans un point de montage ---
    # Renvoie 0 si OK, 1 si échec. Affiche le détail et log la custody.
    _mount_single_ro() {
        local dev="$1" mnt="$2"
        local fstype mount_opts ro_check

        [ ! -e "$mnt" ] && [ ! -L "$mnt" ] || return 1
        sudo mkdir -p "$mnt" 2>/dev/null || {
            echo -e "$(vigil_text "${RED}❌ Impossible de créer le point de montage $mnt.${NC}" "${RED}❌ Cannot create mountpoint $mnt.${NC}")"
            log_action "mkdir_mountpoint" "$dev" "$mnt" "failed" "Échec de la création du répertoire"
            return 1
        }

        if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
            _case_lock_block_ro "$dev" || {
                sudo rmdir "$mnt" 2>/dev/null || true
                return 1
            }
        elif command -v blockdev >/dev/null 2>&1; then
            sudo blockdev --setro "$dev" 2>/dev/null || true
        fi

        fstype=$(lsblk -no FSTYPE "$dev" 2>/dev/null || echo "")
        mount_opts="-o ro,noexec,nosuid,nodev,noatime"
        case "$fstype" in
            fat32|vfat) mount_opts="$mount_opts,utf8=true" ;;
            ext3|ext4)  mount_opts="$mount_opts,noload" ;;
            ufs)        mount_opts="$mount_opts,ufstype=ufs2" ;;
            iso9660)    mount_opts="$mount_opts,unhide" ;;
            btrfs)      mount_opts="$mount_opts,subvolid=0" ;;
        esac

        local mount_rc=0
        vigil_mount_volume /investigation "$dev" "$mnt" $mount_opts || mount_rc=$?
        if [ "$mount_rc" -ne 0 ]; then
            echo -e "$(vigil_text "${RED}❌ Échec du montage de $dev → $mnt${NC}" "${RED}❌ Failed to mount $dev → $mnt${NC}")"
            log_action "mount" "$dev" "$mnt" "failed" "Échec du montage"
            sudo rmdir "$mnt" 2>/dev/null || true
            return 1
        fi

        ro_check=$(lsblk -o RO "$dev" 2>/dev/null | tail -n 1 | awk '{print $1}' || echo "")
        if [ "$ro_check" != "1" ]; then
            echo -e "$(vigil_text "${RED}❌ $dev n'est pas monté en lecture seule !${NC}" "${RED}❌ $dev is not mounted read-only!${NC}")"
            sudo umount "$mnt" 2>/dev/null || true
            sudo rmdir "$mnt" 2>/dev/null || true
            if [ "${VIGIL_CASE_CENSUS:-0}" != "1" ]; then
                command -v blockdev >/dev/null 2>&1 && sudo blockdev --setrw "$dev" 2>/dev/null || true
            fi
            log_action "mount" "$dev" "$mnt" "failed" "Périphérique non monté en lecture seule"
            return 1
        fi

        echo -e "${GREEN}✅ ${NC}${BOLD}$dev${NC}${GREEN} → $mnt${NC}"
        log_action "mount" "$dev" "$mnt" "success" "Périphérique monté en lecture seule"
        return 0
    }

    # --- Helper : vérification chiffrement LUKS/BitLocker sur un device ---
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

    # --- Helper : calcul du hash SHA-256 d'un point de montage ---
    _compute_hash() {
        local dev="$1" mnt="$2" tag="$3"
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
            python3 "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" defer "$mnt" "$INTEGRITY_DIR" || return 1
            echo "$(vigil_text "SHA-256 global différé : montage rapide, sans empreinte complète." "Whole-volume SHA-256 deferred: fast mount without full fingerprint.")"
            log_action "hash_calculation" "$dev" "$mnt" "skipped" "Empreinte complète non calculée (mode rapide)"
            return 0
        fi
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ]; then
            local result
            echo "$(vigil_text "SHA-256 complet : progression dans ce terminal." "Full SHA-256: progress displayed in this terminal.")"
            local progress_log status=0
            progress_log=$(mktemp) || return 1
            local python="$VIGIL_BASE/.venv/bin/python"
            [ -x "$python" ] || python=python3
            # Keep live stderr on the terminal; preserve the result separately for custody.
            if [ -t 2 ] && [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" > "$progress_log" || status=$?
                cat -- "$progress_log"
            else
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" 2>&1 | tee "$progress_log"
                status=${PIPESTATUS[0]}
            fi
            result=$(tail -n 1 "$progress_log")
            rm -f -- "$progress_log"
            if [ "$status" -eq 0 ]; then
                log_action "hash_calculation" "$dev" "$mnt" "success" "$result"
            else
                log_action "hash_calculation" "$dev" "$mnt" "warning" "$result"
                return 1
            fi
            return 0
        fi
        echo "Invalid integrity policy" >&2
        return 1
    }

    if [ "$DEVICE_NUM" -eq 0 ]; then
        fail "$(vigil_text 'Aucun stockage USB compatible.' 'No compatible USB storage found.')"
    fi
    if [ -n "${VIGIL_DEVICE_SELECTION:-}" ]; then
        select_device_path "$VIGIL_DEVICE_SELECTION" || fail "$(vigil_text "Périphérique sélectionné indisponible." "Selected device is unavailable.")"
        SELECTED_INDICES=("$SELECTED_INDEX")
    else
        vigil_triage_render 5/7 "$(vigil_text 'Sélection du support' 'Media selection')" vigil_triage_selection_panel "$(vigil_text 'Stockage compatible' 'Compatible storage')"
        TRIAGE_SELECTION_RENDERED=1 select_usb_devices || { final_pause; exit 0; }
        vigil_triage_erase
    fi

    declare -A selected_identities=()
    for index in "${SELECTED_INDICES[@]}"; do
        IFS='|' read -r kind name _ <<< "${USB_DEVICES[$index]}"
        if identity=$(vigil_device_check capture /investigation "/dev/$name"); then
            selected_identities[$index]=$identity
        fi
    done
    mount_status=0
    mounted_any=0
    mount_results=()
    for SELECTED_INDEX in "${SELECTED_INDICES[@]}"; do
    (
        IFS='|' read -r SELECTED_KIND SELECTED_DEVICE SELECTED_SIZE SELECTED_MODEL SELECTED_FSTYPE SELECTED_LABEL SELECTED_PARTTYPE SELECTED_PKNAME <<< "${USB_DEVICES[$SELECTED_INDEX]}"

        if triage_disk_blocked "${SELECTED_PKNAME:-$SELECTED_DEVICE}"; then
            fail "$(vigil_text "Montage refusé : périphérique exclu du triage." "Mount refused: device excluded during triage.")"
        fi

        [ -n "${selected_identities[$SELECTED_INDEX]:-}" ] || exit 1
        if [ "${VIGIL_TRIAGE_REQUIRE_NEW:-0}" = 1 ]; then
            triage_disk_is_new "${SELECTED_PKNAME:-$SELECTED_DEVICE}" || exit 1
        fi
        export VIGIL_DEVICE_IDENTITY="${selected_identities[$SELECTED_INDEX]}"
        vigil_device_check mount /investigation "/dev/$SELECTED_DEVICE" || exit 1

        # --- 5/6. Montage selon le kind d'entrée sélectionnée ---
        mount_stage_panel() {
            vigil_menu_heading "$(vigil_text 'Montage du support' 'Mounting media')"
            vigil_menu_emphasis "/dev/$SELECTED_DEVICE"
            vigil_menu_field "$(vigil_text Destination Destination)" /investigation
            vigil_menu_field "$(vigil_text Intégrité Integrity)" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text "SHA-256 complet" "Full SHA-256")"
            vigil_menu_end
        }
        vigil_triage_render 6/7 "$(vigil_text 'Montage en lecture seule' 'Read-only mounting')" mount_stage_panel
        # Mount diagnostics are not transient: preserve errors and RO verification.
        vigil_triage_release

        if [ "$SELECTED_KIND" = "whole" ]; then
            # Monter toutes les partitions du disque sous /investigation/<disk>/<part>
            echo -e "$(vigil_text "${YELLOW}Montage de toutes les partitions de /dev/$SELECTED_DEVICE...${NC}" "${YELLOW}Mounting all partitions on /dev/$SELECTED_DEVICE...${NC}")"
            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _case_lock_disk_ro "/dev/$SELECTED_DEVICE" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "/dev/$SELECTED_DEVICE" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device (/dev/$SELECTED_DEVICE).${NC}" "${GREEN}✅ Enforced block-device read-only mode (/dev/$SELECTED_DEVICE).${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            fi

            _ok=0; _fail=0
            _parts="${DISK_PARTS["$SELECTED_DEVICE"]:-}"
            for _part in $_parts; do
                _dev="/dev/$_part"; _mnt="/investigation/$SELECTED_DEVICE/$_part"
                _enc=$(_is_encrypted "$_dev")
                if [ -n "$_enc" ]; then
                    echo -e "$(vigil_text "${RED}❌ $_dev est chiffré ($_enc). Ignoré.${NC}" "${RED}❌ $_dev is encrypted ($_enc). Skipped.${NC}")"
                    log_action "mount_attempt" "$_dev" "$_mnt" "failed" "Partition chiffrée ($_enc)"
                    _fail=$((_fail + 1))
                    continue
                fi
                if _mount_single_ro "$_dev" "$_mnt"; then
                    _ok=$((_ok + 1))
                    if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ] || [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
                        _compute_hash "$_dev" "$_mnt" "$_part" || _fail=$((_fail + 1))
                    fi
                else
                    _fail=$((_fail + 1))
                fi
            done

            echo ""
            echo -e "$(vigil_text "${GREEN}✅ $_ok partition(s) montée(s), $_fail échec(s) sous /investigation/$SELECTED_DEVICE/${NC}" "${GREEN}✅ $_ok partition(s) mounted, $_fail failure(s) under /investigation/$SELECTED_DEVICE/${NC}")"
            log_action "mount_whole" "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "success" "$_ok partition(s) montée(s), $_fail échec(s)"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ] && [ "$_ok" -eq 0 ]; then
                exit 1
            fi

            # Hash global du disque (union de toutes les partitions montées)
            if [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "1" ] && [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "deferred" ]; then
                _compute_hash "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "$SELECTED_DEVICE"
            fi

        else
            # Montage d'un device unique (partition ou disque sans table)
            DEVICE_PATH="/dev/$SELECTED_DEVICE"
            _enc=$(_is_encrypted "$DEVICE_PATH")
            if [ -n "$_enc" ]; then
                echo -e "$(vigil_text "${RED}❌ Ce périphérique est chiffré ($_enc).${NC}" "${RED}❌ This device is encrypted ($_enc).${NC}")"
                echo -e "$(vigil_text "${YELLOW}Utilisez un outil de déchiffrement avant de continuer.${NC}" "${YELLOW}Use a decryption tool before continuing.${NC}")"
                log_action "mount_attempt" "$DEVICE_PATH" "/investigation" "failed" "Périphérique chiffré ($_enc)"
                exit 1
            fi

            MOUNT_POINT="/investigation/$SELECTED_DEVICE"
            echo -e "$(vigil_text "${YELLOW}Montage de ${GREEN}$DEVICE_PATH${YELLOW} dans $MOUNT_POINT...${NC}" "${YELLOW}Mounting ${GREEN}$DEVICE_PATH${YELLOW} at $MOUNT_POINT...${NC}")"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _disk="$DEVICE_PATH"
                if [ "$SELECTED_KIND" = "part" ]; then
                    _parent=$(lsblk -dnro PKNAME -- "$DEVICE_PATH")
                    if [ -z "$_parent" ] || [ "$_parent" != "$SELECTED_PKNAME" ]; then
                        echo "$(vigil_text "Montage refusé : disque parent non confirmé pour $DEVICE_PATH." "Mount refused: parent disk could not be confirmed for $DEVICE_PATH.")"
                        exit 1
                    fi
                    _disk="/dev/$_parent"
                fi
                _case_lock_disk_ro "$_disk" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "$DEVICE_PATH" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device.${NC}" "${GREEN}✅ Enforced block-device read-only mode.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            else
                echo -e "$(vigil_text "${YELLOW}⚠️  blockdev non disponible. Montage read-only standard uniquement.${NC}" "${YELLOW}⚠️  blockdev unavailable. Only standard read-only mounting is possible.${NC}")"
            fi

            if ! _mount_single_ro "$DEVICE_PATH" "$MOUNT_POINT"; then
                exit 1
            fi

            _compute_hash "$DEVICE_PATH" "$MOUNT_POINT" "$SELECTED_DEVICE" || exit 3
        fi

        if [ "$SELECTED_KIND" = "whole" ] && [ "$_fail" -ne 0 ]; then
            if [ "$_ok" -gt 0 ]; then exit 3; fi
            exit 1
        fi
        exit 0
    )
    result=$?
    IFS='|' read -r kind name size model _ _ _ parent <<< "${USB_DEVICES[$SELECTED_INDEX]}"
    port=$(usb_disk_port "${parent:-$name}") || port=
    case "$result" in
        0) mount_results+=("/dev/$name · $(vigil_text 'Montage RO confirmé' 'RO mount confirmed')") ;;
        3) mount_results+=("/dev/$name · $(vigil_text 'Montage ou intégrité partiels' 'Partial mount or integrity')") ;;
        *) mount_results+=("/dev/$name · $(vigil_text 'Échec ou refus' 'Failed or refused')") ;;
    esac
    if [ "$result" -eq 0 ]; then
        mounted_any=1
        [ -z "$port" ] || record_triage_choice "$port" mounted "/dev/$name"
        log_action "usb_selection" "/dev/$name" "/investigation" "success" "Montage RO confirmé"
    else
        log_action "usb_selection" "/dev/$name" "/investigation" "failed" "Montage RO incomplet ou refusé"
        mount_status=1
        if [ "$result" -eq 3 ]; then mounted_any=1; fi
        [ -z "$port" ] || record_triage_choice "$port" incomplete "/dev/$name"
    fi
    done
    if [ "$mount_status" -ne 0 ] && [ "$mounted_any" -eq 1 ]; then mount_status=3; fi
    mount_result_panel() {
    vigil_menu_heading "$(vigil_text 'Résumé du triage et du montage' 'Triage and mount summary')"
    if [ "$mount_status" -eq 0 ] && [ "$mounted_any" -eq 1 ]; then
        vigil_menu_badge '1;92' RO "$(vigil_text 'Montage terminé' 'Mount completed')"
    else
        vigil_menu_badge '1;93' '!' "$(vigil_text 'Montage incomplet ou refusé' 'Mount incomplete or refused')"
    fi
    for entry in "${mount_results[@]}"; do
        vigil_menu_row '1;39' '' "$entry"
    done
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "${TRIAGE_NEW_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Alertes HID' 'HID alerts')" "${HID_ALERT_COUNT:-0}"
    vigil_menu_field "$(vigil_text 'Échecs du blocage' 'Blocking failures')" "${TRIAGE_UNBLOCKABLE:-—}"
    vigil_menu_field "$(vigil_text 'Politique d’intégrité' 'Integrity policy')" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text 'SHA-256 complet' 'Full SHA-256')"
    vigil_menu_field "$(vigil_text Durée Duration)" "$((SECONDS-TRIAGE_STARTED)) s"
    vigil_menu_end
    }
    vigil_triage_render 7/7 "$(vigil_text 'Résultat du montage' 'Mount result')" mount_result_panel
    vigil_triage_release
    final_pause
    exit "$mount_status"
\n'
        if ! vigil_triage_live || [ "$state" = blocked ]; then printf '%s\n' "$detail"; fi
        record_triage_choice "$port" "$state" ""
        log_action "usb_selection" "" "$port" "excluded" "$reason"
    done < "$TRIAGE_DIR/usb_new.txt"
    printf '%s: %s · %s: %s · %s: %s\n' "$(vigil_text 'Compatibles' 'Compatible')" "${#eligible_ports[@]}" \
        "$(vigil_text 'Bloqués' 'Blocked')" "$blocked_count" \
        "$(vigil_text 'Non pris en charge' 'Unsupported')" "$unsupported_count"
fi

    _case_lock_block_ro() {
        local dev="$1"
        if ! sudo blockdev --setro "$dev" ||
           [ "$(sudo blockdev --getro "$dev")" != "1" ]; then
            echo "$(vigil_text "Montage refusé : lecture seule au niveau bloc non confirmée pour $dev." "Mount refused: block-level read-only mode could not be confirmed for $dev.")"
            log_action "set_ro" "$dev" "" "failed" "Protection bloc RO non confirmée"
            return 1
        fi
        echo "$(vigil_text "Lecture seule au niveau bloc confirmée : $dev" "Block-level read-only mode confirmed: $dev")"
        log_action "set_ro" "$dev" "" "success" "Protection bloc RO confirmée"
    }

    _case_lock_disk_ro() {
        local disk="$1" mountpoints
        if [ "$(lsblk -dnro TYPE -- "$disk")" != "disk" ] ||
           ! mountpoints=$(lsblk -nr -o MOUNTPOINTS -- "$disk") ||
           [[ "$mountpoints" =~ [^[:space:]] ]]; then
            echo "$(vigil_text "Montage refusé : disque $disk déjà utilisé ou absence de montage non vérifiable." "Mount refused: disk $disk is already in use or its mount status cannot be verified.")"
            log_action "set_ro" "$disk" "" "failed" "Disque parent non vérifié ou déjà monté"
            return 1
        fi
        _case_lock_block_ro "$disk"
    }

    # --- Helper : montage lecture seule d'un device dans un point de montage ---
    # Renvoie 0 si OK, 1 si échec. Affiche le détail et log la custody.
    _mount_single_ro() {
        local dev="$1" mnt="$2"
        local fstype mount_opts ro_check

        [ ! -e "$mnt" ] && [ ! -L "$mnt" ] || return 1
        sudo mkdir -p "$mnt" 2>/dev/null || {
            echo -e "$(vigil_text "${RED}❌ Impossible de créer le point de montage $mnt.${NC}" "${RED}❌ Cannot create mountpoint $mnt.${NC}")"
            log_action "mkdir_mountpoint" "$dev" "$mnt" "failed" "Échec de la création du répertoire"
            return 1
        }

        if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
            _case_lock_block_ro "$dev" || {
                sudo rmdir "$mnt" 2>/dev/null || true
                return 1
            }
        elif command -v blockdev >/dev/null 2>&1; then
            sudo blockdev --setro "$dev" 2>/dev/null || true
        fi

        fstype=$(lsblk -no FSTYPE "$dev" 2>/dev/null || echo "")
        mount_opts="-o ro,noexec,nosuid,nodev,noatime"
        case "$fstype" in
            fat32|vfat) mount_opts="$mount_opts,utf8=true" ;;
            ext3|ext4)  mount_opts="$mount_opts,noload" ;;
            ufs)        mount_opts="$mount_opts,ufstype=ufs2" ;;
            iso9660)    mount_opts="$mount_opts,unhide" ;;
            btrfs)      mount_opts="$mount_opts,subvolid=0" ;;
        esac

        local mount_rc=0
        vigil_mount_volume /investigation "$dev" "$mnt" $mount_opts || mount_rc=$?
        if [ "$mount_rc" -ne 0 ]; then
            echo -e "$(vigil_text "${RED}❌ Échec du montage de $dev → $mnt${NC}" "${RED}❌ Failed to mount $dev → $mnt${NC}")"
            log_action "mount" "$dev" "$mnt" "failed" "Échec du montage"
            sudo rmdir "$mnt" 2>/dev/null || true
            return 1
        fi

        ro_check=$(lsblk -o RO "$dev" 2>/dev/null | tail -n 1 | awk '{print $1}' || echo "")
        if [ "$ro_check" != "1" ]; then
            echo -e "$(vigil_text "${RED}❌ $dev n'est pas monté en lecture seule !${NC}" "${RED}❌ $dev is not mounted read-only!${NC}")"
            sudo umount "$mnt" 2>/dev/null || true
            sudo rmdir "$mnt" 2>/dev/null || true
            if [ "${VIGIL_CASE_CENSUS:-0}" != "1" ]; then
                command -v blockdev >/dev/null 2>&1 && sudo blockdev --setrw "$dev" 2>/dev/null || true
            fi
            log_action "mount" "$dev" "$mnt" "failed" "Périphérique non monté en lecture seule"
            return 1
        fi

        echo -e "${GREEN}✅ ${NC}${BOLD}$dev${NC}${GREEN} → $mnt${NC}"
        log_action "mount" "$dev" "$mnt" "success" "Périphérique monté en lecture seule"
        return 0
    }

    # --- Helper : vérification chiffrement LUKS/BitLocker sur un device ---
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

    # --- Helper : calcul du hash SHA-256 d'un point de montage ---
    _compute_hash() {
        local dev="$1" mnt="$2" tag="$3"
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
            python3 "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" defer "$mnt" "$INTEGRITY_DIR" || return 1
            echo "$(vigil_text "SHA-256 global différé : montage rapide, sans empreinte complète." "Whole-volume SHA-256 deferred: fast mount without full fingerprint.")"
            log_action "hash_calculation" "$dev" "$mnt" "skipped" "Empreinte complète non calculée (mode rapide)"
            return 0
        fi
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ]; then
            local result
            echo "$(vigil_text "SHA-256 complet : progression dans ce terminal." "Full SHA-256: progress displayed in this terminal.")"
            local progress_log status=0
            progress_log=$(mktemp) || return 1
            local python="$VIGIL_BASE/.venv/bin/python"
            [ -x "$python" ] || python=python3
            # Keep live stderr on the terminal; preserve the result separately for custody.
            if [ -t 2 ] && [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" > "$progress_log" || status=$?
                cat -- "$progress_log"
            else
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" 2>&1 | tee "$progress_log"
                status=${PIPESTATUS[0]}
            fi
            result=$(tail -n 1 "$progress_log")
            rm -f -- "$progress_log"
            if [ "$status" -eq 0 ]; then
                log_action "hash_calculation" "$dev" "$mnt" "success" "$result"
            else
                log_action "hash_calculation" "$dev" "$mnt" "warning" "$result"
                return 1
            fi
            return 0
        fi
        echo "Invalid integrity policy" >&2
        return 1
    }

    if [ "$DEVICE_NUM" -eq 0 ]; then
        fail "$(vigil_text 'Aucun stockage USB compatible.' 'No compatible USB storage found.')"
    fi
    if [ -n "${VIGIL_DEVICE_SELECTION:-}" ]; then
        select_device_path "$VIGIL_DEVICE_SELECTION" || fail "$(vigil_text "Périphérique sélectionné indisponible." "Selected device is unavailable.")"
        SELECTED_INDICES=("$SELECTED_INDEX")
    else
        vigil_triage_render 5/7 "$(vigil_text 'Sélection du support' 'Media selection')" vigil_triage_selection_panel "$(vigil_text 'Stockage compatible' 'Compatible storage')"
        TRIAGE_SELECTION_RENDERED=1 select_usb_devices || { final_pause; exit 0; }
        vigil_triage_erase
    fi

    declare -A selected_identities=()
    for index in "${SELECTED_INDICES[@]}"; do
        IFS='|' read -r kind name _ <<< "${USB_DEVICES[$index]}"
        if identity=$(vigil_device_check capture /investigation "/dev/$name"); then
            selected_identities[$index]=$identity
        fi
    done
    mount_status=0
    mounted_any=0
    mount_results=()
    for SELECTED_INDEX in "${SELECTED_INDICES[@]}"; do
    (
        IFS='|' read -r SELECTED_KIND SELECTED_DEVICE SELECTED_SIZE SELECTED_MODEL SELECTED_FSTYPE SELECTED_LABEL SELECTED_PARTTYPE SELECTED_PKNAME <<< "${USB_DEVICES[$SELECTED_INDEX]}"

        if triage_disk_blocked "${SELECTED_PKNAME:-$SELECTED_DEVICE}"; then
            fail "$(vigil_text "Montage refusé : périphérique exclu du triage." "Mount refused: device excluded during triage.")"
        fi

        [ -n "${selected_identities[$SELECTED_INDEX]:-}" ] || exit 1
        if [ "${VIGIL_TRIAGE_REQUIRE_NEW:-0}" = 1 ]; then
            triage_disk_is_new "${SELECTED_PKNAME:-$SELECTED_DEVICE}" || exit 1
        fi
        export VIGIL_DEVICE_IDENTITY="${selected_identities[$SELECTED_INDEX]}"
        vigil_device_check mount /investigation "/dev/$SELECTED_DEVICE" || exit 1

        # --- 5/6. Montage selon le kind d'entrée sélectionnée ---
        mount_stage_panel() {
            vigil_menu_heading "$(vigil_text 'Montage du support' 'Mounting media')"
            vigil_menu_emphasis "/dev/$SELECTED_DEVICE"
            vigil_menu_field "$(vigil_text Destination Destination)" /investigation
            vigil_menu_field "$(vigil_text Intégrité Integrity)" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text "SHA-256 complet" "Full SHA-256")"
            vigil_menu_end
        }
        vigil_triage_render 6/7 "$(vigil_text 'Montage en lecture seule' 'Read-only mounting')" mount_stage_panel
        # Mount diagnostics are not transient: preserve errors and RO verification.
        vigil_triage_release

        if [ "$SELECTED_KIND" = "whole" ]; then
            # Monter toutes les partitions du disque sous /investigation/<disk>/<part>
            echo -e "$(vigil_text "${YELLOW}Montage de toutes les partitions de /dev/$SELECTED_DEVICE...${NC}" "${YELLOW}Mounting all partitions on /dev/$SELECTED_DEVICE...${NC}")"
            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _case_lock_disk_ro "/dev/$SELECTED_DEVICE" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "/dev/$SELECTED_DEVICE" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device (/dev/$SELECTED_DEVICE).${NC}" "${GREEN}✅ Enforced block-device read-only mode (/dev/$SELECTED_DEVICE).${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            fi

            _ok=0; _fail=0
            _parts="${DISK_PARTS["$SELECTED_DEVICE"]:-}"
            for _part in $_parts; do
                _dev="/dev/$_part"; _mnt="/investigation/$SELECTED_DEVICE/$_part"
                _enc=$(_is_encrypted "$_dev")
                if [ -n "$_enc" ]; then
                    echo -e "$(vigil_text "${RED}❌ $_dev est chiffré ($_enc). Ignoré.${NC}" "${RED}❌ $_dev is encrypted ($_enc). Skipped.${NC}")"
                    log_action "mount_attempt" "$_dev" "$_mnt" "failed" "Partition chiffrée ($_enc)"
                    _fail=$((_fail + 1))
                    continue
                fi
                if _mount_single_ro "$_dev" "$_mnt"; then
                    _ok=$((_ok + 1))
                    if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ] || [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
                        _compute_hash "$_dev" "$_mnt" "$_part" || _fail=$((_fail + 1))
                    fi
                else
                    _fail=$((_fail + 1))
                fi
            done

            echo ""
            echo -e "$(vigil_text "${GREEN}✅ $_ok partition(s) montée(s), $_fail échec(s) sous /investigation/$SELECTED_DEVICE/${NC}" "${GREEN}✅ $_ok partition(s) mounted, $_fail failure(s) under /investigation/$SELECTED_DEVICE/${NC}")"
            log_action "mount_whole" "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "success" "$_ok partition(s) montée(s), $_fail échec(s)"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ] && [ "$_ok" -eq 0 ]; then
                exit 1
            fi

            # Hash global du disque (union de toutes les partitions montées)
            if [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "1" ] && [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "deferred" ]; then
                _compute_hash "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "$SELECTED_DEVICE"
            fi

        else
            # Montage d'un device unique (partition ou disque sans table)
            DEVICE_PATH="/dev/$SELECTED_DEVICE"
            _enc=$(_is_encrypted "$DEVICE_PATH")
            if [ -n "$_enc" ]; then
                echo -e "$(vigil_text "${RED}❌ Ce périphérique est chiffré ($_enc).${NC}" "${RED}❌ This device is encrypted ($_enc).${NC}")"
                echo -e "$(vigil_text "${YELLOW}Utilisez un outil de déchiffrement avant de continuer.${NC}" "${YELLOW}Use a decryption tool before continuing.${NC}")"
                log_action "mount_attempt" "$DEVICE_PATH" "/investigation" "failed" "Périphérique chiffré ($_enc)"
                exit 1
            fi

            MOUNT_POINT="/investigation/$SELECTED_DEVICE"
            echo -e "$(vigil_text "${YELLOW}Montage de ${GREEN}$DEVICE_PATH${YELLOW} dans $MOUNT_POINT...${NC}" "${YELLOW}Mounting ${GREEN}$DEVICE_PATH${YELLOW} at $MOUNT_POINT...${NC}")"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _disk="$DEVICE_PATH"
                if [ "$SELECTED_KIND" = "part" ]; then
                    _parent=$(lsblk -dnro PKNAME -- "$DEVICE_PATH")
                    if [ -z "$_parent" ] || [ "$_parent" != "$SELECTED_PKNAME" ]; then
                        echo "$(vigil_text "Montage refusé : disque parent non confirmé pour $DEVICE_PATH." "Mount refused: parent disk could not be confirmed for $DEVICE_PATH.")"
                        exit 1
                    fi
                    _disk="/dev/$_parent"
                fi
                _case_lock_disk_ro "$_disk" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "$DEVICE_PATH" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device.${NC}" "${GREEN}✅ Enforced block-device read-only mode.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            else
                echo -e "$(vigil_text "${YELLOW}⚠️  blockdev non disponible. Montage read-only standard uniquement.${NC}" "${YELLOW}⚠️  blockdev unavailable. Only standard read-only mounting is possible.${NC}")"
            fi

            if ! _mount_single_ro "$DEVICE_PATH" "$MOUNT_POINT"; then
                exit 1
            fi

            _compute_hash "$DEVICE_PATH" "$MOUNT_POINT" "$SELECTED_DEVICE" || exit 3
        fi

        if [ "$SELECTED_KIND" = "whole" ] && [ "$_fail" -ne 0 ]; then
            if [ "$_ok" -gt 0 ]; then exit 3; fi
            exit 1
        fi
        exit 0
    )
    result=$?
    IFS='|' read -r kind name size model _ _ _ parent <<< "${USB_DEVICES[$SELECTED_INDEX]}"
    port=$(usb_disk_port "${parent:-$name}") || port=
    case "$result" in
        0) mount_results+=("/dev/$name · $(vigil_text 'Montage RO confirmé' 'RO mount confirmed')") ;;
        3) mount_results+=("/dev/$name · $(vigil_text 'Montage ou intégrité partiels' 'Partial mount or integrity')") ;;
        *) mount_results+=("/dev/$name · $(vigil_text 'Échec ou refus' 'Failed or refused')") ;;
    esac
    if [ "$result" -eq 0 ]; then
        mounted_any=1
        [ -z "$port" ] || record_triage_choice "$port" mounted "/dev/$name"
        log_action "usb_selection" "/dev/$name" "/investigation" "success" "Montage RO confirmé"
    else
        log_action "usb_selection" "/dev/$name" "/investigation" "failed" "Montage RO incomplet ou refusé"
        mount_status=1
        if [ "$result" -eq 3 ]; then mounted_any=1; fi
        [ -z "$port" ] || record_triage_choice "$port" incomplete "/dev/$name"
    fi
    done
    if [ "$mount_status" -ne 0 ] && [ "$mounted_any" -eq 1 ]; then mount_status=3; fi
    mount_result_panel() {
    vigil_menu_heading "$(vigil_text 'Résumé du triage et du montage' 'Triage and mount summary')"
    if [ "$mount_status" -eq 0 ] && [ "$mounted_any" -eq 1 ]; then
        vigil_menu_badge '1;92' RO "$(vigil_text 'Montage terminé' 'Mount completed')"
    else
        vigil_menu_badge '1;93' '!' "$(vigil_text 'Montage incomplet ou refusé' 'Mount incomplete or refused')"
    fi
    for entry in "${mount_results[@]}"; do
        vigil_menu_row '1;39' '' "$entry"
    done
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "${TRIAGE_NEW_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Alertes HID' 'HID alerts')" "${HID_ALERT_COUNT:-0}"
    vigil_menu_field "$(vigil_text 'Échecs du blocage' 'Blocking failures')" "${TRIAGE_UNBLOCKABLE:-—}"
    vigil_menu_field "$(vigil_text 'Politique d’intégrité' 'Integrity policy')" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text 'SHA-256 complet' 'Full SHA-256')"
    vigil_menu_field "$(vigil_text Durée Duration)" "$((SECONDS-TRIAGE_STARTED)) s"
    vigil_menu_end
    }
    vigil_triage_render 7/7 "$(vigil_text 'Résultat du montage' 'Mount result')" mount_result_panel
    vigil_triage_release
    final_pause
    exit "$mount_status"
\n'
            if ! vigil_triage_live; then printf '%s\n' "$detail"; fi
            continue
        fi
        reason=$(vigil_text 'Accès compatible non confirmé' 'No verified supported access')
        state=unsupported
        if triage_port_blocked "$port"; then
            reason=$(vigil_text 'Bloqué par le triage' 'Blocked by triage')
            state=blocked
        elif grep -qlx 06 "/sys/bus/usb/devices/$port"/"$port":*/bInterfaceClass 2>/dev/null; then
            reason=$(vigil_text 'Interface image : accès MTP/PTP non vérifié' 'Still-image interface: MTP/PTP access not verified')
        fi
        if [ "$state" = blocked ]; then
            blocked_count=$((blocked_count + 1))
        else
            unsupported_count=$((unsupported_count + 1))
        fi
        printf '%s · %s %s · %s · %s\n' "$port" "$mfr" "$prod" "${ser:-—}" "$reason"
        record_triage_choice "$port" "$state" ""
        log_action "usb_selection" "" "$port" "excluded" "$reason"
    done < "$TRIAGE_DIR/usb_new.txt"
    printf '%s: %s · %s: %s · %s: %s\n' "$(vigil_text 'Compatibles' 'Compatible')" "${#eligible_ports[@]}" \
        "$(vigil_text 'Bloqués' 'Blocked')" "$blocked_count" \
        "$(vigil_text 'Non pris en charge' 'Unsupported')" "$unsupported_count"
fi

    _case_lock_block_ro() {
        local dev="$1"
        if ! sudo blockdev --setro "$dev" ||
           [ "$(sudo blockdev --getro "$dev")" != "1" ]; then
            echo "$(vigil_text "Montage refusé : lecture seule au niveau bloc non confirmée pour $dev." "Mount refused: block-level read-only mode could not be confirmed for $dev.")"
            log_action "set_ro" "$dev" "" "failed" "Protection bloc RO non confirmée"
            return 1
        fi
        echo "$(vigil_text "Lecture seule au niveau bloc confirmée : $dev" "Block-level read-only mode confirmed: $dev")"
        log_action "set_ro" "$dev" "" "success" "Protection bloc RO confirmée"
    }

    _case_lock_disk_ro() {
        local disk="$1" mountpoints
        if [ "$(lsblk -dnro TYPE -- "$disk")" != "disk" ] ||
           ! mountpoints=$(lsblk -nr -o MOUNTPOINTS -- "$disk") ||
           [[ "$mountpoints" =~ [^[:space:]] ]]; then
            echo "$(vigil_text "Montage refusé : disque $disk déjà utilisé ou absence de montage non vérifiable." "Mount refused: disk $disk is already in use or its mount status cannot be verified.")"
            log_action "set_ro" "$disk" "" "failed" "Disque parent non vérifié ou déjà monté"
            return 1
        fi
        _case_lock_block_ro "$disk"
    }

    # --- Helper : montage lecture seule d'un device dans un point de montage ---
    # Renvoie 0 si OK, 1 si échec. Affiche le détail et log la custody.
    _mount_single_ro() {
        local dev="$1" mnt="$2"
        local fstype mount_opts ro_check

        [ ! -e "$mnt" ] && [ ! -L "$mnt" ] || return 1
        sudo mkdir -p "$mnt" 2>/dev/null || {
            echo -e "$(vigil_text "${RED}❌ Impossible de créer le point de montage $mnt.${NC}" "${RED}❌ Cannot create mountpoint $mnt.${NC}")"
            log_action "mkdir_mountpoint" "$dev" "$mnt" "failed" "Échec de la création du répertoire"
            return 1
        }

        if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
            _case_lock_block_ro "$dev" || {
                sudo rmdir "$mnt" 2>/dev/null || true
                return 1
            }
        elif command -v blockdev >/dev/null 2>&1; then
            sudo blockdev --setro "$dev" 2>/dev/null || true
        fi

        fstype=$(lsblk -no FSTYPE "$dev" 2>/dev/null || echo "")
        mount_opts="-o ro,noexec,nosuid,nodev,noatime"
        case "$fstype" in
            fat32|vfat) mount_opts="$mount_opts,utf8=true" ;;
            ext3|ext4)  mount_opts="$mount_opts,noload" ;;
            ufs)        mount_opts="$mount_opts,ufstype=ufs2" ;;
            iso9660)    mount_opts="$mount_opts,unhide" ;;
            btrfs)      mount_opts="$mount_opts,subvolid=0" ;;
        esac

        local mount_rc=0
        vigil_mount_volume /investigation "$dev" "$mnt" $mount_opts || mount_rc=$?
        if [ "$mount_rc" -ne 0 ]; then
            echo -e "$(vigil_text "${RED}❌ Échec du montage de $dev → $mnt${NC}" "${RED}❌ Failed to mount $dev → $mnt${NC}")"
            log_action "mount" "$dev" "$mnt" "failed" "Échec du montage"
            sudo rmdir "$mnt" 2>/dev/null || true
            return 1
        fi

        ro_check=$(lsblk -o RO "$dev" 2>/dev/null | tail -n 1 | awk '{print $1}' || echo "")
        if [ "$ro_check" != "1" ]; then
            echo -e "$(vigil_text "${RED}❌ $dev n'est pas monté en lecture seule !${NC}" "${RED}❌ $dev is not mounted read-only!${NC}")"
            sudo umount "$mnt" 2>/dev/null || true
            sudo rmdir "$mnt" 2>/dev/null || true
            if [ "${VIGIL_CASE_CENSUS:-0}" != "1" ]; then
                command -v blockdev >/dev/null 2>&1 && sudo blockdev --setrw "$dev" 2>/dev/null || true
            fi
            log_action "mount" "$dev" "$mnt" "failed" "Périphérique non monté en lecture seule"
            return 1
        fi

        echo -e "${GREEN}✅ ${NC}${BOLD}$dev${NC}${GREEN} → $mnt${NC}"
        log_action "mount" "$dev" "$mnt" "success" "Périphérique monté en lecture seule"
        return 0
    }

    # --- Helper : vérification chiffrement LUKS/BitLocker sur un device ---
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

    # --- Helper : calcul du hash SHA-256 d'un point de montage ---
    _compute_hash() {
        local dev="$1" mnt="$2" tag="$3"
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
            python3 "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" defer "$mnt" "$INTEGRITY_DIR" || return 1
            echo "$(vigil_text "SHA-256 global différé : montage rapide, sans empreinte complète." "Whole-volume SHA-256 deferred: fast mount without full fingerprint.")"
            log_action "hash_calculation" "$dev" "$mnt" "skipped" "Empreinte complète non calculée (mode rapide)"
            return 0
        fi
        if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ]; then
            local result
            echo "$(vigil_text "SHA-256 complet : progression dans ce terminal." "Full SHA-256: progress displayed in this terminal.")"
            local progress_log status=0
            progress_log=$(mktemp) || return 1
            local python="$VIGIL_BASE/.venv/bin/python"
            [ -x "$python" ] || python=python3
            # Keep live stderr on the terminal; preserve the result separately for custody.
            if [ -t 2 ] && [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" > "$progress_log" || status=$?
                cat -- "$progress_log"
            else
                "$python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" record "$mnt" "$INTEGRITY_DIR" 2>&1 | tee "$progress_log"
                status=${PIPESTATUS[0]}
            fi
            result=$(tail -n 1 "$progress_log")
            rm -f -- "$progress_log"
            if [ "$status" -eq 0 ]; then
                log_action "hash_calculation" "$dev" "$mnt" "success" "$result"
            else
                log_action "hash_calculation" "$dev" "$mnt" "warning" "$result"
                return 1
            fi
            return 0
        fi
        echo "Invalid integrity policy" >&2
        return 1
    }

    if [ "$DEVICE_NUM" -eq 0 ]; then
        fail "$(vigil_text 'Aucun stockage USB compatible.' 'No compatible USB storage found.')"
    fi
    if [ -n "${VIGIL_DEVICE_SELECTION:-}" ]; then
        select_device_path "$VIGIL_DEVICE_SELECTION" || fail "$(vigil_text "Périphérique sélectionné indisponible." "Selected device is unavailable.")"
        SELECTED_INDICES=("$SELECTED_INDEX")
    else
        vigil_triage_render 5/7 "$(vigil_text 'Sélection du support' 'Media selection')" vigil_triage_selection_panel "$(vigil_text 'Stockage compatible' 'Compatible storage')"
        TRIAGE_SELECTION_RENDERED=1 select_usb_devices || { final_pause; exit 0; }
        vigil_triage_erase
    fi

    declare -A selected_identities=()
    for index in "${SELECTED_INDICES[@]}"; do
        IFS='|' read -r kind name _ <<< "${USB_DEVICES[$index]}"
        if identity=$(vigil_device_check capture /investigation "/dev/$name"); then
            selected_identities[$index]=$identity
        fi
    done
    mount_status=0
    mounted_any=0
    mount_results=()
    for SELECTED_INDEX in "${SELECTED_INDICES[@]}"; do
    (
        IFS='|' read -r SELECTED_KIND SELECTED_DEVICE SELECTED_SIZE SELECTED_MODEL SELECTED_FSTYPE SELECTED_LABEL SELECTED_PARTTYPE SELECTED_PKNAME <<< "${USB_DEVICES[$SELECTED_INDEX]}"

        if triage_disk_blocked "${SELECTED_PKNAME:-$SELECTED_DEVICE}"; then
            fail "$(vigil_text "Montage refusé : périphérique exclu du triage." "Mount refused: device excluded during triage.")"
        fi

        [ -n "${selected_identities[$SELECTED_INDEX]:-}" ] || exit 1
        if [ "${VIGIL_TRIAGE_REQUIRE_NEW:-0}" = 1 ]; then
            triage_disk_is_new "${SELECTED_PKNAME:-$SELECTED_DEVICE}" || exit 1
        fi
        export VIGIL_DEVICE_IDENTITY="${selected_identities[$SELECTED_INDEX]}"
        vigil_device_check mount /investigation "/dev/$SELECTED_DEVICE" || exit 1

        # --- 5/6. Montage selon le kind d'entrée sélectionnée ---
        mount_stage_panel() {
            vigil_menu_heading "$(vigil_text 'Montage du support' 'Mounting media')"
            vigil_menu_emphasis "/dev/$SELECTED_DEVICE"
            vigil_menu_field "$(vigil_text Destination Destination)" /investigation
            vigil_menu_field "$(vigil_text Intégrité Integrity)" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text "SHA-256 complet" "Full SHA-256")"
            vigil_menu_end
        }
        vigil_triage_render 6/7 "$(vigil_text 'Montage en lecture seule' 'Read-only mounting')" mount_stage_panel
        # Mount diagnostics are not transient: preserve errors and RO verification.
        vigil_triage_release

        if [ "$SELECTED_KIND" = "whole" ]; then
            # Monter toutes les partitions du disque sous /investigation/<disk>/<part>
            echo -e "$(vigil_text "${YELLOW}Montage de toutes les partitions de /dev/$SELECTED_DEVICE...${NC}" "${YELLOW}Mounting all partitions on /dev/$SELECTED_DEVICE...${NC}")"
            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _case_lock_disk_ro "/dev/$SELECTED_DEVICE" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "/dev/$SELECTED_DEVICE" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device (/dev/$SELECTED_DEVICE).${NC}" "${GREEN}✅ Enforced block-device read-only mode (/dev/$SELECTED_DEVICE).${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "/dev/$SELECTED_DEVICE" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            fi

            _ok=0; _fail=0
            _parts="${DISK_PARTS["$SELECTED_DEVICE"]:-}"
            for _part in $_parts; do
                _dev="/dev/$_part"; _mnt="/investigation/$SELECTED_DEVICE/$_part"
                _enc=$(_is_encrypted "$_dev")
                if [ -n "$_enc" ]; then
                    echo -e "$(vigil_text "${RED}❌ $_dev est chiffré ($_enc). Ignoré.${NC}" "${RED}❌ $_dev is encrypted ($_enc). Skipped.${NC}")"
                    log_action "mount_attempt" "$_dev" "$_mnt" "failed" "Partition chiffrée ($_enc)"
                    _fail=$((_fail + 1))
                    continue
                fi
                if _mount_single_ro "$_dev" "$_mnt"; then
                    _ok=$((_ok + 1))
                    if [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "1" ] || [ "${VIGIL_CASE_INTEGRITY:-deferred}" = "deferred" ]; then
                        _compute_hash "$_dev" "$_mnt" "$_part" || _fail=$((_fail + 1))
                    fi
                else
                    _fail=$((_fail + 1))
                fi
            done

            echo ""
            echo -e "$(vigil_text "${GREEN}✅ $_ok partition(s) montée(s), $_fail échec(s) sous /investigation/$SELECTED_DEVICE/${NC}" "${GREEN}✅ $_ok partition(s) mounted, $_fail failure(s) under /investigation/$SELECTED_DEVICE/${NC}")"
            log_action "mount_whole" "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "success" "$_ok partition(s) montée(s), $_fail échec(s)"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ] && [ "$_ok" -eq 0 ]; then
                exit 1
            fi

            # Hash global du disque (union de toutes les partitions montées)
            if [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "1" ] && [ "${VIGIL_CASE_INTEGRITY:-deferred}" != "deferred" ]; then
                _compute_hash "/dev/$SELECTED_DEVICE" "/investigation/$SELECTED_DEVICE" "$SELECTED_DEVICE"
            fi

        else
            # Montage d'un device unique (partition ou disque sans table)
            DEVICE_PATH="/dev/$SELECTED_DEVICE"
            _enc=$(_is_encrypted "$DEVICE_PATH")
            if [ -n "$_enc" ]; then
                echo -e "$(vigil_text "${RED}❌ Ce périphérique est chiffré ($_enc).${NC}" "${RED}❌ This device is encrypted ($_enc).${NC}")"
                echo -e "$(vigil_text "${YELLOW}Utilisez un outil de déchiffrement avant de continuer.${NC}" "${YELLOW}Use a decryption tool before continuing.${NC}")"
                log_action "mount_attempt" "$DEVICE_PATH" "/investigation" "failed" "Périphérique chiffré ($_enc)"
                exit 1
            fi

            MOUNT_POINT="/investigation/$SELECTED_DEVICE"
            echo -e "$(vigil_text "${YELLOW}Montage de ${GREEN}$DEVICE_PATH${YELLOW} dans $MOUNT_POINT...${NC}" "${YELLOW}Mounting ${GREEN}$DEVICE_PATH${YELLOW} at $MOUNT_POINT...${NC}")"

            if [ "${VIGIL_CASE_CENSUS:-0}" = "1" ]; then
                _disk="$DEVICE_PATH"
                if [ "$SELECTED_KIND" = "part" ]; then
                    _parent=$(lsblk -dnro PKNAME -- "$DEVICE_PATH")
                    if [ -z "$_parent" ] || [ "$_parent" != "$SELECTED_PKNAME" ]; then
                        echo "$(vigil_text "Montage refusé : disque parent non confirmé pour $DEVICE_PATH." "Mount refused: parent disk could not be confirmed for $DEVICE_PATH.")"
                        exit 1
                    fi
                    _disk="/dev/$_parent"
                fi
                _case_lock_disk_ro "$_disk" || exit 1
            elif command -v blockdev >/dev/null 2>&1; then
                if sudo blockdev --setro "$DEVICE_PATH" 2>/dev/null; then
                    echo -e "$(vigil_text "${GREEN}✅ Mode RO forcé au niveau block device.${NC}" "${GREEN}✅ Enforced block-device read-only mode.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "success" "Mode RO forcé au niveau block device"
                else
                    echo -e "$(vigil_text "${YELLOW}⚠️  blockdev --setro a échoué. Poursuite avec montage read-only standard.${NC}" "${YELLOW}⚠️  blockdev --setro failed. Continuing with standard read-only mounting.${NC}")"
                    log_action "set_ro" "$DEVICE_PATH" "" "warning" "blockdev --setro a échoué (non bloquant)"
                fi
            else
                echo -e "$(vigil_text "${YELLOW}⚠️  blockdev non disponible. Montage read-only standard uniquement.${NC}" "${YELLOW}⚠️  blockdev unavailable. Only standard read-only mounting is possible.${NC}")"
            fi

            if ! _mount_single_ro "$DEVICE_PATH" "$MOUNT_POINT"; then
                exit 1
            fi

            _compute_hash "$DEVICE_PATH" "$MOUNT_POINT" "$SELECTED_DEVICE" || exit 3
        fi

        if [ "$SELECTED_KIND" = "whole" ] && [ "$_fail" -ne 0 ]; then
            if [ "$_ok" -gt 0 ]; then exit 3; fi
            exit 1
        fi
        exit 0
    )
    result=$?
    IFS='|' read -r kind name size model _ _ _ parent <<< "${USB_DEVICES[$SELECTED_INDEX]}"
    port=$(usb_disk_port "${parent:-$name}") || port=
    case "$result" in
        0) mount_results+=("/dev/$name · $(vigil_text 'Montage RO confirmé' 'RO mount confirmed')") ;;
        3) mount_results+=("/dev/$name · $(vigil_text 'Montage ou intégrité partiels' 'Partial mount or integrity')") ;;
        *) mount_results+=("/dev/$name · $(vigil_text 'Échec ou refus' 'Failed or refused')") ;;
    esac
    if [ "$result" -eq 0 ]; then
        mounted_any=1
        [ -z "$port" ] || record_triage_choice "$port" mounted "/dev/$name"
        log_action "usb_selection" "/dev/$name" "/investigation" "success" "Montage RO confirmé"
    else
        log_action "usb_selection" "/dev/$name" "/investigation" "failed" "Montage RO incomplet ou refusé"
        mount_status=1
        if [ "$result" -eq 3 ]; then mounted_any=1; fi
        [ -z "$port" ] || record_triage_choice "$port" incomplete "/dev/$name"
    fi
    done
    if [ "$mount_status" -ne 0 ] && [ "$mounted_any" -eq 1 ]; then mount_status=3; fi
    mount_result_panel() {
    vigil_menu_heading "$(vigil_text 'Résumé du triage et du montage' 'Triage and mount summary')"
    if [ "$mount_status" -eq 0 ] && [ "$mounted_any" -eq 1 ]; then
        vigil_menu_badge '1;92' RO "$(vigil_text 'Montage terminé' 'Mount completed')"
    else
        vigil_menu_badge '1;93' '!' "$(vigil_text 'Montage incomplet ou refusé' 'Mount incomplete or refused')"
    fi
    for entry in "${mount_results[@]}"; do
        vigil_menu_row '1;39' '' "$entry"
    done
    vigil_menu_field "$(vigil_text 'Nouveaux périphériques' 'New devices')" "${TRIAGE_NEW_COUNT:-—}"
    vigil_menu_field "$(vigil_text 'Alertes HID' 'HID alerts')" "${HID_ALERT_COUNT:-0}"
    vigil_menu_field "$(vigil_text 'Échecs du blocage' 'Blocking failures')" "${TRIAGE_UNBLOCKABLE:-—}"
    vigil_menu_field "$(vigil_text 'Politique d’intégrité' 'Integrity policy')" "$([ "${VIGIL_CASE_INTEGRITY:-deferred}" = deferred ] && vigil_text Différée Deferred || vigil_text 'SHA-256 complet' 'Full SHA-256')"
    vigil_menu_field "$(vigil_text Durée Duration)" "$((SECONDS-TRIAGE_STARTED)) s"
    vigil_menu_end
    }
    vigil_triage_render 7/7 "$(vigil_text 'Résultat du montage' 'Mount result')" mount_result_panel
    vigil_triage_release
    final_pause
    exit "$mount_status"
