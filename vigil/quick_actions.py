"""Command builders for Qt actions that do not require elevated privileges."""
import os
import json
import re
import shutil
import stat
import subprocess
import tempfile
import sys
from pathlib import Path
from uuid import uuid4

from .clamav import signature_environment, signatures_path
from .entity import data_directory, legacy_base
from .report_copies import SYNC_REPORTS, report_sync_context
from .storage import case_storage_directory


def tool(name):
    path = shutil.which(name)
    if not path:
        raise ValueError(f"{name}: executable unavailable")
    return path


def scan_command(path, state):
    path = path.resolve(strict=True)
    if not (path.is_file() or path.is_dir()):
        raise ValueError("select a regular file or directory")
    arguments = [tool("clamscan"), "--database", str(signatures_path(state)),
                 "--recursive=yes", "--scan-archive=yes",
                 "--alert-encrypted=yes", "--follow-dir-symlinks=0",
                 "--follow-file-symlinks=0", "--cross-fs=no"]
    return [*arguments, "--", str(path)]


def update_command(state):
    return freshclam_command(signatures_path(state))


def freshclam_command(signatures):
    executable = tool("freshclam")
    signatures.mkdir(mode=0o700, parents=True, exist_ok=True)
    if signatures.is_symlink():
        raise ValueError("Vigil signature directory must not be a symbolic link")
    if any(character in str(signatures) for character in '\r\n"'):
        raise ValueError("unsupported characters in the signature directory")
    config = signatures / "vigil-freshclam.conf"
    with tempfile.NamedTemporaryFile(
        dir=signatures, prefix=".freshclam-", mode="w", encoding="utf-8", delete=False,
    ) as stream:
        generated = Path(stream.name)
        try:
            stream.write(f'DatabaseDirectory "{signatures}"\nDatabaseMirror database.clamav.net\n')
            stream.flush()
            os.replace(generated, config)
        finally:
            generated.unlink(missing_ok=True)
    arguments = [executable, f"--config-file={config}"]
    # FreshClam parses its configuration before printing its version. Probe
    # with the same executable and operator before opening the update terminal.
    try:
        result = subprocess.run([*arguments, "--version"], capture_output=True, text=True, timeout=10, check=False)
    except subprocess.TimeoutExpired as error:
        raise ValueError("FreshClam : vérification de la configuration expirée / configuration check timed out") from error
    if result.returncode:
        diagnostic = (result.stderr or result.stdout).strip()
        help_text = (
            "Vérifiez les droits de lecture et les refus AppArmor ; sur /opt/vigil, relancez "
            "scripts/post-install/update-cli.sh. / Check file permissions and AppArmor denials; "
            "on /opt/vigil, rerun scripts/post-install/update-cli.sh."
        )
        raise ValueError(f"FreshClam · {config}\n{diagnostic}\n{help_text}")
    return arguments


def update_run_directory(state):
    root = state.absolute().parent / "antivirus-updates"
    if root.resolve() != root or root.is_relative_to("/investigation"):
        raise ValueError("Invalid antivirus update journal directory")
    run = root / uuid4().hex
    run.mkdir(mode=0o700, parents=True)
    return run


def update_workflow_command(state):
    run = update_run_directory(state)
    base = legacy_base()
    fr = os.environ.get("VIGIL_LANG", "fr") != "en"
    steps = (["Préparation", "Mise à jour du moteur", "Téléchargement des signatures",
              "Validation et installation", "Bilan"]
             if fr else ["Preparation", "Engine update", "Signature download",
                         "Validation and installation", "Summary"])
    return ["/usr/bin/env", signature_environment(state), f"VIGIL_UPDATE_RUN={run}",
            "/usr/bin/bash", "-c",
            '/usr/bin/sudo -v && exec "$@"', "vigil",
            sys.executable, str(base / "vigil/usb_workflow.py"),
            "--steps", json.dumps(steps, ensure_ascii=False), "--",
            "/usr/bin/bash", "-o", "pipefail", "-c",
            '"$@" 2>&1 | tee -a "$VIGIL_UPDATE_RUN/update.log"', "vigil",
            sys.executable, "-u", "-m", "vigil.clamav", "online"]


