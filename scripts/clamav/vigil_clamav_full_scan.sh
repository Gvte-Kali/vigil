#!/bin/bash
set -uo pipefail

# --- Scan antivirus complet : montage -> scan ClamAV -> demontage ---
#
# Enchaine 3 etapes dans un seul terminal :
#   1. Montage d'un peripherique dans /investigation (interactif)
#   2. Scan antivirus ClamAV sur tous les dossiers montes (non-interactif)
#   3. Demontage de /investigation
#
# L'utilisateur choisit le peripherique a monter (etape 1), puis le scan
# s'execute automatiquement, puis le peripherique est demonte.
#
# Utilisateur : passe en argument (--user NOM) ou choisi interactivement
# parmi les utilisateurs configures ; le script ne demande jamais de saisir
# un nom libre.

# --- Couleurs ---
RED='\e[91m'
GREEN='\e[92m'
YELLOW='\e[93m'
BLUE='\e[96m'
GREY='\e[90m'
BOLD='\e[1m'
NC='\e[0m'

. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-terminal.sh"
vigil_color_policy
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-device-ops.sh"
. "$(dirname -- "${BASH_SOURCE[0]}")/../lib/vigil-render-session.sh"
vigil_device_begin

print_banner() {
    vigil_logo
}

print_options_table() {
    echo -e "${BOLD}  Récapitulatif${NC}"
    echo -e "${GREY}  ---------------------------------${NC}"
    echo -e "  $(vigil_text "Utilisateur :" "Operator:") ${BOLD}${ACTIVE_USER}${NC}"
    echo -e "  Archives    : ${BOLD}contenu scanné${NC}"
    echo -e "  Taille max  : ${BOLD}$([ "$SIZE_MODE" = "limit" ] && echo "limitée (512 Mo max)" || echo "illimitée (2047 Mo max)")${NC}"
    echo -e "  Chiffrées   : ${BOLD}signalées${NC}"
    echo ""
}

# --- Utilisateur : passe en argument ou choisi interactivement ---
VIGIL_BASE="${VIGIL_BASE:-/opt/vigil}"
USERS_DIR="$VIGIL_BASE/data/users"
ACTIVE_USER_FILE="$VIGIL_BASE/data/active_user"
SELECTED_USER=""
ACTIVE_USER=""

SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MOUNT_SCRIPT="$SCRIPT_DIR/analyse/vigil_usb_mount.sh"
SCAN_SCRIPT="$SCRIPT_DIR/clamav/vigil_clamav_scan.sh"
UMOUNT_SCRIPT="$SCRIPT_DIR/analyse/vigil_usb_umount.sh"

ERRORS=0
workflow_started=$SECONDS
VIGIL_WORKFLOW_STARTED=$(python3 -c 'import time; print(time.monotonic())') || exit 1
export VIGIL_WORKFLOW_STARTED
trap 'trap - EXIT; av_finish 130; exit 130' INT
trap 'trap - EXIT; av_finish 143; exit 143' TERM
export VIGIL_FULL_SCAN=1
# One step namespace for the entire scan. The mount child uses steps 1–6;
# the orchestrator owns 7–11, and unmount must not overwrite mount states.
av_step() {
    vigil_workflow_step "$@"
}
av_read() {
    local variable=$1 prompt=$2 key typed="" overflow=0 event
    if [ "${AV_WORKFLOW_ACTIVE:-0}" != 1 ]; then
        printf '%s' "$prompt"
        IFS= read -r "$variable"
        return
    fi
    while true; do
        event=$(jq -cn --arg prompt "$prompt" --arg answer "$typed" '{type:"workflow-prompt",prompt:$prompt,answer:$answer}') || return 1
        printf '%s\n' "$event" | python3 "$VIGIL_RENDER_CLIENT" || return 1
        IFS= read -rsn1 key || return 1
        case "$key" in
            '') [ "$overflow" -eq 0 ] || return 1; printf -v "$variable" '%s' "$typed"; return 0 ;;
             {
    if [ "${AV_WORKFLOW_ACTIVE:-0}" = 1 ]; then
        # The permanent panel replaces the former five-phase header.
        unset VIGIL_WORKFLOW_PHASE
        export VIGIL_COMPACT_SCAN=1
        return 0
    fi
    export VIGIL_WORKFLOW_PHASE="$1"
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        export VIGIL_COMPACT_SCAN=1
        jq -cn --arg title "$1" --arg detail "$(vigil_text 'En cours…' 'Running…')" '{type:"activity",title:$title,detail:$detail}' | python3 "$VIGIL_RENDER_CLIENT" && return 0
    fi
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] &&
       [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ]; then
        export VIGIL_COMPACT_SCAN=1
    fi
    if [ "${VIGIL_COMPACT_SCAN:-0}" = 1 ]; then
        vigil_style '1;96' "$1"
    else
        vigil_menu_heading "$1"
        vigil_menu_field "$(vigil_text 'Durée totale' 'Workflow elapsed')" "$(printf '%02d:%02d:%02d' "$(((SECONDS-workflow_started)/3600))" "$(((SECONDS-workflow_started)/60%60))" "$(((SECONDS-workflow_started)%60))")"
        vigil_menu_end
    fi
}
# Open one private graphical session before the initial operator/report prompts.
workflow_render_start() {
    [ -t 0 ] && [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] &&
    [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] || return 0
    # Interactive privilege acquisition must stay outside captured terminal output.
    if [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null; then return 0; fi
    command -v jq >/dev/null 2>&1 || return 0
    local python="$VIGIL_BASE/.venv/bin/python" dims i
    [ -x "$python" ] || python=python3
    WORKFLOW_RENDER_DIR=$(mktemp -d -t vigil-render.XXXXXXXX) || return 0
    VIGIL_RENDER_CLIENT="$SCRIPT_DIR/../vigil/render_client.py"
    dims=$(stty size <&0 2>/dev/null) || dims="40 100"
    read -r VIGIL_RENDER_ROWS VIGIL_RENDER_WIDTH <<< "$dims"
    VIGIL_RENDER_SOCKET="$WORKFLOW_RENDER_DIR/render.sock"
    exec {VIGIL_WORKFLOW_TERMINAL_FD}>&1
    export VIGIL_RENDER_CLIENT VIGIL_RENDER_SOCKET VIGIL_RENDER_ROWS VIGIL_RENDER_WIDTH VIGIL_WORKFLOW_TERMINAL_FD
    "$python" "$SCRIPT_DIR/../vigil/render_session.py" --socket "$VIGIL_RENDER_SOCKET" < /dev/null >&"$VIGIL_WORKFLOW_TERMINAL_FD" &
    WORKFLOW_RENDER_PID=$!
    for ((i=0;i<50;i++)); do
        if [ -S "$VIGIL_RENDER_SOCKET" ]; then
            local steps
            if [ "${VIGIL_LANG:-fr}" = en ]; then
                steps='["Preparation and baseline","USB detection","USB security checks","Media selection","Read-only mount","SHA-256 integrity","ClamAV preparation","ClamAV scan","Additional checks and YARA","Finalization and unmount","PDF report"]'
            else
                steps='["Préparation et relevé initial","Détection USB","Contrôles de sécurité USB","Sélection des supports","Montage en lecture seule","Intégrité SHA-256","Préparation ClamAV","Analyse ClamAV","Contrôles complémentaires et YARA","Finalisation et démontage","Rapport PDF"]'
            fi
            if jq -cn --argjson steps "$steps" '{type:"workflow-start",steps:$steps}' | python3 "$VIGIL_RENDER_CLIENT"; then
                AV_WORKFLOW_ACTIVE=1
                export VIGIL_STEP_WORKFLOW=1 VIGIL_USB_WORKFLOW=1 VIGIL_COMPACT_SCAN=1 VIGIL_AV_STEP_WORKFLOW=1
                return 0
            fi
            break
        fi
        kill -0 "$WORKFLOW_RENDER_PID" 2>/dev/null || break
        sleep 0.1
    done
    workflow_render_close
}
workflow_render_close() {
    # Early failure paths still publish the partial report via the EXIT trap.
    [ "${AV_WORKFLOW_ACTIVE:-0}" != 1 ] || return 0
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        local closed=0
        printf '%s\n' '{"type":"close"}' | python3 "$VIGIL_RENDER_CLIENT" && closed=1
        if [ -n "${WORKFLOW_RENDER_PID:-}" ]; then
            if [ "$closed" -ne 1 ]; then kill "$WORKFLOW_RENDER_PID" 2>/dev/null || true; fi
            wait "$WORKFLOW_RENDER_PID" 2>/dev/null || true
        fi
        unset VIGIL_RENDER_SOCKET
    fi
    if [ -n "${WORKFLOW_RENDER_DIR:-}" ]; then rm -rf -- "$WORKFLOW_RENDER_DIR"; fi
}
workflow_run() {
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then "$@"; return "$?"; fi
    local -a rc
    # Preserve stdin for explicit operator prompts; only capture diagnostic output.
    if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
        "$@" 2>&1 | tee -a -- "$VIGIL_ANTIVIRUS_REPORT_RUN/terminal-diagnostics.log" | python3 "$VIGIL_RENDER_CLIENT" stream
        rc=("${PIPESTATUS[@]}")
    else
        "$@" 2>&1 | python3 "$VIGIL_RENDER_CLIENT" stream
        rc=("${PIPESTATUS[@]}")
    fi
    return "${rc[0]}"
}
workflow_notice() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        jq -cn --arg text "$1" '{type:"notice",text:$text}' | python3 "$VIGIL_RENDER_CLIENT" && return 0
    fi
    printf '%s\n' "$1"
}
# --- Parsing des arguments (transmis au scan ClamAV) ---
# --pdf/--no-pdf : activer/désactiver le rapport PDF consolidé
# --log/--no-log : conserver/ne pas conserver le fichier journal clamscan
# --user NOM     : utilisateur passe directement (pas de sélection interactive)
SCAN_ARGS=()
INTEGRITY_MODE=fast
SCAN_PROFILE=standard
MOUNTED_ONLY=0
GEN_PDF=1
CUSTOM_REPORT_NAME=
REPORT_NAME_SET=0
SIZE_SET=0
SIZE_MODE="unlimited"
while [ $# -gt 0 ]; do
    case "$1" in
        --profile) if [ "$#" -lt 2 ]; then echo "Missing scan profile / Profil manquant" >&2; exit 2; fi; shift; SCAN_PROFILE="$1" ;;
        --profile=*) SCAN_PROFILE="${1#--profile=}" ;;
        --mounted-only) MOUNTED_ONLY=1 ;;
        --integrity) [ "$#" -ge 2 ] || exit 2; shift; INTEGRITY_MODE="$1" ;;
        --integrity=*) INTEGRITY_MODE="${1#*=}" ;;
        --help) printf 'Usage: %s [--profile standard|deep] [--user OPERATOR] [--report-name NAME] [--offline] [--verbose] [--mounted-only] [--integrity fast|full]\n' "$0"; exit 0 ;;
        --pdf)    GEN_PDF=1 ;;
        --no-pdf) GEN_PDF=0 ;;
        --report-name)
            if [ "$#" -lt 2 ]; then echo "Nom de rapport manquant / Missing report name" >&2; exit 1; fi
            shift
            CUSTOM_REPORT_NAME="$1"
            REPORT_NAME_SET=1
            ;;
        --log)    SCAN_ARGS+=(--log) ;;
        --no-log) SCAN_ARGS+=(--no-log) ;;
        --user)
            shift
            SELECTED_USER="${1:-}"
            ;;
        --user=*)
            SELECTED_USER="${1#--user=}"
            ;;
        --verbose)    SCAN_ARGS+=(--verbose); export VIGIL_SCAN_VERBOSE=1 ;;
        --offline)     SCAN_ARGS+=(--offline) ;;
        --archives)    SCAN_ARGS+=(--archives) ;;
        --no-archives) SCAN_ARGS+=(--no-archives) ;;
        --size-unlimited) SCAN_ARGS+=(--size-unlimited); SIZE_SET=1; SIZE_MODE="unlimited" ;;
        --size-limit)     SCAN_ARGS+=(--size-limit); SIZE_SET=1; SIZE_MODE="limit" ;;
        --alert-encrypted)    SCAN_ARGS+=(--alert-encrypted) ;;
        --no-alert-encrypted) SCAN_ARGS+=(--no-alert-encrypted) ;;
    esac
    shift
