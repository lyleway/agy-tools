"""Windows process snapshot, LockFileEx, and Win32 process tree primitives.

[INPUT]
- agylib._platform.contracts::ProcessRow (POS: 平台契约)
[OUTPUT]
- WinFileLock: 基于 LockFileEx 的共享与独占非阻塞文件锁
- descendants / detached_children / live_pids: 一个进程的全部后代、不与它共用控制台的直接子进程、
  仍存活的进程
- reap: 先短暂等一批进程自行退出，仍在的强制结束并等它们消失
- ps_status_rows / ps_ancestor_row: 进程表与单个进程的父进程、控制台宿主、启动时间、命令行
[POS] Windows 进程与锁后端。基于 Toolhelp32、LockFileEx 与 Win32 句柄操作。
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as wt
import importlib
import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from functools import cache
from typing import IO

from agylib._platform.contracts import ProcessRow

_TH32CS_SNAPPROCESS = 0x00000002
_LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
_LOCKFILE_EXCLUSIVE_LOCK = 0x00000002
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SYNCHRONIZE = 0x00100000
_WAIT_TIMEOUT = 0x00000102
_MAX_PATH = 260
_PROCESS_CONSOLE_HOST_PROCESS = 49
_PROCESS_COMMAND_LINE_INFO = 60
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1 & (2**64 - 1)).value


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wt.DWORD),
        ("OffsetHigh", wt.DWORD),
        ("hEvent", wt.HANDLE),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * _MAX_PATH),
    ]


class _UnicodeString(ctypes.Structure):
    _fields_ = [
        ("Length", wt.USHORT),
        ("MaximumLength", wt.USHORT),
        ("Buffer", wt.LPWSTR),
    ]


@cache
def _k32() -> ctypes.CDLL:
    win_dll = getattr(ctypes, "WinDLL")  # noqa: B009
    dll: ctypes.CDLL = win_dll("kernel32", use_last_error=True)
    dll.LockFileEx.argtypes = [
        wt.HANDLE,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    dll.LockFileEx.restype = wt.BOOL
    dll.UnlockFileEx.argtypes = [
        wt.HANDLE,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    dll.UnlockFileEx.restype = wt.BOOL
    dll.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    dll.CreateToolhelp32Snapshot.restype = wt.HANDLE
    dll.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    dll.Process32FirstW.restype = wt.BOOL
    dll.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    dll.Process32NextW.restype = wt.BOOL
    dll.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    dll.OpenProcess.restype = wt.HANDLE
    dll.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    dll.WaitForSingleObject.restype = wt.DWORD
    dll.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
    dll.TerminateProcess.restype = wt.BOOL
    dll.CloseHandle.argtypes = [wt.HANDLE]
    dll.CloseHandle.restype = wt.BOOL
    dll.GetProcessTimes.argtypes = [
        wt.HANDLE,
        ctypes.POINTER(wt.FILETIME),
        ctypes.POINTER(wt.FILETIME),
        ctypes.POINTER(wt.FILETIME),
        ctypes.POINTER(wt.FILETIME),
    ]
    dll.GetProcessTimes.restype = wt.BOOL
    return dll


@cache
def _ntdll() -> ctypes.CDLL:
    win_dll = getattr(ctypes, "WinDLL")  # noqa: B009
    dll: ctypes.CDLL = win_dll("ntdll", use_last_error=False)
    dll.NtQueryInformationProcess.argtypes = [
        wt.HANDLE,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    ]
    dll.NtQueryInformationProcess.restype = ctypes.c_long
    return dll


@cache
def _shell32() -> ctypes.CDLL:
    win_dll = getattr(ctypes, "WinDLL")  # noqa: B009
    dll: ctypes.CDLL = win_dll("shell32", use_last_error=True)
    dll.CommandLineToArgvW.argtypes = [wt.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    dll.CommandLineToArgvW.restype = ctypes.POINTER(wt.LPWSTR)
    return dll


def _osfhandle(fd: int) -> int:
    msvcrt = importlib.import_module("msvcrt")
    return int(msvcrt.get_osfhandle(fd))


class WinFileLock:
    """Shared/exclusive non-blocking byte-range lock backed by `LockFileEx`."""

    def try_lock(self, handle: IO[str], *, exclusive: bool) -> bool:
        if sys.platform != "win32":
            raise RuntimeError("WinFileLock is only available on Windows")
        flags = _LOCKFILE_FAIL_IMMEDIATELY | (_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0)
        ov = _OVERLAPPED()
        osf = _osfhandle(handle.fileno())
        return bool(_k32().LockFileEx(osf, flags, 0, 1, 0, ctypes.byref(ov)))

    def unlock(self, handle: IO[str]) -> None:
        if sys.platform != "win32":
            raise RuntimeError("WinFileLock is only available on Windows")
        ov = _OVERLAPPED()
        osf = _osfhandle(handle.fileno())
        _k32().UnlockFileEx(osf, 0, 1, 0, ctypes.byref(ov))


def _snapshot() -> list[tuple[int, int, str]]:
    if sys.platform != "win32":
        return []
    k32 = _k32()
    snap = k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap == _INVALID_HANDLE_VALUE or not snap:
        return []
    rows: list[tuple[int, int, str]] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not k32.Process32FirstW(snap, ctypes.byref(entry)):
            return []
        while True:
            rows.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID), entry.szExeFile))
            if not k32.Process32NextW(snap, ctypes.byref(entry)):
                break
    finally:
        k32.CloseHandle(snap)
    return rows


def _process_created_at(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    k32 = _k32()
    handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        ct, et, kt, ut = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        ok = k32.GetProcessTimes(
            handle, ctypes.byref(ct), ctypes.byref(et), ctypes.byref(kt), ctypes.byref(ut)
        )
        if not ok:
            return None
        return (int(ct.dwHighDateTime) << 32) | int(ct.dwLowDateTime)
    finally:
        k32.CloseHandle(handle)


def _alive(pid: int) -> bool:
    if sys.platform != "win32" or pid <= 0:
        return False
    k32 = _k32()
    handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION | _SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        return bool(k32.WaitForSingleObject(handle, 0) == _WAIT_TIMEOUT)
    finally:
        k32.CloseHandle(handle)


def _console_host_of(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    k32 = _k32()
    handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        val = ctypes.c_size_t(0)
        ret_len = ctypes.c_ulong(0)
        status = _ntdll().NtQueryInformationProcess(
            handle,
            _PROCESS_CONSOLE_HOST_PROCESS,
            ctypes.byref(val),
            ctypes.sizeof(val),
            ctypes.byref(ret_len),
        )
        if status != 0:
            return None
        return int(val.value) & ~0x3
    finally:
        k32.CloseHandle(handle)


def _cmdline_argv(pid: int, fallback_exe: str) -> tuple[str, ...]:
    if sys.platform != "win32":
        return (fallback_exe,) if fallback_exe else ()
    k32 = _k32()
    ntdll = _ntdll()
    handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return (fallback_exe,) if fallback_exe else ()
    try:
        need = ctypes.c_ulong(0)
        ntdll.NtQueryInformationProcess(
            handle, _PROCESS_COMMAND_LINE_INFO, None, 0, ctypes.byref(need)
        )
        size = max(int(need.value), 512)
        buf = (ctypes.c_ubyte * size)()
        status = ntdll.NtQueryInformationProcess(
            handle, _PROCESS_COMMAND_LINE_INFO, buf, size, ctypes.byref(need)
        )
        if status != 0:
            return (fallback_exe,) if fallback_exe else ()
        ustr = ctypes.cast(buf, ctypes.POINTER(_UnicodeString)).contents
        cmdline = ustr.Buffer or ""
        if not cmdline.strip():
            return (fallback_exe,) if fallback_exe else ()
        argc = ctypes.c_int(0)
        argv_ptr = _shell32().CommandLineToArgvW(cmdline, ctypes.byref(argc))
        if not argv_ptr:
            return (fallback_exe,) if fallback_exe else ()
        try:
            return tuple(argv_ptr[i] for i in range(argc.value) if argv_ptr[i] is not None)
        finally:
            k32.LocalFree(argv_ptr)
    finally:
        k32.CloseHandle(handle)


def descendants(root: int) -> list[int]:
    rows = _snapshot()
    root_created = _process_created_at(root)
    children: dict[int, list[int]] = defaultdict(list)
    for pid, ppid, _exe in rows:
        if pid != root and ppid > 0:
            children[ppid].append(pid)
    found: list[int] = []
    frontier = [root]
    seen = {root}
    while frontier:
        next_level: list[int] = []
        for parent in frontier:
            for child in children.get(parent, []):
                if child in seen:
                    continue
                if root_created is not None:
                    child_created = _process_created_at(child)
                    if child_created is not None and child_created < root_created:
                        continue
                seen.add(child)
                next_level.append(child)
        found.extend(next_level)
        frontier = next_level
    return found[::-1]


def detached_children(parent: int) -> set[int]:
    parent_host = _console_host_of(parent)
    parent_created = _process_created_at(parent)
    found: set[int] = set()
    for pid, ppid, _exe in _snapshot():
        if ppid != parent or not _alive(pid):
            continue
        if parent_created is not None:
            child_created = _process_created_at(pid)
            if child_created is not None and child_created < parent_created:
                continue
        child_host = _console_host_of(pid)
        if child_host is None or child_host == 0 or (parent_host and child_host != parent_host):
            found.add(pid)
    return found


def live_pids(pids: Iterable[int]) -> set[int]:
    return {pid for pid in pids if pid > 0 and _alive(pid)}


def reap(pids: Iterable[int], grace_seconds: float) -> None:
    if sys.platform != "win32":
        return
    k32 = _k32()
    alive = [pid for pid in pids if _alive(pid)]
    deadline = time.monotonic() + min(grace_seconds, 0.25)
    while alive and time.monotonic() < deadline:
        time.sleep(0.05)
        alive = [pid for pid in alive if _alive(pid)]
    handles: list[wt.HANDLE] = []
    try:
        for pid in alive:
            with contextlib.suppress(OSError):
                handle = k32.OpenProcess(_PROCESS_TERMINATE | _SYNCHRONIZE, False, pid)
                if handle:
                    k32.TerminateProcess(handle, 1)
                    handles.append(handle)
        # TerminateProcess is asynchronous on Win32; wait for handles so live_pids sees them gone.
        for handle in handles:
            k32.WaitForSingleObject(handle, 1000)
    finally:
        for handle in handles:
            with contextlib.suppress(OSError):
                k32.CloseHandle(handle)


def ps_status_rows(_timeout: float) -> dict[int, ProcessRow]:
    rows: dict[int, ProcessRow] = {}
    for pid, ppid, exe in _snapshot():
        if not _alive(pid):
            continue
        argv = _cmdline_argv(pid, exe)
        host = _console_host_of(pid)
        tty = f"con-{host}" if host else "??"
        rows[pid] = ProcessRow(pid=pid, ppid=ppid, tty=tty, started="", argv=argv)
    return rows


def ps_ancestor_row(pid: int, _timeout: float) -> ProcessRow | None:
    if not _alive(pid):
        return None
    for proc_pid, ppid, exe in _snapshot():
        if proc_pid == pid:
            created = _process_created_at(pid)
            started = str(created) if created is not None else ""
            host = _console_host_of(pid)
            tty = f"con-{host}" if host else "??"
            return ProcessRow(
                pid=pid,
                ppid=ppid,
                tty=tty,
                started=started,
                argv=_cmdline_argv(pid, exe),
            )
    return None