def offline_update_command(state, operator):
    base = legacy_base()
    run = update_run_directory(state)
    fr = os.environ.get("VIGIL_LANG", "fr") != "en"
    steps = (["Préparation et relevé initial", "Détection USB", "Contrôles de sécurité USB",
              "Sélection des supports", "Montage en lecture seule", "Intégrité SHA-256",
              "Recherche et vérification des signatures", "Validation et confirmation",
              "Installation des signatures", "Démontage et libération du support"]
             if fr else ["Preparation and baseline", "USB detection", "USB security checks",
                         "Media selection", "Read-only mounting", "SHA-256 integrity",
                         "Search and verify signatures", "Validation and confirmation",
                         "Install signatures", "Unmount and release media"])
    return ["/usr/bin/env", signature_environment(state), f"VIGIL_BASE={base}",
            f"VIGIL_DATA_DIR={data_directory(base)}", f"VIGIL_ACTIVE_USER={operator}",
            f"VIGIL_UPDATE_RUN={run}", f"VIGIL_REPORT_PYTHON={sys.executable}",
            "/usr/bin/bash", "-c", '/usr/bin/sudo -v && exec "$@"', "vigil",
            sys.executable, str(base / "vigil/usb_workflow.py"),
            "--steps", json.dumps(steps, ensure_ascii=False), "--",
            "/usr/bin/bash", str(base / "scripts/clamav/vigil_clamav_update_usb.sh")]


def mount_command(operation):
    """Invoke only the system-installed helper, with interactive sudo."""

    helper = Path("/usr/local/sbin/vigil-mount")
    if operation not in {"mount", "unmount"}:
        raise ValueError("unsupported mount operation")
    for directory in reversed(helper.parents):
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError("untrusted mount helper directory")
    info = helper.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise ValueError("untrusted mount helper")
    return ["/usr/bin/sudo", "-k", "--", str(helper), operation]


