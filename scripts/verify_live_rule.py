from __future__ import annotations

import argparse
import ctypes
import tempfile
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from two_second.activity_log import ActivityLogStore
from two_second.config import ConfigStore
from two_second.models import Decision, InterventionRequest, Rule
from two_second.ui import InterventionOverlay, TwoSecondApp


class AutoOverlayGate:
    def __init__(self, root) -> None:
        self.root = root
        self.overlay_seen = False

    def present(self, request: InterventionRequest) -> Decision:
        overlay = InterventionOverlay(self.root, request)
        self.overlay_seen = True
        overlay.after(700, lambda: overlay._choose(Decision.DISMISS))
        return overlay.wait_for_result()


def find_visible_window(title_exact: str) -> tuple[int, int] | None:
    user32 = ctypes.windll.user32
    enum_windows = user32.EnumWindows
    enum_windows_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    get_window_text_length = user32.GetWindowTextLengthW
    get_window_text = user32.GetWindowTextW
    is_window_visible = user32.IsWindowVisible
    get_window_thread_process_id = user32.GetWindowThreadProcessId

    result: tuple[int, int] | None = None

    def callback(hwnd, _lparam):
        nonlocal result
        if not is_window_visible(hwnd):
            return True
        length = get_window_text_length(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        get_window_text(hwnd, buffer, length + 1)
        if buffer.value != title_exact:
            return True
        pid = ctypes.c_ulong()
        get_window_thread_process_id(hwnd, ctypes.byref(pid))
        result = (int(hwnd), int(pid.value))
        return False

    enum_windows(enum_windows_proc(callback), 0)
    return result


def bring_to_foreground(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    sw_restore = 9
    user32.ShowWindow(hwnd, sw_restore)
    user32.SetForegroundWindow(hwnd)


def main() -> int:
    parser = argparse.ArgumentParser(description="Live foreground-rule verification for two_second")
    parser.add_argument("--window-title", required=True, help="Exact visible window title to activate")
    parser.add_argument("--process-name", required=True, help="Executable name to match, e.g. Feishu.exe")
    parser.add_argument("--process-path", default="", help="Full executable path for exact match")
    parser.add_argument("--timeout", type=float, default=8.0, help="Seconds to wait for the overlay/log")
    args = parser.parse_args()

    window = find_visible_window(args.window_title)
    if window is None:
        raise SystemExit(f"Window not found: {args.window_title}")
    hwnd, _pid = window

    with tempfile.TemporaryDirectory() as temp_dir:
        config_store = ConfigStore(Path(temp_dir) / "config.json")
        log_store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
        app = TwoSecondApp(config_store=config_store, log_store=log_store)
        gate = AutoOverlayGate(app.root)
        app._engine._gate = gate
        app.rules = [
            Rule.create(
                name=args.process_name,
                process_name=args.process_name,
                process_path=args.process_path,
                delay_seconds=0,
                cooldown_seconds=0,
                kill_on_dismiss=False,
            )
        ]
        config_store.save(app.rules)
        app._refresh_rule_table()
        app.root.update()
        app.root.deiconify()
        app.root.lift()
        app.root.focus_force()
        app.start_monitoring()

        try:
            time.sleep(0.8)
            bring_to_foreground(hwnd)
            deadline = time.time() + args.timeout
            while time.time() < deadline:
                app.root.update()
                entries = log_store.read_recent(limit=10)
                if gate.overlay_seen and any(
                    entry.process_name.lower() == args.process_name.lower() for entry in entries
                ):
                    last = entries[-1]
                    print("Live verification passed.")
                    print(f"Overlay seen: {gate.overlay_seen}")
                    print(f"Process: {last.process_name}")
                    print(f"Path: {last.process_path}")
                    print(f"Decision: {last.decision}")
                    print(f"Timestamp: {last.timestamp}")
                    return 0
                time.sleep(0.05)
            raise RuntimeError("Overlay or log entry did not appear before timeout.")
        finally:
            app.stop_monitoring()
            app.root.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
