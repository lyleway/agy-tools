#!/usr/bin/env python3
"""A stand-in for `agy --version`, steered by FAKE_VERSION_MODE.

  print   print FAKE_VERSION_TEXT and exit 0
  fail    print FAKE_VERSION_TEXT and exit 3
  hang    wait forever

At start it writes {"argv", "no_update"} to FAKE_VERSION_RECORD ("no_update" is the value of
AGY_CLI_DISABLE_AUTO_UPDATE), so tests can check how it was asked.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    record = {
        "argv": sys.argv[1:],
        "no_update": os.environ.get("AGY_CLI_DISABLE_AUTO_UPDATE"),
    }
    Path(os.environ["FAKE_VERSION_RECORD"]).write_text(json.dumps(record), encoding="utf-8")
    mode = os.environ["FAKE_VERSION_MODE"]
    if mode == "hang":
        time.sleep(60)
    print(os.environ.get("FAKE_VERSION_TEXT", ""))
    return 3 if mode == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
