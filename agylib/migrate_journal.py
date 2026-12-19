"""The record of a migration: what it changed, so that it can be undone.

Before a migration writes anything, every file it may touch is fingerprinted and copied aside;
afterwards the files are fingerprinted again. The difference is the list of changes, found rather
than kept by each step, so no change can be forgotten. Undoing a change puts the file back only
while it is still as the migration left it: whatever the user did since stays.

[INPUT]
- agylib.accounts::AccountStore (POS: 账号与槽位仓库)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- Watch: 迁移可能碰到的文件与文件夹
- Journal / recording: 迁移前后的指纹与备份；整个迁移期间记录，结束时写下清单
- Undone / undo: 撤销一次迁移，报告还原了什么、什么因为迁移之后又被改过而没有动
- undoable: 现在撤销会撤销哪一次迁移（没有则为空）
- new_stamp: 一次迁移的名字（按时间）
[POS] 迁移记录。迁移前给要碰的文件拍指纹并备份，结束后再比一次得到改动清单，撤销时只还原仍保持
      迁移后样子的文件。备份里只有程序文件与设置，不含任何登录凭据。
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import stat
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from agylib.accounts import AccountStore
from agylib.errors import UserFacingError

_MANIFEST = "manifest.json"
_FILES = "files"
_ROLLED_BACK = "rolled-back"
_NOTHING_TO_UNDO = "没有可以撤销的迁移"
_NOT_FOUND = "找不到这次迁移的记录"
_ALREADY_UNDONE = "这次迁移已经撤销过了"


@dataclass(frozen=True)
class Watch:
    """What a migration may touch.

    Single files (or links), every file under some folders, and the files of a folder whose names
    fit a pattern (those are looked for afresh each time, so one that appears is seen).
    """

    files: tuple[Path, ...] = ()
    trees: tuple[Path, ...] = ()
    patterns: tuple[tuple[Path, str], ...] = ()


@dataclass(frozen=True)
class State:
    """What a path holds: a file (by the hash of its bytes) or a link (by where it points)."""

    kind: str
    value: str
    mode: int = 0

    def to_json(self) -> dict[str, object]:
        return {"kind": self.kind, "value": self.value, "mode": self.mode}

    @classmethod
    def from_json(cls, raw: object) -> State | None:
        if not isinstance(raw, dict):
            return None
        kind, value, mode = raw.get("kind"), raw.get("value"), raw.get("mode")
        if not isinstance(kind, str) or not isinstance(value, str) or not isinstance(mode, int):
            return None
        return cls(kind, value, mode)


@dataclass(frozen=True)
class Undone:
    restored: int
    # Paths that changed after the migration and were left as they are now.
    kept: tuple[str, ...]
    # Accounts the migration added whose logins were taken out again, and ones left in.
    logins_removed: int
    logins_kept: int


def _state(path: Path) -> State | None:
    try:
        if path.is_symlink():
            return State("link", str(path.readlink()))
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            return State("file", digest, stat.S_IMODE(path.stat().st_mode))
    except OSError:
        return None
    return None


def _paths(watch: Watch) -> list[Path]:
    found = dict.fromkeys(watch.files)
    for directory, pattern in watch.patterns:
        found.update(dict.fromkeys(p for p in directory.glob(pattern) if not p.is_dir()))
    for tree in watch.trees:
        for folder, folders, names in os.walk(tree):
            base = Path(folder)
            found.update(dict.fromkeys(base / name for name in names))
            # A link to a folder is not walked into: it is one thing that can change.
            found.update(
                dict.fromkeys(base / name for name in folders if (base / name).is_symlink())
            )
    return list(found)


def _directories(watch: Watch) -> set[Path]:
    """The folders that exist before the migration among the places it may write to."""
    found: set[Path] = set()
    for place in (*watch.files, *watch.trees):
        found.update(parent for parent in place.parents if parent.is_dir())
    for directory, _ in watch.patterns:
        found.update(parent for parent in (directory, *directory.parents) if parent.is_dir())
    for tree in watch.trees:
        found.update(Path(current) for current, _, _ in os.walk(tree))
    return found


def _snapshot(watch: Watch) -> dict[Path, State]:
    states = ((path, _state(path)) for path in _paths(watch))
    return {path: state for path, state in states if state is not None}


def new_stamp(root: Path, now: datetime) -> str:
    """A name for a migration done at `now` that no earlier one has."""
    base = now.strftime("%Y%m%d-%H%M%S")
    stamp, count = base, 1
    while (root / stamp).exists():
        count += 1
        stamp = f"{base}-{count}"
    return stamp


def _private(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)


class Journal:
    """Records one migration; use `recording`."""

    def __init__(self, folder: Path, watch: Watch) -> None:
        self._folder = folder
        self._watch = watch
        self._logins: list[dict[str, str]] = []
        _private(folder)
        _private(folder / _FILES)
        self._directories = _directories(watch)
        self._before = _snapshot(watch)
        self._backups: dict[Path, str] = {}
        for number, (path, state) in enumerate(self._before.items()):
            if state.kind == "file":
                name = f"{number:05d}"
                copy = folder / _FILES / name
                shutil.copyfile(path, copy)
                copy.chmod(0o600)
                self._backups[path] = name

    def keep_login(self, email: str, stored: str) -> None:
        """Note an account login the migration wrote (`stored`: the text now in the keychain)."""
        self._logins.append(
            {"email": email, "sha256": hashlib.sha256(stored.encode("utf-8")).hexdigest()}
        )

    def finish(self, status: str) -> Path | None:
        """Write the list of changes; None, with nothing kept, when there was none."""
        after = _snapshot(self._watch)
        entries: list[dict[str, object]] = []
        for path in sorted({*self._before, *after}, key=str):
            before, now = self._before.get(path), after.get(path)
            if before == now:
                with contextlib.suppress(KeyError):
                    (self._folder / _FILES / self._backups.pop(path)).unlink()
                continue
            entries.append(
                {
                    "path": str(path),
                    "before": before.to_json() if before else None,
                    "after": now.to_json() if now else None,
                    "backup": self._backups.get(path),
                }
            )
        if not entries and not self._logins:
            shutil.rmtree(self._folder, ignore_errors=True)
            return None
        manifest = {
            "version": 1,
            "status": status,
            "entries": entries,
            "directories": sorted(str(directory) for directory in self._directories),
            "logins": self._logins,
        }
        _write_manifest(self._folder, manifest)
        return self._folder


@contextlib.contextmanager
def recording(root: Path, watch: Watch, stamp: str) -> Iterator[Journal]:
    """Record what the block inside changes; the list is written even when the block fails."""
    journal = Journal(root / stamp, watch)
    status = "failed"
    try:
        yield journal
        status = "done"
    finally:
        journal.finish(status)


def _write_manifest(folder: Path, manifest: Mapping[str, object]) -> None:
    target = folder / _MANIFEST
    staged = target.with_suffix(".tmp")
    staged.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    staged.chmod(0o600)
    staged.replace(target)


def _read_manifest(folder: Path) -> dict[str, object] | None:
    try:
        raw: object = json.loads((folder / _MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def _latest(root: Path) -> Path | None:
    for folder in sorted(root.glob("*"), reverse=True) if root.is_dir() else ():
        manifest = _read_manifest(folder)
        if manifest is not None and manifest.get("status") != _ROLLED_BACK:
            return folder
    return None


@dataclass(frozen=True)
class _Entry:
    path: Path
    before: State | None
    after: State | None
    backup: str | None


def _entries(manifest: Mapping[str, object]) -> list[_Entry]:
    raw = manifest.get("entries")
    found: list[_Entry] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        backup = item.get("backup")
        found.append(
            _Entry(
                Path(item["path"]),
                State.from_json(item.get("before")),
                State.from_json(item.get("after")),
                backup if isinstance(backup, str) else None,
            )
        )
    return found


def _logins(manifest: Mapping[str, object]) -> list[tuple[str, str]]:
    raw = manifest.get("logins")
    return [
        (item["email"], item["sha256"])
        for item in (raw if isinstance(raw, list) else [])
        if isinstance(item, dict)
        and isinstance(item.get("email"), str)
        and isinstance(item.get("sha256"), str)
    ]


def _directories_of(manifest: Mapping[str, object]) -> frozenset[Path]:
    raw = manifest.get("directories")
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(Path(item) for item in raw if isinstance(item, str))


def _remove(path: Path, existing: frozenset[Path]) -> None:
    path.unlink()
    # The folders the migration made go with its files, never the ones it found. Without the
    # list of those, none is touched.
    parent = path.parent
    while existing and parent not in existing:
        try:
            parent.rmdir()
        except OSError:
            return
        parent = parent.parent


def _restore(path: Path, before: State, copy: Path | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        if before.kind == "link":
            staged.symlink_to(before.value)
        elif copy is not None:
            shutil.copyfile(copy, staged)
            staged.chmod(before.mode)
        else:
            raise OSError(f"no copy of {path}")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _folder_of(root: Path, stamp: str | None) -> Path | None:
    """The folder of the migration called `stamp` (the latest one when none is named)."""
    if not stamp:
        return _latest(root)
    # A name, never a path: records are only looked for under `root`.
    return root / stamp if Path(stamp).name == stamp else None


def undoable(root: Path) -> str:
    """The name of the migration `undo` puts back by default; "" when there is none."""
    folder = _latest(root)
    return folder.name if folder is not None else ""


def undo(root: Path, stamp: str | None, store: AccountStore) -> Undone:
    """Put back what the migration `stamp` (the latest one by default) changed."""
    folder = _folder_of(root, stamp)
    manifest = _read_manifest(folder) if folder is not None else None
    if folder is None or manifest is None:
        raise UserFacingError(_NOT_FOUND if stamp else _NOTHING_TO_UNDO)
    if manifest.get("status") == _ROLLED_BACK:
        raise UserFacingError(_ALREADY_UNDONE)
    existing = _directories_of(manifest)
    restored, kept = 0, []
    for entry in reversed(_entries(manifest)):
        if _state(entry.path) != entry.after:
            kept.append(str(entry.path))
            continue
        if entry.before is None:
            _remove(entry.path, existing)
        else:
            copy = folder / _FILES / entry.backup if entry.backup else None
            _restore(entry.path, entry.before, copy)
        restored += 1
    removed, left = _undo_logins(_logins(manifest), store)
    _write_manifest(folder, {**manifest, "status": _ROLLED_BACK})
    return Undone(restored, tuple(kept), removed, left)


def _undo_logins(logins: list[tuple[str, str]], store: AccountStore) -> tuple[int, int]:
    """Take out the logins the migration wrote, unless they have been refreshed since."""
    removed = left = 0
    for email, digest in logins:
        current = store.backup_raw(email)
        if current is None:
            continue
        if hashlib.sha256(current.encode("utf-8")).hexdigest() == digest:
            store.delete_backup(email)
            removed += 1
        else:
            left += 1
    return removed, left
