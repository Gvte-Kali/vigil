"""Interactive presentation of the Vigil Typer registry."""
import asyncio
import io
import os
import re
import shlex
import sqlite3
import subprocess
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from prompt_toolkit.application import Application, run_in_terminal
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import Completer, Completion, ThreadedCompleter
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import ANSI, fragment_list_to_text, split_lines, to_formatted_text
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import BufferControl, ConditionalContainer, Float, FloatContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.lexers import Lexer
from prompt_toolkit.styles import Style
from prompt_toolkit.filters import Condition, has_completions
from rich.console import Console
from typer.core import TyperArgument, TyperGroup

try:
    from typer import _click as click
except ImportError:
    import click

from . import device_manager, storage
from .cli_output import safe
from .terminal import logo_text

BUILTINS = {
    "help": "Show help for this context or command",
    "tree": "Show the command hierarchy",
    "back": "Go to the parent category",
    "home": "Go to the root category",
    "status": "Refresh case and device supervision",
    "history": "Show safe commands remembered this session",
    "clear": "Clear the results pane",
    "exit": "Close the shell",
    "operator": "Set or show the session operator",
    "use": "Select a case by ID, reference or exact name; use - to deselect",
    "profile": "Set or show the Standard/Deep antivirus profile",
}
INTERFACES = {"shell", "gui", "tui"}
TERMINAL_JOBS = {
    ("analysis", "run"), ("antivirus", "case-scan"),
    ("antivirus", "scan"), ("antivirus", "update"),
    ("devices", "triage"), ("devices", "mount"), ("devices", "unmount"),
    ("devices", "integrity", "record"), ("devices", "integrity", "verify"),
    ("acquisition", "image"), ("acquisition", "clone"),
    ("cases", "export"), ("cases", "import-archive"),
    ("evidence", "add"), ("evidence", "migrate"), ("evidence", "verify"),
}
REFRESH_SECONDS = 5
STALE_SECONDS = 12


def commands(group, *, root=False):
    if not isinstance(group, TyperGroup):
        return {}
    return {name: command for name, command in group.commands.items()
            if not command.hidden and not (root and name in INTERFACES)}


def lookup(root, words):
    path = []
    node = root
    for word in words:
        child = commands(node, root=not path).get(word)
        if child is None:
            break
        path.append(word)
        node = child
    return tuple(path), node, words[len(path):]


def argument_layout(command, words):
    """Locate positional arguments and option values using the registered parameters."""
    arguments = [p for p in command.params if isinstance(p, TyperArgument)]
    options = {name: p for p in command.params if not isinstance(p, TyperArgument)
               for name in (*p.opts, *p.secondary_opts)}
    positional, pending = [], None
    literal = False
    for index, word in enumerate(words):
        if pending is not None:
            pending = None
        elif literal:
            positional.append(index)
        elif word == "--":
            literal = True
        elif word.startswith("-") and word != "-":
            option, equals, _ = word.partition("=")
            param = options.get(option)
            if param is not None and not param.is_flag and not equals:
                pending = param
        else:
            positional.append(index)
    return arguments, options, positional, pending


def root_flags(tokens):
    args = list(tokens)
    flags = []
    while args:
        word = args[0]
        if word == "--json" or word.startswith("--format="):
            flags.append(args.pop(0))
        elif word == "--format":
            flags.append(args.pop(0))
            if args:
                flags.append(args.pop(0))
        else:
            break
    return flags, args


def case_arguments(command, tail, selected):
    arguments, _, indices, pending = argument_layout(command, tail)
    if not selected or not arguments or arguments[0].name != "case_id" or pending:
        return tail
    if len(indices) >= len(arguments):
        return tail
    if indices:
        index = indices[0]
        # An explicit-looking case ID with a missing operand must get Typer's
        # missing-argument error, never run against the active case.
        if re.fullmatch(r"[a-fA-F0-9]{32}", tail[index]):
            return tail
        return [*tail[:index], selected, *tail[index:]]
    return [*tail, selected]


