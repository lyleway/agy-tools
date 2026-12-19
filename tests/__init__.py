"""The test package.

The probes run whatever `agylib.probe.AGY_BIN` names, which by default is the user's real agy,
signed in to real accounts. No test may reach it: a probe a test forgot to fake has to fail loudly
instead of quietly running the real thing. Tests of the probe itself point `AGY_BIN` at a fake.
The installation id the private probe dirs copy is the user's real one, so it is off limits too,
and so are the user's proxy setting (a test must not depend on, or probe the machine for, a
proxy) and the account weights and aliases (a test must not be steered by, or change, the real
preferences).
"""

from pathlib import Path
from unittest import mock

from agylib import account_aliases, account_weights, probe, probe_home, proxy

_OFF_LIMITS = Path("/nonexistent/the-real-agy-is-off-limits-to-tests")

# Never stopped: the guard holds for the whole test run so no test reaches real `agy` or data.
mock.patch.object(probe, "AGY_BIN", _OFF_LIMITS).start()
mock.patch.object(probe_home, "INSTALLATION_ID_FILE", _OFF_LIMITS / "installation_id").start()
mock.patch.object(proxy, "PROXY_FILE", _OFF_LIMITS / "agy-proxy.json").start()
mock.patch.object(
    account_weights, "ACCOUNT_WEIGHTS_FILE", _OFF_LIMITS / "agy-account-weights.json"
).start()
mock.patch.object(
    account_aliases, "ACCOUNT_ALIASES_FILE", _OFF_LIMITS / "agy-account-aliases.json"
).start()
