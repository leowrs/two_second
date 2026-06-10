from __future__ import annotations

import psutil

from .models import ProcessInfo


class PsutilProcessController:
    def terminate(self, process: ProcessInfo) -> bool:
        try:
            target = psutil.Process(process.pid)
        except psutil.Error:
            return False
        if process.exe_path:
            try:
                if _normalize_path(target.exe()) != _normalize_path(process.exe_path):
                    return False
            except psutil.Error:
                return False

        try:
            target.terminate()
            target.wait(timeout=2)
            return True
        except psutil.NoSuchProcess:
            return True
        except psutil.TimeoutExpired:
            try:
                target.kill()
                target.wait(timeout=2)
                return True
            except psutil.NoSuchProcess:
                return True
            except psutil.Error:
                return False
        except psutil.Error:
            return False


def _normalize_path(value: str) -> str:
    normalized = str(value or "").strip().replace("/", "\\").lower()
    if normalized.startswith("\\\\?\\unc\\"):
        return "\\\\" + normalized[len("\\\\?\\unc\\") :]
    if normalized.startswith("\\\\?\\"):
        return normalized[len("\\\\?\\") :]
    return normalized
