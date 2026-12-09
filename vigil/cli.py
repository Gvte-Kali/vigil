"""Vigil 2.0 commands, usable without Qt or a desktop session."""
import base64
import json
import io
import os
import sqlite3
import shutil
import subprocess
import sys
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from typer.core import TyperGroup, TyperCommand, TyperArgument
from typer.main import get_command

from .report_settings import DocumentLanguage, ReportLanguage, get_report_language, set_report_language
from . import clamav, device_manager, source_index, storage, workflow_presets, workflows
from .quick_actions import scan_command
from .case_export import export_case
from .case_import import import_archive, verify_archive
from .core import BUILTIN_MODULES, discover, doctor
from .images import inspect_case_raw, inspect_raw
from .terminal import show_logo
from .cli_output import render_result

RESULT_CONSOLE = ContextVar("vigil_result_console", default=None)
OUTPUT_MODE = ContextVar('vigil_output_mode', default='auto')


class CompactHelp:
    """Render compact, accessible Rich panels without Click internals."""

    def help_sections(self, ctx):
        arguments, options = [], []
        for parameter in self.get_params(ctx):
            if isinstance(parameter, TyperArgument):
                description = getattr(parameter, "help", "") or ""
                if parameter.required:
                    description += " [required]"
                arguments.append(((getattr(parameter, 'metavar', None) or parameter.name.upper()), description.strip()))
            else:
                record = parameter.get_help_record(ctx)
                if record:
                    options.append(record)
        if isinstance(self, TyperGroup):
            yield from self.command_sections(ctx)
        if arguments:
            yield "Arguments", arguments, "cyan"
        if options:
            yield "Options", options, "bright_blue"

    def get_help(self, ctx):
        buffer = io.StringIO()
        interactive = sys.stdout.isatty()
        console = Console(file=buffer, width=ctx.terminal_width or min(
            100, shutil.get_terminal_size((80, 24)).columns),
            force_terminal=interactive and ctx.color is not False,
            no_color="NO_COLOR" in os.environ or ctx.color is False,
            color_system="auto", highlight=False, legacy_windows=False)
        usage = ctx.make_formatter()
        self.format_usage(ctx, usage)
        console.print(Text(usage.getvalue().strip(), style="bold cyan"))
        if self.help:
            console.print(Text(self.help.strip()))
        for title, rows, color in self.help_sections(ctx):
            table = Table.grid(padding=(0, 1))
            table.add_column(style="bold cyan", no_wrap=False, max_width=30)
            table.add_column(ratio=1)
            for name, description in rows:
                table.add_row(Text(str(name)), Text(str(description or "")))
            console.print(Panel(table, title=Text(title + ":", style="bold"),
                                title_align="left", border_style=color,
                                box=box.ROUNDED, padding=(0, 1)))
        if self.epilog:
            console.print(Text(self.epilog.strip(), style="dim"))
        if isinstance(self, TyperGroup):
            console.print(Text("Use COMMAND -h for details.", style="dim"))
        return buffer.getvalue().rstrip()


class CompactCommand(CompactHelp, TyperCommand):
    pass


class CompactGroup(CompactHelp, TyperGroup):
    def command_sections(self, ctx):
        sections = (
            ("Interfaces", ("gui", "tui", "shell"), "cyan"),
            ("Investigation", ("devices", "cases", "evidence", "analysis", "antivirus", "acquisition", "reports"), "bright_cyan"),
            ("System", ("doctor", "system", "modules", "tree"), "blue"),
        ) if ctx.parent is None else (
            ("Commands", tuple(self.commands), "cyan"),
        )
        known = {name for _, names, _ in sections for name in names}
        sections += (("Other commands", tuple(sorted(set(self.commands) - known)), "cyan"),)
        for title, names, color in sections:
            rows = [(name, self.commands[name].get_short_help_str(limit=100))
                    for name in names if name in self.commands and not self.commands[name].hidden]
            if rows:
                yield title, rows, color


class VigilCLI(typer.Typer):
    def __call__(self, *args, **kwargs):
        # Preserve the shared logo on interactive help; never clear the screen.
        # Non-interactive output remains suitable for scripts and completion.
        arguments = list(kwargs.get("args") if kwargs.get("args") is not None
                         else (args[0] if args else sys.argv[1:]))
        if "_VIGIL_COMPLETE" not in os.environ:
            if not arguments:
                arguments = ["--help"]
            # A bare group is an explicit help request, with a successful exit.
            group = get_command(self)
            for name in arguments:
                if not isinstance(group, TyperGroup) or name not in group.commands:
                    break
                group = group.commands[name]
            else:
                if isinstance(group, TyperGroup):
                    arguments.append("--help")
            if sys.stderr.isatty() and ("--help" in arguments or "-h" in arguments):
                show_logo(stream=sys.stderr)
        if not args:
            kwargs["args"] = arguments
        return super().__call__(*args, **kwargs)


HELP_SETTINGS = {"help_option_names": ["-h", "--help"], "max_content_width": 88}


def command_group(help_text):
    return typer.Typer(cls=CompactGroup, no_args_is_help=True,
                       context_settings=HELP_SETTINGS, help=help_text,
                       rich_markup_mode=None)


app = VigilCLI(name="vigil", cls=CompactGroup, no_args_is_help=True,
               context_settings=HELP_SETTINGS, rich_markup_mode=None,
               add_completion=True)
modules = command_group("Discover available analysis modules.")
cases = command_group("Create, list, import and export cases.")
evidence = command_group("Register, inspect and verify evidence.")
devices = command_group("Manage devices and protected mounts.")
antivirus = command_group("Manage ClamAV scans and signature databases.")
yara_commands = command_group("Manage the local YARA rule catalog.")
analysis = command_group("Run built-in analyses on protected case sources.")
acquisition = command_group("Acquire, clone and inspect images using the Vigil workflows.")
reports = command_group("List reports and export case audit snapshots.")
system = command_group("Inspect system readiness and verified mounts.")
for name, group in (("analysis", analysis), ("acquisition", acquisition), ("reports", reports), ("system", system)):
    app.add_typer(group, name=name)