done

# Only the two explicitly approved profiles are accepted.
case "$SCAN_PROFILE" in
    standard|deep) ;;
    *) echo "Profil invalide / Invalid profile: $SCAN_PROFILE" >&2; exit 2 ;;
esac

export VIGIL_SCAN_PROFILE="$SCAN_PROFILE"
export VIGIL_VISUAL_PANELS=1

# --- Options transmises au scan ClamAV ---
# Archives (contenu scanné, --scan-archive=yes explicite), alerte sur les
# archives chiffrées et taille illimitée (plafond réel ClamAV : 2047M)
# sont FORCÉS par défaut, sans question interactive. Les flags
# --no-archives / --no-alert-encrypted / --size-limit restent des overrides
# CLI, propagés via SCAN_ARGS au scan ClamAV.
print_banner
workflow_render_start
trap 'rc=$?; av_finish "$rc"' EXIT

echo -e "${BLUE}=== Utilisateur ===${NC}"
echo ""

# --- Sélection de l'utilisateur ---
# Si un utilisateur a été passé en argument (--user), l'utiliser tel quel.
# Sinon, lister les utilisateurs configurés ($VIGIL_BASE/data/users) et
# laisser l'opérateur en choisir un par numéro. Le script ne demande jamais
# de saisir un nom libre : seuls les utilisateurs configurés sont acceptés.
if [ -n "$SELECTED_USER" ]; then
    ACTIVE_USER="$SELECTED_USER"
    echo -e "${GREY}--user : utilisateur fourni en argument.${NC}"
    echo -e "  ${BOLD}${ACTIVE_USER}${NC}"
else
    # Lister les utilisateurs configurés (un dossier par utilisateur, avec
    # un fichier profile.json, comme dans la page Configuration de la GUI).
    USERS_LIST=()
    if [ -d "$USERS_DIR" ]; then
        while IFS= read -r -d '' udir; do
            [ -f "$udir/profile.json" ] && USERS_LIST+=("$(basename "$udir")")
        done < <(find "$USERS_DIR" -maxdepth 1 -mindepth 1 -type d -print0 2>/dev/null | sort -z)
    fi

    if [ "${#USERS_LIST[@]}" -eq 0 ]; then
        echo -e "${RED}❌ Aucun utilisateur configuré.${NC}"
        echo "Créez un utilisateur via la page Configuration de la GUI"
        echo "(Configuration du système → Utilisateurs)."
        echo ""
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        av_pause
        exit 1
    fi

    # Environnement non interactif (stdin fermé) : utiliser l'utilisateur
    # actif s'il existe, sinon prendre le premier utilisateur configuré.
    if ! [ -t 0 ]; then
        if [ -f "$ACTIVE_USER_FILE" ]; then
            ACTIVE_USER=$(cat "$ACTIVE_USER_FILE" 2>/dev/null)
        fi
        if [ -z "$ACTIVE_USER" ] || ! printf '%s\n' "${USERS_LIST[@]}" | grep -qx "$ACTIVE_USER"; then
            ACTIVE_USER="${USERS_LIST[0]}"
        fi
        echo -e "${GREY}Mode non interactif : utilisateur « ${ACTIVE_USER} » sélectionné automatiquement.${NC}"
    else
        echo -e "${GREY}Sélectionnez l'utilisateur qui effectue le scan :${NC}"
        echo ""
        vigil_menu_heading "$(vigil_text "Opérateur" "Operator")"
        for idx in "${!USERS_LIST[@]}"; do
            vigil_menu_item "$((idx+1))" "${USERS_LIST[$idx]}"
        done
        vigil_menu_item q "$(vigil_text Quitter Quit)"
        vigil_menu_end
        echo ""
        while true; do
            av_read CHOICE "$(vigil_text "Numéro de l’opérateur (q pour quitter) : " "Operator number (q to quit): ")" || exit 1
            [ -z "$CHOICE" ] && continue
            if [ "$CHOICE" = "q" ]; then
                echo -e "${YELLOW}$(vigil_text "Annulé." "Cancelled.")${NC}"
                if [ "${AV_WORKFLOW_ACTIVE:-0}" = 1 ]; then av_step 1 cancelled; exit 130; fi
                exit 0
            fi
            if ! [[ "$CHOICE" =~ ^[0-9]+$ ]] || [ "$CHOICE" -lt 1 ] || [ "$CHOICE" -gt "${#USERS_LIST[@]}" ]; then
                echo -e "${RED}❌ Numéro invalide : $CHOICE${NC}"
                continue
            fi
            ACTIVE_USER="${USERS_LIST[$((CHOICE-1))]}"
            break
        done
    fi
fi

echo ""

# Managed callers pass the profile explicitly. Direct launches resolve it in Core.
VIGIL_CLAMAV_DB_DIR=$(python3 "$SCRIPT_DIR/../vigil/clamav.py" directory) || exit 1
export VIGIL_CLAMAV_DB_DIR

