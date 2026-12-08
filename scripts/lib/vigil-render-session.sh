# Shared terminal session for shell modules.
# Duplicate the original terminal before any pipeline redirects stdin.
# Only the owning shell may repaint; ordinary redirected output stays plain.
vigil_render_open() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ] && [ -S "$VIGIL_RENDER_SOCKET" ]; then return 0; fi
    [ "${VIGIL_EMBEDDED_TERMINAL:-0}" != 1 ] &&
    [ "${VIGIL_SCAN_VERBOSE:-0}" != 1 ] &&
    [ "${TERM:-dumb}" != dumb ] || return 1
    if [ "${VIGIL_RENDER_OWNER:-}" = "$BASHPID" ] &&
       [ -n "${VIGIL_RENDER_FD:-}" ] && [ -t "$VIGIL_RENDER_FD" ]; then
        return 0
    fi
    [ -t 0 ] && [ -t 1 ] || return 1
    exec {VIGIL_RENDER_FD}>&1 || return 1
    VIGIL_RENDER_OWNER=$BASHPID
    VIGIL_RENDER_LINES=0
}
vigil_render_dimensions() {
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then printf "%s %s\n" "${VIGIL_RENDER_ROWS:-40}" "${VIGIL_RENDER_WIDTH:-100}"; return; fi
    stty size <&"$VIGIL_RENDER_FD" 2>/dev/null
}
vigil_render_release() {
    vigil_render_service_boundary release
    VIGIL_RENDER_LINES=0
}
vigil_render_erase() {
    local dimensions
    vigil_render_service_boundary erase
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ] && vigil_render_open && [ "${VIGIL_RENDER_LINES:-0}" -gt 0 ]; then
        dimensions=$(vigil_render_dimensions) || dimensions=''
        if [ "$dimensions" = "${VIGIL_RENDER_SIZE:-}" ]; then
            printf '\033[%dA\r\033[J' "$VIGIL_RENDER_LINES" >&"$VIGIL_RENDER_FD"
        fi
    fi
    vigil_render_release
}
vigil_render_frame() {
    local frame=$1 dimensions=$2 rows=$3 lines previous=${VIGIL_RENDER_LINES:-0}
    lines=$(printf '%s\n' "$frame" | wc -l)
    if [ "${VIGIL_RENDER_SIZE:-}" != "$dimensions" ]; then previous=0; fi
    if (( previous > 0 && previous < rows )); then
        printf '\033[%dA\r\033[J' "$previous" >&"$VIGIL_RENDER_FD"
    fi
    printf '%s\n' "$frame" >&"$VIGIL_RENDER_FD"
    VIGIL_RENDER_LINES=$lines
    VIGIL_RENDER_SIZE=$dimensions
    if (( lines + 3 >= rows )); then vigil_render_release; fi
}
vigil_render_prompt_consumed() {
    if [ "${VIGIL_RENDER_LINES:-0}" -gt 0 ]; then
        VIGIL_RENDER_LINES=$((VIGIL_RENDER_LINES + 1))
    fi
}

