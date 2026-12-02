---
layout: reference
title: "Interactive DFIR Shell"
permalink: /en/features/interactive-shell/
translation_key: interactive-dfir-shell
parent: "Features"
nav_order: 8
---
# Interactive DFIR Shell

Run `vigil shell` as an ordinary operator. On an interactive terminal,
`vigil` opens the same shell. Direct commands and `vigil --help` still work.
In a pipeline or a noninteractive terminal, bare `vigil` displays help.

## Work in a case

```text
operator "Case Analyst"
cases list
use CASE_ID
evidence list
antivirus
profile deep
antivirus case-scan
```

`use` accepts an exact case ID, name or reference. Use `use -` to deselect.
The shell supplies the current case and operator when a command can use
them. Explicit arguments take precedence. With an explicit `--db` on a
command, supply its case ID too. The Core checks the case again when the
operation starts. The context and antivirus profile are session-only.

## Command map

| Category | Examples |
|---|---|
| Cases | `cases list`, `cases export`, `cases verify-archive` |
| Devices | `devices list`, `devices mount`, `devices status`, `devices verify` |
| Evidence | `evidence list`, `evidence add`, `evidence verify` |
| Analysis | `analysis list`, `analysis run vigil.census` with a selected case |
| Antivirus and YARA | `antivirus case-scan`, `antivirus status`, `antivirus yara list` |
| Acquisition | `acquisition inspect`, `acquisition image`, `acquisition clone` |
| Reports | `reports list`, `reports antivirus`, `reports export-audit` |
| Modules and system | `modules list`, `system doctor`, `system status` |

Enter a category name to navigate into it. Enter `tree` for the registry
and `help` for the current category. `back` and `home` change context.
A qualified command such as `antivirus status` works from any context.
For automation, run the direct command, such as `vigil --json devices status`.

## Supervision and keys

The fixed header shows the selected operator and case, the last live
verification of each Vigil mount zone, and current activity. Unknown,
stale and failed results are labelled. The shell reports hotplug
protection as unknown because it does not supervise the OS-wide hotplug
policy. Operations perform their own checks. Case analysis uses the
existing mounted sources and leaves them mounted.

Tab, Shift+Tab and arrow keys navigate suggestions. Page Up and Page Down
scroll the results. `status` refreshes the header. `history` displays
safe commands held in memory. Commands containing names, case IDs, paths
or options are excluded from persistent and in-session command recall.
`clear` resets the results pane. Ctrl+C cancels input or interrupts a
foreground operation when its terminal supports it. Ctrl+D on an empty
prompt or `exit` closes the shell.

Some existing workflows take over the terminal temporarily for dialogue,
progress or confirmation. Their operation label remains visible and the
shell refreshes supervision when control returns. Acquisition is still
interactive, with the original destination and overwrite confirmations.
