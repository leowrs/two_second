from __future__ import annotations

import sys
from pathlib import Path
from tkinter import messagebox

from .activity_log import ActivityLogStore
from .config import (
    ConfigLoadError,
    ConfigStore,
    config_path_for,
    diagnostics_path_for,
    logs_path_for,
)
from .diagnostics import DiagnosticsLogger
from .ui import TwoSecondApp


def run_app(data_dir: Path) -> None:
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        _show_startup_error(f"数据目录无法创建：{data_dir}\n\n原因：{error}")
        raise SystemExit(2) from error
    diagnostics = DiagnosticsLogger(diagnostics_path_for(data_dir))
    config_store = ConfigStore(config_path_for(data_dir))
    try:
        app = TwoSecondApp(
            config_store=config_store,
            log_store=ActivityLogStore(logs_path_for(data_dir)),
            diagnostics=diagnostics,
        )
    except ConfigLoadError as error:
        diagnostics.log("config_load_failed", path=str(error.path), reason=error.reason)
        _show_config_load_error(error)
        raise SystemExit(2) from error
    if config_store.last_migration_error:
        diagnostics.log(
            "config_migration_write_failed",
            path=str(config_store.path),
            reason=config_store.last_migration_error,
        )
    app.run()


def _show_startup_error(message: str) -> None:
    try:
        messagebox.showerror("two_second 无法启动", message)
    except Exception:
        print(message, file=sys.stderr)
        return


def _show_config_load_error(error: ConfigLoadError) -> None:
    message = _format_config_load_error_message(error)
    try:
        messagebox.showerror("配置文件无法读取", message)
    except Exception:
        print(message, file=sys.stderr)
        return


def _format_config_load_error_message(error: ConfigLoadError) -> str:
    return f"{error}\n\n请修复或备份后删除该文件，再重新启动 two_second。"