class ShellHistory(InMemoryHistory):
    """Keep only fixed, non-sensitive vocabulary, in RAM for this session."""

    def __init__(self, root):
        super().__init__()
        self.root = root

    def append_string(self, string):
        try:
            tokens = shlex.split(string)
        except ValueError:
            return
        path, node, rest = lookup(self.root, tokens)
        if tokens and (tokens[0] in {"help", "tree", "back", "home", "status"}
                       and len(tokens) == 1 or path and not rest
                       and (isinstance(node, TyperGroup) or path in {
                           ("devices", "status"), ("modules", "list"), ("analysis", "list"),
                       })):
            super().append_string(string)


class ContextCompleter(Completer):
    def __init__(self, shell):
        self.shell = shell

    def values(self, name, param, prefix=""):
        shell = self.shell
        from .report_settings import DocumentLanguage, ReportLanguage
        descriptor = getattr(param, "type_descriptor", None)
        annotation = getattr(descriptor, "annotation", None)
        if annotation in (DocumentLanguage, ReportLanguage):
            return [(value.value, "Report language") for value in annotation]
        if name == "profile":
            return [("standard", "Standard checks"), ("deep", "Additional checks")]
        if name == "integrity":
            return [("fast", "Deferred fingerprint"), ("full", "Full file-tree fingerprint")]
        if name == "zone":
            return [("investigation", "Expected RO"), ("storage", "Expected RW")]
        if name == "case_id":
            return [(row["id"], safe(row["name"])) for row in shell.cases]
        if name == "operator":
            return [(shell.operator, "Active operator")] if shell.operator else []
        if name == "device":
            return [(value, "Block device (verify before use)") for value in shell.devices]
        if name == "module_id":
            return [(key, "Built-in analysis") for key in shell.modules]
        if name == "target":
            return [(row["mountpoint"], safe(row["zone"])) for row in shell.mounts or ()]
        if (annotation is Path
                or getattr(getattr(param, "type", None), "name", "") in {"path", "file", "directory"}):
            expanded = Path(prefix or ".")
            if not prefix or prefix.endswith("/"):
                parent, start = expanded, ""
                typed_parent = prefix
            else:
                parent, start = expanded.parent, expanded.name
                typed_parent = prefix[:len(prefix) - len(start)]
            try:
                from itertools import islice
                return [(typed_parent + entry.name + ("/" if entry.is_dir() else ""), "Path")
                        for entry in islice((entry for entry in parent.iterdir()
                                             if entry.name.startswith(start)), 80)]
            except OSError:
                return []
        return []

    def get_completions(self, document, complete_event):
        line = document.text_before_cursor
        if not line and not complete_event.completion_requested:
            return
        try:
            words = shlex.split(line)
        except ValueError:
            # Complete a partially quoted argument without executing it.
            try:
                words = shlex.split(line + ("'" if line.count("'") % 2 else '"'))
            except ValueError:
                return
        if line and not line[-1].isspace() and words:
            prefix = words.pop()
            match = re.search(r"""(?:^|\s)((?:[^\s'"]|\\.|'(?:[^']*)'?|"(?:[^"]*)"?)+)$""", line)
            replace = len(match[1]) if match else len(prefix)
        else:
            prefix, replace = "", 0
        shell = self.shell
        _, words = root_flags(words)
        if words and words[0] in {"use", "operator", "profile"}:
            key = "case_id" if words[0] == "use" else words[0]
            options = self.values(key, None, prefix)
        elif words and words[0] == "help":
            _, node, _ = shell.resolve(words[1:])
            options = [(name, cmd.get_short_help_str(limit=70)) for name, cmd in commands(node).items()]
        else:
            path, node, rest = shell.resolve(words)
            if isinstance(node, TyperGroup):
                options = [(name, cmd.get_short_help_str(limit=70))
                           for name, cmd in commands(node, root=not path).items()]
                if not words:
                    options += list(BUILTINS.items())
                    options += [(name, cmd.get_short_help_str(limit=70))
                                for name, cmd in commands(shell.root, root=True).items()
                                if name not in commands(node)]
            else:
                params, switches, positions, pending = argument_layout(node, rest)
                used = {value.partition("=")[0] for value in rest}
                if pending is not None:
                    options = self.values(pending.name, pending, prefix)
                elif "=" in prefix and prefix.split("=", 1)[0] in switches:
                    option, partial = prefix.split("=", 1)
                    param = switches[option]
                    options = [(f"{option}={value}", description)
                               for value, description in self.values(param.name, param, partial)]
                elif prefix.startswith("-"):
                    options = [(name, param.help or "") for name, param in switches.items() if name not in used]
                    options += [("--help", "Show command help")]
                else:
                    index = len(positions)
                    if params and index == 0 and params[0].name == "case_id" and shell.case_id and len(params) > 1:
                        options = self.values("case_id", params[0], prefix)
                        options += self.values(params[1].name, params[1], prefix)
                    else:
                        options = self.values(params[index].name, params[index], prefix) if index < len(params) else []
                    if not prefix:
                        options += [(name, param.help or "") for name, param in switches.items() if name not in used]
        seen = set()
        for value, description in options:
            if value and value not in seen and value.casefold().startswith(prefix.casefold()):
                seen.add(value)
                yield Completion(shlex.quote(value), start_position=-replace,
                                 display=safe(value), display_meta=safe(description))


