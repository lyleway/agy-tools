"""Quota reports that tests of account choice share."""

from __future__ import annotations

from datetime import datetime, timezone

from agylib.quota import AccountQuota, Bucket


def ok(gw: int = 100, g5: int = 100, cw: int = 100, c5: int = 100) -> AccountQuota:
    buckets = {"gw": Bucket(gw), "g5": Bucket(g5), "cw": Bucket(cw), "c5": Bucket(c5)}
    return AccountQuota("ok", buckets)


def with_resets(now: float, **figures: tuple[int, float | None]) -> AccountQuota:
    """A quota report whose named buckets are `(pct, hours until reset)`; None keeps no reset."""
    buckets: dict[str, Bucket] = {}
    for key, (pct, hours) in figures.items():
        reset = ""
        if hours is not None:
            moment = datetime.fromtimestamp(now + hours * 3600.0, timezone.utc)
            reset = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
        buckets[key] = Bucket(pct, reset)
    return AccountQuota("ok", buckets)