def legacy_mount_command(operation, state, case_id, name, operator, *, run_id=None, profile="standard", integrity="fast"):
    from .device_manager import integrity_directory

    names = {
        "mount": "analyse/vigil_usb_mount.sh",
        "unmount": "analyse/vigil_usb_umount.sh",
        "scan": "clamav/vigil_clamav_full_scan.sh",
    }
    if operation not in names or (not case_id and operation != "unmount") or (case_id and not re.fullmatch(r"[0-9a-f]{32}", case_id)):
        raise ValueError("invalid historical mount context")
    if not isinstance(operator, str) or not operator.strip():
        raise ValueError("invalid historical mount context")
    base = legacy_base()
    script = base / "scripts" / names[operation]
    if not script.is_file():
        raise ValueError(f"legacy script unavailable: {script}")
    directory = case_storage_directory(state, case_id) if case_id else state.parent / "device-operations"
    if directory.resolve() != directory.absolute() or directory.resolve().is_relative_to("/investigation"):
        raise ValueError("invalid mount log directory")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)

    def label(value):
        return "".join(character if character.isprintable() else " " for character in value)

    context = [f"VIGIL_BASE={base}", f"VIGIL_DATA_DIR={data_directory(base)}",
               f"VIGIL_LEGACY_PROJECT={label(name) if case_id else '(no-project)'}",
               f"VIGIL_ACTIVE_USER={label(operator)}", f"VIGIL_LEGACY_CASE_DIR={directory}",
               f"VIGIL_INTEGRITY_DIR={integrity_directory()}"]
    arguments = []
    if operation in {"mount", "unmount"}:
        if integrity not in {"fast", "full"}:
            raise ValueError("invalid integrity mode")
        context.append("VIGIL_CASE_INTEGRITY=" + (
            ("1" if integrity == "full" else "deferred") if operation == "mount" else "auto"
        ))
    if operation == "scan":
        if profile not in {"standard", "deep"}:
            raise ValueError("invalid antivirus scan profile")
        if not run_id or not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("invalid scan execution ID")
        run = directory / f"scan-{run_id}"
        run.mkdir(mode=0o700)
        context.extend((f"VIGIL_LEGACY_SCAN_DIR={run}", signature_environment(state)))
        arguments = ["--integrity", "full", "--user", label(operator), "--log", "--pdf", "--profile", profile]

    wrapper = '/usr/bin/sudo -v && exec /usr/bin/bash "$@"'
    if operation == "mount":
        wrapper = (
            '/usr/bin/python3 -I "$VIGIL_BASE/scripts/analyse/vigil_census_mount_guard.py" '
            '--before-mount && /usr/bin/sudo -v && /usr/bin/env VIGIL_CASE_CENSUS=1 /usr/bin/bash "$@" && '
            '/usr/bin/env VIGIL_CASE_CENSUS=1 VIGIL_CENSUS_CHAINED=1 /usr/bin/bash '
            '"$VIGIL_BASE/scripts/analyse/vigil_census.sh" --no-dedup --no-checksafe --user "$VIGIL_ACTIVE_USER"; '
            f'rc=$?; {SYNC_REPORTS} || {{ [ "$rc" -ne 0 ] || rc=1; }}; exit "$rc"'
        )
        # Authenticate before starting the renderer, so a password prompt is
        # never captured or hidden. The original guard still runs in the child.
        wrapper = (
            '/usr/bin/sudo -v && exec "$VIGIL_WORKFLOW_PYTHON" "$VIGIL_BASE/vigil/usb_workflow.py" '
            '/usr/bin/bash -c "$VIGIL_USB_COMMAND" vigil "$@"'
        ) if not os.environ.get("VIGIL_RENDER_SOCKET") else wrapper
        if "VIGIL_USB_COMMAND" in wrapper:
            inner = (
                '/usr/bin/python3 -I "$VIGIL_BASE/scripts/analyse/vigil_census_mount_guard.py" '
                '--before-mount && /usr/bin/env VIGIL_CASE_CENSUS=1 /usr/bin/bash "$@" && '
                '/usr/bin/env VIGIL_CASE_CENSUS=1 VIGIL_CENSUS_CHAINED=1 /usr/bin/bash '
                '"$VIGIL_BASE/scripts/analyse/vigil_census.sh" --no-dedup --no-checksafe --user "$VIGIL_ACTIVE_USER"; '
                f'rc=$?; {SYNC_REPORTS} || {{ [ "$rc" -ne 0 ] || rc=1; }}; exit "$rc"'
            )
            context.extend((f"VIGIL_WORKFLOW_PYTHON={sys.executable}", f"VIGIL_USB_COMMAND={inner}"))
    if operation == "unmount" and not os.environ.get("VIGIL_RENDER_SOCKET"):
        fr = os.environ.get("VIGIL_LANG", "fr") != "en"
        steps = (["Inventaire des supports", "Vérification d’intégrité et démontage", "Nettoyage et vérification finale"]
                 if fr else ["Media inventory", "Integrity verification and unmount", "Cleanup and final verification"])
        context.extend((f"VIGIL_WORKFLOW_PYTHON={sys.executable}",
                        f"VIGIL_UNMOUNT_STEPS={json.dumps(steps, ensure_ascii=False)}"))
        wrapper = ('/usr/bin/sudo -v && exec "$VIGIL_WORKFLOW_PYTHON" "$VIGIL_BASE/vigil/usb_workflow.py" '
                   '--steps "$VIGIL_UNMOUNT_STEPS" -- /usr/bin/bash "$@"')
    if operation == "scan":
        wrapper = (
            '/usr/bin/sudo -v && /usr/bin/bash "$@"; '
            f'rc=$?; {SYNC_REPORTS} || {{ [ "$rc" -ne 0 ] || rc=1; }}; exit "$rc"'
        )
    return [
        "/usr/bin/env", *report_sync_context(directory), *context, "/usr/bin/bash", "-c", wrapper,
        "vigil", str(script), *arguments,
    ]


