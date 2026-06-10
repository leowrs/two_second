from __future__ import annotations

import argparse
import sys
import time


MAX_DEMO_TARGET_SECONDS = 3600


def _non_negative_seconds(value: str) -> int:
    try:
        seconds = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("seconds must be an integer") from error
    if seconds < 0:
        raise argparse.ArgumentTypeError("seconds must be non-negative")
    if seconds > MAX_DEMO_TARGET_SECONDS:
        raise argparse.ArgumentTypeError(f"seconds must be at most {MAX_DEMO_TARGET_SECONDS}")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="保持一个示例目标进程用于 two_second 验证")
    parser.add_argument(
        "seconds",
        nargs="?",
        type=_non_negative_seconds,
        default=30,
        help=f"保持进程运行的秒数，必须为 0 到 {MAX_DEMO_TARGET_SECONDS} 的整数",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args(sys.argv[1:])
    seconds = args.seconds
    print(f"示例目标进程将保持 {seconds} 秒。")
    time.sleep(seconds)


if __name__ == "__main__":
    main()
