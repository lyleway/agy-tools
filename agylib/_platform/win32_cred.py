"""Windows Credential Manager backend backed by Advapi32 ctypes calls.

Matches zalando/go-keyring's Windows layout (`TargetName = service + ":" + account`,
raw UTF-8 `CredentialBlob`, 2560-byte API limit).

[INPUT]
- agylib.errors::UserFacingError (POS: 面向用户的错误)
[OUTPUT]
- WinCredKeychain: Windows 凭据管理器读写删除后端
[POS] Windows 凭据后端。纯标准库 ctypes 调用 Advapi32.CredReadW/CredWriteW/CredDeleteW。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys

from agylib.errors import UserFacingError

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
CRED_MAX_CREDENTIAL_BLOB_SIZE = 2560
_ERROR_NOT_FOUND = 1168


def _target_name(service: str, account: str) -> str:
    return f"{service}:{account}"


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wt.DWORD),
        ("Type", wt.DWORD),
        ("TargetName", wt.LPWSTR),
        ("Comment", wt.LPWSTR),
        ("LastWritten", wt.FILETIME),
        ("CredentialBlobSize", wt.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wt.DWORD),
        ("AttributeCount", wt.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wt.LPWSTR),
        ("UserName", wt.LPWSTR),
    ]


_PCREDENTIALW = ctypes.POINTER(_CREDENTIALW)


def _load_advapi32() -> ctypes.CDLL | None:
    if sys.platform != "win32":
        return None
    win_dll = getattr(ctypes, "WinDLL")  # noqa: B009
    dll: ctypes.CDLL = win_dll("advapi32", use_last_error=True)
    dll.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(_PCREDENTIALW)]
    dll.CredReadW.restype = wt.BOOL
    dll.CredWriteW.argtypes = [_PCREDENTIALW, wt.DWORD]
    dll.CredWriteW.restype = wt.BOOL
    dll.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
    dll.CredDeleteW.restype = wt.BOOL
    dll.CredFree.argtypes = [ctypes.c_void_p]
    dll.CredFree.restype = None
    return dll


def _last_error() -> int:
    fn = getattr(ctypes, "get_last_error", None)
    return int(fn()) if callable(fn) else 0


class WinCredKeychain:
    """Reads and writes generic Windows credentials matching `go-keyring`."""

    def __init__(self, target_prefix: str = "") -> None:
        self._prefix = target_prefix
        self._advapi: ctypes.CDLL | None = _load_advapi32()

    def _key(self, service: str, account: str) -> str:
        name = _target_name(service, account)
        return f"{self._prefix}{name}" if self._prefix else name

    def read(self, service: str, account: str) -> str | None:
        if self._advapi is None:
            raise RuntimeError("WinCredKeychain is only available on Windows")
        pcred = _PCREDENTIALW()
        target = self._key(service, account)
        if not self._advapi.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(pcred)):
            err = _last_error()
            if err == _ERROR_NOT_FOUND:
                return None
            raise UserFacingError(
                "读取 Windows 凭据失败，请确认当前账户有访问凭据管理器的权限",
                f"CredReadW({target}) failed: winerror={err}",
            )
        try:
            cred = pcred.contents
            raw_bytes = bytes(cred.CredentialBlob[: cred.CredentialBlobSize])
        finally:
            self._advapi.CredFree(pcred)
        return raw_bytes.decode("utf-8", errors="replace").strip()

    def write(self, service: str, account: str, secret: str) -> None:
        if self._advapi is None:
            raise RuntimeError("WinCredKeychain is only available on Windows")
        payload = secret.encode("utf-8")
        if len(payload) > CRED_MAX_CREDENTIAL_BLOB_SIZE:
            raise UserFacingError(
                "登录信息过长，超出 Windows 凭据管理器限制",
                f"credential blob {len(payload)} bytes exceeds {CRED_MAX_CREDENTIAL_BLOB_SIZE}",
            )
        target = self._key(service, account)
        buf = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
        cred = _CREDENTIALW(
            Flags=0,
            Type=CRED_TYPE_GENERIC,
            TargetName=target,
            Comment=None,
            LastWritten=wt.FILETIME(0, 0),
            CredentialBlobSize=len(payload),
            CredentialBlob=buf,
            Persist=CRED_PERSIST_LOCAL_MACHINE,
            AttributeCount=0,
            Attributes=None,
            TargetAlias=None,
            UserName=account,
        )
        if not self._advapi.CredWriteW(ctypes.byref(cred), 0):
            err = _last_error()
            raise UserFacingError(
                "没能保存登录信息到 Windows 凭据管理器",
                f"CredWriteW({target}) failed: winerror={err}",
            )

    def delete(self, service: str, account: str) -> None:
        if self._advapi is None:
            raise RuntimeError("WinCredKeychain is only available on Windows")
        target = self._key(service, account)
        if not self._advapi.CredDeleteW(target, CRED_TYPE_GENERIC, 0):
            err = _last_error()
            if err != _ERROR_NOT_FOUND:
                raise UserFacingError(
                    "没能清除 Windows 凭据管理器中的登录信息",
                    f"CredDeleteW({target}) failed: winerror={err}",
                )
