from __future__ import annotations

import json
import sys


def main() -> int:
    sys.stdout.write(json.dumps({"thread_id": "thread-123"}) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