antivirus.add_typer(yara_commands, name="yara")
app.add_typer(antivirus, name="antivirus")
app.add_typer(modules, name="modules")
app.add_typer(cases, name="cases")
app.add_typer(evidence, name="evidence")
app.add_typer(devices, name="devices")
integrity_app = command_group("Manage file-tree integrity references.")
devices.add_typer(integrity_app, name="integrity")
DatabaseOption = Annotated[Optional[Path], typer.Option("--db", help="Alternative case database path.")]


def tree_lines(group, prefix=""):
    """Read the actual Click registry built by Typer, including future groups."""
    commands = list(group.commands.items())
    commands = [(name, cmd) for name, cmd in commands if cmd is not None and not cmd.hidden]
    for index, (name, cmd) in enumerate(commands):
        last = index == len(commands) - 1
        yield prefix + ("└── " if last else "├── ") + name
        if isinstance(cmd, TyperGroup):
            yield from tree_lines(cmd, prefix + ("    " if last else "│   "))


@app.command("tree", cls=CompactCommand, epilog="Example: vigil tree")
def show_tree():
    """Show the complete command hierarchy."""
    typer.echo("vigil")
    for line in tree_lines(get_command(app)):
        typer.echo(line)


def show_version(requested: bool):
    if requested:
        try:
            release = version("vigil-dfir")
        except PackageNotFoundError:
            release = "2.0.0a1"
        typer.echo(f"Vigil {release}")
        raise typer.Exit()


@app.callback()
def options(
    output_format: Annotated[str, typer.Option('--format', help='Output format: auto, table, or json (structured commands).')] = 'auto',
    json_output: Annotated[bool, typer.Option('--json', help='Emit original JSON for structured commands.')] = False,
    version_requested: Annotated[Optional[bool], typer.Option(
        "--version", callback=show_version, is_eager=True, help="Show the Vigil version and exit.",
    )] = None,
):
    """Vigil digital forensics workspace."""
    if output_format not in {"auto", "table", "json"}:
        raise typer.BadParameter("Choose auto, table, or json.", param_hint="--format")
    OUTPUT_MODE.set("json" if json_output else output_format)