if [ "$GEN_PDF" = 1 ]; then
    report_tool="$SCRIPT_DIR/../vigil/antivirus_reports.py"
    report_started=$(date -Iseconds)
    report_default=$(python3 "$report_tool" name "$report_started" "") || exit 1
    while true; do
        if [ "$REPORT_NAME_SET" = 0 ]; then
            av_read CUSTOM_REPORT_NAME "$(vigil_text "Nom du rapport final" "Final report name") [$report_default] : " || exit 1
        fi
        if report_name=$(python3 "$report_tool" name "$report_started" -- "$CUSTOM_REPORT_NAME"); then
            break
        fi
        [ "$REPORT_NAME_SET" = 0 ] || exit 1
    done
    if [ -z "${VIGIL_LEGACY_SCAN_DIR:-}" ]; then
        mkdir -p -- "$VIGIL_BASE/rapports" || exit 1
        VIGIL_LEGACY_SCAN_DIR=$(mktemp -d -- "$VIGIL_BASE/rapports/scan-XXXXXXXX") || exit 1
        export VIGIL_LEGACY_SCAN_DIR
    fi
    export VIGIL_ANTIVIRUS_REPORT_RUN="$VIGIL_LEGACY_SCAN_DIR"
    printf '%s\n' "$SCAN_PROFILE" > "$VIGIL_ANTIVIRUS_REPORT_RUN/scan-profile.txt"
    export VIGIL_MOUNT_TRIAGE_JSON_OUT="$VIGIL_ANTIVIRUS_REPORT_RUN/usb-triage.json"
    _scan_rc=125
    finalize_report() {
        local workflow_status="$?" report_status=0
        trap - EXIT
        av_step 11 running
        phase "$(vigil_text "[5/5] Génération du rapport PDF" "[5/5] PDF report generation")"
        workflow_run python3 "$report_tool" publish "$VIGIL_ANTIVIRUS_REPORT_RUN" "$report_name" "$report_started" \
            "$ACTIVE_USER" "${VIGIL_LEGACY_PROJECT:-}" "$_scan_rc" "$workflow_status" || report_status=$?
        if [ "${AV_WORKFLOW_ACTIVE:-0}" = 1 ]; then
            if [ "$report_status" -eq 0 ]; then av_step 11 ok; else av_step 11 partial; fi
            vigil_workflow_summary "$(vigil_text Profil Profile)" "$SCAN_PROFILE" "ClamAV" "$_scan_rc" "$(vigil_text 'Code rapport' 'Report code')" "$report_status" "$(vigil_text Erreurs Errors)" "$ERRORS"
            local final_code="$workflow_status"
            if [ "$workflow_status" -eq 0 ]; then final_code="$report_status"; elif [ "$report_status" -eq 2 ] && [ "$workflow_status" -eq 1 ]; then final_code=2; fi
            av_finish "$final_code"
        elif [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
            jq -cn --arg title "$(vigil_text 'VIGIL / RÉSULTAT FINAL' 'VIGIL / FINAL RESULT')" --arg scan "$_scan_rc" --arg workflow "$workflow_status" --arg report "$report_status" '{type:"result",title:$title,rows:[["ClamAV script exit code", $scan],["Workflow exit code",$workflow],["Report coverage code",$report]]}' | python3 "$VIGIL_RENDER_CLIENT" || true
        fi
        workflow_render_close
        if [ "$workflow_status" -eq 0 ]; then exit "$report_status"; fi
        if [ "$report_status" -eq 2 ] && [ "$workflow_status" -eq 1 ]; then exit 2; fi
        exit "$workflow_status"
    }
    trap finalize_report EXIT
    SCAN_ARGS+=(--no-pdf --log)
else
    SCAN_ARGS+=(--no-pdf)
fi

# --- Plus aucune question après le choix de l'utilisateur ---
# Le scan du contenu des archives, le signalement des archives chiffrées et
# le mode de taille (illimité, plafond 2047M) sont FORCÉS par défaut.
# Les flags --no-archives / --no-alert-encrypted / --size-limit restent
# disponibles en override CLI et sont propagés via SCAN_ARGS au scan.

if [ "${AV_WORKFLOW_ACTIVE:-0}" != 1 ]; then
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then clear; fi
    print_banner
fi
av_step 1 running
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    phase "$(vigil_text "[1/5] Vérification des montages existants" "[1/5] Verify existing mounts")"
else
    phase "$(vigil_text "[1/5] Configuration et montage du support" "[1/5] Configuration and mounting")"
fi
if [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
    echo ""
    print_options_table
else
    workflow_notice "$(vigil_text Profil Profile) · $([ "$SCAN_PROFILE" = deep ] && vigil_text Approfondi Deep || vigil_text Standard Standard)"
fi

if [ "$MOUNTED_ONLY" -eq 0 ] && [ ! -f "$MOUNT_SCRIPT" ]; then
    workflow_render_close
    echo -e "${RED}❌ Script de montage introuvable : $MOUNT_SCRIPT${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

source "$SCRIPT_DIR/clamav/vigil_scan_mounts.sh" || exit 1
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    if ! python3 -I "$VIGIL_BASE/scripts/analyse/vigil_census_mount_guard.py" >/dev/null; then
        echo "$(vigil_text "Scan refusé : montages d’investigation non vérifiables en lecture seule." "Scan refused: investigation mounts are not verified read-only.")" >&2
        exit 1
    fi
    _mount_rc=0
    for step in 1 2 3 4; do av_step "$step" skipped; done
    av_step 5 ok
    av_step 6 skipped
else
    if [ -n "${VIGIL_LEGACY_CASE_DIR:-}" ]; then
        if ! read_investigation_mounts /investigation; then
            echo "Impossible de vérifier les montages sous /investigation." >&2
            exit 1
        fi
        if [ "${#INVESTIGATION_MOUNTS[@]}" -ne 0 ]; then
            echo "Scan annulé : /investigation contient déjà un montage." >&2
            exit 1
        fi
    fi
    case "$INTEGRITY_MODE" in
        fast) mount_integrity=deferred ;;
        full) mount_integrity=1 ;;
        *) echo "Invalid integrity policy" >&2; exit 2 ;;
    esac
    VIGIL_CASE_INTEGRITY="$mount_integrity" VIGIL_CASE_CENSUS=1 workflow_run bash "$MOUNT_SCRIPT"
    _mount_rc=$?
fi
if [ "$_mount_rc" -eq 3 ]; then
    workflow_notice "$(vigil_text 'Montage partiel. Analyse des volumes montés et démontage en fin de parcours.' 'Partial mounting. Scanning mounted volumes and unmounting at the end.')"
    ERRORS=$((ERRORS + 1))
elif [ "$_mount_rc" -ne 0 ]; then
    workflow_render_close
    echo -e "${RED}❌ Échec du montage (code $_mount_rc). Abandon du scan.${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

# Un disque peut être monté directement ou via une arborescence disque/partition.
if ! read_investigation_mounts /investigation || [ "${#INVESTIGATION_MOUNTS[@]}" -eq 0 ]; then
    workflow_render_close
    echo -e "${YELLOW}⚠️  Aucun périphérique monté dans /investigation. Scan antivirus ignoré.${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

if [ "$GEN_PDF" = 1 ]; then
    for target in "${INVESTIGATION_MOUNTS[@]}"; do
        findmnt -n --mountpoint "$target" -o SOURCE,FSTYPE,OPTIONS,TARGET
        source_device=$(findmnt -n --mountpoint "$target" -o SOURCE)
        if [ -b "$source_device" ]; then
            lsblk -dn -P -o MODEL,SERIAL,WWN,UUID,SIZE -- "$source_device" || true
        fi
    done > "$VIGIL_ANTIVIRUS_REPORT_RUN/support.txt"
fi

# --- Etape 2 : Scan antivirus ---
av_step 7 running
phase "$(vigil_text "[2/5] Analyse antivirus — ClamAV" "[2/5] Antivirus analysis — ClamAV")"

if [ ! -f "$SCAN_SCRIPT" ]; then
    av_step 7 failed
    workflow_notice "❌ $(vigil_text 'Script de scan introuvable' 'Scan script missing') : $SCAN_SCRIPT"
    ERRORS=$((ERRORS + 1))
else
    # Mode non-interactif : tous les dossiers, confirmation auto, commentaire vide.
    # L'utilisateur sélectionné est propagé au scan pour le rapport PDF.
    workflow_run bash "$SCAN_SCRIPT" "${SCAN_ARGS[@]}" --all --yes --comment "" --user "$ACTIVE_USER"
    _scan_rc=$?
    if [ "$_scan_rc" -ne 0 ]; then
        av_step 8 failed
        workflow_notice "❌ $(vigil_text 'Erreur du scan antivirus' 'Antivirus scan error') (code $_scan_rc)."
        ERRORS=$((ERRORS + 1))
    else
        av_step 8 ok
    fi
fi

# --- Complementary static analysis (unprivileged, before unmounting) ---
av_step 9 running
phase "$(vigil_text "[3/5] Contrôles de sécurité complémentaires" "[3/5] Additional security checks")"
ENRICH_SCRIPT="$SCRIPT_DIR/../vigil/av_enrichment.py"
ENRICH_PYTHON="$VIGIL_BASE/.venv/bin/python"
[ -x "$ENRICH_PYTHON" ] || ENRICH_PYTHON=$(command -v python3)
if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
    enrich_out="$VIGIL_ANTIVIRUS_REPORT_RUN/scan-enrichment.json"
else
    enrich_out=$(mktemp --tmpdir vigil-av-enrichment.XXXXXXXX.json) || exit 1
    trap 'rc=$?; rm -f -- "$enrich_out"; av_finish "$rc"' EXIT
