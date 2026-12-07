#!/bin/bash
export VIGIL_VISUAL_PANELS=1
set -uo pipefail

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"

# --- Demontage des peripheriques de stockage montes dans /stockage ---

# --- Couleurs ---
RED='\e[91m'
GREEN='\e[92m'
YELLOW='\e[93m'
BLUE='\e[96m'
NC='\e[0m'

. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-terminal.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-ops.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-render-session.sh"
vigil_device_begin

print_banner() {
    vigil_logo
}

ERRORS=0
unmounted_count=0

# --- Verifier qu'un utilisateur actif est selectionne ---
# --- Contexte actif (utilisateur + projet) : non bloquant pour le démontage ---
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

mkdir -p "$PROJECT_LOG_DIR" 2>/dev/null || true

log_action() {
    local action="$1"
    local device="$2"
    local file_path="$3"
    local status="$4"
    local message="$5"

    [ "${VIGIL_QT_STORAGE:-}" != "1" ] && [ "$ACTIVE_PROJECT" = "(no-project)" ] && return
    local timestamp=$(date +"%Y-%m-%dT%H:%M:%S.%6NZ")
    local log_entry="[$timestamp] User:$ACTIVE_USER | Entity:$ACTIVE_ENTITY | Project:$ACTIVE_PROJECT | Action:$action | Device:$device | File:$file_path | Status:$status | Message:$message"

    echo "$log_entry" | "${LOG_WRITER[@]}" -a "$PROJECT_LOG_DIR/chain_of_custody.log" > /dev/null 2>&1 || true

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
        [ -n "$json_entry" ] && echo "$json_entry" | "${LOG_WRITER[@]}" -a "$PROJECT_LOG_DIR/actions.log" > /dev/null 2>&1 || true
    fi
}


# --- Lister les points de montage reels sous /stockage (recursif) ---
# Les montages multi-partitions sont imbriques (/stockage/<disk>/<part>).
# /proc/mounts est la source de verite du noyau ; fallback lsblk (lit /sys).
# Tri du plus profond au moins profond (demontage enfants avant parents).
list_mounts_under_stockage() {
    local mounts
    mounts=$(vigil_mounts_in_zone /stockage) || return 1
    if [ -n "${VIGIL_DEVICE_TARGET:-}" ]; then
        printf '%s\n' "$mounts" | grep -Fx -- "$VIGIL_DEVICE_TARGET" || true
    else
        printf '%s\n' "$mounts"
    fi
}


final_pause() {
    echo ""
    if [ "${VIGIL_STEP_WORKFLOW:-0}" = 1 ]; then
        local event
        event=$(jq -cn --arg count "$unmounted_count" --argjson errors "$ERRORS" \
            --arg a "$(vigil_text 'Supports démontés' 'Media unmounted')" \
            --arg b "$(vigil_text Erreurs Errors)" \
            '{version:1,type:"workflow-summary",rows:[[$a,$count],[$b,$errors]]}') &&
            vigil_render_service_send "$event" || true
        return "$((ERRORS != 0))"
    fi
    if [ "${VIGIL_FULL_SCAN:-0}" != 1 ] && [ "${VIGIL_QT_STORAGE:-0}" != 1 ]; then
        vigil_operation_result "$(vigil_text 'VIGIL / DÉMONTAGE' 'VIGIL / UNMOUNT')" \
            "$(vigil_text Zone Zone)" "$STOCKAGE_DIR" \
            "$(vigil_text Erreurs Errors)" "$ERRORS" \
            "$(vigil_text Résultat Result)" "$([ "$ERRORS" -eq 0 ] && vigil_text 'Terminé sans erreur' 'Completed without errors' || vigil_text 'Incomplet ou refusé' 'Incomplete or refused')"
    fi
    if [ "$ERRORS" -gt 0 ]; then
        [ "${VIGIL_QT_STORAGE:-}" = "1" ] && exit 1
        echo -e "$(vigil_text "${RED}\u274c Script termine avec $ERRORS erreur(s).${NC}" "${RED}❌ Script finished with $ERRORS error(s).${NC}")"
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entree pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        read -r
        exit 1
    else
        echo -e "$(vigil_text "${GREEN}\u2705 Script termine sans erreur.${NC}" "${GREEN}✅ Script finished without errors.${NC}")"
    fi
}