def storage_command(operation, state, case_id, name, operator):
    scripts = {"mount": "vigil_stockage_mount.sh", "unmount": "vigil_stockage_umount.sh"}
    if operation not in scripts:
        raise ValueError("Opération de stockage inconnue / Unsupported storage operation")
    if case_id and (not isinstance(case_id, str) or not re.fullmatch(r"[0-9a-f]{32}", case_id)):
        raise ValueError("Identifiant d’affaire invalide / Invalid case ID")
    if not isinstance(operator, str) or not operator.strip():
        raise ValueError("Opérateur requis pour le stockage / Storage requires an operator")
    base = legacy_base()
    script = base / "scripts" / "stockage" / scripts[operation]
    if not script.is_file():
        raise ValueError(f"legacy script unavailable: {script}")
    directory = (case_storage_directory(state, case_id) if case_id
                 else state.parent / "storage-operations")
    if directory.resolve() != directory.absolute() or directory.resolve().is_relative_to("/investigation"):
        raise ValueError("invalid storage log directory")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)

    def label(value):
        return "".join(character if character.isprintable() else " " for character in value)

    wrapper = '/usr/bin/sudo -v && exec /usr/bin/bash "$@"'
    workflow = []
    if not os.environ.get("VIGIL_RENDER_SOCKET"):
        fr = os.environ.get("VIGIL_LANG", "fr") != "en"
        if operation == "mount":
            steps = (["Préparation et relevé initial", "Détection USB", "Contrôles de sécurité",
                      "Sélection du stockage", "Confirmation et contrôle du support", "Montage et vérification"]
                     if fr else ["Preparation and baseline", "USB detection", "Security checks",
                                 "Storage selection", "Confirmation and media checks", "Mount and verification"])
        else:
            steps = (["Inventaire de /stockage", "Démontage des supports", "Vérification et nettoyage"]
                     if fr else ["/stockage inventory", "Unmount media", "Verification and cleanup"])
        workflow = [f"VIGIL_WORKFLOW_PYTHON={sys.executable}",
                    f"VIGIL_STORAGE_STEPS={json.dumps(steps, ensure_ascii=False)}"]
        wrapper = ('/usr/bin/sudo -v && exec "$VIGIL_WORKFLOW_PYTHON" "$VIGIL_BASE/vigil/usb_workflow.py" '
                   '--steps "$VIGIL_STORAGE_STEPS" -- /usr/bin/bash "$@"')
    return [
        "/usr/bin/env", *workflow, "VIGIL_QT_STORAGE=1", f"VIGIL_BASE={base}",
        f"VIGIL_DATA_DIR={data_directory(base)}", f"VIGIL_ACTIVE_USER={label(operator)}",
        f"VIGIL_LEGACY_PROJECT={label(name) if case_id else '(no-project)'}",
        f"VIGIL_LEGACY_CASE_DIR={directory}", "/usr/bin/bash", "-c",
        wrapper, "vigil", str(script),
    ]


def acquisition_command(operation, *, local_directory=None, external=False, language=None, interface="gui"):
    if interface not in {"gui", "tui"}:
        raise ValueError("invalid terminal interface")
    if operation not in {"clone", "image"}:
        raise ValueError("unsupported acquisition operation")
    if (local_directory is not None and external) or (operation == "clone" and (local_directory is not None or external)):
        raise ValueError("invalid acquisition destination")
    script = legacy_base() / "scripts" / "imager" / "vigil_acquire.py"
    if not script.is_file():
        raise ValueError(f"acquisition script unavailable: {script}")
    if language not in {None, "fr", "en"}:
        raise ValueError("invalid script language")
    arguments = ["--data-directory", str(data_directory()), "--interface", interface]
    if language:
        arguments.extend(("--language", language))
    if local_directory is not None:
        arguments.extend(("--local-directory", str(local_directory)))
    elif external:
        arguments.append("--external")
    return [
        "/usr/bin/sudo", "--", "/usr/bin/unshare", "--mount", "--propagation", "private",
        "--", "/usr/bin/python3", "-I", str(script), operation, "--local-default", str(Path.home()), *arguments,
    ]
