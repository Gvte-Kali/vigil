# Presentation for human-facing scripts. Safe to source from POSIX sh.
vigil_color_policy() {
    if [ -n "${NO_COLOR+x}" ] || [ "${TERM:-dumb}" = dumb ]; then
        RED='' GREEN='' YELLOW='' BLUE='' GREY='' GRAY='' CYAN='' BOLD='' DIM='' NC=''
    fi
}

vigil_style() {
    if { [ -t 1 ] || [ "${_VIGIL_RENDER_COLOR:-0}" = 1 ]; } && [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR+x}" ]; then
        printf '\033[%sm%s\033[0m\n' "$1" "$2"
    else
        printf '%s\n' "$2"
    fi
}

vigil_logo() {
    if { [ -t 1 ] || [ "${VIGIL_LOGO_CAPTURE:-}" = 1 ]; } && [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR+x}" ]; then
        set -- --format symbols --colors 256 --size 32x12 "${1:-/opt/vigil/data/icons/vigil.svg}"
        if [ "$(id -u)" = 0 ]; then
            # Parse the SVG without administrator privileges.
            case "${SUDO_UID:-}:${SUDO_GID:-}" in
                :*|*:|*[!0-9:]*|0:*) ;;
                *) /usr/bin/setpriv --reuid "$SUDO_UID" --regid "$SUDO_GID" --clear-groups \
                       /usr/bin/chafa "$@" 2>/dev/null && return 0 ;;
            esac
            /usr/sbin/runuser -u nobody -- /usr/bin/chafa "$@" 2>/dev/null && return 0
        elif command -v chafa >/dev/null 2>&1; then
            chafa "$@" 2>/dev/null && return 0
        fi
    fi
    vigil_style 96 'Vigil'
}

vigil_banner() {
    vigil_logo
    printf '\n'
    vigil_style '1;96' "$1"
    printf '\n'
}

vigil_text() {
    if [ "${VIGIL_LANG:-fr}" = en ]; then
        printf '%s' "$2"
    else
        printf '%s' "$1"
    fi
}

# For internal stage identifiers and numeric/ASCII details only.
vigil_progress_frame() {
    printf '\036VIGIL_PROGRESS {"stage":"%s","percent":%d,"detail":"%s","done":%s}\n' \
        "$1" "$2" "$3" "${4:-false}"
}

# Bash maintenance UI.
vigil_maintenance_choose_language() {
    local choice
    if [ -t 0 ]; then
        printf '1. Français (FR)\n2. English (EN)\n'
        while :; do
            read -r -p 'Votre choix / Your choice: ' choice || return 1
            case "$choice" in
                1|fr|FR) VIGIL_LANG=fr; break ;;
                2|en|EN) VIGIL_LANG=en; break ;;
                *) printf 'Choix invalide / Invalid choice\n' ;;
            esac
        done
    else
        vigil_maintenance_language
    fi
    export VIGIL_LANG
}

vigil_maintenance_language() {
    case "${VIGIL_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}}" in
        fr*) VIGIL_LANG=fr ;; *) VIGIL_LANG=en ;;
    esac
    export VIGIL_LANG
}
vigil_maintenance_start() {
    vigil_maintenance_language
    VIGIL_LOG=$(mktemp "$HOME/vigil-$1.XXXXXX.log") || return 1
    VIGIL_TOTAL=$2
    VIGIL_DONE=0
    VIGIL_STAGE=''
    VIGIL_STARTED=$SECONDS
    vigil_logo
    vigil_menu_heading "$3"
    vigil_menu_field "$(vigil_text Journal Log)" "$VIGIL_LOG"
    vigil_menu_end
}
vigil_maintenance_step() {
    if [ -n "$VIGIL_STAGE" ]; then
        VIGIL_DONE=$((VIGIL_DONE + 1))
        vigil_style 32 "[ OK ] $VIGIL_STAGE ($((SECONDS-VIGIL_STAGE_START))s)"
    fi
    VIGIL_STAGE=$1
    printf '%s\n' "$VIGIL_STAGE" >> "$VIGIL_LOG"
    VIGIL_STAGE_START=$SECONDS
    vigil_maintenance_bar
}
vigil_maintenance_bar() {
    local percent filled bar
    percent=$((100 * VIGIL_DONE / VIGIL_TOTAL))
    filled=$((percent / 5))
    bar=$(printf '%*s' "$filled" '' | tr ' ' '#')$(printf '%*s' "$((20-filled))" '' | tr ' ' '-')
    vigil_style 36 "[$bar] $percent% | $VIGIL_STAGE"
}
vigil_maintenance_run() {
    # Keep the command in the foreground so sudo and signals retain their semantics.
    local ticker='' status=0
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then
        (
            trap 'exit 0' TERM INT
            while sleep 1; do
                printf '\r\033[2K[ ... ] %s (%ss)' "$VIGIL_STAGE" "$((SECONDS-VIGIL_STAGE_START))"
            done
        ) &
        ticker=$!
    fi
    "$@" >>"$VIGIL_LOG" 2>&1 || status=$?
    if [ -n "$ticker" ]; then
        kill "$ticker" 2>/dev/null || :
        wait "$ticker" 2>/dev/null || :
        printf '\r\033[2K'
    fi
    return "$status"
}
vigil_maintenance_finish() {
    vigil_maintenance_step "$(vigil_text Terminé Complete)"
    VIGIL_STAGE=''
    vigil_menu_heading "$(vigil_text "Résultat" "Result")"
    vigil_menu_field "$(vigil_text Durée Duration)" "$((SECONDS-VIGIL_STARTED))s"
    vigil_menu_field "$(vigil_text Journal Log)" "$VIGIL_LOG"
    vigil_menu_end
}
vigil_maintenance_exit() {
    local status=$1
    if [ "$status" -ne 0 ]; then
        vigil_style 31 "[ FAIL ] $VIGIL_STAGE"
        tail -n 20 "$VIGIL_LOG" >&2
        printf '%s: %s\n' "$(vigil_text Journal Log)" "$VIGIL_LOG" >&2
    fi
}

