#!/bin/bash
# Use the normal RO mounting workflow and keep its device lease throughout.
set -uo pipefail

script_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
. "$script_root/lib/vigil-terminal.sh"
. "$script_root/lib/vigil-device-ops.sh"
vigil_device_begin
. "$script_root/lib/vigil-render-session.sh"
if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then vigil_banner "$(vigil_text "Mise à jour antivirus depuis USB" "Antivirus update from USB")"; fi

core="$script_root/../vigil/clamav.py"
python_bin="${VIGIL_REPORT_PYTHON:-python3}"
run="${VIGIL_UPDATE_RUN:?use the Vigil offline update workflow}"
export VIGIL_LEGACY_CASE_DIR="$run" VIGIL_LEGACY_PROJECT="(no-project)"
export VIGIL_MOUNT_TRIAGE_JSON_OUT="$run/usb-triage.json"

"$python_bin" "$core" mounts-clear || exit 1
cleanup() {
    local status=$? release_ok=1
    trap - EXIT INT TERM
    vigil_workflow_step 10 running
    if ! "$python_bin" "$core" mounts-clear 2>/dev/null; then
        VIGIL_FULL_SCAN=1 VIGIL_STEP_WORKFLOW=0 VIGIL_USB_WORKFLOW=0 bash "$script_root/analyse/vigil_usb_umount.sh" || { status=1; release_ok=0; }
    fi
    if ! "$python_bin" "$core" mounts-clear; then
        release_ok=0
        echo "$(vigil_text "Démontage non confirmé." "Unmount was not verified.")" >&2
        status=1
        vigil_workflow_step 10 failed
    elif [ "$release_ok" -eq 0 ]; then
        vigil_workflow_step 10 partial
    else
        vigil_workflow_step 10 ok
    fi
    if [ "$release_ok" -eq 1 ]; then
        echo "$(vigil_text "Libération du support confirmée." "USB release verified.")" | tee -a "$run/update.log"
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [ -z "${VIGIL_RENDER_SOCKET:-}" ]; then sudo -v || exit 1; fi
bash "$script_root/analyse/vigil_usb_mount.sh" || exit 1
"$python_bin" -u "$core" offline 2>&1 | tee -a "$run/update.log"
