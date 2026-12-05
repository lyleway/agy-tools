"""Process entry for the signal tests: supervises the fake agy until it ends.

Usage: python -m tests.supervisor_harness <scratch dir>   (FAKE_AGY_PLAN set by the caller)
"""

from __future__ import annotations

import sys
from pathlib import Path

from agylib.selection import Shortfall
from tests.support import make_supervisor


def main() -> int:
    supervisor, _store, _keychain = make_supervisor(Path(sys.argv[1]), lambda *_: Shortfall())
    return supervisor.run([])


if __name__ == "__main__":
    sys.exit(main())