fi
if [ -f "$ENRICH_SCRIPT" ]; then
    roots=()
    for target in "${INVESTIGATION_MOUNTS[@]}"; do roots+=(--root "$target"); done
    if [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
        printf '%s\n' "$(vigil_text "Contrôles complémentaires ($SCAN_PROFILE)..." "Additional checks ($SCAN_PROFILE)...")"
    fi
    workflow_run "$ENRICH_PYTHON" "$ENRICH_SCRIPT" --profile "$SCAN_PROFILE" "${roots[@]}" --output "$enrich_out"
    enrichment_rc=$?
    if [ "$enrichment_rc" -ne 0 ]; then
        av_step 9 partial
        ERRORS=$((ERRORS + 1))
        workflow_notice "$(vigil_text "Contrôles complémentaires incomplets (code $enrichment_rc)." "Additional checks incomplete (code $enrichment_rc).")"
    else
        av_step 9 ok
    fi
else
    av_step 9 failed
    workflow_notice "$(vigil_text "Moteur de contrôles complémentaires introuvable." "Additional-check engine missing.")"
    if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
        printf '{"profile":"%s","coverage":"partial","coverage_issues":["enrichment engine missing"],"findings":[],"counts":{},"engines":{}}\n' "$SCAN_PROFILE" > "$enrich_out"
    fi
fi

# --- Etape 3 : Demontage ---
av_step 10 running
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    phase "$(vigil_text "[4/5] Finalisation (supports conservés)" "[4/5] Finalization (keep mounts)")"
else
    phase "$(vigil_text "[4/5] Finalisation et démontage" "[4/5] Finalization and unmounting")"
fi

if [ "$MOUNTED_ONLY" -eq 1 ]; then
    av_step 10 skipped
    workflow_notice "$(vigil_text "Supports conservés montés : démontage laissé à l’opérateur." "Devices remain mounted: unmounting is left to the operator.")"
elif [ ! -f "$UMOUNT_SCRIPT" ]; then
    av_step 10 failed
    workflow_notice "❌ $(vigil_text 'Script de démontage introuvable' 'Unmount script missing') : $UMOUNT_SCRIPT"
    ERRORS=$((ERRORS + 1))
else
    VIGIL_STEP_WORKFLOW=0 VIGIL_USB_WORKFLOW=0 VIGIL_CASE_INTEGRITY=auto workflow_run bash "$UMOUNT_SCRIPT"
    _umount_rc=$?
    if [ "$_umount_rc" -ne 0 ]; then
        av_step 10 failed
        workflow_notice "❌ $(vigil_text 'Erreur du démontage' 'Unmount error') (code $_umount_rc)."
        ERRORS=$((ERRORS + 1))
    else
        av_step 10 ok
    fi
fi

# --- Resume final ---
if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then echo ""; fi
if [ "$ERRORS" -gt 0 ]; then
    workflow_notice "$(vigil_text "Scan antivirus complet terminé avec $ERRORS erreur(s)." "Full antivirus scan completed with $ERRORS error(s).")"
elif [ "$GEN_PDF" = 0 ]; then
    phase "$(vigil_text "[5/5] Rapport PDF désactivé" "[5/5] PDF report disabled")"
    workflow_notice "$(vigil_text 'Analyses terminées — consulter les résultats des moteurs.' 'Analysis complete — see engine results.')"
fi
if [ "$GEN_PDF" = 0 ]; then
    av_step 11 skipped
    workflow_render_close
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
fi
if [ "$ERRORS" -gt 0 ]; then
    exit 1
fi
exit 0
\177'| {
    export VIGIL_WORKFLOW_PHASE="$1"
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        export VIGIL_COMPACT_SCAN=1
        jq -cn --arg title "$1" --arg detail "$(vigil_text 'En cours…' 'Running…')" '{type:"activity",title:$title,detail:$detail}' | python3 "$VIGIL_RENDER_CLIENT" && return 0
    fi
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] &&
       [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ]; then
        export VIGIL_COMPACT_SCAN=1
    fi
    if [ "${VIGIL_COMPACT_SCAN:-0}" = 1 ]; then
        vigil_style '1;96' "$1"
    else
        vigil_menu_heading "$1"
        vigil_menu_field "$(vigil_text 'Durée totale' 'Workflow elapsed')" "$(printf '%02d:%02d:%02d' "$(((SECONDS-workflow_started)/3600))" "$(((SECONDS-workflow_started)/60%60))" "$(((SECONDS-workflow_started)%60))")"
        vigil_menu_end
    fi
}
# A private workflow session is opened only after the initial operator/report prompts.
workflow_render_start() {
    [ -t 0 ] && [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] &&
    [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] || return 0
    # Interactive privilege acquisition must stay outside captured terminal output.
    if [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null; then return 0; fi
    command -v jq >/dev/null 2>&1 || return 0
    local python="$VIGIL_BASE/.venv/bin/python" dims i
    [ -x "$python" ] || python=python3
    WORKFLOW_RENDER_DIR=$(mktemp -d -t vigil-render.XXXXXXXX) || return 0
    VIGIL_RENDER_CLIENT="$SCRIPT_DIR/../vigil/render_client.py"
    dims=$(stty size <&0 2>/dev/null) || dims="40 100"
    read -r VIGIL_RENDER_ROWS VIGIL_RENDER_WIDTH <<< "$dims"
    VIGIL_RENDER_SOCKET="$WORKFLOW_RENDER_DIR/render.sock"
    exec {VIGIL_WORKFLOW_TERMINAL_FD}>&1
    export VIGIL_RENDER_CLIENT VIGIL_RENDER_SOCKET VIGIL_RENDER_ROWS VIGIL_RENDER_WIDTH VIGIL_WORKFLOW_TERMINAL_FD
    "$python" "$SCRIPT_DIR/../vigil/render_session.py" --socket "$VIGIL_RENDER_SOCKET" < /dev/null >&"$VIGIL_WORKFLOW_TERMINAL_FD" &
    WORKFLOW_RENDER_PID=$!
    for ((i=0;i<50;i++)); do
        [ -S "$VIGIL_RENDER_SOCKET" ] && return 0
        kill -0 "$WORKFLOW_RENDER_PID" 2>/dev/null || break
        sleep 0.1
    done
    workflow_render_close
}
workflow_render_close() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        local closed=0
        printf '%s\n' '{"type":"close"}' | python3 "$VIGIL_RENDER_CLIENT" && closed=1
        if [ -n "${WORKFLOW_RENDER_PID:-}" ]; then
            if [ "$closed" -ne 1 ]; then kill "$WORKFLOW_RENDER_PID" 2>/dev/null || true; fi
            wait "$WORKFLOW_RENDER_PID" 2>/dev/null || true
        fi
        unset VIGIL_RENDER_SOCKET
    fi
    if [ -n "${WORKFLOW_RENDER_DIR:-}" ]; then rm -rf -- "$WORKFLOW_RENDER_DIR"; fi
}
workflow_run() {
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then "$@"; return "$?"; fi
    local -a rc
    # Preserve stdin for explicit operator prompts; only capture diagnostic output.
    if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
        "$@" 2>&1 | tee -a -- "$VIGIL_ANTIVIRUS_REPORT_RUN/terminal-diagnostics.log" | python3 "$VIGIL_RENDER_CLIENT" stream
        rc=("${PIPESTATUS[@]}")
    else
        "$@" 2>&1 | python3 "$VIGIL_RENDER_CLIENT" stream
        rc=("${PIPESTATUS[@]}")
    fi
    return "${rc[0]}"
}
workflow_notice() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        jq -cn --arg text "$1" '{type:"notice",text:$text}' | python3 "$VIGIL_RENDER_CLIENT" && return 0
    fi
    printf '%s\n' "$1"
}
# --- Parsing des arguments (transmis au scan ClamAV) ---
# --pdf/--no-pdf : activer/désactiver le rapport PDF consolidé
# --log/--no-log : conserver/ne pas conserver le fichier journal clamscan
# --user NOM     : utilisateur passe directement (pas de sélection interactive)
SCAN_ARGS=()
INTEGRITY_MODE=fast
SCAN_PROFILE=standard
MOUNTED_ONLY=0
GEN_PDF=1
CUSTOM_REPORT_NAME=
REPORT_NAME_SET=0
SIZE_SET=0
SIZE_MODE="unlimited"
while [ $# -gt 0 ]; do
    case "$1" in
        --profile) if [ "$#" -lt 2 ]; then echo "Missing scan profile / Profil manquant" >&2; exit 2; fi; shift; SCAN_PROFILE="$1" ;;
        --profile=*) SCAN_PROFILE="${1#--profile=}" ;;
        --mounted-only) MOUNTED_ONLY=1 ;;
        --integrity) [ "$#" -ge 2 ] || exit 2; shift; INTEGRITY_MODE="$1" ;;
        --integrity=*) INTEGRITY_MODE="${1#*=}" ;;
        --help) printf 'Usage: %s [--profile standard|deep] [--user OPERATOR] [--report-name NAME] [--offline] [--verbose] [--mounted-only] [--integrity fast|full]\n' "$0"; exit 0 ;;
        --pdf)    GEN_PDF=1 ;;
        --no-pdf) GEN_PDF=0 ;;
        --report-name)
            if [ "$#" -lt 2 ]; then echo "Nom de rapport manquant / Missing report name" >&2; exit 1; fi
            shift
            CUSTOM_REPORT_NAME="$1"
            REPORT_NAME_SET=1
            ;;
        --log)    SCAN_ARGS+=(--log) ;;
        --no-log) SCAN_ARGS+=(--no-log) ;;
        --user)
            shift
            SELECTED_USER="${1:-}"
            ;;
        --user=*)
            SELECTED_USER="${1#--user=}"
            ;;
        --verbose)    SCAN_ARGS+=(--verbose); export VIGIL_SCAN_VERBOSE=1 ;;
        --offline)     SCAN_ARGS+=(--offline) ;;
        --archives)    SCAN_ARGS+=(--archives) ;;
        --no-archives) SCAN_ARGS+=(--no-archives) ;;
        --size-unlimited) SCAN_ARGS+=(--size-unlimited); SIZE_SET=1; SIZE_MODE="unlimited" ;;
        --size-limit)     SCAN_ARGS+=(--size-limit); SIZE_SET=1; SIZE_MODE="limit" ;;
        --alert-encrypted)    SCAN_ARGS+=(--alert-encrypted) ;;
        --no-alert-encrypted) SCAN_ARGS+=(--no-alert-encrypted) ;;
    esac
    shift
done

# Only the two explicitly approved profiles are accepted.
case "$SCAN_PROFILE" in
    standard|deep) ;;
    *) echo "Profil invalide / Invalid profile: $SCAN_PROFILE" >&2; exit 2 ;;
esac

export VIGIL_SCAN_PROFILE="$SCAN_PROFILE"
export VIGIL_VISUAL_PANELS=1

# --- Options transmises au scan ClamAV ---
# Archives (contenu scanné, --scan-archive=yes explicite), alerte sur les
# archives chiffrées et taille illimitée (plafond réel ClamAV : 2047M)
# sont FORCÉS par défaut, sans question interactive. Les flags
# --no-archives / --no-alert-encrypted / --size-limit restent des overrides
# CLI, propagés via SCAN_ARGS au scan ClamAV.
print_banner

echo -e "${BLUE}=== Utilisateur ===${NC}"
echo ""

# --- Sélection de l'utilisateur ---
# Si un utilisateur a été passé en argument (--user), l'utiliser tel quel.
# Sinon, lister les utilisateurs configurés ($VIGIL_BASE/data/users) et
# laisser l'opérateur en choisir un par numéro. Le script ne demande jamais
# de saisir un nom libre : seuls les utilisateurs configurés sont acceptés.
if [ -n "$SELECTED_USER" ]; then
    ACTIVE_USER="$SELECTED_USER"
    echo -e "${GREY}--user : utilisateur fourni en argument.${NC}"
    echo -e "  ${BOLD}${ACTIVE_USER}${NC}"
