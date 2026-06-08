from __future__ import annotations

import argparse
import sys
import time


def _non_negative_seconds(value: str) -> int:
    try:
        seconds = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("seconds must be an integer") from error
    if seconds < 0:
        raise argparse.ArgumentTypeError("seconds must be non-negative")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="保持一个示例目标进程用于 two_second 验证")
    parser.add_argument(
        "seconds",
        nargs="?",
        type=_non_negative_seconds,
        default=30,
        help="保持进程运行的秒数，必须为非负整数",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args(sys.argv[1:])
    seconds = args.seconds
    print(f"示例目标进程将保持 {seconds} 秒。")
    time.sleep(seconds)


if __name__ == "__main__":
    main()
