"""Windows ConPTY pseudo-terminal backend via standard-library ctypes.

Mirrors `portable-pty`'s `STARTF_USESTDHANDLES + INVALID_HANDLE_VALUE` wiring so child
console applications bind cleanly to the pseudo console even when stdout/stderr are piped.

[INPUT]
- agylib._platform.contracts::PtySession (POS: 伪终端会话协议)
[OUTPUT]
- WinPtySession / spawn_pty: Windows ConPTY 会话与启动函数
[POS] Windows 伪终端。用原生 CreatePseudoConsole 启动 agy.exe 交互登录，零第三方依赖。
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as wt
import queue
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path

from agylib._platform.contracts import PtySession

_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_STARTF_USESTDHANDLES = 0x00000100
_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_PSEUDOCONSOLE_INHERIT_CURSOR = 0x00000001
_PSEUDOCONSOLE_RESIZE_QUIRK = 0x00000002
_PSEUDOCONSOLE_WIN32_INPUT_MODE = 0x00000004
_INFINITE = 0xFFFFFFFF
_INVALID_HANDLE = ctypes.c_void_p(-1 & (2**64 - 1)).value


class _COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("lpReserved", wt.LPWSTR),
        ("lpDesktop", wt.LPWSTR),
        ("lpTitle", wt.LPWSTR),
        ("dwX", wt.DWORD),
        ("dwY", wt.DWORD),
        ("dwXSize", wt.DWORD),
        ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD),
        ("dwYCountChars", wt.DWORD),
        ("dwFillAttribute", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("wShowWindow", wt.WORD),
        ("cbReserved2", wt.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wt.HANDLE),
        ("hStdOutput", wt.HANDLE),
        ("hStdError", wt.HANDLE),
    ]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wt.HANDLE),
        ("hThread", wt.HANDLE),
        ("dwProcessId", wt.DWORD),
        ("dwThreadId", wt.DWORD),
    ]


@cache
def _con_k32() -> ctypes.CDLL:
    win_dll = getattr(ctypes, "WinDLL")  # noqa: B009
    dll: ctypes.CDLL = win_dll("kernel32", use_last_error=True)
    dll.CreatePipe.argtypes = [
        ctypes.POINTER(wt.HANDLE),
        ctypes.POINTER(wt.HANDLE),
        ctypes.c_void_p,
        wt.DWORD,
    ]
    dll.CreatePipe.restype = wt.BOOL
    dll.CreatePseudoConsole.argtypes = [
        _COORD,
        wt.HANDLE,
        wt.HANDLE,
        wt.DWORD,
        ctypes.POINTER(wt.HANDLE),
    ]
    dll.CreatePseudoConsole.restype = ctypes.c_long
    dll.ClosePseudoConsole.argtypes = [wt.HANDLE]
    dll.ClosePseudoConsole.restype = None
    dll.InitializeProcThreadAttributeList.argtypes = [
        ctypes.c_void_p,
        wt.DWORD,
        wt.DWORD,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    dll.InitializeProcThreadAttributeList.restype = wt.BOOL
    dll.UpdateProcThreadAttribute.argtypes = [
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    dll.UpdateProcThreadAttribute.restype = wt.BOOL
    dll.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    dll.DeleteProcThreadAttributeList.restype = None
    dll.CreateProcessW.argtypes = [
        wt.LPCWSTR,
        wt.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wt.BOOL,
        wt.DWORD,
        ctypes.c_void_p,
        wt.LPCWSTR,
        ctypes.c_void_p,
        ctypes.POINTER(_ProcessInformation),
    ]
    dll.CreateProcessW.restype = wt.BOOL
    dll.ReadFile.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        ctypes.c_void_p,
    ]
    dll.ReadFile.restype = wt.BOOL
    dll.WriteFile.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        ctypes.c_void_p,
    ]
    dll.WriteFile.restype = wt.BOOL
    dll.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    dll.WaitForSingleObject.restype = wt.DWORD
    dll.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
    dll.TerminateProcess.restype = wt.BOOL
    dll.CloseHandle.argtypes = [wt.HANDLE]
    dll.CloseHandle.restype = wt.BOOL
    return dll


def _unicode_env_block(env: Mapping[str, str]) -> ctypes.Array[ctypes.c_wchar]:
    items = [f"{k}={v}" for k, v in env.items()]
    joined = "\0".join(items) + "\0\0"
    return ctypes.create_unicode_buffer(joined)


class WinPtySession(PtySession):
    """ConPTY child process wrapper exposed through `PtySession`."""

    def __init__(
        self,
        *,
        hpc: wt.HANDLE,
        in_w: wt.HANDLE,
        out_r: wt.HANDLE,
        process_handle: wt.HANDLE,
        pid: int,
    ) -> None:
        self._hpc = hpc
        self._in_w = in_w
        self._out_r = out_r
        self._process = process_handle
        self._pid = pid
        self._chunks: queue.Queue[bytes] = queue.Queue()
        self._lock = threading.Lock()
        self._hpc_closed = False
        self._closed = False
        self._reader = threading.Thread(target=self._pump_output, daemon=True)
        self._watcher = threading.Thread(target=self._watch_exit, daemon=True)
        self._reader.start()
        self._watcher.start()

    def _close_pseudoconsole(self) -> None:
        if sys.platform != "win32":
            return
        with self._lock:
            if self._hpc_closed:
                return
            self._hpc_closed = True
            _con_k32().ClosePseudoConsole(self._hpc)

    def _watch_exit(self) -> None:
        if sys.platform != "win32":
            return
        _con_k32().WaitForSingleObject(self._process, _INFINITE)
        # Closing the pseudo console once the child exits unblocks ReadFile with EOF after draining.
        self._close_pseudoconsole()

    def _pump_output(self) -> None:
        if sys.platform != "win32":
            return
        k32 = _con_k32()
        buf = (ctypes.c_char * 4096)()
        read_bytes = wt.DWORD(0)
        while k32.ReadFile(self._out_r, buf, 4096, ctypes.byref(read_bytes), None):
            count = int(read_bytes.value)
            if count <= 0:
                break
            data = ctypes.string_at(buf, count)
            if b"\x1b[6n" in data:
                with contextlib.suppress(OSError):
                    self.write(b"\x1b[1;1R")
            self._chunks.put(data)
        self._chunks.put(b"")

    def read(self, size: int = 4096) -> bytes:
        del size
        return self._chunks.get()

    def write(self, data: bytes) -> None:
        if sys.platform != "win32" or not data or self._closed:
            return
        buf = (ctypes.c_char * len(data)).from_buffer_copy(data)
        written = wt.DWORD(0)
        _con_k32().WriteFile(self._in_w, buf, len(data), ctypes.byref(written), None)

    def close(self) -> None:
        if sys.platform != "win32":
            return
        self._close_pseudoconsole()
        with self._lock:
            if self._closed:
                return
            self._closed = True
            k32 = _con_k32()
            k32.CloseHandle(self._in_w)
            k32.CloseHandle(self._out_r)
            k32.CloseHandle(self._process)

    def stop(self, grace_seconds: float) -> None:
        if sys.platform != "win32":
            return
        if not self._closed:
            k32 = _con_k32()
            k32.TerminateProcess(self._process, 1)
            k32.WaitForSingleObject(self._process, int(grace_seconds * 1000))
            self._watcher.join(timeout=0.5)
            self.close()
        else:
            self._watcher.join(timeout=0.5)
        self._reader.join(timeout=1.0)


def spawn_pty(binary: Path, argv: Sequence[str], env: Mapping[str, str]) -> PtySession:
    if sys.platform != "win32":
        raise RuntimeError("WinPtySession is only available on Windows")
    k32 = _con_k32()
    in_r, in_w = wt.HANDLE(), wt.HANDLE()
    out_r, out_w = wt.HANDLE(), wt.HANDLE()
    if not k32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), None, 0):
        raise OSError(ctypes.get_last_error(), "CreatePipe stdin failed")
    if not k32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), None, 0):
        k32.CloseHandle(in_r)
        k32.CloseHandle(in_w)
        raise OSError(ctypes.get_last_error(), "CreatePipe stdout failed")

    hpc = wt.HANDLE()
    flags = (
        _PSEUDOCONSOLE_INHERIT_CURSOR
        | _PSEUDOCONSOLE_RESIZE_QUIRK
        | _PSEUDOCONSOLE_WIN32_INPUT_MODE
    )
    hr = k32.CreatePseudoConsole(_COORD(120, 30), in_r, out_w, flags, ctypes.byref(hpc))
    if hr != 0:
        hr = k32.CreatePseudoConsole(_COORD(120, 30), in_r, out_w, 0, ctypes.byref(hpc))
    k32.CloseHandle(in_r)
    k32.CloseHandle(out_w)
    if hr != 0:
        k32.CloseHandle(in_w)
        k32.CloseHandle(out_r)
        raise OSError(f"CreatePseudoConsole failed: HRESULT {hr:#x}")

    sz = ctypes.c_size_t(0)
    k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(sz))
    attr_buf = (ctypes.c_byte * sz.value)()
    if not k32.InitializeProcThreadAttributeList(attr_buf, 1, 0, ctypes.byref(sz)):
        k32.ClosePseudoConsole(hpc)
        k32.CloseHandle(in_w)
        k32.CloseHandle(out_r)
        raise OSError(ctypes.get_last_error(), "InitializeProcThreadAttributeList failed")

    try:
        if not k32.UpdateProcThreadAttribute(
            attr_buf,
            0,
            _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
            hpc,
            ctypes.sizeof(wt.HANDLE),
            None,
            None,
        ):
            raise OSError(ctypes.get_last_error(), "UpdateProcThreadAttribute failed")

        si = _STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
        si.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput = _INVALID_HANDLE
        si.StartupInfo.hStdOutput = _INVALID_HANDLE
        si.StartupInfo.hStdError = _INVALID_HANDLE
        si.lpAttributeList = ctypes.addressof(attr_buf)
        pi = _ProcessInformation()

        tail = list(argv[1:]) if argv else []
        cmd_parts = (
            [sys.executable, str(binary), *tail]
            if binary.suffix.lower() == ".py" and binary.is_file()
            else [str(binary), *tail]
        )
        cmdline = subprocess.list2cmdline(cmd_parts)
        env_buf = _unicode_env_block(env)
        ok = k32.CreateProcessW(
            None,
            cmdline,
            None,
            None,
            False,
            _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT,
            env_buf,
            None,
            ctypes.byref(si),
            ctypes.byref(pi),
        )
        if not ok:
            raise OSError(ctypes.get_last_error(), f"CreateProcessW failed: {cmdline}")
        k32.CloseHandle(pi.hThread)
        return WinPtySession(
            hpc=hpc,
            in_w=in_w,
            out_r=out_r,
            process_handle=pi.hProcess,
            pid=int(pi.dwProcessId),
        )
    except Exception:
        k32.ClosePseudoConsole(hpc)
        k32.CloseHandle(in_w)
        k32.CloseHandle(out_r)
        raise
    finally:
        k32.DeleteProcThreadAttributeList(attr_buf)