else
    # Lister les utilisateurs configurés (un dossier par utilisateur, avec
    # un fichier profile.json, comme dans la page Configuration de la GUI).
    USERS_LIST=()
    if [ -d "$USERS_DIR" ]; then
        while IFS= read -r -d '' udir; do
            [ -f "$udir/profile.json" ] && USERS_LIST+=("$(basename "$udir")")
        done < <(find "$USERS_DIR" -maxdepth 1 -mindepth 1 -type d -print0 2>/dev/null | sort -z)
    fi

    if [ "${#USERS_LIST[@]}" -eq 0 ]; then
        echo -e "${RED}❌ Aucun utilisateur configuré.${NC}"
        echo "Créez un utilisateur via la page Configuration de la GUI"
        echo "(Configuration du système → Utilisateurs)."
        echo ""
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        av_pause
        exit 1
    fi

    # Environnement non interactif (stdin fermé) : utiliser l'utilisateur
    # actif s'il existe, sinon prendre le premier utilisateur configuré.
    if ! [ -t 0 ]; then
        if [ -f "$ACTIVE_USER_FILE" ]; then
            ACTIVE_USER=$(cat "$ACTIVE_USER_FILE" 2>/dev/null)
        fi
        if [ -z "$ACTIVE_USER" ] || ! printf '%s\n' "${USERS_LIST[@]}" | grep -qx "$ACTIVE_USER"; then
            ACTIVE_USER="${USERS_LIST[0]}"
        fi
        echo -e "${GREY}Mode non interactif : utilisateur « ${ACTIVE_USER} » sélectionné automatiquement.${NC}"
    else
        echo -e "${GREY}Sélectionnez l'utilisateur qui effectue le scan :${NC}"
        echo ""
        vigil_menu_heading "$(vigil_text "Opérateur" "Operator")"
        for idx in "${!USERS_LIST[@]}"; do
            vigil_menu_item "$((idx+1))" "${USERS_LIST[$idx]}"
        done
        vigil_menu_item q "$(vigil_text Quitter Quit)"
        vigil_menu_end
        echo ""
        while true; do
            echo -ne "${BOLD}${YELLOW}Entrez le numéro de l'utilisateur (ou 'q' pour quitter) : ${NC}"
            read -r CHOICE || exit 1
            [ -z "$CHOICE" ] && continue
            if [ "$CHOICE" = "q" ]; then
                echo -e "${YELLOW}$(vigil_text "Annulé." "Cancelled.")${NC}"
                exit 0
            fi
            if ! [[ "$CHOICE" =~ ^[0-9]+$ ]] || [ "$CHOICE" -lt 1 ] || [ "$CHOICE" -gt "${#USERS_LIST[@]}" ]; then
                echo -e "${RED}❌ Numéro invalide : $CHOICE${NC}"
                continue
            fi
            ACTIVE_USER="${USERS_LIST[$((CHOICE-1))]}"
            break
        done
    fi
fi

echo ""

# Managed callers pass the profile explicitly. Direct launches resolve it in Core.
VIGIL_CLAMAV_DB_DIR=$(python3 "$SCRIPT_DIR/../vigil/clamav.py" directory) || exit 1
export VIGIL_CLAMAV_DB_DIR

if [ "$GEN_PDF" = 1 ]; then
    report_tool="$SCRIPT_DIR/../vigil/antivirus_reports.py"
    report_started=$(date -Iseconds)
    report_default=$(python3 "$report_tool" name "$report_started" "") || exit 1
    while true; do
        if [ "$REPORT_NAME_SET" = 0 ]; then
            printf '%s [%s] : ' "$(vigil_text "Nom du rapport final" "Final report name")" "$report_default"
            IFS= read -r CUSTOM_REPORT_NAME || exit 1
        fi
        if report_name=$(python3 "$report_tool" name "$report_started" -- "$CUSTOM_REPORT_NAME"); then
            break
        fi
        [ "$REPORT_NAME_SET" = 0 ] || exit 1
    done
    if [ -z "${VIGIL_LEGACY_SCAN_DIR:-}" ]; then
        mkdir -p -- "$VIGIL_BASE/rapports" || exit 1
        VIGIL_LEGACY_SCAN_DIR=$(mktemp -d -- "$VIGIL_BASE/rapports/scan-XXXXXXXX") || exit 1
        export VIGIL_LEGACY_SCAN_DIR
    fi
    export VIGIL_ANTIVIRUS_REPORT_RUN="$VIGIL_LEGACY_SCAN_DIR"
    printf '%s\n' "$SCAN_PROFILE" > "$VIGIL_ANTIVIRUS_REPORT_RUN/scan-profile.txt"
    export VIGIL_MOUNT_TRIAGE_JSON_OUT="$VIGIL_ANTIVIRUS_REPORT_RUN/usb-triage.json"
    _scan_rc=125
    finalize_report() {
        local workflow_status="$?" report_status=0
        trap - EXIT
        phase "$(vigil_text "[5/5] Génération du rapport PDF" "[5/5] PDF report generation")"
        workflow_run python3 "$report_tool" publish "$VIGIL_ANTIVIRUS_REPORT_RUN" "$report_name" "$report_started" \
            "$ACTIVE_USER" "${VIGIL_LEGACY_PROJECT:-}" "$_scan_rc" "$workflow_status" || report_status=$?
        if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
            jq -cn --arg title "$(vigil_text 'VIGIL / RÉSULTAT FINAL' 'VIGIL / FINAL RESULT')" --arg scan "$_scan_rc" --arg workflow "$workflow_status" --arg report "$report_status" '{type:"result",title:$title,rows:[["ClamAV script exit code", $scan],["Workflow exit code",$workflow],["Report coverage code",$report]]}' | python3 "$VIGIL_RENDER_CLIENT" || true
        fi
        workflow_render_close
        if [ "$workflow_status" -eq 0 ]; then exit "$report_status"; fi
        if [ "$report_status" -eq 2 ] && [ "$workflow_status" -eq 1 ]; then exit 2; fi
        exit "$workflow_status"
    }
    trap finalize_report EXIT
    SCAN_ARGS+=(--no-pdf --log)
else
    SCAN_ARGS+=(--no-pdf)
fi

# --- Plus aucune question après le choix de l'utilisateur ---
# Le scan du contenu des archives, le signalement des archives chiffrées et
# le mode de taille (illimité, plafond 2047M) sont FORCÉS par défaut.
# Les flags --no-archives / --no-alert-encrypted / --size-limit restent
# disponibles en override CLI et sont propagés via SCAN_ARGS au scan.

if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
    clear
fi
print_banner
workflow_render_start
if [ "$GEN_PDF" = 0 ]; then trap workflow_render_close EXIT; fi
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    phase "$(vigil_text "[1/5] Vérification des montages existants" "[1/5] Verify existing mounts")"
else
    phase "$(vigil_text "[1/5] Configuration et montage du support" "[1/5] Configuration and mounting")"
fi
if [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
    echo ""
    print_options_table
else
    workflow_notice "$(vigil_text Profil Profile) · $([ "$SCAN_PROFILE" = deep ] && vigil_text Approfondi Deep || vigil_text Standard Standard)"
fi

if [ "$MOUNTED_ONLY" -eq 0 ] && [ ! -f "$MOUNT_SCRIPT" ]; then
    workflow_render_close
    echo -e "${RED}❌ Script de montage introuvable : $MOUNT_SCRIPT${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

source "$SCRIPT_DIR/clamav/vigil_scan_mounts.sh" || exit 1
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    if ! python3 -I "$VIGIL_BASE/scripts/analyse/vigil_census_mount_guard.py" >/dev/null; then
        echo "$(vigil_text "Scan refusé : montages d’investigation non vérifiables en lecture seule." "Scan refused: investigation mounts are not verified read-only.")" >&2
        exit 1
    fi
    _mount_rc=0
else
    if [ -n "${VIGIL_LEGACY_CASE_DIR:-}" ]; then
        if ! read_investigation_mounts /investigation; then
            echo "Impossible de vérifier les montages sous /investigation." >&2
            exit 1
        fi
        if [ "${#INVESTIGATION_MOUNTS[@]}" -ne 0 ]; then
            echo "Scan annulé : /investigation contient déjà un montage." >&2
            exit 1
        fi
    fi
    case "$INTEGRITY_MODE" in
        fast) mount_integrity=deferred ;;
        full) mount_integrity=1 ;;
        *) echo "Invalid integrity policy" >&2; exit 2 ;;
    esac
    VIGIL_CASE_INTEGRITY="$mount_integrity" VIGIL_CASE_CENSUS=1 workflow_run bash "$MOUNT_SCRIPT"
    _mount_rc=$?
fi
if [ "$_mount_rc" -eq 3 ]; then
    workflow_notice "$(vigil_text 'Montage partiel. Analyse des volumes montés et démontage en fin de parcours.' 'Partial mounting. Scanning mounted volumes and unmounting at the end.')"
    ERRORS=$((ERRORS + 1))
elif [ "$_mount_rc" -ne 0 ]; then
    workflow_render_close
    echo -e "${RED}❌ Échec du montage (code $_mount_rc). Abandon du scan.${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

# Un disque peut être monté directement ou via une arborescence disque/partition.
if ! read_investigation_mounts /investigation || [ "${#INVESTIGATION_MOUNTS[@]}" -eq 0 ]; then
    workflow_render_close
    echo -e "${YELLOW}⚠️  Aucun périphérique monté dans /investigation. Scan antivirus ignoré.${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

if [ "$GEN_PDF" = 1 ]; then
    for target in "${INVESTIGATION_MOUNTS[@]}"; do
        findmnt -n --mountpoint "$target" -o SOURCE,FSTYPE,OPTIONS,TARGET
        source_device=$(findmnt -n --mountpoint "$target" -o SOURCE)
        if [ -b "$source_device" ]; then
            lsblk -dn -P -o MODEL,SERIAL,WWN,UUID,SIZE -- "$source_device" || true
        fi
    done > "$VIGIL_ANTIVIRUS_REPORT_RUN/support.txt"
fi

# --- Etape 2 : Scan antivirus ---
phase "$(vigil_text "[2/5] Analyse antivirus — ClamAV" "[2/5] Antivirus analysis — ClamAV")"

if [ ! -f "$SCAN_SCRIPT" ]; then
    workflow_notice "❌ $(vigil_text 'Script de scan introuvable' 'Scan script missing') : $SCAN_SCRIPT"
    ERRORS=$((ERRORS + 1))