# Persistent renderer for uninterrupted activities. The shell still owns input.
vigil_render_service_start() {
    local root python ready
    [ "${VIGIL_RENDER_SERVICE_DISABLED:-0}" != 1 ] || return 1
    vigil_render_open || return 1
    if [ -n "${VIGIL_RENDER_SERVICE_PID:-}" ] && kill -0 "$VIGIL_RENDER_SERVICE_PID" 2>/dev/null; then
        return 0
    fi
    command -v jq >/dev/null 2>&1 || return 1
    root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
    python="$root/.venv/bin/python"
    [ -x "$python" ] || python=python3
    # The coprocess owns no input terminal. Its stdout is only the acknowledgement pipe.
    coproc VIGIL_RENDER_CHILD { exec "$python" "$root/vigil/render_session.py" --terminal-fd "$VIGIL_RENDER_FD"; }
    VIGIL_RENDER_SERVICE_PID=$VIGIL_RENDER_CHILD_PID
    exec {VIGIL_RENDER_WRITE}>&"${VIGIL_RENDER_CHILD[1]}" {VIGIL_RENDER_READ}<&"${VIGIL_RENDER_CHILD[0]}"
    # Close the original pipe copies; otherwise EOF cannot terminate the child.
    local original_write=${VIGIL_RENDER_CHILD[1]} original_read=${VIGIL_RENDER_CHILD[0]}
    exec {original_write}>&- {original_read}<&-
    if ! IFS= read -r -t 5 ready <&"$VIGIL_RENDER_READ" || [ "$ready" != READY ]; then
        vigil_render_service_close
        VIGIL_RENDER_SERVICE_DISABLED=1
        return 1
    fi
}
vigil_render_service_send() {
    local event=$1 answer
    if [ -n "${VIGIL_WORKFLOW_MARKER:-}" ] && [ -n "${VIGIL_WORKFLOW_EVENT_FD:-}" ]; then
        # One ordered stream for shell events and logs in the global workflow.
        (trap '' PIPE; printf '%s%s\n' "$VIGIL_WORKFLOW_MARKER" "$event" >&"$VIGIL_WORKFLOW_EVENT_FD") 2>/dev/null
        return
    fi
    if [ -n "${VIGIL_RENDER_SOCKET:-}" ]; then
        printf "%s\n" "$event" | python3 "$VIGIL_RENDER_CLIENT"
        return
    fi
    [ -n "${VIGIL_RENDER_SERVICE_PID:-}" ] || return 1
    # A failed renderer must not kill the device operation via SIGPIPE.
    if ! (trap '' PIPE; printf '%s\n' "$event" >&"$VIGIL_RENDER_WRITE") 2>/dev/null ||
       ! IFS= read -r -t 5 answer <&"$VIGIL_RENDER_READ" || [ "$answer" != OK ]; then
        vigil_render_service_close
        VIGIL_RENDER_SERVICE_DISABLED=1
        return 1
    fi
}
vigil_render_service_close() {
    if [ -n "${VIGIL_RENDER_WRITE:-}" ]; then exec {VIGIL_RENDER_WRITE}>&-; fi
    if [ -n "${VIGIL_RENDER_READ:-}" ]; then exec {VIGIL_RENDER_READ}<&-; fi
    if [ -n "${VIGIL_RENDER_SERVICE_PID:-}" ]; then
        # The child normally exits on EOF. Kill on transport failure or leaked pipe.
        kill "$VIGIL_RENDER_SERVICE_PID" 2>/dev/null || true
        wait "$VIGIL_RENDER_SERVICE_PID" 2>/dev/null || true
    fi
    unset VIGIL_RENDER_SERVICE_PID VIGIL_RENDER_WRITE VIGIL_RENDER_READ
    VIGIL_RENDER_SERVICE_ACTIVE=0
}
vigil_render_service_boundary() {
    local kind=$1
    if [ "${VIGIL_RENDER_SERVICE_ACTIVE:-0}" = 1 ]; then
        vigil_render_service_send "{\"version\":1,\"type\":\"$kind\"}" || true
        VIGIL_RENDER_SERVICE_ACTIVE=0
    fi
}
vigil_render_service_triage() {
    local step=$1 title=$2 body=$3 event
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then vigil_render_service_start || return 1; fi
    event=$(printf '%s' "$body" | jq -cRs --arg step "$step" --arg title "$title" --arg language "${VIGIL_LANG:-fr}"         '{version:1,type:"triage",step:$step,title:$title,language:$language,lines:split("\n")}') || return 1
    if [ -z "${VIGIL_RENDER_SOCKET:-}" ] && [ "${VIGIL_RENDER_SERVICE_ACTIVE:-0}" != 1 ]; then
        vigil_render_erase
    fi
    vigil_render_service_send "$event" || return 1
    VIGIL_RENDER_SERVICE_ACTIVE=1
}

# Explicit state events are emitted only by the opt-in USB workflow.
vigil_workflow_step() {
    [ "${VIGIL_STEP_WORKFLOW:-${VIGIL_USB_WORKFLOW:-0}}" = 1 ] || return 0
    local index=$1 state=$2 detail=${3:-} event
    event=$(jq -cn --argjson index "$index" --arg state "$state" --arg detail "$detail" '{version:1,type:"workflow-step",index:$index,state:$state,detail:$detail}') || return 0
    vigil_render_service_send "$event" || true
}
vigil_workflow_log() {
    [ "${VIGIL_STEP_WORKFLOW:-${VIGIL_USB_WORKFLOW:-0}}" = 1 ] || return 0
    local index=$1 message=$2 event
    event=$(jq -cn --argjson index "$index" --arg message "$message" '{version:1,type:"workflow-log",index:$index,lines:[$message]}') || return 0
    vigil_render_service_send "$event" || true
}

# Summary values are literal text; no shell evaluation of log or evidence names.
vigil_workflow_summary() {
    [ "${VIGIL_STEP_WORKFLOW:-${VIGIL_USB_WORKFLOW:-0}}" = 1 ] || return 0
    [ "$(( $# % 2 ))" -eq 0 ] || return 0
    local event
    event=$(jq -cn --args '$ARGS.positional as $a | {version:1,type:"workflow-summary",rows:[range(0; ($a|length); 2) as $i | [$a[$i],$a[$i+1]]]}' -- "$@") || return 0
    vigil_render_service_send "$event" || true
}
