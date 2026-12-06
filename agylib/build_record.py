"""What the hook self-test found about the agy build it judged last.

agy updates itself in the background, so the build on disk changes without notice. The record
names the build the self-test last judged and what it found: a build that passed is not judged
again, and a problem with a build is reported once.

[INPUT]
- agylib.paths::BUILD_RECORD_FILE (POS: 文件路径常量)
- agylib.state_file::read_object, replace_object (POS: 共享状态文件)
[OUTPUT]
- Build / identify: 一个 agy 构建的标识（可执行文件的大小与修改时间）
- Result: 自检结论
- BuildRecord: 记住最近一次自检的构建及其结论
[POS] agy 构建的自检记录。记住自检过的构建及其结论，使通过的构建不再检查、同一个问题只报一次。
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, NamedTuple

from agylib.paths import BUILD_RECORD_FILE
from agylib.state_file import read_object, replace_object

Result = Literal["passed", "failed"]


class Build(NamedTuple):
    """An agy build, told apart by its executable's size and modification time."""

    size: int
    mtime_ns: int


def identify(agy_bin: Path) -> Build | None:
    """The build at `agy_bin`; an update changes both numbers. None when it cannot be read."""
    try:
        stat = agy_bin.stat()
    except OSError:
        return None
    return Build(stat.st_size, stat.st_mtime_ns)


class BuildRecord:
    """The one build the self-test judged last, and what it found."""

    def __init__(self, path: Path = BUILD_RECORD_FILE) -> None:
        self._path = path

    def result_of(self, build: Build | None) -> Result | None:
        """What the self-test found for exactly `build`; None when it never judged this one."""
        if build is None:
            return None
        raw = read_object(self._path)
        if raw is None or raw.get("build") != list(build):
            return None
        result = raw.get("result")
        if result == "passed":
            return "passed"
        return "failed" if result == "failed" else None

    def save(self, build: Build, result: Result) -> None:
        """Remember `result` for `build`, forgetting any other build. Raises OSError on failure."""
        replace_object(self._path, {"build": list(build), "result": result})