else
    # Mode non-interactif : tous les dossiers, confirmation auto, commentaire vide.
    # L'utilisateur sélectionné est propagé au scan pour le rapport PDF.
    workflow_run bash "$SCAN_SCRIPT" "${SCAN_ARGS[@]}" --all --yes --comment "" --user "$ACTIVE_USER"
    _scan_rc=$?
    if [ "$_scan_rc" -ne 0 ]; then
        workflow_notice "❌ $(vigil_text 'Erreur du scan antivirus' 'Antivirus scan error') (code $_scan_rc)."
        ERRORS=$((ERRORS + 1))
    fi
fi

# --- Complementary static analysis (unprivileged, before unmounting) ---
phase "$(vigil_text "[3/5] Contrôles de sécurité complémentaires" "[3/5] Additional security checks")"
ENRICH_SCRIPT="$SCRIPT_DIR/../vigil/av_enrichment.py"
ENRICH_PYTHON="$VIGIL_BASE/.venv/bin/python"
[ -x "$ENRICH_PYTHON" ] || ENRICH_PYTHON=$(command -v python3)
if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
    enrich_out="$VIGIL_ANTIVIRUS_REPORT_RUN/scan-enrichment.json"
else
    enrich_out=$(mktemp --tmpdir vigil-av-enrichment.XXXXXXXX.json) || exit 1
    trap 'workflow_render_close; rm -f -- "$enrich_out"' EXIT
fi
if [ -f "$ENRICH_SCRIPT" ]; then
    roots=()
    for target in "${INVESTIGATION_MOUNTS[@]}"; do roots+=(--root "$target"); done
    if [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
        printf '%s\n' "$(vigil_text "Contrôles complémentaires ($SCAN_PROFILE)..." "Additional checks ($SCAN_PROFILE)...")"
    fi
    workflow_run "$ENRICH_PYTHON" "$ENRICH_SCRIPT" --profile "$SCAN_PROFILE" "${roots[@]}" --output "$enrich_out"
    enrichment_rc=$?
    if [ "$enrichment_rc" -ne 0 ]; then
        ERRORS=$((ERRORS + 1))
        workflow_notice "$(vigil_text "Contrôles complémentaires incomplets (code $enrichment_rc)." "Additional checks incomplete (code $enrichment_rc).")"
    fi
else
    workflow_notice "$(vigil_text "Moteur de contrôles complémentaires introuvable." "Additional-check engine missing.")"
    if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
        printf '{"profile":"%s","coverage":"partial","coverage_issues":["enrichment engine missing"],"findings":[],"counts":{},"engines":{}}\n' "$SCAN_PROFILE" > "$enrich_out"
    fi
fi

# --- Etape 3 : Demontage ---
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    phase "$(vigil_text "[4/5] Finalisation (supports conservés)" "[4/5] Finalization (keep mounts)")"
else
    phase "$(vigil_text "[4/5] Finalisation et démontage" "[4/5] Finalization and unmounting")"
fi

if [ "$MOUNTED_ONLY" -eq 1 ]; then
    workflow_notice "$(vigil_text "Supports conservés montés : démontage laissé à l’opérateur." "Devices remain mounted: unmounting is left to the operator.")"
elif [ ! -f "$UMOUNT_SCRIPT" ]; then
    workflow_notice "❌ $(vigil_text 'Script de démontage introuvable' 'Unmount script missing') : $UMOUNT_SCRIPT"
    ERRORS=$((ERRORS + 1))
else
    VIGIL_CASE_INTEGRITY=auto workflow_run bash "$UMOUNT_SCRIPT"
    _umount_rc=$?
    if [ "$_umount_rc" -ne 0 ]; then
        workflow_notice "❌ $(vigil_text 'Erreur du démontage' 'Unmount error') (code $_umount_rc)."
        ERRORS=$((ERRORS + 1))
    fi
fi

# --- Resume final ---
if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then echo ""; fi
if [ "$ERRORS" -gt 0 ]; then
    workflow_notice "$(vigil_text "Scan antivirus complet terminé avec $ERRORS erreur(s)." "Full antivirus scan completed with $ERRORS error(s).")"
elif [ "$GEN_PDF" = 0 ]; then
    phase "$(vigil_text "[5/5] Rapport PDF désactivé" "[5/5] PDF report disabled")"
    workflow_notice "$(vigil_text 'Analyses terminées — consulter les résultats des moteurs.' 'Analysis complete — see engine results.')"
fi
if [ "$GEN_PDF" = 0 ]; then
    workflow_render_close
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
fi
if [ "$ERRORS" -gt 0 ]; then
    exit 1
fi
exit 0
\b') if [ "$overflow" -gt 0 ]; then overflow=$((overflow-1)); else typed=${typed%?}; fi ;;
            *) if [ "${#typed}" -ge 4096 ]; then overflow=$((overflow+1)); else typed+="$key"; fi ;;
        esac
    done
}
av_pause() {
    if [ "${AV_WORKFLOW_ACTIVE:-0}" != 1 ]; then read -r; fi
}
av_finish() {
    local code=$1
    if [ "${AV_WORKFLOW_ACTIVE:-0}" = 1 ]; then
        jq -cn --argjson code "$code" '{type:"workflow-end",code:$code}' | python3 "$VIGIL_RENDER_CLIENT" || true
        AV_WORKFLOW_ACTIVE=0
    fi
    workflow_render_close
}
phase() {
    export VIGIL_WORKFLOW_PHASE="$1"
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        export VIGIL_COMPACT_SCAN=1
        jq -cn --arg title "$1" --arg detail "$(vigil_text 'En cours…' 'Running…')" '{type:"activity",title:$title,detail:$detail}' | python3 "$VIGIL_RENDER_CLIENT" && return 0
    fi
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] &&
       [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ]; then
        export VIGIL_COMPACT_SCAN=1
    fi
    if [ "${VIGIL_COMPACT_SCAN:-0}" = 1 ]; then
        vigil_style '1;96' "$1"
    else
        vigil_menu_heading "$1"
        vigil_menu_field "$(vigil_text 'Durée totale' 'Workflow elapsed')" "$(printf '%02d:%02d:%02d' "$(((SECONDS-workflow_started)/3600))" "$(((SECONDS-workflow_started)/60%60))" "$(((SECONDS-workflow_started)%60))")"
        vigil_menu_end
    fi
}
# A private workflow session is opened only after the initial operator/report prompts.
workflow_render_start() {
    [ -t 0 ] && [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] &&
    [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] || return 0
    # Interactive privilege acquisition must stay outside captured terminal output.
    if [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null; then return 0; fi
    command -v jq >/dev/null 2>&1 || return 0
    local python="$VIGIL_BASE/.venv/bin/python" dims i
    [ -x "$python" ] || python=python3
    WORKFLOW_RENDER_DIR=$(mktemp -d -t vigil-render.XXXXXXXX) || return 0
    VIGIL_RENDER_CLIENT="$SCRIPT_DIR/../vigil/render_client.py"
    dims=$(stty size <&0 2>/dev/null) || dims="40 100"
    read -r VIGIL_RENDER_ROWS VIGIL_RENDER_WIDTH <<< "$dims"
    VIGIL_RENDER_SOCKET="$WORKFLOW_RENDER_DIR/render.sock"
    exec {VIGIL_WORKFLOW_TERMINAL_FD}>&1
    export VIGIL_RENDER_CLIENT VIGIL_RENDER_SOCKET VIGIL_RENDER_ROWS VIGIL_RENDER_WIDTH VIGIL_WORKFLOW_TERMINAL_FD
    "$python" "$SCRIPT_DIR/../vigil/render_session.py" --socket "$VIGIL_RENDER_SOCKET" < /dev/null >&"$VIGIL_WORKFLOW_TERMINAL_FD" &
    WORKFLOW_RENDER_PID=$!
    for ((i=0;i<50;i++)); do
        [ -S "$VIGIL_RENDER_SOCKET" ] && return 0
        kill -0 "$WORKFLOW_RENDER_PID" 2>/dev/null || break
        sleep 0.1
    done
    workflow_render_close
}
workflow_render_close() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        local closed=0
        printf '%s\n' '{"type":"close"}' | python3 "$VIGIL_RENDER_CLIENT" && closed=1
        if [ -n "${WORKFLOW_RENDER_PID:-}" ]; then
            if [ "$closed" -ne 1 ]; then kill "$WORKFLOW_RENDER_PID" 2>/dev/null || true; fi
            wait "$WORKFLOW_RENDER_PID" 2>/dev/null || true
        fi
        unset VIGIL_RENDER_SOCKET
    fi
    if [ -n "${WORKFLOW_RENDER_DIR:-}" ]; then rm -rf -- "$WORKFLOW_RENDER_DIR"; fi
}
workflow_run() {
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then "$@"; return "$?"; fi
    local -a rc
    # Preserve stdin for explicit operator prompts; only capture diagnostic output.
    if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
        "$@" 2>&1 | tee -a -- "$VIGIL_ANTIVIRUS_REPORT_RUN/terminal-diagnostics.log" | python3 "$VIGIL_RENDER_CLIENT" stream
        rc=("${PIPESTATUS[@]}")
    else
        "$@" 2>&1 | python3 "$VIGIL_RENDER_CLIENT" stream
        rc=("${PIPESTATUS[@]}")
    fi
    return "${rc[0]}"
}
workflow_notice() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        jq -cn --arg text "$1" '{type:"notice",text:$text}' | python3 "$VIGIL_RENDER_CLIENT" && return 0
    fi
    printf '%s\n' "$1"
}
# --- Parsing des arguments (transmis au scan ClamAV) ---
# --pdf/--no-pdf : activer/désactiver le rapport PDF consolidé
# --log/--no-log : conserver/ne pas conserver le fichier journal clamscan
# --user NOM     : utilisateur passe directement (pas de sélection interactive)
SCAN_ARGS=()
INTEGRITY_MODE=fast
SCAN_PROFILE=standard
MOUNTED_ONLY=0
GEN_PDF=1
CUSTOM_REPORT_NAME=
REPORT_NAME_SET=0
SIZE_SET=0
SIZE_MODE="unlimited"
while [ $# -gt 0 ]; do
    case "$1" in
        --profile) if [ "$#" -lt 2 ]; then echo "Missing scan profile / Profil manquant" >&2; exit 2; fi; shift; SCAN_PROFILE="$1" ;;
        --profile=*) SCAN_PROFILE="${1#--profile=}" ;;
        --mounted-only) MOUNTED_ONLY=1 ;;
        --integrity) [ "$#" -ge 2 ] || exit 2; shift; INTEGRITY_MODE="$1" ;;
        --integrity=*) INTEGRITY_MODE="${1#*=}" ;;
        --help) printf 'Usage: %s [--profile standard|deep] [--user OPERATOR] [--report-name NAME] [--offline] [--verbose] [--mounted-only] [--integrity fast|full]\n' "$0"; exit 0 ;;
        --pdf)    GEN_PDF=1 ;;
        --no-pdf) GEN_PDF=0 ;;
        --report-name)
            if [ "$#" -lt 2 ]; then echo "Nom de rapport manquant / Missing report name" >&2; exit 1; fi
            shift
            CUSTOM_REPORT_NAME="$1"
            REPORT_NAME_SET=1
            ;;
        --log)    SCAN_ARGS+=(--log) ;;
        --no-log) SCAN_ARGS+=(--no-log) ;;
        --user)
            shift
            SELECTED_USER="${1:-}"
            ;;
        --user=*)
            SELECTED_USER="${1#--user=}"
            ;;
        --verbose)    SCAN_ARGS+=(--verbose); export VIGIL_SCAN_VERBOSE=1 ;;
        --offline)     SCAN_ARGS+=(--offline) ;;
        --archives)    SCAN_ARGS+=(--archives) ;;
        --no-archives) SCAN_ARGS+=(--no-archives) ;;
        --size-unlimited) SCAN_ARGS+=(--size-unlimited); SIZE_SET=1; SIZE_MODE="unlimited" ;;
        --size-limit)     SCAN_ARGS+=(--size-limit); SIZE_SET=1; SIZE_MODE="limit" ;;
        --alert-encrypted)    SCAN_ARGS+=(--alert-encrypted) ;;
        --no-alert-encrypted) SCAN_ARGS+=(--no-alert-encrypted) ;;
    esac
    shift
