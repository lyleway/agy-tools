"""Which models each account may select, as `agy models` lists them for that account.

The lists differ between accounts: one that has Gemini 4 offers ids the others reject, and agy
refuses to start with an id its account does not list. A session may therefore only move to an
account whose list contains the session's model.

[INPUT]
- agylib.backoff::retry_delay (POS: 失败退避)
- agylib.paths::MODELS_CACHE (POS: 文件路径常量)
[OUTPUT]
- ModelCatalog: 按账号查询、记录、合并与保存模型清单
- parse_models: 解析 agy models 的输出
- Model: 模型 id 与显示名
[POS] 每账号模型清单。记录每个账号可选的模型（agy models 的结果）、取得时间与失败退避，并落盘缓存。
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agylib.backoff import retry_delay
from agylib.paths import MODELS_CACHE

# Lists change rarely (a new model family, a plan change), so one fetch a day is plenty. A failed
# fetch is retried sooner, on the shared backoff curve.
CATALOG_TTL_SECONDS = 24 * 3600


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    tag: str = ""

    def to_json(self) -> dict[str, str]:
        data = {"id": self.id, "name": self.name}
        if self.tag:
            data["tag"] = self.tag
        return data


@dataclass(frozen=True)
class Listing:
    """What one account offered, and when it was last asked."""

    at: float  # when the newest attempt finished
    models: tuple[Model, ...] = ()  # from the newest successful attempt, kept while later ones fail
    failures: int = 0  # consecutive attempts that produced no list, the newest included
    default_model: str = ""  # server-chosen default agent model id


def parse_models(output: str, tags: Mapping[str, str] | None = None) -> list[Model]:
    """Models from `agy models`: one `id<TAB>display name` per line."""
    models: list[Model] = []
    for line in output.splitlines():
        model_id, _, name = line.partition("\t")
        mid = model_id.strip()
        if mid and name.strip():
            tag = tags.get(mid, "") if tags else ""
            models.append(Model(mid, name.strip(), tag))
    return models


def _model_from_json(obj: object) -> Model | None:
    if not isinstance(obj, dict):
        return None
    model_id, name = obj.get("id"), obj.get("name")
    if not (isinstance(model_id, str) and isinstance(name, str)):
        return None
    tag = obj.get("tag")
    return Model(model_id, name, tag if isinstance(tag, str) else "")


def _listing_from_json(obj: object) -> Listing | None:
    if not isinstance(obj, dict):
        return None
    at, items = obj.get("at"), obj.get("models")
    if isinstance(at, bool) or not isinstance(at, int | float) or not isinstance(items, list):
        return None
    models = tuple(model for item in items if (model := _model_from_json(item)) is not None)
    failures = obj.get("failures", 0)
    if isinstance(failures, bool) or not isinstance(failures, int) or failures < 0:
        return None
    default_model = obj.get("default_model")
    default_str = default_model if isinstance(default_model, str) else ""
    # A listing is either a list that worked or an attempt that did not; anything else is damage.
    return Listing(float(at), models, failures, default_str) if models or failures else None


def _listing_to_json(listing: Listing) -> dict[str, object]:
    data: dict[str, object] = {"at": listing.at, "models": [m.to_json() for m in listing.models]}
    if listing.failures:
        data["failures"] = listing.failures
    if listing.default_model:
        data["default_model"] = listing.default_model
    return data


class ModelCatalog:
    """Listings by account email, persisted as one JSON file.

    Writers hold the keychain slot lock, so there is at most one at a time.
    """

    def __init__(
        self,
        listings: Mapping[str, Listing] | None = None,
        path: Path = MODELS_CACHE,
        *,
        disk_stamp: tuple[int, int] | None = None,
    ) -> None:
        self._listings = dict(listings or {})
        self._path = path
        self._disk_stamp = disk_stamp

    @classmethod
    def load(cls, path: Path = MODELS_CACHE) -> ModelCatalog:
        """The saved catalog; a missing or unreadable file gives an empty one.

        Listings that fail validation are dropped one by one, not the whole file.
        """
        try:
            st = path.stat()
            stamp: tuple[int, int] | None = (int(st.st_mtime_ns), int(st.st_size))
            content: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls(path=path)
        raw = content.get("accounts") if isinstance(content, dict) else None
        listings: dict[str, Listing] = {}
        if isinstance(raw, dict):
            for email, item in raw.items():
                listing = _listing_from_json(item)
                if isinstance(email, str) and listing is not None:
                    listings[email] = listing
        return cls(listings, path, disk_stamp=stamp)

    @property
    def path(self) -> Path:
        return self._path

    def models(self, email: str) -> tuple[Model, ...] | None:
        """The models `email` may select; None while they are unknown."""
        listing = self._listings.get(email)
        return listing.models if listing is not None and listing.models else None

    def default_model(self, email: str) -> str:
        """The server-assigned default model id for `email`, or "" when unknown."""
        listing = self._listings.get(email)
        return listing.default_model if listing is not None else ""

    def find(self, email: str, model_id: str) -> Model | None:
        """`model_id` as `email` lists it, or None when it does not (or is unknown)."""
        return next((m for m in self.models(email) or () if m.id == model_id), None)

    def offers(self, email: str, model_id: str) -> bool:
        return self.find(email, model_id) is not None

    def needs_fetch(self, email: str, now: float) -> bool:
        """Whether `email`'s list is missing or has outlived its lifetime."""
        listing = self._listings.get(email)
        if listing is None or listing.at > now:
            return True  # dated in the future: the clock was set back, so the age is meaningless
        lifetime = retry_delay(listing.failures) if listing.failures else CATALOG_TTL_SECONDS
        return now - listing.at >= lifetime

    def record(
        self, email: str, models: Sequence[Model] | None, at: float, default_model: str = ""
    ) -> None:
        """Remember a fetch; `models` is None or empty when it produced no list.

        A failed fetch keeps the older list, which still describes the account better than none,
        and lengthens the wait before the next attempt; a list that worked resets it.
        """
        if models:
            self._listings[email] = Listing(at, tuple(models), default_model=default_model)
            return
        previous = self._listings.get(email)
        self._listings[email] = Listing(
            at,
            previous.models if previous else (),
            (previous.failures if previous else 0) + 1,
            previous.default_model if previous else "",
        )

    def absorb(self, other: ModelCatalog) -> None:
        """Take over what another process learned since this catalog was loaded."""
        for email, listing in other._listings.items():
            mine = self._listings.get(email)
            if mine is None or listing.at > mine.at:
                self._listings[email] = listing

    def absorb_disk_changes(self) -> None:
        """Reload and merge external disk updates only if the file stat changed."""
        try:
            st = self._path.stat()
            stamp = (int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            return
        if stamp == self._disk_stamp:
            return
        disk = ModelCatalog.load(self._path)
        self.absorb(disk)
        self._disk_stamp = disk._disk_stamp

    def retain(self, accounts: Iterable[str]) -> None:
        """Forget accounts that are no longer configured."""
        keep = set(accounts)
        self._listings = {e: listing for e, listing in self._listings.items() if e in keep}

    def save(self) -> None:
        """Atomic replace, so a concurrent reader never sees a half-written file.

        A catalog that cannot be written only costs the next run a fetch, so errors are dropped.
        """
        payload = {"accounts": {e: _listing_to_json(item) for e, item in self._listings.items()}}
        with contextlib.suppress(OSError):
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_name(f".{self._path.name}.{os.getpid()}.tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(self._path)
            st = self._path.stat()
            self._disk_stamp = (int(st.st_mtime_ns), int(st.st_size))
