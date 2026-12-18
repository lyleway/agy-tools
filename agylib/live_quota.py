"""The quota agy reports about a running session, kept in the quota cache.

A supervised agy hands its status line the account, plan and quota it is showing. Folding that
into the cache means the account in use needs no probe of its own, and every reader of the
cache sees its numbers as fresh as agy does.

[INPUT]
- agylib.accounts::listed_as (POS: 账号与槽位仓库)
- agylib.argv::has_flag (POS: 命令行参数判定)
- agylib.hud_setting::is_enabled (POS: HUD 开关)
- agylib.paths::HUD_BIN, HUD_FILE, LIVE_DIR, QUOTA_CACHE, STATUSLINE_BIN (POS: 文件路径常量)
- agylib.quota::AccountQuota, Bucket, percent_of, reset_epoch (POS: 额度模型与解析)
- agylib.rendering::default_rendering (POS: 渲染模式默认值)
- agylib.settings_flag::lists_settings_flag (POS: agy 能力探测)
- agylib.statusline::install_helper, install_hud, status_line_settings (POS: 状态栏接管)
- agylib.usage_cache::updating (POS: 额度缓存)
[OUTPUT]
- LiveQuota: 让一次监管会话的状态栏载荷汇入额度缓存（不让滞后的载荷冲掉缓存里已知用尽的窗口），
  并备好这次运行的 `--settings`（用户没有自己的状态栏、也没关掉 HUD 时，带上 HUD）
- for_session: 为当前监管会话创建 LiveQuota，可令会话默认全屏渲染；不支持的平台返回 None
- quota_from_status: 状态栏载荷中的账号与额度
[POS] 会话实时额度。把 agy 在状态栏里给出的额度并入额度缓存，使正在使用的账号无需单独探测。
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from agylib.accounts import listed_as
from agylib.argv import has_flag
from agylib.hud_setting import is_enabled
from agylib.paths import HUD_BIN, HUD_FILE, LIVE_DIR, QUOTA_CACHE, STATUSLINE_BIN
from agylib.quota import AccountQuota, Bucket, percent_of, reset_epoch
from agylib.rendering import default_rendering
from agylib.settings_flag import lists_settings_flag
from agylib.statusline import install_helper, install_hud, status_line_settings
from agylib.usage_cache import updating

# agy's names for the four limits, and the bucket each fills.
_BUCKETS = {"gemini-weekly": "gw", "gemini-5h": "g5", "3p-weekly": "cw", "3p-5h": "c5"}
# The reset time agy gives a window nobody has used yet: there is nothing to count down to.
_UNUSED_WINDOW_RESET = "1970-01-01"
# Two reports name the end of one window within this many seconds of each other; the windows
# of one limit end hours apart.
_SAME_WINDOW_SECONDS = 60.0
_SYNC_INTERVAL_SECONDS = 10.0
_JOIN_TIMEOUT_SECONDS = 2.0
# A payload (or half-published one) left by a supervisor or helper that was killed.
_ABANDONED_AFTER_SECONDS = 24 * 3600


def _bucket(raw: object) -> Bucket | None:
    """One limit of the payload; None when it is absent or malformed."""
    if not isinstance(raw, dict):
        return None
    fraction, reset = raw.get("remaining_fraction"), raw.get("reset_time")
    if isinstance(fraction, bool) or not isinstance(fraction, int | float):
        return None
    if not 0 <= fraction <= 1:
        return None
    used = isinstance(reset, str) and not reset.startswith(_UNUSED_WINDOW_RESET)
    return Bucket(percent_of(fraction), reset if used and isinstance(reset, str) else "")


def model_label_from_status(text: str) -> str:
    """The selected model's display label in a status payload, or "" when none is reported."""
    try:
        status: object = json.loads(text)
    except ValueError:
        return ""
    if not isinstance(status, dict):
        return ""
    model = status.get("model")
    if not isinstance(model, dict):
        return ""
    for key in ("display_name", "id"):
        value = model.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def quota_from_status(text: str) -> tuple[str, AccountQuota] | None:
    """The account and its quota in a status payload; None unless it reports some limit.

    A limit the payload does not list is unknown, as in `agy usage`: an account may have no
    quota of one family at all (a trial plan lists Gemini only).
    """
    try:
        status: object = json.loads(text)
    except ValueError:
        return None
    if not isinstance(status, dict):
        return None
    email, limits = status.get("email"), status.get("quota")
    if not isinstance(email, str) or not email or not isinstance(limits, dict):
        return None
    reported = {key: _bucket(limits.get(name)) for name, key in _BUCKETS.items()}
    buckets = {key: bucket or Bucket() for key, bucket in reported.items()}
    if not any(reported.values()):
        return None
    plan = status.get("plan_tier")
    return email, AccountQuota("ok", buckets, tier_name=plan if isinstance(plan, str) else "")


