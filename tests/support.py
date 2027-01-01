"""Shared test doubles."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from unittest import mock

from agylib import _platform
from agylib.accounts import BACKUP_SERVICE, AccountStore
from agylib.app_login import APP_LOGIN_ACCOUNT, APP_LOGIN_SERVICE
from agylib.catalog import ModelCatalog
from agylib.exhaustion import QuotaLedger
from agylib.journal import Journal, Notifier
from agylib.launch import Anchor
from agylib.live_quota import LiveQuota
from agylib.rotation_groups import RotationGroups
from agylib.selection import Picker
from agylib.session_status import SessionStatus
from agylib.supervisor import Supervisor
from agylib.supervisor_settings import Settings
from agylib.token_slot import FileTokenSlot, email_of
from agylib.usage_accounts import AccountJournal

FIXTURES = Path(__file__).parent / "fixtures"
STATUS_FIXTURES = FIXTURES / "status"
FAKE_AGY = Path(__file__).parent / "fake_agy.py"
FAKE_USAGE_AGY = Path(__file__).parent / "fake_usage_agy.py"
FAKE_VERSION_AGY = Path(__file__).parent / "fake_version_agy.py"
ACCOUNTS = ["a@x.com", "b@x.com", "c@x.com"]
# Every test account in one group: any of them may take over from any other.
ONE_GROUP = RotationGroups({"G": tuple(ACCOUNTS)})
# Short timings so scenarios run in a second or two; behaviour is identical.
TEST_SETTINGS = Settings(
    fast_fail_seconds=30.0,
    credential_grace_seconds=0.1,
    terminate_timeout_seconds=3.0,
    poll_interval_seconds=0.05,
    lock_timeout_seconds=5.0,
    barrier_timeout_seconds=5.0,
    give_up_cooldown_seconds=30.0,
)


def recorded_status(name: str = "idle", /, **changes: object) -> dict[str, object]:
    """A real status payload of agy 1.6.0 (`tests/fixtures/status`), with `changes` made to it."""
    payload: dict[str, object] = json.loads(
        (STATUS_FIXTURES / f"{name}.json").read_text(encoding="utf-8")
    )
    payload.update(changes)
    return payload


def make_token(
    email: str,
    access: str = "access",
    *,
    refresh: str = "refresh",
    expiry: str = "",
) -> str:
    """A backup/login credential payload shaped like the one agy stores."""
    token: dict[str, object] = {"access_token": access, "refresh_token": refresh}
    if expiry:
        token["expiry"] = expiry
    payload: dict[str, object] = {
        "token": token,
        "auth_method": "oauth",
        "id_token_email": email,
    }
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return "go-keyring-base64:" + encoded


def sign_in_app(keychain: _platform.Keychain, email: str) -> str:
    """Sign the Antigravity app in as `email` in `keychain`; returns the login it now holds."""
    login = make_token(email, access="app")
    keychain.write(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT, login)
    return login


def app_login_of(keychain: _platform.Keychain) -> str | None:
    """The login the Antigravity app currently holds in `keychain`."""
    return keychain.read(APP_LOGIN_SERVICE, APP_LOGIN_ACCOUNT)


class FakeAntigravityApp:
    """The Antigravity app as a script, so no test ever touches the real one.

    `calls` lists what was asked of it, each with the account `keychain` named as the app's at that
    moment: that is how a test sees whether the login changed before or after the app quit.
    """

    def __init__(
        self,
        keychain: _platform.Keychain,
        *,
        running: bool = False,
        leaves_when_asked: bool = True,
    ) -> None:
        self._keychain = keychain
        self.is_installed = True
        self.is_running = running
        self.leaves_when_asked = leaves_when_asked
        # This process stands in for the app's, so a hub file naming it passes for a live part of
        # the app while `is_running`.
        self.pids = frozenset({os.getpid()})
        self.installed_error: OSError | None = None
        self.listing_error: OSError | None = None
        self.quit_error: OSError | None = None
        self.open_error: OSError | None = None
        # What happens while the app is leaving, e.g. the user signing in elsewhere.
        self.while_leaving: Callable[[], None] | None = None
        self.calls: list[tuple[str, str | None]] = []

    def _record(self, call: str) -> None:
        raw = app_login_of(self._keychain)
        self.calls.append((call, email_of(raw) if raw else None))

    def installed(self) -> bool:
        if self.installed_error is not None:
            raise self.installed_error
        return self.is_installed

    def running(self) -> bool:
        if self.listing_error is not None:
            raise self.listing_error
        return self.is_running

    def process_ids(self) -> frozenset[int]:
        if self.listing_error is not None:
            raise self.listing_error
        return self.pids if self.is_running else frozenset()

    def quit(self, timeout: float) -> bool:
        self._record("quit")
        if self.quit_error is not None:
            raise self.quit_error
        if self.while_leaving is not None:
            self.while_leaving()
        if self.leaves_when_asked:
            self.is_running = False
        return not self.is_running

    def open(self) -> None:
        self._record("open")
        if self.open_error is not None:
            raise self.open_error
        self.is_running = True


def seed_store(store: AccountStore, emails: list[str], live: str = "") -> AccountStore:
    """Seed backups for `emails` and initialize the isolated CLI file slot with `live`."""
    for email in emails:
        store.write_backup(email, make_token(email, access="backup"))
    if live:
        with store.locked():
            store.write_slot(make_token(live, access="backup"))
    return store


class FakeKeychain:
    """In-memory keychain for per-account backups (`corrupt_writes` simulates a lossy backend)."""

    def __init__(self, corrupt_writes: bool = False) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.writes: list[tuple[str, str, str]] = []
        self._corrupt = corrupt_writes

    def read(self, service: str, account: str) -> str | None:
        return self.items.get((service, account))

    def write(self, service: str, account: str, secret: str) -> None:
        self.writes.append((service, account, secret))
        self.items[(service, account)] = secret[:-1] if self._corrupt else secret

    def delete(self, service: str, account: str) -> None:
        self.items.pop((service, account), None)

    def seed(self, emails: list[str], live: str = "", *, slot_dir: Path | None = None) -> None:
        """Backups for every account, optionally writing the CLI file slot in `slot_dir`."""
        for email in emails:
            self.items[(BACKUP_SERVICE, email)] = make_token(email, access="backup")
        if live and slot_dir is not None:
            FileTokenSlot(slot_dir / "antigravity-oauth-token").write(
                make_token(live, access="backup")
            )


class FileKeychain:
    """Keychain backed by a JSON file, plus sibling CLI `antigravity-oauth-token` slot on seed."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        items: dict[str, str] = json.loads(self._path.read_text(encoding="utf-8"))
        return items

    def _save(self, items: dict[str, str]) -> None:
        """Replace the file in one step, so a reader never sees it half written."""
        handle, staged = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(items, stream)
        Path(staged).replace(self._path)

    def read(self, service: str, account: str) -> str | None:
        return self._load().get(f"{service}|{account}")

    def write(self, service: str, account: str, secret: str) -> None:
        items = self._load()
        items[f"{service}|{account}"] = secret
        self._save(items)

    def delete(self, service: str, account: str) -> None:
        items = self._load()
        if items.pop(f"{service}|{account}", None) is not None:
            self._save(items)

    def seed(self, emails: list[str], live: str = "") -> None:
        for email in emails:
            self.write(BACKUP_SERVICE, email, make_token(email, access="backup"))
        if live:
            FileTokenSlot(self._path.parent / "antigravity-oauth-token").write(
                make_token(live, access="backup")
            )


