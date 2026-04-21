# two_second

`two_second` is a Windows desktop MVP inspired by one sec. It watches for newly launched apps and immediately inserts a short friction layer before the user continues.

## What Is Implemented

- Windows desktop control panel built with Tkinter
- Rule-based monitoring for selected executables
- Existing background apps are also caught when they become the foreground window
- Full-screen intervention overlay with countdown
- "Continue anyway" vs "Not now" decision flow
- Optional process termination when the user backs off
- JSON config persistence and JSONL activity log
- Headless smoke test that proves real process-launch detection

## Project Outputs

- Product research: [docs/competitive-analysis.md](docs/competitive-analysis.md)
- MVP plan: [docs/windows-mvp-plan.md](docs/windows-mvp-plan.md)
- App source: [src/two_second](src/two_second)
- Smoke test: [scripts/run_smoke_test.py](scripts/run_smoke_test.py)

## Quick Start

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
two-second --data-dir .\.two_second_data
```

## Suggested First Manual Demo

1. Launch the app.
2. Add a rule for `notepad.exe`.
3. Keep the default 8-second countdown and enable `Close app when dismissed`.
4. Start Notepad.
5. The overlay should appear immediately and force a choice.

## Automated Verification

Run the headless smoke test:

```powershell
python scripts\run_smoke_test.py
```

It starts the real process monitor, launches a disposable Python child process, confirms the monitor catches the launch, and verifies the engine logs and terminates the target process.

For a live foreground-window verification against an installed desktop app:

```powershell
python scripts\verify_live_rule.py --window-title "飞书" --process-name Feishu.exe --process-path D:\Feishu\app\Feishu.exe
```

That script launches `two_second`, activates the target window, waits for the real overlay to appear, auto-dismisses it, and verifies the resulting log entry.

## Notes

- This is an MVP, not a bypass-proof blocker.
- The current version focuses on the one sec-style friction moment, not enterprise-grade lockout or kernel-level enforcement.
- For local repo demos, `--data-dir .\.two_second_data` keeps config and logs in the workspace instead of `%APPDATA%`.
