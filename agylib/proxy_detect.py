"""Finding the proxy a person already runs on this machine.

An open port is not yet a proxy: a development server may sit on one of the usual proxy ports,
and sending agy through it would break the session. A port therefore counts only when it answers
the way a proxy does, and a proxy that wants a user name and password is left out because the
address alone would not get agy through it.

[INPUT]
- agylib.proxy_address::normalize (POS: 代理地址规则)
[OUTPUT]
- Candidate: 探测到的一个代理
- KNOWN_PORTS: 常见代理软件默认监听的本机端口
- detect: 系统代理与本机常见端口上的可用代理，系统设置的在前
- system_proxies / parse_scutil: 读取操作系统的代理设置；解析 macOS `scutil --proxy` 的输出
- is_reachable: 某个代理地址的端口是否开着
[POS] 代理探测。读取 macOS 系统代理并向本机常见端口发送一次握手，只回报真的像代理的结果。
"""

from __future__ import annotations

import re
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

from agylib.errors import UserFacingError
from agylib.proxy_address import host_port, normalize

Source = Literal["system", "local"]

# The default listening ports of the common proxy clients, most common first.
KNOWN_PORTS = (7897, 7890, 6152, 10809, 1087, 20171, 20172, 10808, 1080)

_LOCALHOST = "127.0.0.1"
_PROBE_SECONDS = 0.3
_SCUTIL_SECONDS = 2.0
# A tunnel request to a closed port: a proxy answers it in its own way, and a plain web server,
# which does not know the method, refuses it.
_CONNECT = b"CONNECT 127.0.0.1:9 HTTP/1.1\r\nHost: 127.0.0.1:9\r\n\r\n"
_SOCKS5_HELLO = b"\x05\x01\x00"
_SOCKS5_NO_AUTH = b"\x05\x00"
# A proxy opens the tunnel (2xx), refuses it (403), wants credentials (407) or fails to reach the
# target (502-504); a web server that does not know CONNECT says 400, 404, 405 or 501.
_PROXY_STATUSES = frozenset({403, 407, 502, 503, 504})
_STATUS_LINE = re.compile(rb"^HTTP/1\.[01] (\d{3})")
_SCUTIL_VALUE = re.compile(r"^\s*(\w+)\s*:\s*(\S+)\s*$")
_SCUTIL_PROTOCOLS = (
    ("HTTPS", "http"),
    ("HTTP", "http"),
    ("SOCKS", "socks5"),
)


@dataclass(frozen=True, slots=True)
class Candidate:
    url: str
    source: Source


def parse_scutil(output: str) -> list[Candidate]:
    """The proxies `scutil --proxy` lists as switched on, HTTPS and HTTP ones before SOCKS."""
    values = {m[1]: m[2] for line in output.splitlines() if (m := _SCUTIL_VALUE.match(line))}
    found: list[Candidate] = []
    for prefix, scheme in _SCUTIL_PROTOCOLS:
        host, port = values.get(f"{prefix}Proxy"), values.get(f"{prefix}Port")
        if values.get(f"{prefix}Enable") != "1" or not host or not port:
            continue
        try:
            url = normalize(f"{scheme}://{host}:{port}")
        except UserFacingError:
            continue
        if all(known.url != url for known in found):
            found.append(Candidate(url, "system"))
    return found


def system_proxies() -> list[Candidate]:
    """The proxies the operating system is set to use; only macOS is asked."""
    if sys.platform != "darwin":
        return []
    try:
        done = subprocess.run(
            ["scutil", "--proxy"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=_SCUTIL_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_scutil(done.stdout) if done.returncode == 0 else []


def _first_reply(port: int, request: bytes, size: int) -> bytes:
    """What the service on the local `port` sends first once it has `request`; empty if nothing."""
    try:
        with socket.create_connection((_LOCALHOST, port), timeout=_PROBE_SECONDS) as conn:
            conn.settimeout(_PROBE_SECONDS)
            conn.sendall(request)
            return conn.recv(size)
    except OSError:
        return b""


def _speaks_http(port: int) -> bool:
    match = _STATUS_LINE.match(_first_reply(port, _CONNECT, 32))
    if match is None:
        return False
    status = int(match[1])
    return 200 <= status < 300 or status in _PROXY_STATUSES


def _speaks_socks5(port: int) -> bool:
    return _first_reply(port, _SOCKS5_HELLO, 2) == _SOCKS5_NO_AUTH


def _local_proxy(port: int) -> Candidate | None:
    """HTTP is tried first: clients that speak both on one port are used best through HTTP."""
    if _speaks_http(port):
        return Candidate(f"http://{_LOCALHOST}:{port}", "local")
    if _speaks_socks5(port):
        return Candidate(f"socks5://{_LOCALHOST}:{port}", "local")
    return None


def detect(
    ports: Sequence[int] = KNOWN_PORTS,
    system: Callable[[], list[Candidate]] = system_proxies,
) -> list[Candidate]:
    """Every usable proxy found, the system's own before the ones on `ports`, in order."""
    with ThreadPoolExecutor(max_workers=max(len(ports), 1)) as pool:
        # The probes wait on the network, so they run while the system is being asked.
        local = pool.map(_local_proxy, ports)
        found = system()
        found.extend(candidate for candidate in local if candidate is not None)
    return found


def is_reachable(url: str) -> bool:
    """Whether something accepts connections where the proxy at `url` should listen."""
    address = host_port(url)
    if address is None:
        return False
    try:
        with socket.create_connection(address, timeout=_PROBE_SECONDS):
            return True
    except OSError:
        return False
