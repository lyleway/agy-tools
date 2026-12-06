"""spawn_pty: a signal that reaches the child before it has started the program."""

from __future__ import annotations

import signal
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# The child gets SIGTERM the moment it exists, as it could from a caller that gives up at once.
# The caller has `exit_on_termination` active, so the child inherits a handler that raises
# SystemExit; that would unwind a copy of the caller's stack inside the child, which shows as
# the child leaving with status 3 instead of being ended by the signal.
_SIGNAL_RIGHT_AFTER_FORK = """
import os
import signal
from pathlib import Path

from agylib import _platform
from agylib.termination import exit_on_termination

caller = os.getpid()
children = []
forkpty = os.forkpty


def forkpty_and_signal_the_child():
    pid, fd = forkpty()
    if pid == 0:
        os.kill(os.getpid(), signal.SIGTERM)
    else:
        children.append(pid)
    return pid, fd


os.forkpty = forkpty_and_signal_the_child
with exit_on_termination():
    try:
        _platform.spawn_pty(Path("/bin/sleep"), ["/bin/sleep", "5"], dict(os.environ))
    except BaseException:
        if os.getpid() != caller:
            os._exit(3)
        raise
status = os.waitpid(children[0], 0)[1]
if os.WIFSIGNALED(status):
    fate = f"signal {os.WTERMSIG(status)}"
else:
    fate = f"exit {os.WEXITSTATUS(status)}"
blocked = sorted(int(sig) for sig in signal.pthread_sigmask(signal.SIG_BLOCK, []))
print(f"{fate}; caller blocks {blocked}")
"""


class SpawnPtyTest(unittest.TestCase):
    @unittest.skipIf(sys.platform == "win32", "a POSIX pseudo-terminal")
    def test_a_signal_before_the_program_starts_ends_the_child_where_it_stands(self) -> None:
        done = subprocess.run(
            [sys.executable, "-c", _SIGNAL_RIGHT_AFTER_FORK],
            cwd=REPO,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        expected = f"signal {int(signal.SIGTERM)}; caller blocks []"
        self.assertEqual(done.stdout.strip(), expected, done.stderr)


if __name__ == "__main__":
    unittest.main()