done

# Only the two explicitly approved profiles are accepted.
case "$SCAN_PROFILE" in
    standard|deep) ;;
    *) echo "Profil invalide / Invalid profile: $SCAN_PROFILE" >&2; exit 2 ;;
esac

export VIGIL_SCAN_PROFILE="$SCAN_PROFILE"
export VIGIL_VISUAL_PANELS=1

# --- Options transmises au scan ClamAV ---
# Archives (contenu scanné, --scan-archive=yes explicite), alerte sur les
# archives chiffrées et taille illimitée (plafond réel ClamAV : 2047M)
# sont FORCÉS par défaut, sans question interactive. Les flags
# --no-archives / --no-alert-encrypted / --size-limit restent des overrides
# CLI, propagés via SCAN_ARGS au scan ClamAV.
print_banner

echo -e "${BLUE}=== Utilisateur ===${NC}"
echo ""

# --- Sélection de l'utilisateur ---
# Si un utilisateur a été passé en argument (--user), l'utiliser tel quel.
# Sinon, lister les utilisateurs configurés ($VIGIL_BASE/data/users) et
# laisser l'opérateur en choisir un par numéro. Le script ne demande jamais
# de saisir un nom libre : seuls les utilisateurs configurés sont acceptés.
if [ -n "$SELECTED_USER" ]; then
    ACTIVE_USER="$SELECTED_USER"
    echo -e "${GREY}--user : utilisateur fourni en argument.${NC}"
    echo -e "  ${BOLD}${ACTIVE_USER}${NC}"
else
    # Lister les utilisateurs configurés (un dossier par utilisateur, avec
    # un fichier profile.json, comme dans la page Configuration de la GUI).
    USERS_LIST=()
    if [ -d "$USERS_DIR" ]; then
        while IFS= read -r -d '' udir; do
            [ -f "$udir/profile.json" ] && USERS_LIST+=("$(basename "$udir")")
        done < <(find "$USERS_DIR" -maxdepth 1 -mindepth 1 -type d -print0 2>/dev/null | sort -z)
    fi

    if [ "${#USERS_LIST[@]}" -eq 0 ]; then
        echo -e "${RED}❌ Aucun utilisateur configuré.${NC}"
        echo "Créez un utilisateur via la page Configuration de la GUI"
        echo "(Configuration du système → Utilisateurs)."
        echo ""
        echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
        av_pause
        exit 1
    fi

    # Environnement non interactif (stdin fermé) : utiliser l'utilisateur
    # actif s'il existe, sinon prendre le premier utilisateur configuré.
    if ! [ -t 0 ]; then
        if [ -f "$ACTIVE_USER_FILE" ]; then
            ACTIVE_USER=$(cat "$ACTIVE_USER_FILE" 2>/dev/null)
        fi
        if [ -z "$ACTIVE_USER" ] || ! printf '%s\n' "${USERS_LIST[@]}" | grep -qx "$ACTIVE_USER"; then
            ACTIVE_USER="${USERS_LIST[0]}"
        fi
        echo -e "${GREY}Mode non interactif : utilisateur « ${ACTIVE_USER} » sélectionné automatiquement.${NC}"
    else
        echo -e "${GREY}Sélectionnez l'utilisateur qui effectue le scan :${NC}"
        echo ""
        vigil_menu_heading "$(vigil_text "Opérateur" "Operator")"
        for idx in "${!USERS_LIST[@]}"; do
            vigil_menu_item "$((idx+1))" "${USERS_LIST[$idx]}"
        done
        vigil_menu_item q "$(vigil_text Quitter Quit)"
        vigil_menu_end
        echo ""
        while true; do
            echo -ne "${BOLD}${YELLOW}Entrez le numéro de l'utilisateur (ou 'q' pour quitter) : ${NC}"
            read -r CHOICE || exit 1
            [ -z "$CHOICE" ] && continue
            if [ "$CHOICE" = "q" ]; then
                echo -e "${YELLOW}$(vigil_text "Annulé." "Cancelled.")${NC}"
                exit 0
            fi
            if ! [[ "$CHOICE" =~ ^[0-9]+$ ]] || [ "$CHOICE" -lt 1 ] || [ "$CHOICE" -gt "${#USERS_LIST[@]}" ]; then
                echo -e "${RED}❌ Numéro invalide : $CHOICE${NC}"
                continue
            fi
            ACTIVE_USER="${USERS_LIST[$((CHOICE-1))]}"
            break
        done
    fi
fi

echo ""

# Managed callers pass the profile explicitly. Direct launches resolve it in Core.
VIGIL_CLAMAV_DB_DIR=$(python3 "$SCRIPT_DIR/../vigil/clamav.py" directory) || exit 1
export VIGIL_CLAMAV_DB_DIR

if [ "$GEN_PDF" = 1 ]; then
    report_tool="$SCRIPT_DIR/../vigil/antivirus_reports.py"
    report_started=$(date -Iseconds)
    report_default=$(python3 "$report_tool" name "$report_started" "") || exit 1
    while true; do
        if [ "$REPORT_NAME_SET" = 0 ]; then
            printf '%s [%s] : ' "$(vigil_text "Nom du rapport final" "Final report name")" "$report_default"
            IFS= read -r CUSTOM_REPORT_NAME || exit 1
        fi
        if report_name=$(python3 "$report_tool" name "$report_started" -- "$CUSTOM_REPORT_NAME"); then
            break
        fi
        [ "$REPORT_NAME_SET" = 0 ] || exit 1
    done
    if [ -z "${VIGIL_LEGACY_SCAN_DIR:-}" ]; then
        mkdir -p -- "$VIGIL_BASE/rapports" || exit 1
        VIGIL_LEGACY_SCAN_DIR=$(mktemp -d -- "$VIGIL_BASE/rapports/scan-XXXXXXXX") || exit 1
        export VIGIL_LEGACY_SCAN_DIR
    fi
    export VIGIL_ANTIVIRUS_REPORT_RUN="$VIGIL_LEGACY_SCAN_DIR"
    printf '%s\n' "$SCAN_PROFILE" > "$VIGIL_ANTIVIRUS_REPORT_RUN/scan-profile.txt"
    export VIGIL_MOUNT_TRIAGE_JSON_OUT="$VIGIL_ANTIVIRUS_REPORT_RUN/usb-triage.json"
    _scan_rc=125
    finalize_report() {
        local workflow_status="$?" report_status=0
        trap - EXIT
        phase "$(vigil_text "[5/5] Génération du rapport PDF" "[5/5] PDF report generation")"
        workflow_run python3 "$report_tool" publish "$VIGIL_ANTIVIRUS_REPORT_RUN" "$report_name" "$report_started" \
            "$ACTIVE_USER" "${VIGIL_LEGACY_PROJECT:-}" "$_scan_rc" "$workflow_status" || report_status=$?
        if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
            jq -cn --arg title "$(vigil_text 'VIGIL / RÉSULTAT FINAL' 'VIGIL / FINAL RESULT')" --arg scan "$_scan_rc" --arg workflow "$workflow_status" --arg report "$report_status" '{type:"result",title:$title,rows:[["ClamAV script exit code", $scan],["Workflow exit code",$workflow],["Report coverage code",$report]]}' | python3 "$VIGIL_RENDER_CLIENT" || true
        fi
        workflow_render_close
        if [ "$workflow_status" -eq 0 ]; then exit "$report_status"; fi
        if [ "$report_status" -eq 2 ] && [ "$workflow_status" -eq 1 ]; then exit 2; fi
        exit "$workflow_status"
    }
    trap finalize_report EXIT
    SCAN_ARGS+=(--no-pdf --log)
