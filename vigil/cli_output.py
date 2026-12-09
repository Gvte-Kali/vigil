"""Human-oriented CLI presentation. Core payloads and JSON stay unchanged."""
import json
import shutil
import unicodedata
from collections import Counter
from rich import box
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text


def safe(value):
    """Treat all external strings as literal text, including terminal controls."""
    if value is None:
        return "Unknown"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False)
    return "".join(c if not unicodedata.category(c).startswith("C") else
                   ("\\n" if c == "\n" else f"\\u{ord(c):04x}") for c in str(value))


def size(value):
    if not isinstance(value, (int, float)):
        return safe(value)
    n = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(n) < 1024 or unit == "PiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024


def table(console, title, columns, rows, empty="No records."):
    rows = list(rows)
    if not rows:
        console.print(Panel(Text(empty), title=title, border_style="cyan"))
        return
    grid = Table(title=title, title_justify="left", title_style="bold cyan",
                 box=box.ROUNDED, border_style="cyan", header_style="bold cyan",
                 show_lines=False, expand=False, padding=(0, 1))
    for name in columns:
        grid.add_column(name, overflow="fold")
    for row in rows:
        grid.add_row(*(value if isinstance(value, Text) else Text(safe(value)) for value in row))
    console.print(grid)


def fields(console, title, data, keys=None):
    if not isinstance(data, dict):
        table(console, title, ("Value",), ((item,) for item in data) if isinstance(data, list) else [(data,)])
        return
    if keys is None:
        keys = tuple((k, k.replace("_", " ").capitalize()) for k in data)
    table(console, title, ("Field", "Value"),
          ((label, data[key]) for key, label in keys if key in data))


def status(value, yes="Verified", no="Failed"):
    if value is True:
        return Text(yes, style="bold green")
    if value is False:
        return Text(no, style="bold red")
    return Text("Unknown", style="yellow")


def mount_table(console, records):
    table(console, "Mounted resources", ("Device", "Mount point", "Mount", "Block", "Disk", "Check"),
          ((r.get("path"), r.get("mountpoint"), r.get("mount_mode"),
            r.get("block_mode"), r.get("disk_mode"), status(r.get("verified"))) for r in records),
          empty="No Vigil resources mounted.")
    for row in records:
        if row.get("error"):
            console.print(Text(safe(row.get("mountpoint")) + ": " + safe(row["error"]), style="red"))


