"""Vigil 2.0 commands, usable without Qt or a desktop session."""
import json
import io
import os
import sqlite3
import shutil
import subprocess
import sys
from contextlib import contextmanager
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

from . import clamav, device_manager, storage
from .quick_actions import scan_command
from .case_export import export_case
from .case_import import import_archive, verify_archive
from .core import BUILTIN_MODULES, discover, doctor
from .images import inspect_raw
from .terminal import show_logo
from .cli_output import render_result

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
            no_color=bool(os.environ.get("NO_COLOR")) or ctx.color is False,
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
            ("Interfaces", ("gui", "tui"), "cyan"),
            ("Investigation", ("devices", "cases", "evidence", "antivirus"), "bright_cyan"),
            ("System", ("doctor", "modules", "tree"), "blue"),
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
        render_result(kind, result)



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
            if physical.is_relative_to("/investigation"):
                from .inspection import investigation_mounts

                if not any(physical.is_relative_to(root) for root in investigation_mounts()):
                    raise ValueError("Montage d’investigation RO requis / A read-only investigation mount is required")
                status = device_manager.run_job(argv, analysis=True)
            else:
                status = subprocess.run(argv, check=False).returncode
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
        manifest.model_dump() for manifest in manifests.values()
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


@cases.command("import", cls=CompactCommand, help="Import a legacy project directory.",
                  epilog="Example: vigil cases import /path/to/project --operator Analyst")
def import_case(path: Annotated[Path, typer.Argument(help="Input file or directory path.")], operator: str = typer.Option(..., help="Operator name."), db: DatabaseOption = None):
    with command():
        path = path.resolve(strict=True)
        name, raw = storage.read_legacy_project(path)
        with storage.database(db or storage.default_database()) as connection:
            case_id = storage.create_case(connection, name, operator, str(path), raw)
        emit({"id": case_id, "legacy_path": str(path)}, "cases.import")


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
        emit(storage.register_file(db or storage.default_database(), case_id, path, operator), "evidence.add")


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
def inspect_raw_command(path: Annotated[Path, typer.Argument(help="Input file or directory path.")], sector_size: int = typer.Option(512, help="Logical sector size in bytes.")):
    with command():
        emit(inspect_raw(path, sector_size), "evidence.inspect-raw")


def main():
    app(prog_name="vigil")


def tui_main():
    app(args=["tui", *sys.argv[1:]], prog_name="vigil")


if __name__ == "__main__":
    main()
