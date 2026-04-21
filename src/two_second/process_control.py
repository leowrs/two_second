from __future__ import annotations

import psutil

from .models import ProcessInfo


class PsutilProcessController:
    def terminate(self, process: ProcessInfo) -> bool:
        try:
            target = psutil.Process(process.pid)
        except psutil.Error:
            return False

        try:
            target.terminate()
            target.wait(timeout=2)
            return True
        except psutil.TimeoutExpired:
            try:
                target.kill()
                target.wait(timeout=2)
                return True
            except psutil.Error:
                return False
        except psutil.Error:
            return False