def _not_older(reported: Bucket, held: Bucket | None, at: float) -> Bucket:
    """`reported`, unless it says more is left of a window than the cache knows is.

    agy's status line lags behind what the account used: once a limit has run out it keeps showing
    the window as unused, or with what was left before. A window gets nothing back before it ends,
    so a report that says so is older than the cache's figure, not newer.
    """
    if held is None or held.pct < 0 or reported.pct < 0:
        return reported
    ends = reset_epoch(held.reset)
    if ends is None or ends <= at:
        return reported  # the held window is over: what is reported belongs to the next one
    if not reported.reset:
        return held  # an unused window is no window yet, and the held one is still running
    reported_ends = reset_epoch(reported.reset)
    same_window = reported_ends is not None and abs(reported_ends - ends) <= _SAME_WINDOW_SECONDS
    return held if same_window and reported.pct > held.pct else reported


def _folded(reported: AccountQuota, known: AccountQuota | None, at: float) -> AccountQuota:
    """`reported` taken into what the cache knows.

    A status line never lists the models of a family, and it can be behind on a window.
    """
    if known is None:
        return reported
    buckets = {
        key: _not_older(bucket, known.buckets.get(key), at)
        for key, bucket in reported.buckets.items()
    }
    return replace(reported, buckets=buckets, members=known.members)


def _no_hud() -> None:
    return None


