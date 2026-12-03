# Shared terminal session for shell modules.
# Duplicate the original terminal before any pipeline redirects stdin.
# Only the owning shell may repaint; ordinary redirected output stays plain.
vigil_render_open() {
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
    stty size <&"$VIGIL_RENDER_FD" 2>/dev/null
}
vigil_render_release() {
    VIGIL_RENDER_LINES=0
}
vigil_render_erase() {
    local dimensions
    if vigil_render_open && [ "${VIGIL_RENDER_LINES:-0}" -gt 0 ]; then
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
