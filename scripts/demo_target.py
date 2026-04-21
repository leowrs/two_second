from __future__ import annotations

import sys
import time


def main() -> None:
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    print(f"demo target sleeping for {seconds} seconds")
    time.sleep(seconds)


if __name__ == "__main__":
    main()