# --- Nettoyer l'ecran ---
if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then clear; fi
if [ "${VIGIL_STEP_WORKFLOW:-0}" != 1 ]; then print_banner; fi
if [ "$ACTIVE_PROJECT" = "(no-project)" ]; then
    echo -e "${BLUE}$(vigil_text "Projet :" "Project:") $(vigil_text "(aucun)" "(none)")${NC}"
else
    echo -e "${BLUE}$(vigil_text "Projet :" "Project:") ${ACTIVE_PROJECT}${NC}"
fi
echo -e "$(vigil_text "${BLUE}Entite : ${ACTIVE_ENTITY} | $(vigil_text "Utilisateur :" "Operator:") ${ACTIVE_USER}${NC}" "${BLUE}Entity: ${ACTIVE_ENTITY} | $(vigil_text "Utilisateur :" "Operator:") ${ACTIVE_USER}${NC}")"
echo ""

# S'assurer que /stockage existe
sudo mkdir -p "$STOCKAGE_DIR" 2>/dev/null || true

# --- 1. Lister tous les points de montage sous /stockage ---
echo -e "$(vigil_text "${BLUE}=== Recherche des peripheriques montes dans $STOCKAGE_DIR ===${NC}" "${BLUE}=== Searching for mounted devices in $STOCKAGE_DIR ===${NC}")"

MOUNT_POINTS=()
if ! mounted=$(list_mounts_under_stockage); then
    vigil_workflow_step 1 failed
    echo "$(vigil_text 'Inventaire de /stockage indisponible.' '/stockage inventory unavailable.')" >&2
    ERRORS=$((ERRORS + 1))
    final_pause
    exit 1
fi
while IFS= read -r dir; do
    [ -n "$dir" ] && MOUNT_POINTS+=("$dir")
done <<< "$mounted"
vigil_workflow_step 1 ok "${#MOUNT_POINTS[@]}"

