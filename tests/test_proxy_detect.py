"""Finding proxies: only a port that answers as a proxy counts, and the system's come first."""

from __future__ import annotations

import subprocess
import sys
import unittest
from unittest import mock

from agylib import proxy_detect
from agylib.proxy_detect import Candidate, detect, is_reachable, parse_scutil, system_proxies
from tests.local_services import (
    HTTP_PROXY_REPLY,
    SOCKS5_REPLY,
    answer,
    banner,
    closed_port,
    listening,
    silent,
)

SCUTIL_ENABLED = """\
<dictionary> {
  ExceptionsList : <array> {
    0 : *.local
    1 : 169.254/16
  }
  FTPPassive : 1
  HTTPEnable : 1
  HTTPPort : 7890
  HTTPProxy : 127.0.0.1
  HTTPSEnable : 1
  HTTPSPort : 7890
  HTTPSProxy : 127.0.0.1
  ProxyAutoConfigEnable : 0
  SOCKSEnable : 1
  SOCKSPort : 7891
  SOCKSProxy : 10.0.0.2
}
"""
SCUTIL_OFF = """\
<dictionary> {
  HTTPEnable : 0
  HTTPSEnable : 0
  ProxyAutoConfigEnable : 0
  SOCKSEnable : 0
}
"""


class ParseScutilTest(unittest.TestCase):
    def test_every_proxy_switched_on_is_found_in_order(self) -> None:
        self.assertEqual(
            parse_scutil(SCUTIL_ENABLED),
            [
                Candidate("http://127.0.0.1:7890", "system"),
                Candidate("socks5://10.0.0.2:7891", "system"),
            ],
        )

    def test_proxies_switched_off_are_not_found(self) -> None:
        self.assertEqual(parse_scutil(SCUTIL_OFF), [])
        self.assertEqual(parse_scutil(""), [])

    def test_an_entry_without_a_port_or_with_a_bad_one_is_left_out(self) -> None:
        text = (
            "HTTPEnable : 1\nHTTPProxy : 127.0.0.1\n"
            "SOCKSEnable : 1\nSOCKSProxy : h\nSOCKSPort : 0\n"
        )
        self.assertEqual(parse_scutil(text), [])


class SystemProxiesTest(unittest.TestCase):
    def _ask(self, stdout: str, returncode: int = 0) -> list[Candidate]:
        done = subprocess.CompletedProcess(["scutil"], returncode, stdout=stdout, stderr="")
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(subprocess, "run", return_value=done) as run,
        ):
            found = system_proxies()
        self.assertEqual(run.call_args.args[0], ["scutil", "--proxy"])
        return found

    def test_the_proxies_scutil_lists_are_the_systems(self) -> None:
        self.assertEqual(self._ask(SCUTIL_ENABLED)[0], Candidate("http://127.0.0.1:7890", "system"))

    def test_a_scutil_that_fails_finds_nothing(self) -> None:
        self.assertEqual(self._ask(SCUTIL_ENABLED, returncode=1), [])

    def test_a_missing_scutil_finds_nothing(self) -> None:
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(subprocess, "run", side_effect=FileNotFoundError),
        ):
            self.assertEqual(system_proxies(), [])

    def test_other_systems_are_not_asked(self) -> None:
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(subprocess, "run") as run,
        ):
            self.assertEqual(system_proxies(), [])
        run.assert_not_called()


class DetectTest(unittest.TestCase):
    def setUp(self) -> None:
        patch = mock.patch.object(proxy_detect, "_PROBE_SECONDS", 0.1)
        patch.start()
        self.addCleanup(patch.stop)

    def found(self, *ports: int) -> list[Candidate]:
        return detect(ports, system=list)

    def test_a_port_that_opens_a_tunnel_is_an_http_proxy(self) -> None:
        for status in (b"200 Connection established", b"403 Forbidden", b"407 Auth", b"502 Bad"):
            reply = b"HTTP/1.1 " + status + b"\r\n\r\n"
            with self.subTest(status=status), listening(answer(reply)) as port:
                self.assertEqual(self.found(port), [Candidate(f"http://127.0.0.1:{port}", "local")])

    def test_a_web_server_that_does_not_know_the_method_is_not_a_proxy(self) -> None:
        for status in (b"400 Bad Request", b"404 Not Found", b"405 Method Not Allowed", b"501 No"):
            reply = b"HTTP/1.1 " + status + b"\r\n\r\n"
            with self.subTest(status=status), listening(answer(reply)) as port:
                self.assertEqual(self.found(port), [])

    def test_a_port_that_answers_the_socks5_greeting_is_a_socks5_proxy(self) -> None:
        with listening(answer(SOCKS5_REPLY)) as port:
            self.assertEqual(self.found(port), [Candidate(f"socks5://127.0.0.1:{port}", "local")])

    def test_a_socks5_proxy_that_wants_a_password_is_left_out(self) -> None:
        with listening(answer(b"\x05\x02")) as port:
            self.assertEqual(self.found(port), [])

    def test_a_service_that_stays_silent_or_speaks_first_is_not_a_proxy(self) -> None:
        with listening(silent) as quiet, listening(banner) as talkative:
            self.assertEqual(self.found(quiet, talkative), [])

    def test_a_port_nothing_listens_on_finds_nothing(self) -> None:
        self.assertEqual(self.found(closed_port()), [])

    def test_the_ports_are_reported_in_the_order_given(self) -> None:
        with (
            listening(answer(HTTP_PROXY_REPLY)) as first,
            listening(answer(SOCKS5_REPLY)) as second,
            listening(answer(HTTP_PROXY_REPLY)) as third,
        ):
            self.assertEqual(
                [found.url for found in self.found(second, first, closed_port(), third)],
                [
                    f"socks5://127.0.0.1:{second}",
                    f"http://127.0.0.1:{first}",
                    f"http://127.0.0.1:{third}",
                ],
            )

    def test_the_systems_proxies_come_before_the_local_ones(self) -> None:
        system = Candidate("http://10.0.0.1:3128", "system")
        with listening(answer(HTTP_PROXY_REPLY)) as port:
            self.assertEqual(
                detect([port], system=lambda: [system])[0],
                system,
            )

    def test_no_ports_leaves_only_the_systems_proxies(self) -> None:
        system = Candidate("http://10.0.0.1:3128", "system")
        self.assertEqual(detect([], system=lambda: [system]), [system])

    def test_the_usual_ports_are_the_default(self) -> None:
        with mock.patch.object(proxy_detect, "_local_proxy", return_value=None) as probe:
            detect(system=list)
        self.assertEqual(
            sorted(call.args[0] for call in probe.call_args_list),
            sorted(proxy_detect.KNOWN_PORTS),
        )


class IsReachableTest(unittest.TestCase):
    def test_an_open_port_is_reachable(self) -> None:
        with listening(silent) as port:
            self.assertTrue(is_reachable(f"http://127.0.0.1:{port}"))

    def test_a_closed_port_is_not(self) -> None:
        self.assertFalse(is_reachable(f"http://127.0.0.1:{closed_port()}"))

    def test_an_address_without_a_host_is_not(self) -> None:
        self.assertFalse(is_reachable("http://"))
