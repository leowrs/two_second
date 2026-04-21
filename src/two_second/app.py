from __future__ import annotations

from pathlib import Path

from .activity_log import ActivityLogStore
from .config import ConfigStore, config_path_for, diagnostics_path_for, logs_path_for
from .diagnostics import DiagnosticsLogger
from .ui import TwoSecondApp


def run_app(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    diagnostics = DiagnosticsLogger(diagnostics_path_for(data_dir))
    app = TwoSecondApp(
        config_store=ConfigStore(config_path_for(data_dir)),
        log_store=ActivityLogStore(logs_path_for(data_dir)),
        diagnostics=diagnostics,
    )
    app.run()
