"""Find and open the installed Antigravity desktop app on Windows."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from pathlib import Path

from agylib.errors import UserFacingError

_EXE_NAME = "Antigravity.exe"
_APP_PATH = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Antigravity.exe"


def _usual_locations() -> Iterable[Path]:
    for variable, folders in (
        ("LOCALAPPDATA", ("Programs", "Antigravity")),
        ("ProgramW6432", ("Antigravity",)),
        ("ProgramFiles", ("Antigravity",)),
        ("ProgramFiles(x86)", ("Antigravity",)),
    ):
        directory = os.environ.get(variable)
        if directory:
            yield Path(directory).joinpath(*folders, _EXE_NAME)


def _registered_locations() -> Iterable[Path]:
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, _APP_PATH, 0, winreg.KEY_READ | view) as key:
                    value, _ = winreg.QueryValueEx(key, "")
            except OSError:
                continue
            if isinstance(value, str) and value.strip():
                yield Path(os.path.expandvars(value.strip().strip('"')))


def installed_app() -> Path | None:
    if sys.platform != "win32":
        return None

    for locations in (_usual_locations(), _registered_locations()):
        for path in locations:
            if (
                path.is_absolute()
                and path.name.casefold() == _EXE_NAME.casefold()
                and path.is_file()
            ):
                return path
    return None


def open_app() -> None:
    if sys.platform != "win32":
        raise UserFacingError("这个入口仅用于 Windows 版 Antigravity")
    application = installed_app()
    if application is None:
        raise UserFacingError("没有找到 Antigravity 桌面版，请确认它已安装")
    try:
        os.startfile(str(application), "open", cwd=str(application.parent))
    except OSError as exc:
        raise UserFacingError("无法打开 Antigravity 桌面版，请从开始菜单打开", str(exc)) from exc
