"""Quota reports that tests of account choice share."""

from __future__ import annotations

from agylib.quota import AccountQuota, Bucket


def ok(gw: int = 100, g5: int = 100, cw: int = 100, c5: int = 100) -> AccountQuota:
    buckets = {"gw": Bucket(gw), "g5": Bucket(g5), "cw": Bucket(cw), "c5": Bucket(c5)}
    return AccountQuota("ok", buckets)
