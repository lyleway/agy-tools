"""Bring the usage ledger up to date with agy's conversation databases.

Only a database whose stamp or attribution stamp differs from the one in the ledger is read
again, newest first, so a look costs about as much as what happened since the last one. A
caller that has little time gives a `deadline`; what it did not get to stays pending, and the
ledger says so honestly instead of passing a part for the whole. Whoever calls this holds the
ledger's lock, so two readers never write over one another.

[INPUT]
- agylib.paths::APP_CONVERSATIONS_DIR, CLI_CONVERSATIONS_DIR, STATS_LEDGER_FILE,
  STATS_LOCK_FILE, STATS_RATES_FILE, USAGE_ACCOUNTS_FILE (POS: 文件路径常量)
- agylib.state_file::wait_exclusive (POS: 共享状态文件)
- agylib.stats_ledger::Entry, Ledger, load_ledger, save_ledger (POS: 用量账本)
- agylib.stats_scan::DatabaseUsage, scan_database, version_stamp (POS: 对话库的读取)
- agylib.usage_accounts::AccountJournal, SpanIndex (POS: 用量账号归属)
[OUTPUT]
- Root / StatsSettings: 对话库所在的文件夹，以及账本、锁与自定价格文件的位置
- Progress: 对话库一共有几个、几个还没读到最新
- refresh: 重读变过的对话库，更新账本并保存
- forget_saved: 丢掉已存的账本，让全部对话库重新读一遍
- forget_database: 从账本里移除一个已删除的对话库
- outstanding: 只数一数还有几个没读到最新，不读也不写
[POS] 用量账本的刷新。找出变过的对话库、限时地重读、不把没读完的当成读完。
"""

from __future__ import annotations

import contextlib
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agylib.paths import (
    APP_CONVERSATIONS_DIR,
    CLI_CONVERSATIONS_DIR,
    STATS_LEDGER_FILE,
    STATS_LOCK_FILE,
    STATS_RATES_FILE,
    USAGE_ACCOUNTS_FILE,
)
from agylib.state_file import wait_exclusive
from agylib.stats_ledger import Entry, Ledger, load_ledger, save_ledger
from agylib.stats_scan import DatabaseUsage, scan_database, version_stamp
from agylib.usage_accounts import AccountJournal, SpanIndex

# While reading many databases the ledger is saved this often, so work is not lost to an exit.
_SAVE_EVERY_SECONDS = 2.0


@dataclass(frozen=True, slots=True)
class Root:
    # "cli" for the terminal agy's folder, "desktop" for the Antigravity app's.
    source: str
    directory: Path


@dataclass(frozen=True)
class StatsSettings:
    roots: tuple[Root, ...] = (
        Root("cli", CLI_CONVERSATIONS_DIR),
        Root("desktop", APP_CONVERSATIONS_DIR),
    )
    ledger_file: Path = STATS_LEDGER_FILE
    lock_file: Path = STATS_LOCK_FILE
    # The prices the user set themselves.
    rates_file: Path = STATS_RATES_FILE
    # The account attribution records written by supervised sessions.
    accounts_file: Path = USAGE_ACCOUNTS_FILE


@dataclass(frozen=True, slots=True)
class Progress:
    total: int
    pending: int


@dataclass(frozen=True, slots=True)
class _Found:
    source: str
    path: Path
    stamp: str
    accounts_stamp: str
    modified_ns: int


def _databases(root: Root, attribution: SpanIndex) -> list[_Found] | None:
    """The databases in a root; None when the folder cannot be listed (it may well be there)."""
    try:
        with os.scandir(root.directory) as listing:
            files = [item for item in listing if item.name.endswith(".db") and item.is_file()]
    except FileNotFoundError:
        return []
    except OSError:
        return None
    found: list[_Found] = []
    for item in files:
        path = Path(item.path)
        stamp = version_stamp(path)
        with contextlib.suppress(OSError):
            if stamp is not None:
                found.append(
                    _Found(
                        root.source,
                        path,
                        stamp,
                        attribution.stamp(path.stem),
                        path.stat().st_mtime_ns,
                    )
                )
    return found


