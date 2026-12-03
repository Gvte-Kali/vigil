#!/bin/bash
export VIGIL_VISUAL_PANELS=1
set -uo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"

# --- Couleurs ---
RED='\e[91m'
GREEN='\e[92m'
YELLOW='\e[93m'
BLUE='\e[96m'
NC='\e[0m'

. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-terminal.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-ops.sh"
vigil_device_begin

print_banner() {
    vigil_logo
}

# --- Contexte actif (utilisateur + projet) : non bloquant pour le démontage ---
# Le démontage est une opération matérielle utilitaire : elle doit rester
# possible même sans utilisateur/projet actifs. Si un contexte existe, on
# l'utilise pour tracer l'action dans la chaîne de custody ; sinon, on
# démonte quand même et on n'écrit pas de log.
VIGIL_BASE="${VIGIL_BASE:-/opt/vigil}"
ACTIVE_PROJECT_FILE="$VIGIL_BASE/data/active_project"
ACTIVE_USER_FILE="$VIGIL_BASE/data/active_user"
PROJECTS_DIR="$VIGIL_BASE/data/projects"
CONFIG_FILE="${VIGIL_DATA_DIR:-$VIGIL_BASE/data}/config/system.json"

ERRORS=0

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


# Créer le dossier de logs s'il n'existe pas (si un projet est actif)
[ "$ACTIVE_PROJECT" != "(no-project)" ] && mkdir -p "$PROJECT_LOG_DIR" 2>/dev/null || true

# --- Vérification des privilèges root ---
if [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null; then
    echo -e "$(vigil_text "${YELLOW}⚠️  Ce script nécessite des privilèges root pour démonter les périphériques.${NC}" "${YELLOW}⚠️  Root privileges are required to unmount devices.${NC}")"
    echo -e "$(vigil_text "${YELLOW}    Vérifiez la configuration sudo de l'utilisateur courant.${NC}" "${YELLOW}    Check the current user's sudo configuration.${NC}")"
fi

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
        local json_entry
        json_entry=$(jq -n \
            --arg timestamp "$timestamp" \
            --arg user "$ACTIVE_USER" \
            --arg entity "$ACTIVE_ENTITY" \
            --arg project "$ACTIVE_PROJECT" \
            --arg action "$action" \
            --arg device "$device" \
            --arg file_path "$file_path" \
            --arg status "$status" \
            --arg message "$message" \
            '{timestamp: $timestamp, user: $user, entity: $entity, project: $project, action: $action, device: $device, file_path: $file_path, status: $status, message: $message}' 2>/dev/null) || true
        [ -n "$json_entry" ] && echo "$json_entry" | "${PROJECT_TEE[@]}" -a "$PROJECT_LOG_DIR/actions.log" > /dev/null 2>&1 || true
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
    local mounts
    mounts=$(vigil_mounts_in_zone /investigation) || return 1
    if [ -n "${VIGIL_DEVICE_TARGET:-}" ]; then
        printf '%s\n' "$mounts" | grep -Fx -- "$VIGIL_DEVICE_TARGET" || true
    else
        printf '%s\n' "$mounts"
    fi
}

# --- Pause finale : ne jamais fermer sans que l'utilisateur ait vu ---
final_pause() {
    echo ""
    if [ "${VIGIL_FULL_SCAN:-0}" != 1 ] && [ "${VIGIL_QT_STORAGE:-0}" != 1 ]; then
        vigil_operation_result "$(vigil_text 'VIGIL / DÉMONTAGE' 'VIGIL / UNMOUNT')" \
            "$(vigil_text Zone Zone)" "/investigation" \
            "$(vigil_text Erreurs Errors)" "$ERRORS" \
            "$(vigil_text Résultat Result)" "$([ "$ERRORS" -eq 0 ] && vigil_text 'Terminé sans erreur' 'Completed without errors' || vigil_text 'Incomplet ou refusé' 'Incomplete or refused')"
    fi
    if [ "$ERRORS" -gt 0 ]; then
        echo -e "$(vigil_text "${RED}❌ Script terminé avec $ERRORS erreur(s).${NC}" "${RED}❌ Script finished with $ERRORS error(s).${NC}")"
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        read -r
        exit 1
    else
        echo -e "$(vigil_text "${GREEN}✅ Script terminé sans erreur.${NC}" "${GREEN}✅ Script finished without errors.${NC}")"
    fi
}

