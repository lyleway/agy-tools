"""The test package.

The probes run whatever `agylib.probe.AGY_BIN` names, which by default is the user's real agy,
signed in to real accounts, and the client identity asks `agylib.cloud_identity.AGY_BIN` for its
version. No test may reach it: a probe a test forgot to fake has to fail loudly instead of quietly
running the real thing. Tests of the probe itself point `AGY_BIN` at a fake.
"""

from pathlib import Path
from unittest import mock

from agylib import cloud_identity, cloud_probe, probe

_OFF_LIMITS = Path("/nonexistent/the-real-agy-is-off-limits-to-tests")

# Never stopped: the guard holds for the whole test run so no test reaches real `agy` or network.
mock.patch.object(probe, "AGY_BIN", _OFF_LIMITS).start()
mock.patch.object(cloud_identity, "AGY_BIN", _OFF_LIMITS).start()
mock.patch.object(cloud_probe, "OAUTH_TOKEN_URL", "http://127.0.0.1:1/oauth").start()
mock.patch.object(cloud_probe, "DEFAULT_CLOUD_CODE_URL", "http://127.0.0.1:1/cloudcode").start()