def render_result(kind, data, console=None):
    console = console or Console(highlight=False, width=min(120, shutil.get_terminal_size((100, 24)).columns))
    if kind == "modules.list":
        rows = data["modules"]
        table(console, f"Module catalog — {len(rows)} registered",
              ("Module ID", "Category", "Version", "Dependencies"),
              ((r["id"], r["category"], r["version"], ", ".join(r["dependencies"])) for r in rows),
              empty="No matching modules.")
        console.print(Text(f"Manifest errors: {len(data['errors'])}", style="red" if data["errors"] else "dim"))
        if data["errors"]:
            fields(console, "Manifest errors", data["errors"])
        console.print("Registration does not establish runtime readiness.", style="dim")
    elif kind == "devices.list":
        def walk(items, depth=0):
            for r in items:
                mode = r.get("ro")
                yield ("  " * depth + str(r.get("name", "?")), r.get("type"), size(r.get("size")),
                       r.get("fstype"), "RO" if mode in (True, 1, "1") else "RW" if mode in (False, 0, "0") else "?",
                       ", ".join(str(p) for p in (r.get("mountpoints") or []) if p))
                yield from walk(r.get("children") or [], depth + 1)
        table(console, "Block devices", ("Device", "Type", "Size", "FS", "Block", "Mount points"), walk(data["devices"]))
        console.print("Inventory only; not a protection verification.", style="dim")
    elif kind in ("devices.status", "devices.verify", "devices.mount", "devices.unmount"):
        if "success" in data:
            console.print(status(data["success"], "Operation succeeded", "Operation failed"))
            fields(console, "Operation", data, (("operation", "Action"), ("zone", "Zone"), ("exit_code", "Exit code")))
        if "verified" in data:
            console.print(status(data["verified"] if data.get("mounts") or data["verified"] is False else None,
                                 "Protection checks passed", "Protection checks failed"))
        mount_table(console, data.get("mounts", []))
    elif kind == "devices.triage":
        fields(console, "Selected device — triage", data)
    elif kind.startswith("devices.integrity."):
        fields(console, "File-tree integrity", data)
    elif kind == "doctor":
        tools = data["tools"]
        scripts = data["scripts"]
        fields(console, "System diagnostic", {"session": data["session"], "desktop": data["desktop"],
               "tools_found": f"{sum(bool(v) for v in tools.values())}/{len(tools)}",
               "scripts_checked": scripts["checked"], "script_issues": len(scripts["issues"])})
        table(console, "Tool availability", ("Tool", "Status", "Location"),
              ((name, status(bool(path), "Found", "Missing"), path or "—") for name, path in tools.items()))
        if scripts["issues"]:
            fields(console, "Script issues", scripts["issues"])
        console.print("Tool presence alone does not establish operational readiness.", style="dim")
    elif kind == "reports.language":
        table(console, "Report settings", ("Setting", "Value"),
              (("Report language", data["report_language"]),))
    elif kind == "reports.antivirus":
        table(console, "Antivirus reports", ("Scan date", "Verdict", "Coverage status", "PDF"),
              ((row["started"], row["verdict"], row["status"], row["path"]) for row in data),
              empty="No antivirus reports.")
    elif kind == "reports.list":
        table(console, "Case reports", ("Type", "PDF"),
              ((row["kind"] or None, row["path"]) for row in data), empty="No case PDFs.")
    elif kind == "analysis.presets":
        table(console, "Workflow presets", ("Preset", "Revision", "Name"),
              ((r["id"], r["revision"], r["preset"]["name"]) for r in data))
    elif kind == "analysis.plan":
        fields(console, "Workflow plan", data, (("id", "Plan"), ("status", "Status")))
        table(console, "Steps", ("Step", "Run", "Status"),
              ((r["step"], r["run_id"], r["status"]) for r in data["steps"]))
    elif kind == "analysis.module-results":
        fields(console, "Module run", data["run"], (("id", "Run"), ("module_id", "Module"),
                                                    ("module_version", "Version"), ("state", "State")))
        table(console, "Results", ("Position", "Target", "Schema", "Kind", "Payload"),
              ((r["position"], r["target"], r["schema_id"], r["kind"], r["payload"])
               for r in data["results"]))
    elif kind == "analysis.runs":
        table(console, "Workflow runs", ("Run", "Engine", "Status", "Planned"),
              ((r["id"], r["engine"], r["status"], r["planned"]) for r in data))
        for row in data:
            if newer := row.get("newer_attempt"):
                fields(console, f'Newer attempt for {row["id"]}', newer,
                       (("id", "Run"), ("status", "Status"), ("ended_at", "Ended"), ("diagnostic", "Diagnostic")))
    elif kind == "analysis.workflow":
        fields(console, "Workflow run", data, (("id", "Run"), ("engine", "Engine"),
               ("status", "Status"), ("planned", "Planned"), ("diagnostic", "Diagnostic")))
        table(console, "Findings", ("Path", "Status", "Bytes read", "Bits/byte"),
              ((r["path"], r["state"], r["bytes_read"], r["value"]) for r in data["findings"]))
        if data["qualifications"]:
            table(console, "Qualifications", ("Operator", "Assessment", "Evidence"),
                  ((r["operator"], r["assessment"], r["evidence_id"]) for r in data["qualifications"]))
    elif kind == "cases.timeline":
        table(console, "Case timeline", ("Time", "Operator", "Action", "Details"),
              ((r["timestamp"], r["operator"], r["action"], r["details"]) for r in data))
    elif kind == "cases.match-sha256":
        fields(console, "Indicator scope", data, (("scope", "Scope"),))
        table(console, "SHA-256 matches", ("Evidence ID", "Path", "SHA-256"),
              ((r["id"], r["path"], r["sha256"]) for r in data["matches"]))
    elif kind == "cases.snapshots":
        table(console, "Saved inventories", ("Snapshot", "Source", "Status", "Created"),
              ((r["snapshot_id"], r["source_id"], r["status"], r["created_at"]) for r in data))
    elif kind == "cases.index-files":
        table(console, "Indexed files", ("Partition", "Path", "Size", "MIME"),
              ((r["partition_id"], r["path"], size(r["size"]), r["mime_type"]) for r in data))
    elif kind == "cases.list":
        table(console, f"Cases — {len(data)}", ("Name", "Case ID", "Created"),
              ((r.get("name"), r.get("id"), r.get("created_at")) for r in data), empty="No cases.")
    elif kind == "evidence.list":
        table(console, f"Evidence — {len(data)}", ("Evidence ID", "Source", "Size", "Local copy"),
              ((r.get("id"), r.get("path"), size(r.get("size")), r.get("relative_path") or "Not recorded") for r in data),
              empty="No registered evidence.")
        console.print("Full fingerprints: use --json for this inventory.", style="dim")
    elif kind == "evidence.verify":
        console.print(status(data.get("matches"), "Integrity matches", "Integrity mismatch"))
        fields(console, "SHA-256 verification", data, (("id", "Evidence ID"), ("expected_sha256", "Expected SHA-256"), ("sha256", "Actual SHA-256")))
    elif kind == "evidence.inspect-raw":
        fields(console, "RAW image inspection", dict(data, size=size(data.get("size"))),
               (("partition_table", "Partition table"), ("sector_size", "Sector size (bytes)"), ("size", "Image size"), ("sha256", "SHA-256")))
        table(console, "Partitions", ("Number", "Type", "Offset (bytes)", "Size"),
              ((r["number"], r["type"], r["offset"], size(r["size"])) for r in data["partitions"]),
              empty="No partitions identified by this reader.")
    elif kind == "yara.list":
        grouped = Counter()
        for row in data:
            grouped[(row.get("profile"), row.get("repository"))] += len(row.get("ids", []))
        table(console, f"Bundled YARA catalog — {len(data)} source files", ("Profile", "Repository", "Rule declarations"),
              ((profile, repo, count) for (profile, repo), count in sorted(grouped.items(), key=lambda p: str(p[0]))))
        console.print("Bundled declarations, not the active compiled rule count. Use --json for rule IDs and provenance.", style="dim")
    elif kind == "antivirus.status":
        freshness = data.get("freshness")
        console.print(Text("Signature freshness: " + safe(freshness), style="green" if freshness == "current" else "yellow"))
        fields(console, "ClamAV signature database", data)
    elif kind == "yara.import":
        fields(console, "Imported YARA rules", data, (("profile", "Profile"), ("custom_path", "Rule file")))
        profiles = data.get("profiles")
        if isinstance(profiles, dict):
            for profile, details in profiles.items():
                fields(console, "Profile " + safe(profile), details)
    elif kind == "evidence.migrate":
        fields(console, "Evidence migration", data, (("migrated", "Migrated"), ("legacy_paths_retained", "Legacy paths retained")))
        missing = data.get("missing", [])
        table(console, "Missing evidence", ("Record",), ((item,) for item in missing), empty="No missing evidence reported.")
    elif kind == "cases.export":
        fields(console, "Case export", data, (("directory", "Directory"), ("archive", "Archive"), ("coverage", "Coverage")))
        table(console, "Missing evidence", ("Record",), ((item,) for item in data.get("missing_evidence", [])), empty="No missing evidence reported.")
    elif kind == "error":
        console.print(Text("Error: " + safe(data.get("error")), style="bold red"))
    else:
        titles = {"cases.create": "Case created or reused", "cases.import": "Case imported",
                  "cases.export": "Case export", "cases.import-archive": "Archive import",
                  "cases.verify-archive": "Archive verification", "evidence.add": "Evidence registration",
                  "evidence.migrate": "Evidence migration", "yara.import": "YARA import",
                  "yara.purge": "Legacy YARA cleanup"}
        fields(console, titles.get(kind, "Result"), data)