class ResultLexer(Lexer):
    def __init__(self, shell):
        self.shell = shell

    def lex_document(self, document):
        return lambda index: self.shell.result_lines[index] if index < len(self.shell.result_lines) else []


class Capture(io.StringIO):
    def isatty(self):
        return True


class Shell:
    def __init__(self, root, state, *, operator=None, case_id=None):
        self.root, self.state = root, Path(state)
        self.context = ()
        self.operator = self.checked_operator(operator) if operator is not None else None
        self.case_id = case_id
        self.profile = "standard"
        self.operation = ""
        self.no_color = "NO_COLOR" in os.environ
        self.mounts = None
        self.mount_error = None
        self.sample_time = None
        self.cases = []
        self.case_error = False
        self.devices = ()
        self.result_lines = []
        self.refresh_lock = asyncio.Lock()
        from .core import BUILTIN_MODULES, discover

        self.modules = sorted(key for key, module in discover(BUILTIN_MODULES)[0].items() if module.category == "analysis")
        self.history = ShellHistory(root)
        self.result = Buffer(read_only=True)
        self.entry = Buffer(
            history=self.history, multiline=False, auto_suggest=AutoSuggestFromHistory(),
            completer=ThreadedCompleter(ContextCompleter(self)), complete_while_typing=True,
            accept_handler=self.submit,
        )
        self.entry_control = BufferControl(buffer=self.entry)
        self.app = self.layout()

    @staticmethod
    def checked_operator(value):
        value = value.strip()
        if not 1 <= len(value) <= 120 or not value.isprintable():
            raise ValueError("An operator name must contain 1–120 printable characters.")
        return value

    def resolve(self, tokens):
        if not tokens:
            return lookup(self.root, self.context)
        if tokens[0] in commands(self.root, root=True):
            return lookup(self.root, tokens)
        return lookup(self.root, [*self.context, *tokens])

    def title(self):
        if self.case_error and self.case_id:
            return "case unknown"
        case = next((row for row in self.cases if row["id"] == self.case_id), None)
        if case is None:
            return "no case" if not self.case_id else "case unconfirmed"
        return safe(case["name"]) + (" / " + safe(case["reference"]) if case.get("reference") else " / " + case["id"][:8])

    def snapshot(self):
        try:
            mounts = device_manager.status()
            error = None
        except (OSError, ValueError) as exc:
            mounts, error = None, safe(exc)
        sampled = time.monotonic()
        try:
            cases = storage.case_manager_rows(self.state)
        except (OSError, ValueError, sqlite3.Error):
            cases = None
        try:
            names = []
            pending = list(device_manager.inventory(timeout=2))
            while pending:
                node = pending.pop()
                path = node.get("path") or node.get("name")
                if isinstance(path, str) and path.startswith("/dev/"):
                    names.append(path)
                pending.extend(node.get("children") or ())
        except (OSError, ValueError, subprocess.SubprocessError):
            names = []
        return mounts, error, cases, sorted(set(names)), sampled

    async def refresh(self):
        async with self.refresh_lock:
            mounts, error, cases, devices, sampled = await asyncio.to_thread(self.snapshot)
            self.mounts, self.mount_error, self.sample_time = mounts, error, sampled
            self.cases, self.case_error = cases or [], cases is None
            self.devices = devices
        self.app.invalidate()

    async def poll(self):
        while True:
            await self.refresh()
            await asyncio.sleep(REFRESH_SECONDS)

    def zone(self, path):
        if self.mounts is None or self.sample_time is None:
            return "?", "unknown"
        if time.monotonic() - self.sample_time > STALE_SECONDS:
            return "?", "stale"
        rows = [row for row in self.mounts if row["zone"] == path]
        if not rows:
            return "0", "not applicable"
        if any(row.get("verified") is not True for row in rows):
            return str(len(rows)), "failed"
        return str(len(rows)), "verified"

    def header(self):
        width = self.app.output.get_size().columns
        inv, storage_zone = self.zone("/investigation"), self.zone("/stockage")
        values = {inv[1], storage_zone[1]}
        state = ("failed" if "failed" in values else "unknown" if values & {"unknown", "stale"}
                 else "warning" if "verified" in values else "not applicable")
        styles = {"failed": "class:failed", "verified": "class:verified",
                  "unknown": "class:warning", "stale": "class:warning", "warning": "class:warning"}
        symbol = {"failed": "!", "verified": "+", "unknown": "?", "stale": "?", "warning": "?", "not applicable": "-"}
        context = "/".join(self.context) or "root"
        operation = self.operation or "idle"
        lines = [
            [("class:brand", " VIGIL "), ("class:header", f" {safe(self.operator) if self.operator else 'no operator'} | {self.title()}")],
            [("class:header", f" Investigation {inv[0]} RO "), (styles.get(inv[1], "class:header"), f"[{symbol[inv[1]]}] {inv[1]}"),
             ("class:header", f" | Storage {storage_zone[0]} RW "), (styles.get(storage_zone[1], "class:header"), f"[{symbol[storage_zone[1]]}] {storage_zone[1]}")],
            [("class:header", " Protection "), (styles.get(state, "class:header"), f"[{symbol[state]}] {state}"),
             ("class:header", f" | Hotplug ? unknown | {context} | {operation}")],
        ]
        if width < 78:
            lines = [
                lines[0],
                [("class:header", f" Investigation {inv[0]} RO "), (styles.get(inv[1], "class:header"), f"[{symbol[inv[1]]}] {inv[1]}")],
                [("class:header", f" Storage {storage_zone[0]} RW "), (styles.get(storage_zone[1], "class:header"), f"[{symbol[storage_zone[1]]}] {storage_zone[1]}")],
                [("class:header", f" Protection {state} | Hotplug unknown")],
                [("class:header", f" {context} | {operation}")],
            ]
        if self.mount_error:
            lines.append([("class:warning", " Mount check failed; run status for details.")])
        from prompt_toolkit.utils import get_cwidth

        def fit(line):
            remaining = max(1, width - 1)
            result = []
            for style, value in line:
                if get_cwidth(value) > remaining:
                    while value and get_cwidth(value + "…") > remaining:
                        value = value[:-1]
                    result.append((style, value + "…"))
                    break
                result.append((style, value))
                remaining -= get_cwidth(value)
                if remaining <= 0:
                    break
            return result
        return [part for index, line in enumerate(lines) for part in
                ([("", "\n")] if index else []) + fit(line)]

    def prompt(self):
        context = "/".join(self.context) or "root"
        case = self.title().split(" / ", 1)[0]
        width = self.app.output.get_size().columns
        label = f"{context} · {case}" if self.case_id else context
        return [("class:prompt", f"vigil [{label[:max(5, width // 2)]}] > ")]

    def shortcuts(self):
        if self.app.output.get_size().columns < 72:
            return " Tab Complete | PgUp/PgDn | ^C Cancel | ^D Exit"
        return " Tab/Shift+Tab Complete | PgUp/PgDn Results | Ctrl+C Cancel | Ctrl+D Exit"

    def layout(self):
        control = Window(self.entry_control, height=1, wrap_lines=False,
                         get_line_prefix=lambda *_: self.prompt())
        results = Window(BufferControl(buffer=self.result, lexer=ResultLexer(self)),
                         wrap_lines=True, always_hide_cursor=True)
        shortcuts = Window(FormattedTextControl(self.shortcuts),
                           height=1, style="class:footer")
        header = Window(FormattedTextControl(self.header), wrap_lines=False, style="class:header")
        bindings = KeyBindings()

        @bindings.add("c-c")
        def cancel(event):
            self.entry.reset()
            if not self.operation:
                self.append("^C\n")
            else:
                self.append("Input cleared. The current operation is still running.\n")

        @bindings.add("c-d", filter=Condition(lambda: not self.entry.text and not self.operation))
        def close(event):
            event.app.exit()

        @bindings.add("c-l")
        def clear(event):
            if not self.operation:
                self.clear()

        @bindings.add("pageup")
        @bindings.add("pagedown")
        def scroll(event):
            distance = max(1, event.app.output.get_size().rows - 8)
            row = self.result.document.cursor_position_row
            row = max(0, min(self.result.document.line_count - 1,
                             row + (distance if event.key_sequence[-1].key.value == "pagedown" else -distance)))
            self.result.cursor_position = self.result.document.translate_row_col_to_index(row, 0)
            event.app.invalidate()

        @bindings.add("tab")
        def complete(event):
            if self.entry.complete_state:
                self.entry.complete_next()
            else:
                self.entry.start_completion(select_first=True)

        @bindings.add("down", filter=has_completions)
        def next_suggestion(event):
            self.entry.complete_next()

        @bindings.add("up", filter=has_completions)
        def previous_suggestion(event):
            self.entry.complete_previous()

        @bindings.add("s-tab")
        def complete_previous(event):
            if self.entry.complete_state:
                self.entry.complete_previous()
            else:
                self.entry.start_completion(select_last=True)

        completion_height = max(1, min(5, os.get_terminal_size().lines // 4)) if os.isatty(1) else 5
        reserve = ConditionalContainer(Window(height=completion_height), filter=has_completions)
        result_layout = HSplit([header, results, control, reserve, shortcuts])
        container = FloatContainer(result_layout, [
            Float(xcursor=True, ycursor=True, transparent=True,
                  content=CompletionsMenu(max_height=completion_height, scroll_offset=1))
        ])
        palette = {
            "header": "bg:#202a33 #e1e9ee", "brand": "bold bg:#55c5d2 #101419",
            "footer": "bg:#202a33 #b8c5ce", "prompt": "bold #55c5d2",
            "verified": "bold bg:#202a33 #a9deb0", "warning": "bold bg:#202a33 #ffcf82",
            "failed": "bold bg:#202a33 #ff9aa1", "completion-menu.completion.current": "bg:#55c5d2 #101419",
        }
        from prompt_toolkit.output import ColorDepth
        return Application(layout=Layout(container, focused_element=self.entry_control),
                           key_bindings=bindings, full_screen=True, mouse_support=False, refresh_interval=1,
                           style=Style.from_dict({} if self.no_color else palette),
                           color_depth=ColorDepth.DEPTH_1_BIT if self.no_color else None)

    def append(self, text):
        # Preserve only SGR sequences from Rich; keep cursor/OSC controls inert.
        normalized = []
        for chunk in re.split(r"(\x1b\[[0-9;]*m)", text):
            if chunk.startswith("\x1b[") and re.fullmatch(r"\x1b\[[0-9;]*m", chunk):
                if not self.no_color:
                    normalized.append(chunk)
            else:
                normalized.append("".join(c if c in "\n\t" or c.isprintable() else " " for c in chunk))
        lines = list(split_lines(to_formatted_text(ANSI("".join(normalized)))))
        if lines and not fragment_list_to_text(lines[-1]):
            lines.pop()
        self.result_lines = (self.result_lines + lines)[-2500:]
        plain = "\n".join(fragment_list_to_text(line) for line in self.result_lines)
        self.result.set_document(Document(plain, len(plain)), bypass_readonly=True)
        self.app.invalidate()

    def clear(self):
        self.result_lines = []
        self.result.set_document(Document(""), bypass_readonly=True)

    def submit(self, buffer):
        raw = buffer.text.strip()
        if raw and not self.operation:
            self.operation = "dispatch"
            self.app.create_background_task(self.dispatch(raw))
        return False

    def defaults(self, path, node, tail):
        arguments, options, positions, _ = argument_layout(node, tail)
        names = {param.name for param in options.values()}
        values = {}
        if "db" in names:
            values["db"] = str(self.state)
        if self.operator and "operator" in names:
            values["operator"] = self.operator
        module = next((tail[index] for parameter, index in zip(arguments, positions)
                       if parameter.name == "module_id"), None)
        if "profile" in names and (path == ("antivirus", "case-scan") or module == "vigil.clamav"):
            values["profile"] = self.profile
        for parent in reversed(path):
            values = {parent: values}
        return values

    def call(self, path, node, tail, flags, *, capture):
        from .cli import RESULT_CONSOLE

        args = [*(flags or ["--format", "table"]), *path, *tail]
        kwargs = dict(args=args, prog_name="vigil", standalone_mode=False,
                      default_map=self.defaults(path, node, tail),
                      terminal_width=max(16, min(self.app.output.get_size().columns - 2, 120)))
        stream = Capture()

        def run():
            try:
                return self.root.main(**kwargs) or 0
            except click.ClickException as error:
                print(safe(error.format_message()))
                return error.exit_code
            except (click.Abort, KeyboardInterrupt):
                print("Interrupted.")
                return 130

        if capture:
            console = Console(file=stream, force_terminal=not self.no_color, no_color=self.no_color,
                              width=kwargs["terminal_width"], highlight=False, legacy_windows=False)
            token = RESULT_CONSOLE.set(console)
            try:
                with redirect_stdout(stream), redirect_stderr(stream):
                    code = run()
            finally:
                RESULT_CONSOLE.reset(token)
            return code, stream.getvalue()
        code = run()
        try:
            input(f"Exit status: {code}. Press Enter to return to Vigil Shell. ")
        except (EOFError, KeyboardInterrupt):
            pass
        return code, ""

    async def dispatch(self, raw):
        try:
            tokens = shlex.split(raw)
            if not tokens:
                return
            if tokens[0] in BUILTINS:
                await self.builtin(tokens[0], tokens[1:])
                return
            flags, args = root_flags(tokens)
            path, node, tail = self.resolve(args)
            if not path or (isinstance(node, TyperGroup) and tail and tail not in (["--help"], ["-h"])):
                self.append("Unknown Vigil command. Type help or tree.\n")
                return
            if isinstance(node, TyperGroup) and not tail:
                self.context = path
                self.append("Context: " + "/".join(path) + "\n")
                return
            self.operation = " ".join(path)
            self.append("> " + self.operation + "\n")
            selected = None if any(arg.partition("=")[0] == "--db" for arg in tail) else self.case_id
            prepared = case_arguments(node, tail, selected)
            terminal_job = path in TERMINAL_JOBS and not any(option in prepared for option in ("--help", "-h"))
            if terminal_job:
                self.mounts, self.sample_time = None, None
                def terminal():
                    print("Vigil | " + self.operation + " | Live mount checks apply")
                    return self.call(path, node, prepared, flags, capture=False)
                code, output = await run_in_terminal(terminal)
            else:
                code, output = await asyncio.to_thread(self.call, path, node, prepared, flags, capture=True)
            if output:
                self.append(output)
            if code or terminal_job:
                self.append(f"Exit status: {code}\n")
        except (OSError, ValueError, sqlite3.Error) as error:
            self.append(safe(error) + "\n")
        finally:
            self.operation = ""
            await self.refresh()
            self.app.invalidate()

    async def builtin(self, name, args):
        accepts = {"help", "operator", "use", "profile"}
        if args and name not in accepts:
            raise ValueError(f"{name} takes no arguments.")
        if name == "exit":
            self.app.exit()
        elif name == "home":
            self.context = ()
        elif name == "back":
            self.context = self.context[:-1]
        elif name == "clear":
            self.clear()
        elif name == "history":
            self.append("\n".join(self.history.get_strings()[-40:]) or "No safe history recorded.")
        elif name == "operator":
            if args:
                self.operator = self.checked_operator(" ".join(args))
            self.append("Operator: " + (safe(self.operator) if self.operator else "not selected"))
        elif name == "profile":
            if args:
                if args not in (["standard"], ["deep"]):
                    raise ValueError("Choose standard or deep.")
                self.profile = args[0]
            self.append("Antivirus profile: " + self.profile)
        elif name == "use":
            if not args:
                self.append("Case: " + self.title())
                return
            if args == ["-"]:
                self.case_id = None
                return
            rows = await asyncio.to_thread(storage.case_manager_rows, self.state)
            value = " ".join(args)
            matches = [row for row in rows if value in {row["name"], row.get("reference"), row["id"]}]
            if len(matches) != 1:
                raise ValueError("Case is missing or ambiguous. Use cases list and select an exact ID.")
            self.cases, self.case_id = rows, matches[0]["id"]
            self.append("Case: " + self.title())
        elif name == "status":
            await self.refresh()
            if self.mount_error:
                self.append("Mount observation failed: " + self.mount_error)
            elif self.mounts is not None:
                from .cli_output import render_result
                buffer = io.StringIO()
                render_result("devices.status", {"mounts": self.mounts},
                              Console(file=buffer, width=max(16, self.app.output.get_size().columns - 2),
                                      force_terminal=not self.no_color, no_color=self.no_color))
                self.append(buffer.getvalue())
        elif name == "help":
            path, node, tail = self.resolve(args)
            if tail:
                raise ValueError("Unknown help topic. Type tree.")
            if not args and not self.context:
                self.append("\n".join(f"{key:10s} {description}" for key, description in BUILTINS.items()))
            self.append((await asyncio.to_thread(self.call, path, node, ["--help"], [], capture=True))[1])
        elif name == "tree":
            def branch(node, depth=0):
                for key, child in sorted(commands(node, root=depth == 0).items()):
                    yield "  " * depth + key
                    yield from branch(child, depth + 1)
            self.append("vigil\n" + "\n".join(branch(self.root)))

    def run(self):
        self.append(logo_text())
        self.append("Interactive DFIR Shell  |  help · tree · exit\n")
        if self.case_id:
            with storage.database(self.state) as connection:
                storage.require_active_case(connection, self.case_id)
        previous = os.environ.get("VIGIL_LANG")
        os.environ.setdefault("VIGIL_LANG", "en")
        try:
            self.app.run(pre_run=lambda: self.app.create_background_task(self.poll()))
        finally:
            if previous is None:
                os.environ.pop("VIGIL_LANG", None)
