#!/bin/bash
# Compatibility entry point for the historical Tk launcher.
set -uo pipefail
base=${VIGIL_BASE:-$(cd -- "$(dirname -- "$0")/../.." && pwd)}
launcher="$base/.venv/bin/vigil"
if [ ! -x "$launcher" ]; then launcher=$(command -v vigil) || exit 127; fi
user=$(cat -- "$base/data/active_user" 2>/dev/null || true)
project=$(cat -- "$base/data/active_project" 2>/dev/null || true)
if [ -z "$user" ] || [ -z "$project" ] || [ "$user" = "(no-user)" ] ||
   [ "$project" = "(no-project)" ] || [ "$project" = . ] || [ "$project" = .. ] ||
   [[ "$project" == */* ]] || [ ! -d "$base/data/projects/$project" ]; then
    exec "$launcher" acquisition clone
fi

config="${VIGIL_DATA_DIR:-$base/data}/config/system.json"
entity=$(jq -r '.entity_name // empty' "$config" 2>/dev/null || true)
log_action() {
    printf '[%s] User:%q | Entity:%q | Project:%q | Action:disk_clone | Target: | Status:%s | Message:%q\n' \
        "$(date -u +%FT%T.%6NZ)" "$user" "${entity:-(non configurée)}" "$project" "$1" "$2" \
        >> "$base/data/projects/$project/chain_of_custody.log"
}

log_action start "Début du clonage forensique" || exit 1
"$launcher" acquisition clone
status=$?
case $status in
    0) log_action complete "Clonage terminé" || exit 1 ;;
    130) log_action cancelled "Clonage annulé" || exit 1 ;;
    *) log_action error "Clonage non validé (code $status)" || exit 1 ;;
esac
exit "$status"