# --- Nettoyer l'écran ---
# Do not clear the security and antivirus results from the preceding stages.
if [ "${VIGIL_FULL_SCAN:-0}" != 1 ] || [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
    print_banner
    vigil_menu_heading "$(vigil_text 'Démontage des supports' 'Unmounting media')"
    vigil_menu_field "$(vigil_text Affaire Case)" "$ACTIVE_PROJECT"
    vigil_menu_field "$(vigil_text Entité Entity)" "$ACTIVE_ENTITY"
    vigil_menu_field "$(vigil_text Opérateur Operator)" "$ACTIVE_USER"
    vigil_menu_end
fi

# S'assurer que /investigation existe
sudo mkdir -p /investigation 2>/dev/null || true

# --- 1. Lister tous les points de montage sous /investigation ---
echo -e "$(vigil_text "${BLUE}=== Recherche des périphériques montés dans /investigation ===${NC}" "${BLUE}=== Searching for mounted devices in /investigation ===${NC}")"

MOUNT_POINTS=()
while IFS= read -r dir; do
    [ -n "$dir" ] && MOUNT_POINTS+=("$dir")
done < <(list_mounts_under_investigation)

if [ ${#MOUNT_POINTS[@]} -eq 0 ]; then
    echo -e "$(vigil_text "${YELLOW}ℹ️  Aucun périphérique monté dans /investigation.${NC}" "${YELLOW}ℹ️  No devices mounted in /investigation.${NC}")"
    log_action "umount_attempt" "" "/investigation" "info" "Aucun périphérique monté"

    # --- Nettoyage des dossiers vides résiduels même si rien n'est monté ---
    CLEANED=0
    while IFS= read -r -d '' dir; do
        if [ -d "$dir" ] && [ -z "$(ls -A "$dir" 2>/dev/null)" ]; then
            sudo rmdir "$dir" 2>/dev/null && {
                echo -e "$(vigil_text "${GREEN}🧹 Dossier vide supprimé : $dir${NC}" "${GREEN}🧹 Empty directory removed: $dir${NC}")"
                CLEANED=$((CLEANED + 1))
            }
        fi
    done < <(find /investigation -mindepth 1 -depth -type d -print0 2>/dev/null)
    [ "$CLEANED" -gt 0 ] && log_action "cleanup" "" "/investigation" "success" "$CLEANED dossiers vides supprimés"

    # Rien n'est monté : le contexte actif est incohérent -> nettoyage.
    if [ "${VIGIL_DEVICE_MANAGED:-}" != 1 ] && [ -z "${VIGIL_LEGACY_CASE_DIR:-}" ]; then rm -f "$ACTIVE_USER_FILE" "$ACTIVE_PROJECT_FILE"; fi 2>/dev/null || true
    log_action "clear_active" "" "/investigation" "success" "Contexte actif efface (rien monte)"
    final_pause
    exit 0
fi

vigil_menu_heading "$(vigil_text 'Périphériques à démonter' 'Resources to unmount')"
for mount_point in "${MOUNT_POINTS[@]}"; do
    vigil_menu_emphasis "$mount_point"
done
vigil_menu_end

# --- 2. Démontage et vérification d'intégrité pour chaque périphérique ---
operation_index=0
operation_started=$SECONDS
for MOUNT_POINT in "${MOUNT_POINTS[@]}"; do
    operation_index=$((operation_index + 1))
    vigil_device_phase "$(vigil_text 'VIGIL / DÉMONTAGE' 'VIGIL / UNMOUNT')" \
        "$(vigil_text Zone Zone)" "/investigation" \
        "$(vigil_text Cible Target)" "$MOUNT_POINT" \
        "$(vigil_text Phase Phase)" "$operation_index / ${#MOUNT_POINTS[@]}" \
        "$(vigil_text Durée Elapsed)" "$((SECONDS-operation_started)) s" \
        "$(vigil_text Erreurs Errors)" "$ERRORS"
    echo ""
    echo -e "$(vigil_text "${BLUE}--- Traitement de $MOUNT_POINT ---${NC}" "${BLUE}--- Processing $MOUNT_POINT ---${NC}")"

    # --- 2.1. Récupérer le périphérique associé ---
    DEVICE=$(findmnt --noheadings --output SOURCE --mountpoint "$MOUNT_POINT" || true)

    if [ -z "$DEVICE" ]; then
        echo -e "$(vigil_text "${YELLOW}⚠️  Impossible de déterminer le périphérique monté sur $MOUNT_POINT.${NC}" "${YELLOW}⚠️  Cannot identify the device mounted at $MOUNT_POINT.${NC}")"
        log_action "umount_attempt" "" "$MOUNT_POINT" "warning" "Périphérique monté introuvable"
        DEVICE=""
    fi

    # --- 2.2. Calcul du hash actuel (vérification d'intégrité) ---
    integrity_reference=""
    if [ "${VIGIL_CASE_INTEGRITY:-auto}" = "auto" ]; then
        reference_key=$(printf '%s' "$MOUNT_POINT" | sha256sum | awk '{print $1}')
        integrity_reference="$INTEGRITY_DIR/integrity-${reference_key}.json"
    fi
    if [ "${VIGIL_CASE_INTEGRITY:-auto}" = "1" ] || { [ "${VIGIL_CASE_INTEGRITY:-auto}" = "auto" ] && [ -f "$integrity_reference" ]; }; then
        echo "$(vigil_text "=== Vérification SHA-256 complète : $MOUNT_POINT ===" "=== Full SHA-256 verification: $MOUNT_POINT ===")"
        status=0
        progress_log=$(mktemp) || exit 1
        integrity_python="$VIGIL_BASE/.venv/bin/python"
        [ -x "$integrity_python" ] || integrity_python=python3
        if [ -t 2 ] && [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
            "$integrity_python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" verify "$MOUNT_POINT" "$INTEGRITY_DIR" > "$progress_log" || status=$?
            cat -- "$progress_log"
        else
            "$integrity_python" "$VIGIL_BASE/scripts/analyse/vigil_mount_integrity.py" verify "$MOUNT_POINT" "$INTEGRITY_DIR" 2>&1 | tee "$progress_log"
            status=${PIPESTATUS[0]}
        fi
        result=$(tail -n 1 "$progress_log")
        rm -f -- "$progress_log"
        case "$status" in
            0) log_action "integrity_check" "$DEVICE" "$MOUNT_POINT" "success" "$result" ;;
            2)
                log_action "integrity_check" "$DEVICE" "$MOUNT_POINT" "mismatch" "$result"
                ERRORS=$((ERRORS + 1))
                ;;
            *) log_action "integrity_check" "$DEVICE" "$MOUNT_POINT" "warning" "$result"; ERRORS=$((ERRORS + 1)) ;;
        esac
    elif [ "${VIGIL_CASE_INTEGRITY:-auto}" = "auto" ]; then
        echo "$(vigil_text "Aucune référence complète : vérification globale non effectuée (mode rapide)." "No full baseline: whole-volume verification not performed (fast mode).")"
        log_action "integrity_check" "$DEVICE" "$MOUNT_POINT" "skipped" "Pas de référence complète"
    else
        echo "Invalid integrity policy" >&2
        ERRORS=$((ERRORS + 1))
    fi

    # --- 2.3. Démontage du périphérique ---
    echo -e "$(vigil_text "${YELLOW}Démontage de $MOUNT_POINT...${NC}" "${YELLOW}Unmounting $MOUNT_POINT...${NC}")"
    UMOUNT_OK=0

    if vigil_unmount_target /investigation "$MOUNT_POINT"; then
        UMOUNT_OK=1
    else
        log_action "umount" "$DEVICE" "$MOUNT_POINT" "failed" "Démontage refusé / Unmount refused"
        ERRORS=$((ERRORS + 1))
    fi

    if [ "$UMOUNT_OK" -eq 1 ]; then
        echo -e "$(vigil_text "${GREEN}✅ Périphérique $DEVICE démonté avec succès.${NC}" "${GREEN}✅ Device $DEVICE unmounted successfully.${NC}")"
        log_action "umount" "$DEVICE" "$MOUNT_POINT" "success" "Périphérique démonté"


    fi

    # --- 2.5. Nettoyage du répertoire vide (toujours, même si umount a échoué en lazy) ---
    # Attendre un court instant que le noyau libère le point de montage
    sleep 1
    if [ -d "$MOUNT_POINT" ]; then
        if [ -z "$(ls -A "$MOUNT_POINT" 2>/dev/null)" ]; then
            sudo rmdir "$MOUNT_POINT" 2>/dev/null && {
                echo -e "$(vigil_text "${GREEN}🧹 Dossier de montage supprimé : $MOUNT_POINT${NC}" "${GREEN}🧹 Mount directory removed: $MOUNT_POINT${NC}")"
                log_action "cleanup" "$DEVICE" "$MOUNT_POINT" "success" "Répertoire de montage supprimé"
            } || {
                echo -e "$(vigil_text "${YELLOW}⚠️  Impossible de supprimer $MOUNT_POINT (toujours occupé ?).${NC}" "${YELLOW}⚠️  Unable to remove $MOUNT_POINT (still busy?).${NC}")"
                log_action "cleanup" "$DEVICE" "$MOUNT_POINT" "warning" "Répertoire non supprimé (occupé)"
            }
        else
            echo -e "$(vigil_text "${YELLOW}⚠️  $MOUNT_POINT n'est pas vide, non supprimé.${NC}" "${YELLOW}⚠️  $MOUNT_POINT is not empty; not removed.${NC}")"
            log_action "cleanup" "$DEVICE" "$MOUNT_POINT" "warning" "Répertoire non vide"
        fi
    fi
done

# --- 3. Vérifier qu'aucun périphérique n'est plus monté dans /investigation ---
echo ""
echo -e "$(vigil_text "${BLUE}=== Vérification finale ===${NC}" "${BLUE}=== Final verification ===${NC}")"
REMAINING_MOUNTS=()
while IFS= read -r dir; do
    [ -n "$dir" ] && REMAINING_MOUNTS+=("$dir")
done < <(list_mounts_under_investigation)

if [ ${#REMAINING_MOUNTS[@]} -eq 0 ]; then
    echo -e "$(vigil_text "${GREEN}✅ Tous les périphériques ont été démontés avec succès.${NC}" "${GREEN}✅ All devices were unmounted successfully.${NC}")"
    log_action "umount_all" "" "/investigation" "success" "Tous les périphériques démontés"
else
    echo -e "$(vigil_text "${RED}❌ Certains périphériques n'ont pas pu être démontés :${NC}" "${RED}❌ Some devices could not be unmounted:${NC}")"
    for mount_point in "${REMAINING_MOUNTS[@]}"; do
        echo -e "${RED}  - ${mount_point}${NC}"
    done
    log_action "umount_all" "" "/investigation" "failed" "Certains périphériques toujours montés"
    ERRORS=$((ERRORS + 1))
fi

# --- 4. Nettoyage final des dossiers vides résiduels ---
CLEANED=0
while IFS= read -r -d '' dir; do
    if [ -d "$dir" ] && [ -z "$(ls -A "$dir" 2>/dev/null)" ]; then
        sudo rmdir "$dir" 2>/dev/null && {
            echo -e "$(vigil_text "${GREEN}🧹 Dossier résiduel supprimé : $dir${NC}" "${GREEN}🧹 Leftover directory removed: $dir${NC}")"
            CLEANED=$((CLEANED + 1))
        }
    fi
done < <(find /investigation -mindepth 1 -depth -type d -print0 2>/dev/null)
[ "$CLEANED" -gt 0 ] && log_action "cleanup" "" "/investigation" "success" "$CLEANED dossiers résiduels supprimés"

# --- 5. Nettoyage du contexte actif (anti mauvaise manipulation) ---
# Une fois /investigation vide (tout démonté), on efface l'utilisateur et le
# projet actifs pour éviter qu'une action suivante ne s'exécute par erreur
# avec un contexte devenu incohérent.
if [ ${#REMAINING_MOUNTS[@]} -eq 0 ]; then
    if [ "${VIGIL_DEVICE_MANAGED:-}" != 1 ] && [ -z "${VIGIL_LEGACY_CASE_DIR:-}" ]; then rm -f "$ACTIVE_USER_FILE" "$ACTIVE_PROJECT_FILE"; fi 2>/dev/null || true
    log_action "clear_active" "" "/investigation" "success" "Contexte actif (utilisateur/projet) effacé après démontage"
fi

final_pause