else
    SCAN_ARGS+=(--no-pdf)
fi

# --- Plus aucune question après le choix de l'utilisateur ---
# Le scan du contenu des archives, le signalement des archives chiffrées et
# le mode de taille (illimité, plafond 2047M) sont FORCÉS par défaut.
# Les flags --no-archives / --no-alert-encrypted / --size-limit restent
# disponibles en override CLI et sont propagés via SCAN_ARGS au scan.

if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ]; then
    clear
fi
print_banner
workflow_render_start
if [ "$GEN_PDF" = 0 ]; then trap workflow_render_close EXIT; fi
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    phase "$(vigil_text "[1/5] Vérification des montages existants" "[1/5] Verify existing mounts")"
else
    phase "$(vigil_text "[1/5] Configuration et montage du support" "[1/5] Configuration and mounting")"
fi
if [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
    echo ""
    print_options_table
else
    workflow_notice "$(vigil_text Profil Profile) · $([ "$SCAN_PROFILE" = deep ] && vigil_text Approfondi Deep || vigil_text Standard Standard)"
fi

if [ "$MOUNTED_ONLY" -eq 0 ] && [ ! -f "$MOUNT_SCRIPT" ]; then
    workflow_render_close
    echo -e "${RED}❌ Script de montage introuvable : $MOUNT_SCRIPT${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

source "$SCRIPT_DIR/clamav/vigil_scan_mounts.sh" || exit 1
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    if ! python3 -I "$VIGIL_BASE/scripts/analyse/vigil_census_mount_guard.py" >/dev/null; then
        echo "$(vigil_text "Scan refusé : montages d’investigation non vérifiables en lecture seule." "Scan refused: investigation mounts are not verified read-only.")" >&2
        exit 1
    fi
    _mount_rc=0
else
    if [ -n "${VIGIL_LEGACY_CASE_DIR:-}" ]; then
        if ! read_investigation_mounts /investigation; then
            echo "Impossible de vérifier les montages sous /investigation." >&2
            exit 1
        fi
        if [ "${#INVESTIGATION_MOUNTS[@]}" -ne 0 ]; then
            echo "Scan annulé : /investigation contient déjà un montage." >&2
            exit 1
        fi
    fi
    case "$INTEGRITY_MODE" in
        fast) mount_integrity=deferred ;;
        full) mount_integrity=1 ;;
        *) echo "Invalid integrity policy" >&2; exit 2 ;;
    esac
    VIGIL_CASE_INTEGRITY="$mount_integrity" VIGIL_CASE_CENSUS=1 workflow_run bash "$MOUNT_SCRIPT"
    _mount_rc=$?
fi
if [ "$_mount_rc" -eq 3 ]; then
    workflow_notice "$(vigil_text 'Montage partiel. Analyse des volumes montés et démontage en fin de parcours.' 'Partial mounting. Scanning mounted volumes and unmounting at the end.')"
    ERRORS=$((ERRORS + 1))
elif [ "$_mount_rc" -ne 0 ]; then
    workflow_render_close
    echo -e "${RED}❌ Échec du montage (code $_mount_rc). Abandon du scan.${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

# Un disque peut être monté directement ou via une arborescence disque/partition.
if ! read_investigation_mounts /investigation || [ "${#INVESTIGATION_MOUNTS[@]}" -eq 0 ]; then
    workflow_render_close
    echo -e "${YELLOW}⚠️  Aucun périphérique monté dans /investigation. Scan antivirus ignoré.${NC}"
    ERRORS=$((ERRORS + 1))
    echo ""
    echo -e "${RED}❌ Scan terminé avec $ERRORS erreur(s).${NC}"
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
    exit 1
fi

if [ "$GEN_PDF" = 1 ]; then
    for target in "${INVESTIGATION_MOUNTS[@]}"; do
        findmnt -n --mountpoint "$target" -o SOURCE,FSTYPE,OPTIONS,TARGET
        source_device=$(findmnt -n --mountpoint "$target" -o SOURCE)
        if [ -b "$source_device" ]; then
            lsblk -dn -P -o MODEL,SERIAL,WWN,UUID,SIZE -- "$source_device" || true
        fi
    done > "$VIGIL_ANTIVIRUS_REPORT_RUN/support.txt"
fi

# --- Etape 2 : Scan antivirus ---
phase "$(vigil_text "[2/5] Analyse antivirus — ClamAV" "[2/5] Antivirus analysis — ClamAV")"

if [ ! -f "$SCAN_SCRIPT" ]; then
    workflow_notice "❌ $(vigil_text 'Script de scan introuvable' 'Scan script missing') : $SCAN_SCRIPT"
    ERRORS=$((ERRORS + 1))
else
    # Mode non-interactif : tous les dossiers, confirmation auto, commentaire vide.
    # L'utilisateur sélectionné est propagé au scan pour le rapport PDF.
    workflow_run bash "$SCAN_SCRIPT" "${SCAN_ARGS[@]}" --all --yes --comment "" --user "$ACTIVE_USER"
    _scan_rc=$?
    if [ "$_scan_rc" -ne 0 ]; then
        workflow_notice "❌ $(vigil_text 'Erreur du scan antivirus' 'Antivirus scan error') (code $_scan_rc)."
        ERRORS=$((ERRORS + 1))
    fi
fi

# --- Complementary static analysis (unprivileged, before unmounting) ---
phase "$(vigil_text "[3/5] Contrôles de sécurité complémentaires" "[3/5] Additional security checks")"
ENRICH_SCRIPT="$SCRIPT_DIR/../vigil/av_enrichment.py"
ENRICH_PYTHON="$VIGIL_BASE/.venv/bin/python"
[ -x "$ENRICH_PYTHON" ] || ENRICH_PYTHON=$(command -v python3)
if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
    enrich_out="$VIGIL_ANTIVIRUS_REPORT_RUN/scan-enrichment.json"
else
    enrich_out=$(mktemp --tmpdir vigil-av-enrichment.XXXXXXXX.json) || exit 1
    trap 'workflow_render_close; rm -f -- "$enrich_out"' EXIT
fi
if [ -f "$ENRICH_SCRIPT" ]; then
    roots=()
    for target in "${INVESTIGATION_MOUNTS[@]}"; do roots+=(--root "$target"); done
    if [ "${VIGIL_COMPACT_SCAN:-0}" != 1 ]; then
        printf '%s\n' "$(vigil_text "Contrôles complémentaires ($SCAN_PROFILE)..." "Additional checks ($SCAN_PROFILE)...")"
    fi
    workflow_run "$ENRICH_PYTHON" "$ENRICH_SCRIPT" --profile "$SCAN_PROFILE" "${roots[@]}" --output "$enrich_out"
    enrichment_rc=$?
    if [ "$enrichment_rc" -ne 0 ]; then
        ERRORS=$((ERRORS + 1))
        workflow_notice "$(vigil_text "Contrôles complémentaires incomplets (code $enrichment_rc)." "Additional checks incomplete (code $enrichment_rc).")"
    fi
else
    workflow_notice "$(vigil_text "Moteur de contrôles complémentaires introuvable." "Additional-check engine missing.")"
    if [ -n "${VIGIL_ANTIVIRUS_REPORT_RUN:-}" ]; then
        printf '{"profile":"%s","coverage":"partial","coverage_issues":["enrichment engine missing"],"findings":[],"counts":{},"engines":{}}\n' "$SCAN_PROFILE" > "$enrich_out"
    fi
fi

# --- Etape 3 : Demontage ---
if [ "$MOUNTED_ONLY" -eq 1 ]; then
    phase "$(vigil_text "[4/5] Finalisation (supports conservés)" "[4/5] Finalization (keep mounts)")"
else
    phase "$(vigil_text "[4/5] Finalisation et démontage" "[4/5] Finalization and unmounting")"
fi

if [ "$MOUNTED_ONLY" -eq 1 ]; then
    workflow_notice "$(vigil_text "Supports conservés montés : démontage laissé à l’opérateur." "Devices remain mounted: unmounting is left to the operator.")"
elif [ ! -f "$UMOUNT_SCRIPT" ]; then
    workflow_notice "❌ $(vigil_text 'Script de démontage introuvable' 'Unmount script missing') : $UMOUNT_SCRIPT"
    ERRORS=$((ERRORS + 1))
else
    VIGIL_CASE_INTEGRITY=auto workflow_run bash "$UMOUNT_SCRIPT"
    _umount_rc=$?
    if [ "$_umount_rc" -ne 0 ]; then
        workflow_notice "❌ $(vigil_text 'Erreur du démontage' 'Unmount error') (code $_umount_rc)."
        ERRORS=$((ERRORS + 1))
    fi
fi

# --- Resume final ---
if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then echo ""; fi
if [ "$ERRORS" -gt 0 ]; then
    workflow_notice "$(vigil_text "Scan antivirus complet terminé avec $ERRORS erreur(s)." "Full antivirus scan completed with $ERRORS error(s).")"
elif [ "$GEN_PDF" = 0 ]; then
    phase "$(vigil_text "[5/5] Rapport PDF désactivé" "[5/5] PDF report disabled")"
    workflow_notice "$(vigil_text 'Analyses terminées — consulter les résultats des moteurs.' 'Analysis complete — see engine results.')"
fi
if [ "$GEN_PDF" = 0 ]; then
    workflow_render_close
    echo -e "${YELLOW}$(vigil_text "Appuyez sur Entrée pour fermer ce terminal..." "Press Enter to close this terminal...")${NC}"
    av_pause
fi
if [ "$ERRORS" -gt 0 ]; then
    exit 1
fi
exit 0
