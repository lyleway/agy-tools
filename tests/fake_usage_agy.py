#!/usr/bin/env python3
"""A stand-in for `agy usage --json` and `agy models`, steered by FAKE_USAGE_MODE.

  report      print the usage report (as `--json` does), or the model list when asked for
              `models`, and exit
  linger      print the whole report, then keep running as agy does while it shuts down
  chunked     print the report in two halves a moment apart, then keep running
  other_open  call `open` on an unrelated URL, keep working for a moment, print the report
  oauth       call `open` on a Google login URL (agy's browser fallback), then wait forever
  hang        wait forever
  error       fail with a message on stderr

FAKE_USAGE_HELPER=1 also starts a long-lived child, as agy's helpers would be.
At start it writes {"argv", "cwd", "term", "path", "open", "extra", "pid", "helper_pid"} to
FAKE_USAGE_RECORD ("extra" is FAKE_USAGE_EXTRA), so tests can check how it was launched and
whether it was cleaned up.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

USAGE_REPORT = Path(__file__).parent / "fixtures" / "usage_real.json"
MODEL_LIST = Path(__file__).parent / "fixtures" / "agy_models_standard.txt"
LOGIN_URL = "https://accounts.google.com/o/oauth2/auth?client_id=fake"


def main() -> None:
    mode = os.environ["FAKE_USAGE_MODE"]
    helper = (
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        if os.environ.get("FAKE_USAGE_HELPER")
        else None
    )
    browser_cmd = "rundll32" if sys.platform == "win32" else "open"
    resolved_browser = shutil.which(browser_cmd) or browser_cmd
    record = {
        "argv": sys.argv[1:],
        "cwd": str(Path.cwd()),
        "term": os.environ.get("TERM"),
        "path": os.environ.get("PATH"),
        "open": shutil.which(browser_cmd),
        "extra": os.environ.get("FAKE_USAGE_EXTRA"),
        "pid": os.getpid(),
        "helper_pid": helper.pid if helper else None,
    }
    Path(os.environ["FAKE_USAGE_RECORD"]).write_text(json.dumps(record), encoding="utf-8")

    if mode in ("report", "other_open", "linger", "chunked"):
        if mode == "other_open":
            subprocess.run([resolved_browser, "https://example.com/docs"], check=False)
            # Still running when the probe next looks for the login marker.
            time.sleep(1)
        answer = MODEL_LIST if "models" in sys.argv[1:] else USAGE_REPORT
        text = answer.read_text(encoding="utf-8")
        half = len(text) // 2
        sys.stdout.write(text[:half] if mode == "chunked" else text)
        sys.stdout.flush()
        if mode == "chunked":
            time.sleep(1)
            sys.stdout.write(text[half:])
            sys.stdout.flush()
        if mode in ("linger", "chunked"):
            time.sleep(60)
    elif mode == "error":
        # Bytes: a text-mode write would turn "\n" into "\r\n" on Windows and change what the
        # probe reports back.
        sys.stderr.buffer.write(b"boom\n")
        sys.stderr.flush()
        sys.exit(3)
    else:
        if mode == "oauth":
            subprocess.run([resolved_browser, LOGIN_URL], check=False)
        time.sleep(60)


if __name__ == "__main__":
    main()