if [ ${#MOUNT_POINTS[@]} -eq 0 ]; then
    vigil_workflow_step 2 skipped
    vigil_workflow_step 3 running
    echo -e "$(vigil_text "${YELLOW}\u2139\ufe0f  Aucun peripherique monte dans $STOCKAGE_DIR.${NC}" "${YELLOW}ℹ️  No devices mounted in $STOCKAGE_DIR.${NC}")"
    log_action "umount_attempt_stockage" "" "$STOCKAGE_DIR" "info" "Aucun peripherique monte"

    # Nettoyage des dossiers vides residuels
    CLEANED=0
    while IFS= read -r -d '' dir; do
        if [ -d "$dir" ] && [ -z "$(ls -A "$dir" 2>/dev/null)" ]; then
            sudo rmdir "$dir" 2>/dev/null && {
                echo -e "$(vigil_text "${GREEN}\ud83e\uddf9 Dossier vide supprime : $dir${NC}" "${GREEN}🧹 Empty directory removed: $dir${NC}")"
                CLEANED=$((CLEANED + 1))
            }
        fi
    done < <(find "$STOCKAGE_DIR" -mindepth 1 -depth -type d -print0 2>/dev/null)
    [ "$CLEANED" -gt 0 ] && log_action "cleanup_stockage" "" "$STOCKAGE_DIR" "success" "$CLEANED dossiers vides supprimes"

    # Rien n'est monté : le contexte actif est incohérent -> nettoyage.
    [ "${VIGIL_QT_STORAGE:-}" = "1" ] || rm -f "$ACTIVE_USER_FILE" "$ACTIVE_PROJECT_FILE" 2>/dev/null || true
    log_action "clear_active" "" "$STOCKAGE_DIR" "success" "Contexte actif efface (rien monte)"
    vigil_workflow_step 3 ok
    final_pause
    exit 0
fi

vigil_menu_heading "$(vigil_text 'Périphériques à démonter' 'Resources to unmount')"
for mount_point in "${MOUNT_POINTS[@]}"; do
    vigil_menu_emphasis "$mount_point"
done
vigil_menu_end

# --- 2. Demontage de chaque peripherique ---
vigil_workflow_step 2 running
operation_index=0
operation_started=$SECONDS
for MOUNT_POINT in "${MOUNT_POINTS[@]}"; do
    operation_index=$((operation_index + 1))
    if [ "${VIGIL_STEP_WORKFLOW:-0}" = 1 ]; then
        vigil_workflow_step 2 running "$operation_index / ${#MOUNT_POINTS[@]} · $MOUNT_POINT"
    else
        vigil_device_phase "$(vigil_text 'VIGIL / DÉMONTAGE' 'VIGIL / UNMOUNT')" \
        "$(vigil_text Zone Zone)" "/stockage" \
        "$(vigil_text Cible Target)" "$MOUNT_POINT" \
        "$(vigil_text Phase Phase)" "$operation_index / ${#MOUNT_POINTS[@]}" \
        "$(vigil_text Durée Elapsed)" "$((SECONDS-operation_started)) s" \
        "$(vigil_text Erreurs Errors)" "$ERRORS"
    fi
    echo ""
    echo -e "$(vigil_text "${BLUE}--- Traitement de $MOUNT_POINT ---${NC}" "${BLUE}--- Processing $MOUNT_POINT ---${NC}")"

    DEVICE=$(findmnt --noheadings --output SOURCE --mountpoint "$MOUNT_POINT" || true)

    if [ -z "$DEVICE" ]; then
        echo -e "$(vigil_text "${YELLOW}\u26a0\ufe0f  Impossible de determiner le peripherique monte sur $MOUNT_POINT.${NC}" "${YELLOW}⚠️  Cannot identify the device mounted at $MOUNT_POINT.${NC}")"
        log_action "umount_attempt_stockage" "" "$MOUNT_POINT" "warning" "Peripherique monte introuvable"
    fi

    echo -e "$(vigil_text "${YELLOW}Demontage de $MOUNT_POINT...${NC}" "${YELLOW}Unmounting $MOUNT_POINT...${NC}")"
    UMOUNT_OK=0

    if vigil_unmount_target /stockage "$MOUNT_POINT"; then
        UMOUNT_OK=1
    else
        log_action "umount" "$DEVICE" "$MOUNT_POINT" "failed" "Démontage refusé / Unmount refused"
        ERRORS=$((ERRORS + 1))
    fi

    if [ "$UMOUNT_OK" -eq 1 ]; then
        unmounted_count=$((unmounted_count + 1))
        echo -e "$(vigil_text "${GREEN}\u2705 Peripherique $DEVICE demonte avec succes.${NC}" "${GREEN}✅ Device $DEVICE unmounted successfully.${NC}")"
        log_action "umount_stockage" "$DEVICE" "$MOUNT_POINT" "success" "Peripherique demonte"


    fi

    sleep 1
    if [ "$UMOUNT_OK" -eq 1 ] && [ "$MOUNT_POINT" != "$STOCKAGE_DIR" ] && [ -d "$MOUNT_POINT" ]; then
        if [ -z "$(ls -A "$MOUNT_POINT" 2>/dev/null)" ]; then
            sudo rmdir "$MOUNT_POINT" 2>/dev/null && {
                echo -e "$(vigil_text "${GREEN}\ud83e\uddf9 Dossier de montage supprime : $MOUNT_POINT${NC}" "${GREEN}🧹 Mount directory removed: $MOUNT_POINT${NC}")"
                log_action "cleanup_stockage" "$DEVICE" "$MOUNT_POINT" "success" "Repertoire de montage supprime"
            } || {
                echo -e "$(vigil_text "${YELLOW}\u26a0\ufe0f  Impossible de supprimer $MOUNT_POINT (toujours occupe ?).${NC}" "${YELLOW}⚠️  Cannot remove $MOUNT_POINT (still busy?).${NC}")"
                log_action "cleanup_stockage" "$DEVICE" "$MOUNT_POINT" "warning" "Repertoire non supprime (occupe)"
            }
        else
            echo -e "$(vigil_text "${YELLOW}\u26a0\ufe0f  $MOUNT_POINT n'est pas vide, non supprime.${NC}" "${YELLOW}⚠️  $MOUNT_POINT is not empty; not removed.${NC}")"
            log_action "cleanup_stockage" "$DEVICE" "$MOUNT_POINT" "warning" "Repertoire non vide"
        fi
    fi
done

# --- 3. Verification finale ---
if [ "$ERRORS" -eq 0 ]; then vigil_workflow_step 2 ok; else vigil_workflow_step 2 partial; fi
vigil_workflow_step 3 running
echo ""
echo -e "$(vigil_text "${BLUE}=== Verification finale ===${NC}" "${BLUE}=== Final verification ===${NC}")"
REMAINING_MOUNTS=()
if ! remaining=$(list_mounts_under_stockage); then
    vigil_workflow_step 3 failed
    echo "$(vigil_text 'Vérification finale de /stockage indisponible.' 'Final /stockage verification unavailable.')" >&2
    ERRORS=$((ERRORS + 1))
    final_pause
    exit 1
fi
while IFS= read -r dir; do
    [ -n "$dir" ] && REMAINING_MOUNTS+=("$dir")
done <<< "$remaining"

if [ ${#REMAINING_MOUNTS[@]} -eq 0 ]; then
    echo -e "$(vigil_text "${GREEN}\u2705 Tous les peripheriques ont ete demontes avec succes.${NC}" "${GREEN}✅ All devices were unmounted successfully.${NC}")"
    log_action "umount_all_stockage" "" "$STOCKAGE_DIR" "success" "Tous les peripheriques demontes"
else
    echo -e "$(vigil_text "${RED}\u274c Certains peripheriques n'ont pas pu etre demontes :${NC}" "${RED}❌ Some devices could not be unmounted:${NC}")"
    for mount_point in "${REMAINING_MOUNTS[@]}"; do
        echo -e "${RED}  - ${mount_point}${NC}"
    done
    log_action "umount_all_stockage" "" "$STOCKAGE_DIR" "failed" "Certains peripheriques toujours montes"
    ERRORS=$((ERRORS + 1))
fi

if [ "${VIGIL_QT_STORAGE:-}" != "1" ] || [ "${#REMAINING_MOUNTS[@]}" -eq 0 ]; then
# --- 4. Nettoyage final des dossiers vides residuels ---
CLEANED=0
while IFS= read -r -d '' dir; do
    if [ -d "$dir" ] && [ -z "$(ls -A "$dir" 2>/dev/null)" ]; then
        sudo rmdir "$dir" 2>/dev/null && {
            echo -e "$(vigil_text "${GREEN}\ud83e\uddf9 Dossier residuel supprime : $dir${NC}" "${GREEN}🧹 Leftover directory removed: $dir${NC}")"
            CLEANED=$((CLEANED + 1))
        }
    fi
done < <(find "$STOCKAGE_DIR" -mindepth 1 -depth -type d -print0 2>/dev/null)
[ "$CLEANED" -gt 0 ] && log_action "cleanup_stockage" "" "$STOCKAGE_DIR" "success" "$CLEANED dossiers residuels supprimes"

fi

# --- 5. Nettoyage du contexte actif (anti mauvaise manipulation) ---
# Une fois /stockage vide (tout démonté), on efface l'utilisateur et le
# projet actifs pour éviter qu'une action suivante ne s'exécute par erreur
# avec un contexte devenu incohérent.
if [ ${#REMAINING_MOUNTS[@]} -eq 0 ]; then
    [ "${VIGIL_QT_STORAGE:-}" = "1" ] || rm -f "$ACTIVE_USER_FILE" "$ACTIVE_PROJECT_FILE" 2>/dev/null || true
    log_action "clear_active" "" "$STOCKAGE_DIR" "success" "Contexte actif (utilisateur/projet) effacé après démontage"
fi

if [ "$ERRORS" -eq 0 ]; then vigil_workflow_step 3 ok; else vigil_workflow_step 3 partial; fi
final_pause