# Presentation only: callers retain all selection and authorization logic.
vigil_menu_width() {
    local columns=${COLUMNS:-} dimensions
    if [[ ! "$columns" =~ ^[0-9]{2,4}$ ]] && [ -t 1 ]; then
        dimensions=$(stty size < /dev/tty 2>/dev/null) || dimensions=
        columns=${dimensions##* }
    fi
    [[ "$columns" =~ ^[1-9][0-9]{1,3}$ ]] || columns=72
    (( columns >= 20 )) || columns=20
    (( columns <= 72 )) || columns=72
    printf '%s\n' "$columns"
}

vigil_menu_literal() {
    local LC_ALL=C.UTF-8 value=$1 marker
    # Directional overrides can visually rearrange a device label.
    for marker in $'\u061c' $'\u200e' $'\u200f' $'\u202a' $'\u202b' $'\u202c' $'\u202d' $'\u202e' $'\u2066' $'\u2067' $'\u2068' $'\u2069'; do
        value=${value//"$marker"/?}
    done
    if [[ "$value" == *[[:cntrl:]]* ]]; then
        printf '%q' "$value"
    else
        printf '%s' "$value"
    fi
}

# Wrap on character boundaries. Reserve two columns for non-ASCII characters.
vigil_menu_wrap() {
    local LC_ALL=C.UTF-8 value=$1 limit=$2 chunk='' char last=0 used=0 size i=0
    while [ "$i" -lt "${#value}" ]; do
        char=${value:i:1}
        case $char in [\ -~]) size=1 ;; *) size=2 ;; esac
        if (( used + size > limit )); then
            if (( last > 0 )); then
                printf '%s\n' "${chunk:0:last}"
                i=$((i - ${#chunk} + last + 1))
                last=0
                chunk=''
                used=0
                continue
            fi
            printf '%s\n' "$chunk"
            chunk=''
            used=0
        fi
        [ "$char" != ' ' ] || last=${#chunk}
        chunk+=$char
        used=$((used + size))
        i=$((i + 1))
    done
    printf '%s\n' "$chunk"
}

vigil_menu_row() {
    local tone=$1 prefix=$2 value line width label_tone
    value=$(vigil_menu_literal "$3")
    width=$(vigil_menu_width)
    label_tone=${4:-$tone}
    vigil_menu_wrap "$value" "$((width - 3 - ${#prefix}))" | while IFS= read -r line; do
        if { [ -t 1 ] || [ "${_VIGIL_RENDER_COLOR:-0}" = 1 ]; } && [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR+x}" ]; then
            printf '\033[96m│\033[0m \033[%sm%s\033[0m\033[%sm%s\033[0m\n' "$tone" "$prefix" "$label_tone" "$line"
        else
            printf '│ %s%s\n' "$prefix" "$line"
        fi
        prefix=
    done
}

vigil_menu_heading() {
    local width
    width=$(vigil_menu_width)
    printf '\n'
    vigil_menu_rule '┌' "$width"
    vigil_menu_row '1;96' '' "$1"
}
vigil_menu_rule() {
    local rule
    printf -v rule '%*s' "$(($2 - 2))" ''
    vigil_style 96 "$1${rule// /─}"
}
vigil_menu_item() {
    vigil_menu_row '1;96' "[$1] " "$2" '1'
}
vigil_menu_field() {
    vigil_menu_row 39 '' "$1 · $2"
}
vigil_menu_emphasis() {
    vigil_menu_row '1;39' '' "$1"
}
vigil_menu_badge() {
    vigil_menu_row "$1" "[$2] " "$3" 39
}
vigil_menu_end() {
    vigil_menu_rule '└' "$(vigil_menu_width)"
}
vigil_prompt() {
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ -z "${NO_COLOR+x}" ]; then
        printf '\033[1;96m%s\033[0m ' "$1"
    else
        printf '%s ' "$1"
    fi
}
vigil_confirmation_panel() {
    vigil_menu_heading "$1"
    vigil_menu_emphasis "$(vigil_text Source Source) · $2"
    vigil_menu_emphasis "$(vigil_text Destination Destination) · $3"
    vigil_menu_badge "${5:-1;93}" '!' "$4"
    vigil_menu_end
}

# Device choices get their own visual separation without changing the index.
vigil_device_choice() {
    vigil_menu_row 39 '' ''
    vigil_menu_row '1;96' "[$1] " "$2" '1;97'
    vigil_menu_row 39 '' ''
}

# Static common result panel. No terminal ownership, no input consumption.
vigil_operation_result() {
    local title=$1 root python
    shift
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] &&
       [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] && [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ]; then
        root="${VIGIL_BASE:-/opt/vigil}"
        python="$root/.venv/bin/python"
        [ -x "$python" ] || python=python3
        if "$python" -c 'import sys; sys.path.insert(0, sys.argv[1]); from vigil.terminal_panels import result_panel; result_panel(sys.argv[2], list(zip(sys.argv[3::2], sys.argv[4::2])))' "$root" "$title" "$@"; then
            return 0
        fi
    fi
    vigil_menu_heading "$title"
    while [ "$#" -ge 2 ]; do vigil_menu_field "$1" "$2"; shift 2; done
    vigil_menu_end
}
