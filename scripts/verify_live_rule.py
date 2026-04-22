from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in os.sys.path:
    os.sys.path.insert(0, str(ROOT / "src"))

from two_second.models import SUPPORTED_INTENTION_CATEGORIES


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


def find_visible_window_by_pid(pid_match: int) -> tuple[int, int] | None:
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
        process_pid = ctypes.c_ulong()
        get_window_thread_process_id(hwnd, ctypes.byref(process_pid))
        if int(process_pid.value) != pid_match:
            return True
        length = get_window_text_length(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        get_window_text(hwnd, buffer, length + 1)
        if not buffer.value:
            return True
        result = (int(hwnd), int(process_pid.value))
        return False

    enum_windows(enum_windows_proc(callback), 0)
    return result


def bring_to_foreground(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    sw_restore = 9
    user32.ShowWindow(hwnd, sw_restore)
    user32.SetForegroundWindow(hwnd)


def app_activate(title: str) -> None:
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f'$ws = New-Object -ComObject WScript.Shell; [void]$ws.AppActivate("{title}")',
        ],
        check=True,
    )


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="two_second 实时前台规则验证")
    parser.add_argument("--window-title", required=True, help="需要激活的精确窗口标题")
    parser.add_argument("--process-name", required=True, help="要匹配的可执行文件名，例如 Feishu.exe")
    parser.add_argument("--process-path", default="", help="用于精确匹配的完整可执行文件路径")
    parser.add_argument("--timeout", type=float, default=12.0, help="等待弹窗和日志出现的秒数")
    parser.add_argument("--decision", choices=["dismiss", "continue"], default="dismiss")
    parser.add_argument(
        "--category",
        choices=list(SUPPORTED_INTENTION_CATEGORIES),
        default=SUPPORTED_INTENTION_CATEGORIES[0],
        help="自动选择的结构化意图类别。",
    )
    parser.add_argument("--intention", default="完成一次实时验证")
    parser.add_argument(
        "--stay-seconds",
        type=float,
        default=2.0,
        help="切走前，让目标应用停留在前台的秒数。",
    )
    args = parser.parse_args()

    target_window = find_visible_window(args.window_title)
    if target_window is None:
        raise SystemExit(f"未找到窗口：{args.window_title}")
    target_hwnd, _target_pid = target_window
    with tempfile.TemporaryDirectory() as temp_dir:
        data_dir = Path(temp_dir)
        config = {
            "rules": [
                {
                    "id": "live-verify-rule",
                    "name": args.process_name,
                    "process_name": args.process_name,
                    "process_path": args.process_path,
                    "prompt_title": "先停两秒",
                    "prompt_body": "你刚打开了 {app}。现在具体要做什么？",
                    "continue_label": "继续使用",
                    "dismiss_label": "先不用",
                    "delay_seconds": 0,
                    "cooldown_seconds": 0,
                    "kill_on_dismiss": False,
                    "enabled": True,
                }
            ]
        }
        (data_dir / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        env = os.environ.copy()
        env["TWO_SECOND_AUTO_DECISION"] = args.decision
        env["TWO_SECOND_AUTO_CATEGORY"] = args.category
        env["TWO_SECOND_AUTO_INTENTION"] = args.intention
        env["TWO_SECOND_AUTO_DECISION_DELAY_MS"] = "700"

        app_proc = subprocess.Popen(
            [
                str(ROOT / ".venv" / "Scripts" / "python.exe"),
                "-m",
                "two_second",
                "--data-dir",
                str(data_dir),
            ],
            cwd=str(ROOT),
            env=env,
        )
        try:
            time.sleep(3)
            bring_to_foreground(target_hwnd)
            app_activate(args.window_title)
            time.sleep(max(0.1, args.stay_seconds))
            handoff_proc = subprocess.Popen(["notepad.exe"])
            try:
                handoff_hwnd = None
                handoff_deadline = time.time() + 5
                while time.time() < handoff_deadline:
                    handoff_window = find_visible_window_by_pid(handoff_proc.pid)
                    if handoff_window is not None:
                        handoff_hwnd, _ = handoff_window
                        break
                    time.sleep(0.1)
                if handoff_hwnd is not None:
                    bring_to_foreground(handoff_hwnd)
            finally:
                time.sleep(0.5)
                handoff_proc.terminate()
                try:
                    handoff_proc.wait(timeout=2)
                except Exception:
                    handoff_proc.kill()
                    handoff_proc.wait(timeout=2)

            diagnostics_path = data_dir / "diagnostics.jsonl"
            log_path = data_dir / "interventions.jsonl"
            deadline = time.time() + args.timeout
            while time.time() < deadline:
                diagnostics = load_jsonl(diagnostics_path)
                entries = load_jsonl(log_path)
                overlay_seen = any(item.get("event") == "overlay_created" for item in diagnostics)
                matched_entries = [
                    item for item in entries if str(item.get("process_name", "")).lower() == args.process_name.lower()
                ]
                if overlay_seen and matched_entries:
                    last = matched_entries[-1]
                    if last.get("intention_category") != args.category:
                        raise RuntimeError(f"弹窗没有写入受支持的类别：{last}")
                    decision_label = "继续使用" if last.get("decision") == "continue" else "先不用"
                    print("实时验证通过。")
                    print(f"已看到弹窗：{overlay_seen}")
                    print(f"进程：{last.get('process_name')}")
                    print(f"路径：{last.get('process_path')}")
                    print(f"结果：{decision_label}")
                    print(f"类别：{last.get('intention_category', '')}")
                    print(f"意图：{last.get('intention', '')}")
                    print(f"前台停留：{last.get('duration_seconds', 0)}秒")
                    print(f"时间：{last.get('timestamp')}")
                    return 0
                time.sleep(0.2)

            print("诊断日志：")
            print(diagnostics_path.read_text(encoding="utf-8") if diagnostics_path.exists() else "<none>")
            print("拦截日志：")
            print(log_path.read_text(encoding="utf-8") if log_path.exists() else "<none>")
            raise RuntimeError("超时前没有看到弹窗或日志记录。")
        finally:
            app_proc.terminate()
            try:
                app_proc.wait(timeout=3)
            except Exception:
                app_proc.kill()
                app_proc.wait(timeout=3)


if __name__ == "__main__":
    raise SystemExit(main())