def write_plan(tmp: Path, launches: list[dict[str, object]]) -> Path:
    """Fake-agy plan file; the record, keychain, and CLI token file live next to it."""
    plan = {
        "record": str(tmp / "record.jsonl"),
        "keychain": str(tmp / "keychain.json"),
        "slot_file": str(tmp / "antigravity-oauth-token"),
        "launches": launches,
    }
    path = tmp / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def make_supervisor(
    tmp: Path,
    pick: Picker,
    settings: Settings = TEST_SETTINGS,
    notifier: Notifier = lambda _message: None,
    agy_bin: Path = FAKE_AGY,
    groups: Callable[[], RotationGroups] = lambda: ONE_GROUP,
    anchor: Anchor | None = None,
    pinned: bool = False,
    status: SessionStatus | None = None,
    say: Callable[[str], None] | None = None,
    catalog: Callable[[], ModelCatalog] = ModelCatalog,
    live: LiveQuota | None = None,
    ledger: QuotaLedger | None = None,
    usage_accounts: AccountJournal | None = None,
) -> tuple[Supervisor, AccountStore, FileKeychain]:
    """A supervisor wired to the fake agy and a keychain shared with it through a file."""
    keychain = FileKeychain(tmp / "keychain.json")
    keychain.seed(ACCOUNTS, live="a@x.com")
    store = AccountStore(keychain, tmp / "slot.lock")
    supervisor = Supervisor(
        agy_bin=agy_bin,
        store=store,
        groups=groups,
        pick=pick,
        catalog=catalog,
        journal=Journal(tmp / "journal.log", notifier),
        events_dir=tmp / "events",
        settings=settings,
        anchor=anchor,
        pinned=pinned,
        status=status,
        say=say,
        live=live,
        ledger=ledger,
        usage_accounts=usage_accounts,
        cache_path=tmp / "quota.json",
        compaction_file=tmp / "compaction.json",
    )
    return supervisor, store, keychain


def hook_answering_commands(answers: bool) -> AbstractContextManager[object]:
    """Run as a platform whose guard hook does (or does not) answer the commands of a session."""
    commands = _platform.hook_commands()
    return mock.patch.object(
        _platform,
        "hook_commands",
        return_value=_platform.HookCommands(commands.stop, commands.guard, answers),
    )


def hook_scripts_current(current: bool) -> AbstractContextManager[object]:
    """Run with the scripts agy's hooks run reported as the bundled ones (or as outdated)."""
    return mock.patch.object(_platform, "hook_scripts_current", return_value=current)


def process_exists(pid: int) -> bool:
    return pid in _platform.live_pids([pid])


def kill_quietly(pid: int) -> None:
    """Test cleanup for processes a failing test may have left running."""
    _platform.reap([pid], 0.05)


def survivors(pids: list[int], seconds: float = 5.0) -> list[int]:
    """The pids still alive after waiting up to `seconds` for them to disappear."""
    deadline = time.monotonic() + seconds
    while any(process_exists(pid) for pid in pids) and time.monotonic() < deadline:
        time.sleep(0.05)
    return [pid for pid in pids if process_exists(pid)]
