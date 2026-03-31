from __future__ import annotations

import signal
import sys
import time


def _ignore_signal(signum: int, frame: object) -> None:
    _ = (signum, frame)


def main() -> int:
    signal.signal(signal.SIGINT, _ignore_signal)
    signal.signal(signal.SIGTERM, _ignore_signal)
    sys.stdout.write("ready\n")
    sys.stdout.flush()
    while True:
        time.sleep(1)


if __name__ == "__main__":
    raise SystemExit(main())
