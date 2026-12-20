"""What each conversation database said when it was last read, kept so the next look is quick.

Reading a long conversation takes a moment and agy's databases only grow, so the sums of each one
are kept in one small file together with the stamp of the database they came from. The file is
never trusted past what it says: a stamp that differs, a layout from another version or an entry
that does not read cleanly all mean "read that database again", never "use what is left".

[INPUT]
- agylib.stats_records::ModelName (POS: 用量记录的含义)
- agylib.stats_scan::Row (POS: 对话库的读取)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- Entry: 一个对话库上次读出的结果
- Ledger: 全部对话库的结果与已知的模型名
- load_ledger / save_ledger: 读取、整体替换保存的账本文件
[POS] 用量账本。让统计只重读变过的对话库，而不是每次从头读起。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from agylib.state_file import read_object, replace_object
from agylib.stats_records import ModelName
from agylib.stats_scan import Row

# Bumped whenever the way databases are summed changes, so older sums are read again.
LEDGER_VERSION = 2
_ROW_WIDTH = 11


@dataclass(frozen=True, slots=True)
class Entry:
    # "cli" or "desktop": which of agy's two data folders the database is in.
    source: str
    stamp: str
    rows: tuple[Row, ...]
    damaged: int
    # False when the database is not a layout this code knows (it holds no rows then).
    readable: bool


@dataclass(slots=True)
class Ledger:
    # By the database's path.
    entries: dict[str, Entry] = field(default_factory=dict)
    models: dict[int, ModelName] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        return {
            "version": LEDGER_VERSION,
            "models": {str(model): [name.label, name.key] for model, name in self.models.items()},
            "databases": {
                path: {
                    "source": entry.source,
                    "stamp": entry.stamp,
                    "rows": [list(row) for row in entry.rows],
                    "damaged": entry.damaged,
                    "readable": entry.readable,
                }
                for path, entry in self.entries.items()
            },
        }


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _row(raw: object) -> Row | None:
    if isinstance(raw, list) and len(raw) == _ROW_WIDTH and all(map(_is_count, raw)):
        return (*raw,)
    return None


def _entry(raw: object) -> Entry | None:
    if not isinstance(raw, dict):
        return None
    source, stamp, rows = raw.get("source"), raw.get("stamp"), raw.get("rows")
    damaged, readable = raw.get("damaged"), raw.get("readable")
    if not (
        isinstance(source, str)
        and isinstance(stamp, str)
        and isinstance(rows, list)
        and isinstance(damaged, int)
        and _is_count(damaged)
        and isinstance(readable, bool)
    ):
        return None
    parsed = [_row(item) for item in rows]
    if any(row is None for row in parsed):
        return None
    return Entry(source, stamp, tuple(row for row in parsed if row is not None), damaged, readable)


def _models(raw: object) -> dict[int, ModelName]:
    models: dict[int, ModelName] = {}
    if isinstance(raw, dict):
        for number, name in raw.items():
            if (
                number.isdigit()
                and isinstance(name, list)
                and len(name) == 2
                and all(isinstance(part, str) for part in name)
            ):
                models[int(number)] = ModelName(name[0], name[1])
    return models


def load_ledger(path: Path) -> Ledger:
    """The ledger in `path`; an empty one when it is missing, damaged or of another version.

    An entry that does not read cleanly is left out, so its database is read again.
    """
    raw = read_object(path)
    if raw is None or raw.get("version") != LEDGER_VERSION:
        return Ledger()
    databases = raw.get("databases")
    entries: dict[str, Entry] = {}
    if isinstance(databases, Mapping):
        for key, item in databases.items():
            if isinstance(key, str) and (entry := _entry(item)) is not None:
                entries[key] = entry
    return Ledger(entries, _models(raw.get("models")))


def save_ledger(path: Path, ledger: Ledger) -> None:
    """Replace the file with `ledger` in one step. Raises OSError when it cannot."""
    replace_object(path, ledger.to_json())
