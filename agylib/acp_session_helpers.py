"""Pure helpers for ACP session management: config extraction, prompts, files, quota detection.

[INPUT]
- 无外部 agylib 状态依赖，纯数据变换与只读工作区文件扫描
[OUTPUT]
- ConfigState / config_state_from_payload / merge_config_options
- is_quota_error_chunk / build_prompt_blocks / list_workspace_files
[POS] ACP 会话纯函数工具。提取模型/思考深度/权限模式配置、识别 429 额度片段、
      构造多模态请求块与扫描工作区文件。
"""

from __future__ import annotations

import base64
import mimetypes
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agylib.acp_client import JsonDict

_QUOTA_CHUNK_RE = re.compile(
    r"(?:RESOURCE_EXHAUSTED|Individual quota reached|model_capacity_exhausted|code\s*429)",
    re.IGNORECASE,
)

_IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "target",
        "dist",
        "build",
        ".next",
        ".turbo",
    }
)
_MAX_SCANNED_FILES = 4000
_MAX_TEXT_ATTACHMENT_BYTES = 128 * 1024
_MAX_IMAGE_ATTACHMENT_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class ConfigState:
    """Normalized selectable configuration extracted from ACP session payloads."""

    model: str = ""
    thought_level: str = ""
    permission_mode: str = ""
    available_models: list[JsonDict] = field(default_factory=list)
    thought_levels: list[JsonDict] = field(default_factory=list)
    available_modes: list[JsonDict] = field(default_factory=list)


def is_quota_error_chunk(text: str) -> bool:
    """Return True when an `agent_message_chunk` is agy's raw 429 quota banner."""
    return bool(text and _QUOTA_CHUNK_RE.search(text))


