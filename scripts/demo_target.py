from __future__ import annotations

import sys
import time


def main() -> None:
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    print(f"示例目标进程将保持 {seconds} 秒。")
    time.sleep(seconds)


if __name__ == "__main__":
    main()
