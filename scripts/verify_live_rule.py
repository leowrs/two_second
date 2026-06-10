from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from numbers import Integral
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in os.sys.path:
    os.sys.path.insert(0, str(ROOT / "src"))

from two_second.config import ConfigStore, config_path_for
from two_second.models import SUPPORTED_INTENTION_CATEGORIES, Rule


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


def current_foreground_window() -> tuple[int, int, str] | None:
    user32 = ctypes.windll.user32
    hwnd = int(user32.GetForegroundWindow())
    if not hwnd:
        return None
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return hwnd, int(pid.value), buffer.value


def bring_to_foreground(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    sw_restore = 9
    user32.ShowWindow(hwnd, sw_restore)
    user32.SetForegroundWindow(hwnd)


def build_app_activate_command(title: str) -> str:
    escaped_title = title.replace("'", "''")
    return (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"[void]$ws.AppActivate('{escaped_title}')"
    )


def app_activate(title: str) -> None:
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            build_app_activate_command(title),
        ],
        check=True,
    )


def resolve_activated_window_pid(
    title: str,
    fallback_pid: int,
    *,
    foreground_reader=current_foreground_window,
    timeout: float = 0.5,
) -> int:
    safe_timeout = timeout if math.isfinite(timeout) and timeout >= 0 else 0.0
    deadline = time.time() + safe_timeout
    while True:
        foreground = foreground_reader()
        if foreground is not None:
            _hwnd, pid, foreground_title = foreground
            if foreground_title == title:
                return pid
        if time.time() >= deadline:
            return fallback_pid
        time.sleep(0.05)


def python_executable_for_live_verification(root: Path = ROOT) -> str:
    venv_python = root / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable


def pythonpath_env_for_live_verification(root: Path = ROOT, env: dict[str, str] | None = None) -> dict[str, str]:
    child_env = dict(env if env is not None else os.environ)
    src_path = str(root / "src")
    existing = child_env.get("PYTHONPATH", "")
    child_env["PYTHONPATH"] = src_path if not existing else f"{src_path}{os.pathsep}{existing}"
    return child_env


def ensure_process_still_running(process: subprocess.Popen, label: str) -> None:
    return_code = process.poll()
    if return_code is not None:
        raise RuntimeError(f"{label} 启动后提前退出，退出码：{return_code}")


