from __future__ import annotations

import argparse
from pathlib import Path

from .app import run_app
from .config import default_data_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="two_second Windows 桌面版 MVP")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir(),
        help="配置与日志目录，默认为 %%APPDATA%%\\TwoSecond。",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    run_app(args.data_dir)


if __name__ == "__main__":
    main()
