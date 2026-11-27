"""Cached discovery and resolution of OAuth desktop clients from the local `agy` binary.

[INPUT]
- agylib.paths::AGY_BIN, OAUTH_CLIENTS_CACHE (POS: 本地 agy 与 OAuth 缓存路径定位)
[OUTPUT]
- extract_oauth_clients_from_binary / resolve_oauth_clients / remember_working_oauth_client
[POS] 运行时 OAuth 客户端发现与缓存。通过分块流式扫描与指纹磁盘缓存避免冷启动反复读取百兆二进制。
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
import threading
from functools import cache
from pathlib import Path

from agylib.paths import AGY_BIN, OAUTH_CLIENTS_CACHE

_CLIENT_ID_PATTERN = re.compile(rb"[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com")
_CLIENT_SECRET_PATTERN = re.compile(rb"GOCSPX-[A-Za-z0-9_-]{28}")
_SCAN_CHUNK_BYTES = 4 * 1024 * 1024
_SCAN_OVERLAP_BYTES = 256

_OAUTH_CACHE_LOCK = threading.Lock()
_PREFERRED_LOCK = threading.Lock()
_PREFERRED_CLIENTS: dict[tuple[str, int, int], tuple[str, str]] = {}


def _env_oauth_clients() -> tuple[tuple[str, str], ...]:
    if raw_list := os.environ.get("AGY_OAUTH_CLIENTS", "").strip():
        with contextlib.suppress(ValueError):
            parsed: object = json.loads(raw_list)
            if isinstance(parsed, list):
                pairs: list[tuple[str, str]] = []
                for item in parsed:
                    if isinstance(item, list | tuple) and len(item) == 2:
                        cid, sec = str(item[0]).strip(), str(item[1]).strip()
                        if cid and sec:
                            pairs.append((cid, sec))
                if pairs:
                    return tuple(pairs)
    cid = os.environ.get("AGY_OAUTH_CLIENT_ID", "").strip()
    sec = os.environ.get("AGY_OAUTH_CLIENT_SECRET", "").strip()
    return ((cid, sec),) if cid and sec else ()


def _scan_binary_oauth(binary: Path) -> tuple[tuple[str, str], ...]:
    ids: list[str] = []
    seen_ids: set[str] = set()
    secrets: list[str] = []
    seen_secrets: set[str] = set()
    tail = b""
    try:
        with binary.open("rb") as handle:
            while True:
                chunk = handle.read(_SCAN_CHUNK_BYTES)
                if not chunk:
                    break
                window = tail + chunk
                for m in _CLIENT_ID_PATTERN.finditer(window):
                    val = m.group(0).decode("ascii")
                    if val not in seen_ids:
                        seen_ids.add(val)
                        ids.append(val)
                for m in _CLIENT_SECRET_PATTERN.finditer(window):
                    val = m.group(0).decode("ascii")
                    if val not in seen_secrets:
                        seen_secrets.add(val)
                        secrets.append(val)
                tail = window[-_SCAN_OVERLAP_BYTES:]
    except OSError:
        return ()
    return tuple((cid, sec) for cid in ids for sec in secrets)


@cache
def _extract_from_binary(path_str: str, size: int, mtime_ns: int) -> tuple[tuple[str, str], ...]:
    del size, mtime_ns
    return _scan_binary_oauth(Path(path_str))


def _prioritize_preferred(
    pairs: tuple[tuple[str, str], ...], preferred: tuple[str, str] | None
) -> tuple[tuple[str, str], ...]:
    if preferred is None or preferred not in pairs or pairs[0] == preferred:
        return pairs
    return (preferred, *(pair for pair in pairs if pair != preferred))


def _read_disk_cache(
    cache_path: Path, resolved_str: str, size: int, mtime_ns: int
) -> tuple[tuple[str, str], ...] | None:
    try:
        raw: object = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    if (
        raw.get("path") != resolved_str
        or raw.get("size") != size
        or raw.get("mtime_ns") != mtime_ns
    ):
        return None
    items = raw.get("clients")
    if not isinstance(items, list):
        return None
    pairs: list[tuple[str, str]] = []
    for item in items:
        if isinstance(item, list) and len(item) == 2:
            cid, sec = str(item[0]), str(item[1])
            if cid and sec:
                pairs.append((cid, sec))
    return tuple(pairs) if pairs else None


def _write_disk_cache(
    cache_path: Path,
    resolved_str: str,
    size: int,
    mtime_ns: int,
    pairs: tuple[tuple[str, str], ...],
) -> None:
    payload = {
        "path": resolved_str,
        "size": size,
        "mtime_ns": mtime_ns,
        "clients": [[cid, sec] for cid, sec in pairs],
    }
    encoded = json.dumps(payload, separators=(",", ":"))
    with _OAUTH_CACHE_LOCK, contextlib.suppress(OSError):
        cache_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, staged_name = tempfile.mkstemp(
            dir=cache_path.parent, prefix=".agy-oauth-", suffix=".tmp"
        )
        staged = Path(staged_name)
        try:
            with contextlib.suppress(OSError):
                staged.chmod(0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(encoded)
            staged.replace(cache_path)
            with contextlib.suppress(OSError):
                cache_path.chmod(0o600)
        except OSError:
            with contextlib.suppress(OSError):
                staged.unlink(missing_ok=True)


def extract_oauth_clients_from_binary(
    binary: Path, *, cache_path: Path | None = OAUTH_CLIENTS_CACHE
) -> tuple[tuple[str, str], ...]:
    """Read paired desktop OAuth client strings from disk cache or chunk-scanned `agy` binary."""
    try:
        stat = binary.stat()
    except OSError:
        return ()
    if not binary.is_file():
        return ()
    resolved_str = str(binary.resolve())
    fingerprint = (resolved_str, int(stat.st_size), int(stat.st_mtime_ns))
    if cache_path is not None:
        cached = _read_disk_cache(cache_path, *fingerprint)
        if cached:
            with _PREFERRED_LOCK:
                preferred = _PREFERRED_CLIENTS.get(fingerprint)
            return _prioritize_preferred(cached, preferred)
    extracted = _extract_from_binary(*fingerprint)
    if extracted and cache_path is not None:
        _write_disk_cache(cache_path, *fingerprint, extracted)
    with _PREFERRED_LOCK:
        preferred = _PREFERRED_CLIENTS.get(fingerprint)
    return _prioritize_preferred(extracted, preferred)


def _binary_candidates(agy_bin: Path | None = None) -> list[Path]:
    candidates: list[Path] = []
    if agy_bin is not None:
        candidates.append(agy_bin)
    candidates.append(AGY_BIN)
    if which := shutil.which("agy"):
        candidates.append(Path(which))
    return candidates


def remember_working_oauth_client(
    client_id: str,
    client_secret: str,
    agy_bin: Path | None = None,
    *,
    cache_path: Path | None = OAUTH_CLIENTS_CACHE,
) -> None:
    """Promote the OAuth pair that succeeded so future processes try it on the first request."""
    if not client_id or not client_secret or _env_oauth_clients():
        return
    preferred = (client_id, client_secret)
    for candidate in _binary_candidates(agy_bin):
        try:
            stat = candidate.stat()
        except OSError:
            continue
        if not candidate.is_file():
            continue
        resolved_str = str(candidate.resolve())
        fingerprint = (resolved_str, int(stat.st_size), int(stat.st_mtime_ns))
        with _PREFERRED_LOCK:
            _PREFERRED_CLIENTS[fingerprint] = preferred
        if cache_path is not None:
            current = _read_disk_cache(cache_path, *fingerprint)
            if current and preferred in current and current[0] != preferred:
                _write_disk_cache(
                    cache_path, *fingerprint, _prioritize_preferred(current, preferred)
                )
        return


def resolve_oauth_clients(
    agy_bin: Path | None = None, *, cache_path: Path | None = OAUTH_CLIENTS_CACHE
) -> tuple[tuple[str, str], ...]:
    """Resolve OAuth client credentials from env overrides or the installed `agy` binary."""
    if from_env := _env_oauth_clients():
        return from_env
    for candidate in _binary_candidates(agy_bin):
        if extracted := extract_oauth_clients_from_binary(candidate, cache_path=cache_path):
            return extracted
    return ()