class LiveQuota:
    """One supervised session's status payloads, folded into the quota cache."""

    def __init__(
        self,
        *,
        helper: Path,
        live_file: Path,
        user_settings: Path | None,
        cache_path: Path,
        accounts: Callable[[], Sequence[str]],
        full_screen: bool = False,
        hud: Callable[[], Path | None] = _no_hud,
    ) -> None:
        """Only the `accounts` listed now are taken into the cache at `cache_path`.

        With `full_screen`, a run starts in full screen mode too, unless `user_settings` holds
        a rendering mode. `hud` names, each time agy is started, the HUD program that run shows
        below agy's status line, or None for no HUD.
        """
        self._helper = helper
        self._live_file = live_file
        self._user_settings = user_settings
        self._full_screen = full_screen
        self._hud = hud
        self._cache_path = cache_path
        self._lock = threading.Lock()
        self._synced_stamp = 0
        self._done = threading.Event()
        self._thread: threading.Thread | None = None
        self._accounts = accounts
        self._settings_flag: bool | None = None
        self._model_label = ""

    def wrap(self, agy_bin: Path, args: Sequence[str]) -> list[str]:
        """Arguments for a run of `agy_bin` whose status line feeds this object.

        What the agy before it reported is taken first, for the new one's reports replace it.
        The arguments are left alone when the caller chose its own `--settings`, when this agy
        does not offer the flag (asked once), or when the helper cannot be put in place: quota
        then comes from probes only, and a `full_screen` run starts as agy's settings say.
        """
        self.sync()
        if has_flag(args, "settings"):
            return list(args)
        if self._settings_flag is None:
            self._settings_flag = lists_settings_flag(agy_bin)
        if not self._settings_flag:
            return list(args)
        try:
            install_helper(self._helper)
            self._live_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError:
            return list(args)
        settings = status_line_settings(
            self._helper, self._live_file, self._user_settings, self._installed_hud()
        )
        if self._full_screen:
            settings.update(default_rendering(self._user_settings))
        return ["--settings", json.dumps(settings), *args]

    def _installed_hud(self) -> Path | None:
        """The HUD program this run shows, put in place; None when there is none.

        A HUD that cannot be written costs the session only the HUD: its payloads still arrive.
        """
        script = self._hud()
        if script is None:
            return None
        try:
            install_hud(script)
        except OSError:
            return None
        return script

    def start(self) -> None:
        """Keep the cache in step with the session until `finish`."""
        self._prune_abandoned()
        self._live_file.unlink(missing_ok=True)
        self._synced_stamp = 0
        self._model_label = ""
        self._done.clear()
        self._thread = threading.Thread(target=self._follow, name="live-quota", daemon=True)
        self._thread.start()

    def model_label(self) -> str:
        """The newest model display label in the session's status payload, or ""."""
        with self._lock:
            return self._model_label

    def finish(self) -> None:
        """Stop following, take what the session last reported, and tidy up."""
        self._done.set()
        if self._thread is not None:
            self._thread.join(_JOIN_TIMEOUT_SECONDS)
        self.sync()
        self._live_file.unlink(missing_ok=True)

    def sync(self) -> None:
        """Fold the newest payload into the cache, unless it was already or is not newer."""
        with self._lock:
            try:
                stamp = self._live_file.stat().st_mtime_ns
                if stamp == self._synced_stamp:
                    return
                text = self._live_file.read_text(encoding="utf-8")
            except OSError:
                return
            self._synced_stamp = stamp
            if label := model_label_from_status(text):
                self._model_label = label
            reported = quota_from_status(text)
            email = listed_as(self._accounts(), reported[0]) if reported else None
            if reported is None or email is None:
                return
            with updating(self._cache_path) as cache:
                entry, at = cache.get(email), stamp / 1e9
                if entry is not None and entry.latest.at >= at:
                    return
                cache.record(email, _folded(reported[1], cache.last_known().get(email), at), at)
                cache.save()

    def _follow(self) -> None:
        while not self._done.wait(_SYNC_INTERVAL_SECONDS):
            self.sync()

    def _prune_abandoned(self) -> None:
        cutoff = time.time() - _ABANDONED_AFTER_SECONDS
        for leftover in self._live_file.parent.glob("*"):
            try:
                if leftover.stat().st_mtime < cutoff:
                    leftover.unlink()
            except OSError:
                continue


def for_session(
    user_settings: Path | None,
    accounts: Callable[[], Sequence[str]],
    cache_path: Path = QUOTA_CACHE,
    *,
    live_dir: Path | None = LIVE_DIR,
    helper: Path = STATUSLINE_BIN,
    hud_bin: Path = HUD_BIN,
    hud_file: Path = HUD_FILE,
    full_screen: bool = False,
) -> LiveQuota | None:
    """The live quota of this process's session.

    None without a `live_dir`, and on Windows, where agy runs status lines through `cmd` and
    the helper is a POSIX shell script. With `full_screen` the session also starts in full
    screen mode, unless `user_settings` holds a rendering mode. The HUD program `hud_bin` is
    shown unless the user switched it off in `hud_file`.
    """
    if live_dir is None or sys.platform == "win32":
        return None
    return LiveQuota(
        helper=helper,
        hud=lambda: hud_bin if is_enabled(hud_file) else None,
        live_file=live_dir / f"{os.getpid()}.json",
        user_settings=user_settings,
        cache_path=cache_path,
        accounts=accounts,
        full_screen=full_screen,
    )
