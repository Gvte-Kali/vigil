# Unified terminal UI / Interface terminal unifiée

## Objectif / Goal

Un cadre principal actualisé, des encadrés informatifs neutres en dessous et les commandes hors cadre.
One active frame, neutral information panels below, and commands outside the frames.
Device policy, custody logs, exit codes and raw output remain independent of presentation.

## Roadmap

- [x] Shared frame composition for Python activity dashboards and USB triage.
- [x] Shared shell terminal ownership across pipelines; triage uses the common session.
- [x] Persistent Rich Live service and versioned JSON event schema (standalone service).
- [x] Connect uninterrupted triage detection and mount stages to persistent service with synchronous acknowledgements.
- [x] Connect automated antivirus workflow to a private socket renderer: triage, ClamAV, enrichment, finalization and PDF output.
- [ ] Validate real Konsole workflow, prompt boundaries and full-integrity mode; migrate other modules.
- [ ] Migrate investigation and storage mount/unmount and all selectors.
- [ ] Migrate ClamAV, enrichment, signature maintenance and offline import.
- [x] Shared Rich panels for acquisition and clone (operator validated).
- [x] Automated antivirus workflow validated by operator.
- [x] Startup USB protection and shutdown/recovery terminal reports use shared frames (operator accepted for now).
- [x] Interactive CLI evidence copy progress and common standalone unmount result panels.
- [x] Storage selection, confirmation and result use shared frames in standalone terminal.
- [x] ClamAV signature transition uses shared frame on direct interactive terminal.
- [x] Core USB and mounted-resource selectors, storage partition phases, unmount phase context and SHA-256 unknown-total display.
- [ ] Validate physical mount/unmount, GUI/TUI evidence-copy progress, and remaining legacy image mount scripts.
- [ ] Logged antivirus updates, census/MIME.
- [ ] Persistent workflow context across modules; preserve observed counters and outcomes.
- [ ] Verify GUI/TUI/CLI, narrow terminals, resize, NO_COLOR, FR/EN, interrupted and failed operations.
- [ ] Physical device validation.

## Constraints

Keep USB triage independent. Never infer successful RO protection from presentation.
Never invent progress percentages or suppress security warnings.
Use literal Text for external values; preserve raw logs and machine-readable outputs.
Interactive prompts and sudo must not be swallowed by a renderer.
No repeated full-screen clears. Fallback to readable sequential output when safe repaint is unavailable.