def _normalize_options(raw: object) -> list[JsonDict]:
    if not isinstance(raw, list):
        return []
    items: list[JsonDict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        value = item.get("value")
        name = item.get("name")
        if not isinstance(value, str) or not isinstance(name, str):
            continue
        entry: JsonDict = {"value": value, "name": name}
        desc = item.get("description")
        if isinstance(desc, str) and desc:
            entry["description"] = desc
        items.append(entry)
    return items


def _normalize_modes(modes_obj: object) -> tuple[str, list[JsonDict]]:
    if not isinstance(modes_obj, dict):
        return ("", [])
    current = modes_obj.get("currentModeId")
    current_str = current if isinstance(current, str) else ""
    raw_list = modes_obj.get("availableModes")
    items: list[JsonDict] = []
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            name = item.get("name")
            if isinstance(mid, str) and isinstance(name, str):
                entry: JsonDict = {"id": mid, "name": name}
                desc = item.get("description")
                if isinstance(desc, str) and desc:
                    entry["description"] = desc
                items.append(entry)
    return (current_str, items)


def config_state_from_payload(
    config_options: object, modes: object = None, previous: ConfigState | None = None
) -> ConfigState:
    """Extract active model, thought level, permission mode, and option lists."""
    base = previous or ConfigState()
    model = base.model
    thought_level = base.thought_level
    permission_mode = base.permission_mode
    models = list(base.available_models)
    thoughts = list(base.thought_levels)
    available_modes = list(base.available_modes)

    if modes is not None:
        mode_id, mode_list = _normalize_modes(modes)
        if mode_id:
            permission_mode = mode_id
        if mode_list:
            available_modes = mode_list

    if isinstance(config_options, list):
        for option in config_options:
            if not isinstance(option, dict):
                continue
            cid = option.get("id")
            current = option.get("currentValue")
            options = _normalize_options(option.get("options"))
            if cid == "model":
                if isinstance(current, str):
                    model = current
                if options:
                    models = options
            elif cid == "thought_level":
                if isinstance(current, str):
                    thought_level = current
                if options:
                    thoughts = options
            elif cid == "mode":
                if isinstance(current, str):
                    permission_mode = current
                if options and not available_modes:
                    available_modes = [
                        {"id": item["value"], "name": item["name"]} for item in options
                    ]

    return ConfigState(
        model=model,
        thought_level=thought_level,
        permission_mode=permission_mode,
        available_models=models,
        thought_levels=thoughts,
        available_modes=available_modes,
    )


def build_prompt_blocks(
    text: str, attachments: object, cwd: Path
) -> list[JsonDict]:
    """Assemble standard ACP ContentBlock objects for `session/prompt`."""
    blocks: list[JsonDict] = []
    if text:
        blocks.append({"type": "text", "text": text})

    if not isinstance(attachments, list):
        return blocks

    for item in attachments:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind == "image":
            block = _image_block(item, cwd)
            if block is not None:
                blocks.append(block)
        elif kind == "file":
            blocks.extend(_file_blocks(item, cwd))
    return blocks


def _resolve_attachment_path(raw_path: object, cwd: Path) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    candidate = Path(raw_path.strip())
    if not candidate.is_absolute():
        candidate = cwd / candidate
    return candidate


def _image_block(item: dict[object, object], cwd: Path) -> JsonDict | None:
    mime = str(item.get("mime_type") or "").strip()
    data = item.get("data_base64")
    if isinstance(data, str) and data and mime.startswith("image/"):
        return {"type": "image", "mimeType": mime, "data": data}
    path = _resolve_attachment_path(item.get("path"), cwd)
    if path is None or not path.is_file():
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if not raw or len(raw) > _MAX_IMAGE_ATTACHMENT_BYTES:
        return None
    guessed, _ = mimetypes.guess_type(path.name)
    effective_mime = mime or guessed or "image/png"
    if not effective_mime.startswith("image/"):
        return None
    return {
        "type": "image",
        "mimeType": effective_mime,
        "data": base64.b64encode(raw).decode("ascii"),
    }


def _file_blocks(item: dict[object, object], cwd: Path) -> list[JsonDict]:
    path = _resolve_attachment_path(item.get("path"), cwd)
    if path is None:
        return []
    label = str(item.get("name") or path.name)
    try:
        rel = path.resolve().relative_to(cwd.resolve()).as_posix()
    except ValueError:
        rel = str(path)

    if path.is_file():
        try:
            size = path.stat().st_size
            if size <= _MAX_TEXT_ATTACHMENT_BYTES:
                content = path.read_bytes()
                if b"\x00" not in content:
                    text = content.decode("utf-8", errors="replace")
                    guessed, _ = mimetypes.guess_type(path.name)
                    return [
                        {
                            "type": "resource",
                            "resource": {
                                "uri": path.resolve().as_uri(),
                                "mimeType": guessed or "text/plain",
                                "text": text,
                            },
                        }
                    ]
        except OSError:
            pass
    return [{"type": "text", "text": f"@{rel or label}"}]


def list_workspace_files(
    cwd: Path,
    query: str,
    limit: int = 40,
    *,
    should_abort: Callable[[], bool] | None = None,
) -> list[JsonDict]:
    """Scan `cwd` up to a safe cap and rank files/directories matching `query`."""
    if not cwd.is_dir() or limit <= 0:
        return []

    needle = query.strip().lower()
    scored: list[tuple[int, int, str, JsonDict]] = []
    scanned = 0
    root_str = str(cwd)

    for dirpath, dirnames, filenames in os.walk(root_str, topdown=True, followlinks=False):
        if should_abort is not None and should_abort():
            return []
        show_hidden = needle.startswith(".")
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _IGNORED_DIRS and (show_hidden or not d.startswith("."))
        )
        rel_dir = os.path.relpath(dirpath, root_str)
        prefix = "" if rel_dir == "." else rel_dir.replace(os.sep, "/") + "/"

        for name in sorted(filenames):
            if should_abort is not None and should_abort():
                return []
            scanned += 1
            if scanned > _MAX_SCANNED_FILES:
                break
            rel_path = f"{prefix}{name}"
            if needle:
                low_name = name.lower()
                low_rel = rel_path.lower()
                if low_name.startswith(needle):
                    rank = 0
                elif needle in low_name:
                    rank = 1
                elif needle in low_rel:
                    rank = 2
                else:
                    continue
            else:
                rank = 0 if prefix == "" else 1
            ext = Path(name).suffix.lstrip(".")
            scored.append(
                (
                    rank,
                    len(rel_path),
                    rel_path,
                    {"path": rel_path, "name": name, "ext": ext, "is_dir": False},
                )
            )
        if scanned > _MAX_SCANNED_FILES:
            break

    scored.sort(key=lambda row: (row[0], row[1], row[2]))
    return [row[3] for row in scored[:limit]]