def _survey(roots: tuple[Root, ...], attribution: SpanIndex) -> tuple[list[_Found], set[str]]:
    """All databases, and the sources whose folders were listed in full."""
    found: list[_Found] = []
    unlisted: set[str] = set()
    for root in roots:
        listed = _databases(root, attribution)
        if listed is None:
            unlisted.add(root.source)
        else:
            found.extend(listed)
    return found, {root.source for root in roots} - unlisted


def _forget_vanished(ledger: Ledger, found: list[_Found], listed: set[str]) -> bool:
    present = {str(item.path) for item in found}
    gone = [
        path
        for path, entry in ledger.entries.items()
        if entry.source in listed and path not in present
    ]
    for path in gone:
        del ledger.entries[path]
    return bool(gone)


def _stale(ledger: Ledger, found: list[_Found]) -> list[_Found]:
    """The databases the ledger has not read as they are now."""
    return [
        item
        for item in found
        if (entry := ledger.entries.get(str(item.path))) is None
        or entry.stamp != item.stamp
        or entry.accounts_stamp != item.accounts_stamp
    ]


def forget_saved(settings: StatsSettings) -> None:
    """Throw away the saved totals, so the next reading starts every database over.

    The caller holds the lock. What a reading then gets through is saved as it goes, so a reader
    that follows takes up where it stopped.
    """
    with contextlib.suppress(OSError):
        settings.ledger_file.unlink(missing_ok=True)


def forget_database(settings: StatsSettings, path: Path) -> bool:
    """Remove `path` from the saved ledger; False when the ledger lock stays busy.

    The next refresh also forgets vanished databases, so a busy lock only delays cleanup.
    """
    with wait_exclusive(settings.lock_file, 2.0) as held:
        if not held:
            return False
        ledger = load_ledger(settings.ledger_file)
        if str(path) not in ledger.entries:
            return True
        del ledger.entries[str(path)]
        save_ledger(settings.ledger_file, ledger)
        return True


def outstanding(settings: StatsSettings, ledger: Ledger) -> Progress:
    """How many databases `ledger` has not read up to date. Reads and writes nothing."""
    found, _ = _survey(settings.roots, AccountJournal(settings.accounts_file).index())
    return Progress(len(found), len(_stale(ledger, found)))


def refresh(
    settings: StatsSettings,
    ledger: Ledger,
    *,
    deadline: float | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> Progress:
    """Read again the databases that changed (until `deadline`, a `time.monotonic()` reading).

    `on_progress` is told how many of the databases to read have been done and how many there are.
    """
    attribution = AccountJournal(settings.accounts_file).index()
    found, listed = _survey(settings.roots, attribution)
    changed = _forget_vanished(ledger, found, listed)
    stale = _stale(ledger, found)
    stale.sort(key=lambda item: item.modified_ns, reverse=True)
    pending = 0
    saved_at = time.monotonic()
    for done, item in enumerate(stale):
        if deadline is not None and time.monotonic() >= deadline:
            pending += len(stale) - done
            break
        if on_progress is not None:
            on_progress(done, len(stale))
        conversation = item.path.stem

        def account_at(when: int, conv: str = conversation) -> str:
            return attribution.account_at(conv, when)

        result = scan_database(item.path, ledger.models, deadline, account_at)
        if isinstance(result, DatabaseUsage):
            for model, name in result.names.items():
                ledger.models.setdefault(model, name)
            entry = Entry(
                item.source,
                item.stamp,
                item.accounts_stamp,
                result.accounts,
                result.damaged,
                readable=True,
            )
        elif not result.transient:
            entry = Entry(item.source, item.stamp, item.accounts_stamp, (), 0, readable=False)
        else:
            pending += 1
            continue
        ledger.entries[str(item.path)] = entry
        changed = True
        if time.monotonic() - saved_at >= _SAVE_EVERY_SECONDS:
            with contextlib.suppress(OSError):
                save_ledger(settings.ledger_file, ledger)
            saved_at = time.monotonic()
    if changed:
        with contextlib.suppress(OSError):
            save_ledger(settings.ledger_file, ledger)
    return Progress(len(found), pending)
