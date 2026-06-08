from __future__ import annotations

import ctypes
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from numbers import Integral

import psutil

from .diagnostics import DiagnosticsLogger
from .models import MonitorEvent, MonitorEventKind, ProcessInfo


def snapshot_processes() -> dict[int, ProcessInfo]:
    snapshot: dict[int, ProcessInfo] = {}
    for process in psutil.process_iter(["pid", "name", "exe"]):
        try:
            info = process.info
            pid = _strict_pid(info["pid"])
            name = str(info.get("name") or "")
            exe_path = str(info.get("exe") or "")
            snapshot[pid] = ProcessInfo(pid=pid, name=name, exe_path=exe_path)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, KeyError, TypeError, ValueError):
            continue
    return snapshot


def _strict_pid(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("boolean is not a pid")
    if isinstance(value, Integral):
        pid = int(value)
    elif isinstance(value, str):
        pid = int(value)
    else:
        raise ValueError("pid is not an integer")
    if pid <= 0:
        raise ValueError("pid must be positive")
    return pid


def detect_new_processes(
    previous: dict[int, ProcessInfo],
    current: dict[int, ProcessInfo],
) -> list[ProcessInfo]:
    return [current[pid] for pid in sorted(current) if pid not in previous]


def process_info_for_pid(pid: int) -> ProcessInfo | None:
    try:
        process = psutil.Process(pid)
        exe_path = process.exe() or ""
        return ProcessInfo(
            pid=pid,
            name=process.name(),
            exe_path=exe_path,
        )
    except (psutil.Error, TypeError, ValueError):
        return None


def current_foreground_process() -> ProcessInfo | None:
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    return process_info_for_pid(int(pid.value))


class ProcessMonitor:
    def __init__(
        self,
        callback: Callable[[MonitorEvent], None],
        poll_interval: float = 0.75,
        diagnostics: DiagnosticsLogger | None = None,
    ) -> None:
        self._callback = callback
        self._poll_interval = poll_interval
        self._diagnostics = diagnostics
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._known: dict[int, ProcessInfo] = {}
        self.startup_warning = ""
        self._seed_known_on_next_snapshot = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self.startup_warning = ""
        try:
            self._known = snapshot_processes()
            self._seed_known_on_next_snapshot = False
        except Exception as error:
            self.startup_warning = f"初始进程快照失败：{error}"
            self._diagnostics and self._diagnostics.log(
                "process_monitor_start_failed",
                reason=str(error),
            )
            self._known = {}
            self._seed_known_on_next_snapshot = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="two-second-monitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                current = snapshot_processes()
            except Exception as error:
                self._diagnostics and self._diagnostics.log(
                    "process_monitor_poll_failed",
                    reason=str(error),
                )
            else:
                if self._seed_known_on_next_snapshot:
                    self._known = current
                    self._seed_known_on_next_snapshot = False
                    time.sleep(self._poll_interval)
                    continue
                for process in detect_new_processes(self._known, current):
                    self._diagnostics and self._diagnostics.log(
                        "new_process_detected",
                        pid=process.pid,
                        process_name=process.name,
                        process_path=process.exe_path,
                    )
                    self._emit_event(
                        MonitorEvent(
                            kind=MonitorEventKind.NEW_PROCESS,
                            process=process,
                            occurred_at=datetime.now(),
                        )
                    )
                self._known = current
            time.sleep(self._poll_interval)

    def _emit_event(self, event: MonitorEvent) -> None:
        try:
            self._callback(event)
        except Exception as error:
            self._diagnostics and self._diagnostics.log(
                "process_monitor_callback_failed",
                reason=str(error),
                pid=event.process.pid,
                process_name=event.process.name,
                process_path=event.process.exe_path,
            )


@dataclass(slots=True)
class ForegroundStabilizer:
    initial_pid: int | None = None
    stability_seconds: float = 0.7
    _last_emitted_pid: int | None = field(init=False)
    _candidate: ProcessInfo | None = field(init=False, default=None)
    _candidate_since: float = field(init=False, default=0.0)

    def __post_init__(self) -> None:
        self._last_emitted_pid = self.initial_pid
        self._candidate = None
        self._candidate_since = 0.0

    def observe(self, process: ProcessInfo | None, observed_at: float) -> ProcessInfo | None:
        if process is None:
            self._candidate = None
            self._candidate_since = 0.0
            return None
        if process.pid == self._last_emitted_pid:
            self._candidate = None
            self._candidate_since = 0.0
            return None
        if self.stability_seconds <= 0:
            return self._emit(process)
        if self._candidate is None or self._candidate.pid != process.pid:
            self._candidate = process
            self._candidate_since = observed_at
            return None
        self._candidate = process
        if observed_at - self._candidate_since + 1e-9 < self.stability_seconds:
            return None
        return self._emit(process)

    def _emit(self, process: ProcessInfo) -> ProcessInfo:
        self._last_emitted_pid = process.pid
        self._candidate = None
        self._candidate_since = 0.0
        return process


class ForegroundWindowMonitor:
    def __init__(
        self,
        callback: Callable[[MonitorEvent], None],
        poll_interval: float = 0.35,
        stability_seconds: float = 0.7,
        diagnostics: DiagnosticsLogger | None = None,
    ) -> None:
        self._callback = callback
        self._poll_interval = poll_interval
        self._stability_seconds = stability_seconds
        self._diagnostics = diagnostics
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._stabilizer = ForegroundStabilizer(stability_seconds=stability_seconds)
        self._seed_next_foreground = False
        self.startup_warning = ""

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self.startup_warning = ""
        try:
            initial = current_foreground_process()
        except Exception as error:
            self.startup_warning = f"初始前台读取失败：{error}"
            self._diagnostics and self._diagnostics.log(
                "foreground_monitor_start_failed",
                reason=str(error),
            )
            initial = None
            self._seed_next_foreground = True
        else:
            self._seed_next_foreground = False
        self._stabilizer = ForegroundStabilizer(
            initial_pid=initial.pid if initial else None,
            stability_seconds=self._stability_seconds,
        )
        self._thread = threading.Thread(target=self._run, daemon=True, name="two-second-foreground")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                process = current_foreground_process()
            except Exception as error:
                self._diagnostics and self._diagnostics.log(
                    "foreground_monitor_poll_failed",
                    reason=str(error),
                )
            else:
                if self._seed_next_foreground and process is not None:
                    self._stabilizer = ForegroundStabilizer(
                        initial_pid=process.pid,
                        stability_seconds=self._stability_seconds,
                    )
                    self._seed_next_foreground = False
                    time.sleep(self._poll_interval)
                    continue
                stable_process = self._stabilizer.observe(process, time.monotonic())
                if stable_process is not None:
                    self._diagnostics and self._diagnostics.log(
                        "foreground_changed",
                        pid=stable_process.pid,
                        process_name=stable_process.name,
                        process_path=stable_process.exe_path,
                    )
                    self._emit_event(
                        MonitorEvent(
                            kind=MonitorEventKind.FOREGROUND,
                            process=stable_process,
                            occurred_at=datetime.now(),
                        )
                    )
            time.sleep(self._poll_interval)

    def _emit_event(self, event: MonitorEvent) -> None:
        try:
            self._callback(event)
        except Exception as error:
            self._diagnostics and self._diagnostics.log(
                "foreground_monitor_callback_failed",
                reason=str(error),
                pid=event.process.pid,
                process_name=event.process.name,
                process_path=event.process.exe_path,
            )
