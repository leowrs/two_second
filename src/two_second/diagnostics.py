from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


class DiagnosticsLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.last_write_error = ""
        self.write_error_count = 0

    def log(self, event: str, **payload: Any) -> bool:
        entry = {
            **payload,
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "event": event,
        }
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                line = json.dumps(entry, ensure_ascii=False) + "\n"
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
            except (OSError, TypeError, ValueError) as error:
                self.last_write_error = str(error)
                self.write_error_count += 1
                return False
            self.last_write_error = ""
        return True
