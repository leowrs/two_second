# Windows MVP plan

## Goal

Build a Windows desktop app that detects when a configured executable starts and immediately shows a one sec-style intervention before the user continues.

## Scope

Included:

- Per-executable rules
- Launch detection for new processes
- Foreground-window detection for already running apps that are brought back on screen
- Full-screen topmost intervention overlay
- Countdown-based continue flow
- Dismiss flow that can terminate the launched app
- Config persistence
- Activity logging
- Automated smoke test for detection and intervention pipeline

Not included in this iteration:

- Anti-bypass hardening
- Browser blocking
- Cross-device sync
- Installer packaging
- Kernel or service-based enforcement

## Architecture

- `monitor.py`: polls Windows processes and emits newly launched processes
- `engine.py`: matches rules, enforces cooldowns, requests intervention, logs outcomes
- `ui.py`: Tk desktop control panel and full-screen overlay
- `config.py`: JSON config store
- `activity_log.py`: JSONL activity store
- `process_control.py`: optional terminate/kill flow for dismissed apps

## Acceptance criteria

- User can add a rule for an `.exe` from the desktop UI
- Starting the configured app triggers an intervention within one polling interval
- Continue is disabled until the countdown finishes
- Dismiss can close the launched app when enabled
- Decisions are written to a persistent log
- `python scripts/run_smoke_test.py` passes locally
