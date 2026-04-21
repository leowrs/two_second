from __future__ import annotations

import ctypes
import threading
import time
from datetime import datetime
from collections.abc import Callable

import psutil

from .diagnostics import DiagnosticsLogger
from .models import MonitorEvent, MonitorEventKind, ProcessInfo


def snapshot_processes() -> dict[int, ProcessInfo]:
    snapshot: dict[int, ProcessInfo] = {}
    for process in psutil.process_iter(["pid", "name", "exe"]):
        try:
            info = process.info
            pid = int(info["pid"])
            name = str(info.get("name") or "")
            exe_path = str(info.get("exe") or "")
            snapshot[pid] = ProcessInfo(pid=pid, name=name, exe_path=exe_path)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, KeyError):
            continue
    return snapshot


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
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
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

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self._known = snapshot_processes()
        self._thread = threading.Thread(target=self._run, daemon=True, name="two-second-monitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            current = snapshot_processes()
            for process in detect_new_processes(self._known, current):
                self._diagnostics and self._diagnostics.log(
                    "new_process_detected",
                    pid=process.pid,
                    process_name=process.name,
                    process_path=process.exe_path,
                )
                self._callback(
                    MonitorEvent(
                        kind=MonitorEventKind.NEW_PROCESS,
                        process=process,
                        occurred_at=datetime.now(),
                    )
                )
            self._known = current
            time.sleep(self._poll_interval)


class ForegroundWindowMonitor:
    def __init__(
        self,
        callback: Callable[[MonitorEvent], None],
        poll_interval: float = 0.35,
        diagnostics: DiagnosticsLogger | None = None,
    ) -> None:
        self._callback = callback
        self._poll_interval = poll_interval
        self._diagnostics = diagnostics
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_pid: int | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        initial = current_foreground_process()
        self._last_pid = initial.pid if initial else None
        self._thread = threading.Thread(target=self._run, daemon=True, name="two-second-foreground")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            process = current_foreground_process()
            if process and process.pid != self._last_pid:
                self._last_pid = process.pid
                self._diagnostics and self._diagnostics.log(
                    "foreground_changed",
                    pid=process.pid,
                    process_name=process.name,
                    process_path=process.exe_path,
                )
                self._callback(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=process,
                        occurred_at=datetime.now(),
                    )
                )
            time.sleep(self._poll_interval)