def stop_child_process(process: subprocess.Popen, label: str, timeout: float = 3.0) -> None:
    safe_timeout = timeout if math.isfinite(timeout) and timeout >= 0 else 3.0
    try:
        process.terminate()
    except Exception as error:
        print(f"{label} 终止请求失败：{error}", file=sys.stderr)
    try:
        process.wait(timeout=safe_timeout)
        return
    except Exception as error:
        print(f"{label} 等待退出失败，尝试强制结束：{error}", file=sys.stderr)
    try:
        process.kill()
    except Exception as error:
        print(f"{label} 强制结束失败：{error}", file=sys.stderr)
    try:
        process.wait(timeout=safe_timeout)
    except Exception as error:
        print(f"{label} 强制结束后仍未退出：{error}", file=sys.stderr)


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        raw_lines = path.read_bytes().splitlines()
    except OSError:
        return []
    rows: list[dict] = []
    for raw_line in raw_lines:
        if not raw_line.strip():
            continue
        try:
            line = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            continue
        try:
            row = json.loads(line, parse_constant=_reject_nonstandard_json_constant)
        except (ValueError, json.JSONDecodeError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _reject_nonstandard_json_constant(value: str) -> None:
    raise ValueError(f"unsupported JSON constant: {value}")


def read_text_for_report(path: Path) -> str:
    if not path.exists():
        return "<none>"
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return f"<unreadable: {error}>"


def _matches_process_identity(item: dict, process_name: str, target_pid: int | None = None) -> bool:
    target_name = process_name.strip().lower()
    if str(item.get("process_name", "")).strip().lower() != target_name:
        return False
    if target_pid is None:
        return True
    try:
        return _strict_int(item.get("pid")) == target_pid
    except (TypeError, ValueError):
        return False


def _strict_int(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("boolean is not an integer value")
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, str):
        return int(value)
    raise ValueError("value is not an integer")


def _normalize_windows_path(value: str) -> str:
    normalized = str(value or "").strip().replace("/", "\\").lower()
    if normalized.startswith("\\\\?\\unc\\"):
        return "\\\\" + normalized[len("\\\\?\\unc\\") :]
    if normalized.startswith("\\\\?\\"):
        return normalized[len("\\\\?\\") :]
    return normalized


def _has_positive_duration_seconds(value: object) -> bool:
    if isinstance(value, bool):
        return False
    try:
        duration = float(value or 0)
    except (TypeError, ValueError):
        return False
    return math.isfinite(duration) and duration > 0


def _non_negative_finite_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("value must be a number") from error
    if not math.isfinite(parsed):
        raise argparse.ArgumentTypeError("value must be finite")
    if parsed < 0:
        raise argparse.ArgumentTypeError("value must be non-negative")
    return parsed


def has_overlay_for_process(
    diagnostics: list[dict],
    process_name: str,
    target_pid: int | None = None,
) -> bool:
    return any(
        item.get("event") == "overlay_created"
        and _matches_process_identity(item, process_name, target_pid)
        for item in diagnostics
    )


def matching_entries_for_process(
    entries: list[dict],
    process_name: str,
    target_pid: int | None = None,
) -> list[dict]:
    return [
        item
        for item in entries
        if _matches_process_identity(item, process_name, target_pid)
    ]


def write_live_verification_config(data_dir: Path, process_name: str, process_path: str) -> None:
    ConfigStore(config_path_for(data_dir)).save(
        [
            Rule.create(
                id="live-verify-rule",
                name=process_name,
                process_name=process_name,
                process_path=process_path,
                prompt_title="先停两秒",
                prompt_body="你刚打开了 {app}。现在具体要做什么？",
                continue_label="继续使用",
                dismiss_label="先不用",
                delay_seconds=0,
                cooldown_seconds=0,
                kill_on_dismiss=False,
                enabled=True,
            )
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="two_second 实时前台规则验证")
    parser.add_argument("--window-title", required=True, help="需要激活的精确窗口标题")
    parser.add_argument("--process-name", required=True, help="要匹配的可执行文件名，例如 Feishu.exe")
    parser.add_argument("--process-path", default="", help="用于精确匹配的完整可执行文件路径")
    parser.add_argument(
        "--timeout",
        type=_non_negative_finite_float,
        default=12.0,
        help="等待弹窗和日志出现的秒数",
    )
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
        type=_non_negative_finite_float,
        default=2.0,
        help="切走前，让目标应用停留在前台的秒数。",
    )
    args = parser.parse_args(argv)

    target_window = find_visible_window(args.window_title)
    if target_window is None:
        raise SystemExit(f"未找到窗口：{args.window_title}")
    target_hwnd, target_pid = target_window
    with tempfile.TemporaryDirectory() as temp_dir:
        data_dir = Path(temp_dir)
        write_live_verification_config(data_dir, args.process_name, args.process_path)

        env = pythonpath_env_for_live_verification()
        env["TWO_SECOND_AUTO_DECISION"] = args.decision
        env["TWO_SECOND_AUTO_CATEGORY"] = args.category
        env["TWO_SECOND_AUTO_INTENTION"] = args.intention
        env["TWO_SECOND_AUTO_DECISION_DELAY_MS"] = "700"
        env["TWO_SECOND_AUTO_SESSION_OUTCOME"] = "完成了"

        app_proc = subprocess.Popen(
            [
                python_executable_for_live_verification(),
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
            ensure_process_still_running(app_proc, "two_second")
            bring_to_foreground(target_hwnd)
            app_activate(args.window_title)
            target_pid = resolve_activated_window_pid(args.window_title, target_pid)
            time.sleep(max(0.1, args.stay_seconds))
            ensure_process_still_running(app_proc, "two_second")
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
                stop_child_process(handoff_proc, "handoff", timeout=2)

            diagnostics_path = data_dir / "diagnostics.jsonl"
            log_path = data_dir / "interventions.jsonl"
            deadline = time.time() + args.timeout
            while time.time() < deadline:
                ensure_process_still_running(app_proc, "two_second")
                diagnostics = load_jsonl(diagnostics_path)
                entries = load_jsonl(log_path)
                overlay_seen = has_overlay_for_process(
                    diagnostics,
                    args.process_name,
                    target_pid=target_pid,
                )
                matched_entries = matching_entries_for_process(
                    entries,
                    args.process_name,
                    target_pid=target_pid,
                )
                if overlay_seen and matched_entries:
                    last = matched_entries[-1]
                    if last.get("decision") != args.decision:
                        raise RuntimeError(f"日志结果与请求不一致：{last}")
                    if last.get("intention_category") != args.category:
                        raise RuntimeError(f"弹窗没有写入受支持的类别：{last}")
                    if last.get("intention") != args.intention:
                        raise RuntimeError(f"弹窗没有写入请求的意图：{last}")
                    if args.process_path and (
                        _normalize_windows_path(last.get("process_path", "")) != _normalize_windows_path(args.process_path)
                    ):
                        raise RuntimeError(f"日志路径与请求不一致：{last}")
                    if last.get("decision") == "continue" and last.get("session_outcome") != "完成了":
                        raise RuntimeError(f"继续会话没有写入复盘结果：{last}")
                    if last.get("decision") == "continue" and not _has_positive_duration_seconds(
                        last.get("duration_seconds")
                    ):
                        raise RuntimeError(f"继续会话没有写入前台停留时长：{last}")
                    decision_label = "继续使用" if last.get("decision") == "continue" else "先不用"
                    print("实时验证通过。")
                    print(f"已看到弹窗：{overlay_seen}")
                    print(f"进程：{last.get('process_name')}")
                    print(f"路径：{last.get('process_path')}")
                    print(f"结果：{decision_label}")
                    print(f"类别：{last.get('intention_category', '')}")
                    print(f"意图：{last.get('intention', '')}")
                    print(f"复盘：{last.get('session_outcome', '')}")
                    print(f"前台停留：{last.get('duration_seconds', 0)}秒")
                    print(f"时间：{last.get('timestamp')}")
                    return 0
                time.sleep(0.2)

            print("诊断日志：")
            print(read_text_for_report(diagnostics_path))
            print("拦截日志：")
            print(read_text_for_report(log_path))
            raise RuntimeError("超时前没有看到弹窗或日志记录。")
        finally:
            stop_child_process(app_proc, "two_second", timeout=3)


if __name__ == "__main__":
    raise SystemExit(main())
