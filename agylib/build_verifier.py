"""Judging a new agy build in the background, so a session neither waits for it nor hears of it.

agy updates itself without notice, and the automatic switching rests on how agy's hooks behave.
A build nobody has judged is checked beside the session; a build that passes is only recorded
and never checked again, and one that does not is reported once and looked at again at later
starts, so a fixed tool is noticed. A check that comes to no conclusion (no network, a login that
no longer works) leaves a line in the journal and is asked again later.

[INPUT]
- agylib._platform::DefaultFileLock (POS: 平台文件锁)
- agylib.build_record::Build, BuildRecord (POS: agy 构建的自检记录)
- agylib.journal::Journal (POS: 切换日志与提醒)
- agylib.paths::BUILD_RECORD_FILE (POS: 文件路径常量)
- agylib.selftest::Report, check_build, installed_build (POS: 钩子契约自检)
[OUTPUT]
- BuildVerifier: 在后台检查尚未通过检查的 agy 构建
- verify_in_background: 在会话运行期间后台检查 agy 构建
[POS] agy 构建的后台自检。没通过检查的构建在会话旁悄悄检查：通过只记录，不通过才提醒用户
      （只提醒一次，之后每次启动再检）。
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from agylib._platform import DefaultFileLock
from agylib.build_record import Build, BuildRecord
from agylib.journal import Journal
from agylib.paths import BUILD_RECORD_FILE
from agylib.selftest import Report, check_build, installed_build

# A failure that outlasts a pause is the build's, not a busy machine's.
_RETRY_PAUSE_SECONDS = 3.0
_JOIN_SECONDS = 2.0
_PASSED = "agy 新版本通过兼容检查"
_RECOVERED = "agy 兼容检查已恢复通过"
_STILL_FAILING = "agy 兼容检查仍未通过"
_ALERT = "agy 更新后，自动切换的兼容检查没有通过，切换可能失效，请检查工具是否有新版本"

Installed = Callable[[], Build | None]
Checker = Callable[[threading.Event], Report]


class BuildVerifier:
    """Checks the installed agy build on a background thread until it has passed."""

    def __init__(
        self,
        journal: Journal,
        record: BuildRecord,
        lock_file: Path,
        *,
        installed: Installed = installed_build,
        checker: Checker = check_build,
    ) -> None:
        self._journal = journal
        self._record = record
        self._lock_file = lock_file
        self._installed = installed
        self._checker = checker
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Begin judging the installed build in the background, unless it was judged already."""
        self._thread = threading.Thread(target=self._run, name="build-verifier", daemon=True)
        self._thread.start()

    def finish(self) -> None:
        """Abandon a check still under way; the next session starts it over."""
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(_JOIN_SECONDS)

    def _run(self) -> None:
        try:
            if self._settled():
                return
            with self._exclusive() as alone:
                # Another session may have judged the build while this one waited for the lock.
                if alone and not self._settled():
                    self._judge()
        except Exception as exc:
            # Beside the session, not part of it: a traceback here would land on the agy screen.
            self._journal.record(f"agy 兼容检查出错：{exc}")

    def _settled(self) -> bool:
        """Whether there is nothing to check: no agy, or this build passed already."""
        build = self._installed()
        return build is None or self._record.result_of(build) == "passed"

    @contextlib.contextmanager
    def _exclusive(self) -> Iterator[bool]:
        """True while this process alone is checking; False when another one already is."""
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)
        lock = DefaultFileLock()
        with self._lock_file.open("a") as handle:
            if not lock.try_lock(handle, exclusive=True):
                yield False
                return
            try:
                yield True
            finally:
                lock.unlock(handle)

    def _judge(self) -> None:
        # What was reported is not reported again; asking again can only turn it into a pass.
        reported = self._record.result_of(self._installed()) == "failed"
        report = self._checker(self._cancel)
        if report.build is not None and not report.passed and not reported:
            self._journal.record(f"agy 兼容检查未通过，稍后重试：{report.problems()}")
            if self._cancel.wait(_RETRY_PAUSE_SECONDS):
                return
            report = self._checker(self._cancel)
        if report.build is None:
            # Nothing can be said about any build now; the next session asks again. A check the
            # session cut short is no news, but one that never got anywhere is worth a line.
            if not self._cancel.is_set():
                self._journal.record(f"agy 兼容检查没有结论：{report.problems()}")
            return
        if report.passed:
            self._record.save(report.build, "passed")
            self._journal.record(_RECOVERED if reported else _PASSED)
        elif reported:
            self._journal.record(f"{_STILL_FAILING}：{report.problems()}")
        else:
            self._record.save(report.build, "failed")
            self._journal.alert(_ALERT, report.problems())


@contextlib.contextmanager
def verify_in_background(
    journal: Journal, record_file: Path | None = BUILD_RECORD_FILE
) -> Iterator[None]:
    """Check the installed agy build beside whatever runs in the block, unless it has passed.

    Without a `record_file` nothing is checked.
    """
    if record_file is None:
        yield
        return
    verifier = BuildVerifier(journal, BuildRecord(record_file), record_file.with_suffix(".lock"))
    verifier.start()
    try:
        yield
    finally:
        verifier.finish()