@contextmanager
def command():
    try:
        yield
    except (OSError, ValueError, EOFError, sqlite3.Error, subprocess.SubprocessError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


def emit(result, kind):
    mode = OUTPUT_MODE.get()
    if mode == "json" or (mode == "auto" and not sys.stdout.isatty()):
        typer.echo(json.dumps(result, ensure_ascii=False))
    else:
        render_result(kind, result, console=RESULT_CONSOLE.get())



@contextmanager
def device_command():
    try:
        yield
    except (OSError, ValueError) as error:
        emit({"success": False, "error": str(error)}, "error")
        raise typer.Exit(1) from error


@devices.command("list", cls=CompactCommand, help="List block devices.",
                  epilog="Example: vigil devices list")
def list_devices():
    """List block devices"""
    with device_command():
        emit({"devices": device_manager.inventory()}, "devices.list")


@devices.command("triage", cls=CompactCommand, help="Select and validate a device.",
                  epilog="Example: vigil devices triage --device /dev/sdb")
def triage_device(device: Optional[str] = typer.Option(None, help="Block device to select, e.g. /dev/sdb."), zone: str = typer.Option("investigation", help="Zone: investigation (read-only) or storage.")):
    """Select and validate a device"""
    with device_command():
        emit(device_manager.triage(zone, device), "devices.triage")


@devices.command("mount", cls=CompactCommand, help="Mount a device in a Vigil zone.",
                  epilog="Example: vigil devices mount --device /dev/sdb --zone investigation")
def mount_device(device: Optional[str] = typer.Option(None, help="Block device to select, e.g. /dev/sdb."), zone: str = typer.Option("investigation", help="Zone: investigation (read-only) or storage."),
                 confirm_write: bool = typer.Option(False, "--confirm-write", help="Explicitly allow a writable storage operation; verify the destination."),
                 integrity: Optional[str] = typer.Option(None, "--integrity", help="fast (deferred fingerprint) or full (read every regular file).")):
    """Mount a device in a Vigil zone"""
    with device_command():
        if integrity is None and zone.strip("/") == "investigation" and sys.stdin.isatty() and sys.stdout.isatty():
            integrity = typer.prompt("Integrity policy (fast/full)", default="fast")
        result = device_manager.operate("mount", zone, device=device, confirm_write=confirm_write, integrity=integrity or "fast")
        emit(result, "devices.mount")
        if not result["success"]:
            raise typer.Exit(1)


@integrity_app.command("status", cls=CompactCommand, help="Show the reference for a verified mount.",
                       epilog="Example: vigil devices integrity status --target /investigation/sdb1")
def integrity_status(target: str = typer.Option(..., help="Verified investigation mount point.")):
    with device_command():
        emit(device_manager.integrity_operation("status", target), "devices.integrity.status")


@integrity_app.command("record", cls=CompactCommand, help="Record a full file-tree baseline.",
                       epilog="Example: vigil devices integrity record --target /investigation/sdb1")
def integrity_record(target: str = typer.Option(..., help="Verified investigation mount point.")):
    with device_command():
        result = device_manager.integrity_operation("record", target)
        emit(result, "devices.integrity.record")
        if not result["success"]:
            raise typer.Exit(1)


@integrity_app.command("verify", cls=CompactCommand, help="Compare the current file tree against its baseline.",
                       epilog="Example: vigil devices integrity verify --target /investigation/sdb1")
def integrity_verify(target: str = typer.Option(..., help="Verified investigation mount point.")):
    with device_command():
        result = device_manager.integrity_operation("verify", target)
        emit(result, "devices.integrity.verify")
        if not result["success"]:
            raise typer.Exit(2 if result["exit_code"] == 2 else 1)


@devices.command("unmount", cls=CompactCommand, help="Unmount a Vigil resource.",
                  epilog="Example: vigil devices unmount --target /investigation/sdb1")
def unmount_device(target: Optional[str] = typer.Option(None, help="Target mount point."), zone: str = typer.Option("investigation", help="Zone: investigation (read-only) or storage.")):
    """Unmount a Vigil resource"""
    with device_command():
        result = device_manager.operate("unmount", zone, target=target)
        emit(result, "devices.unmount")
        if not result["success"]:
            raise typer.Exit(1)


@devices.command("status", cls=CompactCommand, help="Show mounted resources.",
                  epilog="Example: vigil devices status")
def device_status():
    """Show mounted resources"""
    with device_command():
        emit({"mounts": device_manager.status()}, "devices.status")


@devices.command("verify", cls=CompactCommand, help="Verify mount identity and protections.",
                  epilog="Example: vigil devices verify")
def verify_devices(target: Optional[str] = typer.Option(None, help="Target mount point.")):
    """Verify mount identity and protections"""
    with device_command():
        resources = [row for row in device_manager.status() if target is None or row["mountpoint"] == target]
        verified = all(row["verified"] for row in resources) and (target is None or bool(resources))
        emit({"verified": verified, "mounts": resources}, "devices.verify")
        if not verified:
            raise typer.Exit(1)


@app.command("tui", cls=CompactCommand, help="Open the terminal workspace.",
                  epilog="Example: vigil tui --lang en")
def launch_tui(
    db: DatabaseOption = None,
    lang: Annotated[Optional[str], typer.Option("--lang", help="TUI language: fr or en.")] = None,
    operator: Annotated[Optional[str], typer.Option("--operator", help="Operator name.")] = None,
):
    """Open the terminal workspace"""
    if lang is not None and lang not in {"fr", "en"}:
        raise typer.BadParameter("Français (fr) / English (en)", param_hint="--lang")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        typer.echo("Un terminal interactif est requis / An interactive terminal is required.", err=True)
        raise typer.Exit(1)
    try:
        import textual
    except ModuleNotFoundError as error:
        if error.name != "textual":
            raise
        typer.echo("Textual manquant : réinstallez Vigil / Textual missing: reinstall Vigil.", err=True)
        raise typer.Exit(1) from error
    if lang is None:
        typer.echo("Sélection de la langue / Language selection")
        typer.echo("  1. Français (FR)\n  2. English (EN)")
        choice = typer.prompt("Votre choix / Your choice", type=str)
        while choice.strip().lower() not in {"1", "2", "fr", "en"}:
            typer.echo("Choix invalide / Invalid choice", err=True)
            choice = typer.prompt("Votre choix / Your choice")
        lang = "fr" if choice.strip().lower() in {"1", "fr"} else "en"
    from .session import supervise

    state = (db or storage.default_database()).absolute()
    arguments = ["--db", str(state), "--lang", lang]
    if operator is not None:
        operator = operator.strip()
        if not 1 <= len(operator) <= 120 or not operator.isprintable():
            raise typer.BadParameter("printable name of 1–120 characters required", param_hint="--operator")
        arguments.extend(("--operator", operator))
    raise typer.Exit(supervise(arguments, interface="tui", state=state))


@app.command("gui", cls=CompactCommand, help="Open the graphical Qt workspace.",
                  epilog="Example: vigil gui")
def launch_gui():
    """Open the Qt workspace"""
    from .session import supervise

    raise typer.Exit(supervise([]))


@yara_commands.command("list", cls=CompactCommand, help="List the bundled YARA rule manifest.",
                  epilog="Example: vigil antivirus yara list")
def list_yara():
    from .yara_manager import bundled_manifest

    with command():
        emit(bundled_manifest(), "yara.list")


@yara_commands.command("import", cls=CompactCommand, help="Import and validate local YARA rules.",
                  epilog="Example: vigil antivirus yara import rules.yar --profile deep")
def import_yara(path: Annotated[Path, typer.Argument(help="Input file or directory path.")], profile: str = typer.Option("standard", help="YARA rule profile: standard or deep.")):
    from .yara_manager import import_rules

    with command():
        try:
            import yara
        except ImportError as error:
            raise ValueError("yara-python unavailable") from error
        try:
            emit(import_rules(path, profile), "yara.import")
        except yara.Error as error:
            raise ValueError(str(error)) from error


@yara_commands.command("purge-legacy", cls=CompactCommand, help="Remove obsolete legacy YARA rules.",
                  epilog="Example: vigil antivirus yara purge-legacy")
def purge_yara():
    from .yara_catalogue import purge_legacy

    with command():
        emit({"removed": purge_legacy(log=lambda _: None)}, "yara.purge")


@antivirus.command("status", cls=CompactCommand, help="Show the active ClamAV signature status.",
                  epilog="Example: vigil antivirus status")
def antivirus_status(db: DatabaseOption = None):
    """Verify and show the active Vigil signature set."""
    with command():
        emit(clamav.signature_status(clamav.signatures_path(db or storage.default_database())), "antivirus.status")


@antivirus.command("update", cls=CompactCommand, help="Update and verify ClamAV signatures.",
                  epilog="Example: vigil antivirus update")
def antivirus_update(db: DatabaseOption = None):
    """Update the Vigil signature set and verify it with ClamScan."""
    from . import dev_mode

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        state = db or storage.default_database()
        clamav.describe(clamav.refresh_signatures(clamav.signatures_path(state)))


@antivirus.command("scan", cls=CompactCommand, help="Scan a readable path with ClamAV (not the consolidated USB workflow).",
                  epilog="Example: vigil antivirus scan /path/to/file")
def antivirus_scan(path: Annotated[Path, typer.Argument(help="Input file or directory path.")], db: DatabaseOption = None,
                   offline: bool = typer.Option(False, "--offline", help="Explicitly accept stale signatures.")):
    """Scan a readable path with the Vigil signature set."""
    from . import dev_mode

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        state = db or storage.default_database()
        argv = scan_command(path, state)
        clamav.prepare_scan(clamav.signatures_path(state), offline=offline)
        with clamav.signature_lock(clamav.signatures_path(state), shared=True):
            physical = Path(argv[-1])
            from .progress import LiveActivity, duration

            progress = LiveActivity(
                "clamav", formatter=lambda state, elapsed, dots: (
                    None, f"ClamAV running{dots} | elapsed {duration(elapsed)}"))
            with progress:
                if physical.is_relative_to("/investigation"):
                    from .inspection import investigation_mounts

                    if not any(physical.is_relative_to(root) for root in investigation_mounts()):
                        raise ValueError("Montage d’investigation RO requis / A read-only investigation mount is required")
                    status = device_manager.run_job(argv, analysis=True)
                else:
                    status = subprocess.run(argv, check=False).returncode
                progress.outcome("Completed" if status in {0, 1} else "Failed",
                                 f"engine exit {status}")
        raise typer.Exit(status)


@app.command("doctor", cls=CompactCommand, help="Check system dependencies and configuration.",
                  epilog="Example: vigil doctor")
def doctor_command():
    emit(doctor(), "doctor")


@modules.command("list", cls=CompactCommand, help="List available analysis modules.",
                  epilog="Example: vigil modules list")
def list_modules(category: Optional[str] = typer.Option(None, help="Filter by module category.")):
    manifests, errors = discover(BUILTIN_MODULES)
    emit({"modules": [
        manifest.model_dump(exclude_none=True) for manifest in manifests.values()
        if category is None or manifest.category == category
    ], "errors": errors}, "modules.list")
    if errors:
        raise typer.Exit(1)


@cases.command("create", cls=CompactCommand, help="Create a new investigation case.",
                  epilog="Example: vigil cases create Example --operator Analyst")
def create(name: Annotated[str, typer.Argument(help="Case name.")], operator: str = typer.Option(..., help="Operator name."), db: DatabaseOption = None):
    with command():
        with storage.database(db or storage.default_database()) as connection:
            case_id = storage.create_case(connection, name, operator)
        emit({"id": case_id}, "cases.create")


@cases.command("list", cls=CompactCommand, help="List active investigation cases.",
                  epilog="Example: vigil cases list")
def list_cases(db: DatabaseOption = None):
    with command():
        with storage.database(db or storage.default_database()) as connection:
            rows = connection.execute("SELECT * FROM cases WHERE id NOT IN (SELECT case_id FROM deleted_cases) ORDER BY created_at, id")
            result = [dict(row) for row in rows]
        emit(result, "cases.list")


@cases.command("snapshots", cls=CompactCommand, help="List a case's saved file inventories.",
               epilog="Example: vigil cases snapshots CASE_ID")
def case_snapshots(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                   db: DatabaseOption = None):
    with command():
        emit(source_index.list_snapshots(db or storage.default_database(), case_id), "cases.snapshots")


@cases.command("index-files", cls=CompactCommand, help="Read files from a saved inventory.",
               epilog="Example: vigil --json cases index-files CASE_ID SOURCE_ID SNAPSHOT_ID")
def case_index_files(
    case_id: Annotated[str, typer.Argument(help="Case identifier.")],
    source_id: Annotated[str, typer.Argument(help="Source identifier from snapshots.")],
    snapshot_id: Annotated[str, typer.Argument(help="Saved inventory identifier.")],
    limit: Annotated[int, typer.Option(min=1, max=1000, help="Maximum rows to return.")] = 100,
    offset: Annotated[int, typer.Option(min=0, help="Start after this many rows.")] = 0,
    min_size: Annotated[Optional[int], typer.Option(min=0, help="Minimum file size in bytes.")] = None,
    max_size: Annotated[Optional[int], typer.Option(min=0, help="Maximum file size in bytes.")] = None,
    db: DatabaseOption = None,
):
    with command():
        rows = source_index.list_indexed_files(
            db or storage.default_database(), case_id, source_id, snapshot_id, limit=limit, offset=offset,
            min_size=min_size, max_size=max_size,
        )
        for row in rows:
            path = row.pop("relative_path")
            row["path"] = "".join(
                char if char.isprintable() and char != "\\" else ascii(char)[1:-1]
                for char in os.fsdecode(path)
            )
            row["path_base64"] = base64.b64encode(path).decode("ascii")
        emit(rows, "cases.index-files")


@cases.command("timeline", cls=CompactCommand, help="List persisted case events in chronological order.",
               epilog="Example: vigil --json cases timeline CASE_ID")
def case_timeline(case_id: str, db: DatabaseOption = None):
    from .case_review import timeline

    with command():
        emit(timeline(db or storage.default_database(), case_id), "cases.timeline")


@cases.command("match-sha256", cls=CompactCommand, help="Match SHA-256 indicators against registered evidence.",
               epilog="Example: vigil cases match-sha256 CASE_ID SHA256")
def case_hash_indicators(case_id: str, digests: list[str], db: DatabaseOption = None):
    from .case_review import find_evidence_hashes

    with command():
        emit(find_evidence_hashes(db or storage.default_database(), case_id, digests), "cases.match-sha256")


@cases.command("verify-archive", cls=CompactCommand, help="Verify an exported case archive.",
                  epilog="Example: vigil cases verify-archive case.tar.gz")
def verify_case_archive(path: Annotated[Path, typer.Argument(help="Input file or directory path.")]):
    with command():
        result = verify_archive(path)
        emit({**asdict(result), "status": "valid-partial" if result.missing else "valid"}, "cases.verify-archive")


@cases.command("import-archive", cls=CompactCommand, help="Import a verified case archive.",
                  epilog="Example: vigil cases import-archive case.tar.gz --operator Analyst")
def import_case_archive(path: Annotated[Path, typer.Argument(help="Input file or directory path.")], operator: str = typer.Option(..., help="Operator name."), db: DatabaseOption = None):
    with command():
        emit(import_archive(db or storage.default_database(), path, operator), "cases.import-archive")


@cases.command("export", cls=CompactCommand, help="Export a case and its available evidence.",
                  epilog="Example: vigil cases export CASE_ID /destination --operator Analyst")
def export(case_id: Annotated[str, typer.Argument(help="Case identifier.")], destination: Annotated[Path, typer.Argument(help="Export destination directory.")], operator: str = typer.Option(..., help="Operator name."),
           db: DatabaseOption = None, name: str = typer.Option("affaire", help="Archive name before the fixed .tar.gz extension.")):
    with command():
        result = export_case(db or storage.default_database(), case_id, operator, destination, name)
        emit({"directory": str(result.path), "archive": str(result.archive),
              "coverage": "partial" if result.missing else "complete",
              "missing_evidence": result.missing}, "cases.export")


@evidence.command("add", cls=CompactCommand, help="Register a file and preserve its evidence copy.",
                  epilog="Example: vigil evidence add CASE_ID /path/to/file --operator Analyst")
def add(case_id: Annotated[str, typer.Argument(help="Case identifier.")], path: Annotated[Path, typer.Argument(help="Input file or directory path.")], operator: str = typer.Option(..., help="Operator name."),
        db: DatabaseOption = None):
    with command():
        options = {}
        if OUTPUT_MODE.get() != "json" and sys.stdout.isatty() and sys.stderr.isatty():
            from .progress import TransferProgress, embedded_progress, interactive
            from .terminal_panels import activity_dashboard
            from .cli_output import size
            if interactive(sys.stderr) and not embedded_progress() and os.environ.get("VIGIL_SCAN_VERBOSE") != "1":
                options["progress_factory"] = lambda total: TransferProgress(
                    "Copying evidence and hashing", total, size, stream=sys.stderr,
                    dashboard=activity_dashboard("VIGIL / EVIDENCE COPY"))
        emit(storage.register_file(db or storage.default_database(), case_id, path, operator, **options), "evidence.add")


@evidence.command("migrate", cls=CompactCommand, help="Migrate and verify legacy local evidence copies.",
                  epilog="Example: vigil evidence migrate CASE_ID --operator Analyst")
def migrate_evidence(case_id: Annotated[str, typer.Argument(help="Case identifier.")], operator: str = typer.Option(..., help="Operator name."), db: DatabaseOption = None):
    """Migrate and verify legacy local evidence copies."""
    with command():
        emit(storage.migrate_evidence_copies(db or storage.default_database(), case_id, operator), "evidence.migrate")


@evidence.command("list", cls=CompactCommand, help="List evidence registered in a case.",
                  epilog="Example: vigil evidence list CASE_ID")
def list_evidence(case_id: Annotated[str, typer.Argument(help="Case identifier.")], db: DatabaseOption = None):
    with command():
        emit(storage.case_evidence_rows(db or storage.default_database(), case_id), "evidence.list")


@evidence.command("verify", cls=CompactCommand, help="Verify evidence integrity against its registered hash.",
                  epilog="Example: vigil evidence verify EVIDENCE_ID --operator Analyst --copy")
def verify(evidence_id: Annotated[str, typer.Argument(help="Evidence identifier.")], operator: str = typer.Option(..., help="Operator name."), db: DatabaseOption = None,
           use_copy: bool = typer.Option(False, "--copy", help="Verify the local evidence copy")):
    with command():
        result = storage.verify_file(db or storage.default_database(), evidence_id, operator, use_copy=use_copy)
        emit(result, "evidence.verify")
        if not result["matches"]:
            raise typer.Exit(2)


@evidence.command("inspect-raw", cls=CompactCommand, help="Inspect a RAW image without mounting it.",
                  epilog="Example: vigil evidence inspect-raw image.raw")
def inspect_raw_command(
    path: Annotated[Path, typer.Argument(help="RAW image path.")],
    sector_size: int = typer.Option(512, help="Logical sector size in bytes."),
    case_id: Annotated[Optional[str], typer.Option("--case-id", help="Case to record the inspection in.")] = None,
    operator: Annotated[Optional[str], typer.Option("--operator", help="Operator recording the inspection.")] = None,
    db: DatabaseOption = None,
):
    with command():
        if case_id is None and operator is None:
            result = inspect_raw(path, sector_size)
        else:
            if case_id is None or operator is None:
                raise ValueError("--case-id and --operator must be provided together")
            result = inspect_case_raw(db or storage.default_database(), case_id, operator, path, sector_size)
        emit(result, "evidence.inspect-raw")


@system.command("doctor", cls=CompactCommand, help="Check system dependencies and configuration.",
                epilog="Example: vigil system doctor")
def system_doctor():
    doctor_command()


@system.command("backup-db", cls=CompactCommand, help="Create and verify a local SQLite backup.",
                epilog="Example: vigil system backup-db /backups/vigil.sqlite")
def backup_database(destination: Path, db: DatabaseOption = None):
    from .database_backup import copy_database

    with command():
        emit(copy_database(db or storage.default_database(), destination), "system.backup-db")


@system.command("restore-db", cls=CompactCommand, help="Verify and restore a backup to a new SQLite file.",
                epilog="Example: vigil system restore-db /backups/vigil.sqlite /recovery/cases.sqlite")
def restore_database(source: Path, destination: Path):
    from .database_backup import copy_database

    with command():
        emit(copy_database(source, destination, restore=True), "system.restore-db")


@system.command("status", cls=CompactCommand, help="Check the current Vigil mount identities and protections.",
                epilog="Example: vigil --json system status")
def system_status():
    device_status()


@reports.command("show", cls=CompactCommand, help="Show the global report language preference.",
                 epilog="Example: vigil --json reports show")
def show_report_language():
    emit({"report_language": get_report_language()}, "reports.language")


@reports.command("set-language", cls=CompactCommand, help="Set the global report language.",
                 epilog="Example: vigil reports set-language fr")
def configure_report_language(language: Annotated[ReportLanguage, typer.Argument(help="fr, en or auto")]):
    with command():
        emit({"report_language": set_report_language(language)}, "reports.language")


@analysis.command("list", cls=CompactCommand, help="List built-in analysis modules.",
                  epilog="Example: vigil analysis list")
def list_analyses():
    list_modules("analysis")


@analysis.command("run", cls=CompactCommand, help="Run a built-in module on verified RO mounts for a case.",
                  epilog="Example: vigil analysis run CASE_ID vigil.census --operator Analyst")
def run_analysis(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                 module_id: Annotated[str, typer.Argument(help="Built-in analysis module ID.")],
                 operator: str = typer.Option(..., help="Operator name."),
                 profile: str = typer.Option("standard", help="Antivirus profile: standard or deep."),
                 db: DatabaseOption = None,
                 report_language: Optional[DocumentLanguage] = typer.Option(None, help="Override the report language.")):
    from . import adapters, dev_mode

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        argv = adapters.analysis_command(
            db or storage.default_database(), case_id, operator, module_id, profile=profile,
            report_language=report_language, interface_language=os.environ.get("VIGIL_LANG") or "en",
        )
        raise typer.Exit(device_manager.run_job(argv, analysis=True))


@analysis.command("entropy", cls=CompactCommand, help="Measure Shannon entropy over a saved inventory.",
                  epilog="Example: vigil analysis entropy CASE_ID SOURCE_ID SNAPSHOT_ID --operator Analyst")
def analyze_entropy(
    case_id: Annotated[str, typer.Argument(help="Case identifier.")],
    source_id: Annotated[str, typer.Argument(help="Source identifier.")],
    snapshot_id: Annotated[str, typer.Argument(help="Saved inventory identifier.")],
    operator: Annotated[str, typer.Option(help="Operator name.")],
    partition: Annotated[Optional[str], typer.Option(help="Limit to a partition identifier.")] = None,
    directory: Annotated[Optional[str], typer.Option(help="Relative directory scope.")] = None,
    path_base64: Annotated[Optional[list[str]], typer.Option(help="Select a Base64 relative path; repeat for more.")] = None,
    sample_bytes: Annotated[int, typer.Option(help="Prefix bytes per file, or 0 for a full read.")] = workflows.CHUNK,
    db: DatabaseOption = None,
):
    from . import dev_mode
    from .progress import LiveActivity

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        interactive = sys.stderr.isatty() and OUTPUT_MODE.get() != "json"
        with LiveActivity("Entropy", quiet_success=True) if interactive else nullcontext() as activity:
            run = workflows.run_entropy(
                db or storage.default_database(), case_id, source_id, snapshot_id, operator,
                sample_bytes=sample_bytes, partition=partition,
                prefix=os.fsencode(directory) if directory is not None else None,
                paths=tuple(base64.b64decode(path, validate=True) for path in path_base64 or []),
                progress=(lambda done, total: activity.update(f"{done}/{total} files", done))
                if activity is not None else None,
            )
        emit(run, "analysis.workflow")
        if run["status"] in ("blocked", "cancelled", "partial"):
            raise typer.Exit({"blocked": 1, "cancelled": 130, "partial": 3}[run["status"]])


@analysis.command("entropy-evidence", cls=CompactCommand, help="Verify and measure saved evidence copies.",
                  epilog="Example: vigil analysis entropy-evidence CASE_ID EVIDENCE_ID --operator Analyst")
def analyze_evidence_entropy(
    case_id: Annotated[str, typer.Argument(help="Case identifier.")],
    evidence_ids: Annotated[list[str], typer.Argument(help="One or more evidence identifiers.")],
    operator: Annotated[str, typer.Option(help="Operator name.")],
    sample_bytes: Annotated[int, typer.Option(help="Prefix bytes per copy, or 0 for a full measurement.")] = workflows.CHUNK,
    db: DatabaseOption = None,
):
    from . import dev_mode
    from .progress import LiveActivity

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        interactive = sys.stderr.isatty() and OUTPUT_MODE.get() != "json"
        with LiveActivity("Entropy", quiet_success=True) if interactive else nullcontext() as activity:
            run = workflows.run_evidence_entropy(
                db or storage.default_database(), case_id, evidence_ids, operator,
                sample_bytes=sample_bytes,
                progress=(lambda done, total: activity.update(f"{done}/{total} files", done))
                if activity is not None else None,
            )
        emit(run, "analysis.workflow")
        if run["status"] in ("cancelled", "partial"):
            raise typer.Exit(130 if run["status"] == "cancelled" else 3)


@analysis.command("presets", cls=CompactCommand, help="List current case presets.",
                  epilog="Example: vigil analysis presets CASE_ID")
def list_workflow_presets(case_id: str, all_revisions: Annotated[bool, typer.Option(
    help="Include earlier saved revisions.",
)] = False, db: DatabaseOption = None):
    with command():
        emit(workflow_presets.list_presets(db or storage.default_database(), case_id,
                                           all_revisions=all_revisions), "analysis.presets")


@analysis.command("import-preset", cls=CompactCommand, help="Save a portable JSON preset as a case revision.",
                  epilog="Example: vigil analysis import-preset CASE_ID preset.json --operator Analyst")
def import_workflow_preset(case_id: str, path: Path, operator: Annotated[str, typer.Option()],
                           preset_id: Optional[str] = None, revision: Optional[int] = None,
                           db: DatabaseOption = None):
    with command():
        text = json.dumps(workflow_presets.read_portable(path), ensure_ascii=False)
        emit(workflow_presets.save_preset(
            db or storage.default_database(), case_id, operator, text, identifier=preset_id, revision=revision,
        ), "analysis.preset")


@analysis.command("export-preset", cls=CompactCommand, help="Write one portable preset revision as JSON.",
                  epilog="Example: vigil analysis export-preset CASE_ID PRESET_ID 1")
def export_workflow_preset(case_id: str, preset_id: str, revision: int, db: DatabaseOption = None):
    with command():
        document = workflow_presets.get_preset(db or storage.default_database(), case_id, preset_id, revision)
        typer.echo(json.dumps(document, ensure_ascii=False, indent=2))


@analysis.command("run-preset", cls=CompactCommand, help="Run an ordered preset over a saved inventory.",
                  epilog="Example: vigil analysis run-preset CASE_ID PRESET_ID 1 SOURCE_ID SNAPSHOT_ID --operator Analyst")
def run_workflow_preset(case_id: str, preset_id: str, revision: int, source_id: str, snapshot_id: str,
                        operator: Annotated[str, typer.Option()], db: DatabaseOption = None,
                        global_preset: Annotated[bool, typer.Option(help="Use a global configuration revision.")] = False,
                        consolidated: Annotated[bool, typer.Option(help="Save the consolidated workflow PDF in the case.")] = False):
    from . import dev_mode
    from .progress import LiveActivity

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        state = db or storage.default_database()
        if global_preset:
            frozen = workflow_presets.attach_global_preset(state, case_id, operator, preset_id, revision)
            preset_id = frozen["id"]
        interactive = sys.stderr.isatty() and OUTPUT_MODE.get() != "json"
        with LiveActivity("Workflow", quiet_success=True) if interactive else nullcontext() as activity:
            result = workflow_presets.run_preset(
                db or storage.default_database(), case_id, preset_id, revision, source_id, snapshot_id, operator,
                progress=(lambda done, total: activity.update(f"{done}/{total} steps", done))
                if activity is not None else None,
            )
        if consolidated:
            from .workflow_report import create_plan_pdf
            directory = storage.case_storage_directory(state, case_id) / "rapports"
            if directory.resolve() != directory.absolute():
                raise ValueError("unsafe report directory")
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            result["report"] = str(create_plan_pdf(state, case_id, result["id"], directory,
                                                   interface=os.environ.get("VIGIL_LANG")))
        emit(result, "analysis.plan")
        if result["status"] in ("partial", "blocked", "cancelled"):
            raise typer.Exit({"partial": 3, "blocked": 1, "cancelled": 130}[result["status"]])


@analysis.command("runs", cls=CompactCommand, help="List persisted workflow runs in a case.",
                  epilog="Example: vigil analysis runs CASE_ID")
def workflow_runs(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                  current: Annotated[bool, typer.Option(help="Select current comparable results.")] = False,
                  db: DatabaseOption = None):
    from .workflow_selection import case_selection

    with command():
        state = db or storage.default_database()
        if current:
            with storage.database(state) as connection:
                rows = case_selection(connection, case_id)
        else:
            rows = workflows.list_runs(state, case_id)
        emit(rows, "analysis.runs")


@analysis.command("module-results", cls=CompactCommand, help="Read a page of persisted module results.",
                  epilog="Example: vigil --json analysis module-results CASE_ID RUN_ID --limit 20")
def module_results(case_id: str, run_id: str, after: int = 0, limit: int = 100, db: DatabaseOption = None):
    from .module_store import list_results

    with command():
        emit(list_results(db or storage.default_database(), case_id, run_id, after=after, limit=limit),
             "analysis.module-results")


@analysis.command("reconcile-artifacts", cls=CompactCommand, help="Inspect interrupted artifact publications; optionally repair verified references.",
                  epilog="Example: vigil analysis reconcile-artifacts CASE_ID RUN_ID --operator Analyst --repair")
def reconcile_artifacts(case_id: str, run_id: str, operator: str = typer.Option(""),
                        repair: bool = typer.Option(False, help="Restore only committed, verified artifacts."),
                        db: DatabaseOption = None):
    from .module_artifacts import inspect_artifacts

    with command():
        result = inspect_artifacts(db or storage.default_database(), case_id, run_id,
                                   operator=operator, repair=repair)
        emit(result, "analysis.artifacts")
        if not result["clean"]:
            raise typer.Exit(3)


@analysis.command("qualify-result", cls=CompactCommand, help="Record a qualification for one saved module result.",
                  epilog="Example: vigil analysis qualify-result CASE_ID RUN_ID 1 Reviewed --operator Analyst")
def qualify_module_result(case_id: str, run_id: str, position: int, assessment: str,
                          operator: Annotated[str, typer.Option()], db: DatabaseOption = None):
    from .module_store import qualify_result

    with command():
        qualify_result(db or storage.default_database(), case_id, run_id, position, operator, assessment)
        emit({"run_id": run_id, "position": position, "status": "qualified"}, "analysis.qualified")


@analysis.command("show-run", cls=CompactCommand, help="Read a persisted workflow and its findings.",
                  epilog="Example: vigil analysis show-run CASE_ID RUN_ID")
def workflow_result(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                    run_id: Annotated[str, typer.Argument(help="Workflow run identifier.")], db: DatabaseOption = None):
    with command():
        emit(workflows.show_run(db or storage.default_database(), case_id, run_id), "analysis.workflow")


@analysis.command("qualify-run", cls=CompactCommand, help="Record an operator assessment of a workflow.",
                  epilog="Example: vigil analysis qualify-run CASE_ID RUN_ID 'Reviewed' --operator Analyst")
def qualify_workflow(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                     run_id: Annotated[str, typer.Argument(help="Workflow run identifier.")],
                     assessment: Annotated[str, typer.Argument(help="Assessment to add to the audit.")],
                     operator: Annotated[str, typer.Option(help="Operator name.")],
                     evidence_id: Annotated[Optional[str], typer.Option(help="Existing case evidence identifier.")] = None,
                     db: DatabaseOption = None):
    with command():
        workflows.qualify_run(db or storage.default_database(), case_id, run_id, operator, assessment,
                              evidence_id=evidence_id)
        emit({"id": run_id, "status": "qualified"}, "analysis.qualified")


@analysis.command("recover-run", cls=CompactCommand, help="Finalize a workflow abandoned by its worker.",
                  epilog="Example: vigil analysis recover-run CASE_ID RUN_ID --operator Analyst")
def recover_workflow(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                     run_id: Annotated[str, typer.Argument(help="Workflow run identifier.")],
                     operator: Annotated[str, typer.Option(help="Operator name.")],
                     db: DatabaseOption = None):
    with command():
        workflows.recover_run(db or storage.default_database(), case_id, run_id, operator)
        emit({"id": run_id, "status": "failed"}, "analysis.recovered")


@analysis.command("report-run", cls=CompactCommand, help="Generate a PDF from saved workflow results.",
                  epilog="Example: vigil analysis report-run CASE_ID RUN_ID /reports")
def report_workflow(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                    run_id: Annotated[str, typer.Argument(help="Workflow run identifier.")],
                    destination: Annotated[Path, typer.Argument(help="Existing output directory.")],
                    db: DatabaseOption = None,
                    report_language: Optional[DocumentLanguage] = typer.Option(None, help="Override the report language.")):
    from .workflow_report import create_report

    with command():
        path = create_report(db or storage.default_database(), case_id, run_id, destination, language=report_language)
        emit({"id": run_id, "pdf": str(path)}, "analysis.report")


@antivirus.command("case-scan", cls=CompactCommand, help="Run the consolidated antivirus scan on mounted case sources.",
                   epilog="Example: vigil antivirus case-scan CASE_ID --operator Analyst --profile deep")
def antivirus_case_scan(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                        operator: str = typer.Option(..., help="Operator name."),
                        profile: str = typer.Option("standard", help="Antivirus profile: standard or deep."),
                        db: DatabaseOption = None,
                        report_language: Optional[DocumentLanguage] = typer.Option(None, help="Override the report language.")):
    run_analysis(case_id, "vigil.clamav", operator, profile, db, report_language)


@acquisition.command("inspect", cls=CompactCommand, help="Inspect a RAW image without mounting it.",
                     epilog="Example: vigil acquisition inspect image.raw")
def acquisition_inspect(path: Annotated[Path, typer.Argument(help="RAW image path.")],
                        sector_size: int = typer.Option(512, help="Logical sector size in bytes.")):
    inspect_raw_command(path, sector_size)


def _acquire(operation, **options):
    from . import dev_mode
    from .quick_actions import acquisition_command

    with command():
        if dev_mode.active():
            raise ValueError(dev_mode.BLOCKED)
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise ValueError("An interactive terminal is required for acquisition confirmations.")
        argv = acquisition_command(operation, language="en", **options)
        # The guarded acquisition process owns the exclusive device lease.
        raise typer.Exit(subprocess.run(argv, check=False).returncode)


@acquisition.command("image", cls=CompactCommand, help="Acquire a RAW image with the interactive source and destination checks.",
                     epilog="Example: vigil acquisition image --directory /path/to/output")
def acquisition_image(directory: Optional[Path] = typer.Option(None, help="Local output directory."),
                      external: bool = typer.Option(False, help="Use a removable storage destination.")):
    _acquire("image", local_directory=directory, external=external)


@acquisition.command("clone", cls=CompactCommand, help="Clone to a disk using the interactive overwrite confirmation.",
                     epilog="Example: vigil acquisition clone")
def acquisition_clone():
    _acquire("clone")


@reports.command("antivirus", cls=CompactCommand, help="List the local antivirus PDF catalogue.",
                 epilog="Example: vigil reports antivirus")
def antivirus_catalogue(db: DatabaseOption = None):
    from .antivirus_reports import antivirus_reports

    with command():
        rows = [asdict(report) | {"path": str(report.path),
                                  "started": report.started.isoformat() if report.started else None}
                for report in antivirus_reports(db or storage.default_database())]
        emit(rows, "reports.antivirus")


@reports.command("list", cls=CompactCommand, help="List PDF reports for a case.",
                 epilog="Example: vigil reports list CASE_ID")
def list_case_reports(case_id: Annotated[str, typer.Argument(help="Case identifier.")], db: DatabaseOption = None):
    from .reporting import case_pdf_reports, pdf_analysis_kind

    with command():
        state = db or storage.default_database()
        with storage.database(state) as connection:
            case = storage.require_active_case(connection, case_id)
        emit([{"path": str(path), "kind": pdf_analysis_kind(path)}
              for path in case_pdf_reports(state, case_id, case["legacy_path"])], "reports.list")


@reports.command("case-pdf", cls=CompactCommand, help="Generate an offline case or evidence PDF.",
                 epilog="Example: vigil reports case-pdf CASE_ID /reports --evidence-id EVIDENCE_ID")
def report_case_pdf(case_id: str, destination: Path, evidence_id: Optional[str] = None,
                    report_language: Optional[DocumentLanguage] = None, db: DatabaseOption = None):
    from .workflow_report import create_case_pdf

    with command():
        result = create_case_pdf(db or storage.default_database(), case_id, destination,
                                 evidence_id=evidence_id, language=report_language)
        emit({"pdf": str(result)}, "reports.case-pdf")


@reports.command("export-audit", cls=CompactCommand, help="Export a case audit snapshot with a SHA-256 manifest.",
                 epilog="Example: vigil reports export-audit CASE_ID")
def export_audit(case_id: Annotated[str, typer.Argument(help="Case identifier.")],
                 destination: Optional[Path] = typer.Option(None, help="Existing writable directory."),
                 db: DatabaseOption = None):
    from .reporting import case_report

    with command():
        emit({"directory": str(case_report(db or storage.default_database(), case_id, destination))}, "reports.export-audit")


@reports.command("delete-antivirus", cls=CompactCommand, help="Remove a selected PDF from the antivirus catalogue.",
                 epilog="Example: vigil reports delete-antivirus /path/to/report.pdf --confirm")
def delete_report(path: Annotated[Path, typer.Argument(help="Exact path from reports antivirus.")],
                  confirm: bool = typer.Option(False, "--confirm", help="Explicitly confirm PDF deletion."),
                  db: DatabaseOption = None):
    from .antivirus_reports import antivirus_reports, delete_antivirus_report

    with command():
        if not confirm:
            raise ValueError("Confirm deletion with --confirm.")
        state = db or storage.default_database()
        selected = next((row for row in antivirus_reports(state) if row.path == path.absolute()), None)
        if selected is None:
            raise ValueError("PDF is not in the antivirus catalogue.")
        delete_antivirus_report(state, selected)
        emit({"removed": str(selected.path)}, "reports.delete-antivirus")


@app.command("shell", cls=CompactCommand, help="Open the interactive DFIR shell.",
             epilog="Example: vigil shell --operator \"Case Analyst\"")
def launch_shell(db: DatabaseOption = None,
                 operator: Optional[str] = typer.Option(None, help="Initial operator name."),
                 case_id: Optional[str] = typer.Option(None, "--case", help="Initial active case ID.")):
    if os.getuid() == 0 or os.geteuid() == 0:
        typer.echo("Run Vigil Shell as an unprivileged operator.", err=True)
        raise typer.Exit(1)
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get("TERM") in {None, "", "dumb"}:
        typer.echo("Vigil Shell requires an interactive terminal.", err=True)
        raise typer.Exit(1)
    from .interactive_shell import Shell

    with command():
        Shell(get_command(app), db or storage.default_database(), operator=operator, case_id=case_id).run()



def main():
    app(prog_name="vigil")


def tui_main():
    app(args=["tui", *sys.argv[1:]], prog_name="vigil")


if __name__ == "__main__":
    main()
