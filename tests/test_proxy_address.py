"""The proxy addresses the core accepts are the ones the app accepts, in the same form."""

from __future__ import annotations

import unittest

from agylib.errors import UserFacingError
from agylib.proxy_address import host_port, mask, normalize


class NormalizeTest(unittest.TestCase):
    def test_a_valid_address_takes_its_canonical_form(self) -> None:
        cases = {
            "127.0.0.1:7890": "http://127.0.0.1:7890",
            "  127.0.0.1:7890\n": "http://127.0.0.1:7890",
            "SOCKS5://127.0.0.1:1080/": "socks5://127.0.0.1:1080",
            "socks5h://user:pass@127.0.0.1:1080": "socks5h://user:pass@127.0.0.1:1080",
            "[::1]:7890": "http://[::1]:7890",
            "http://[::1]:7890": "http://[::1]:7890",
            "https://proxy.example.com": "https://proxy.example.com",
            "http://user%40mail:pass@127.0.0.1:7890": "http://user%40mail:pass@127.0.0.1:7890",
            "HTTP://Proxy.Example.com:8080": "http://Proxy.Example.com:8080",
        }
        for raw, canonical in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize(raw), canonical)

    def test_blank_input_means_no_proxy(self) -> None:
        self.assertEqual(normalize(""), "")
        self.assertEqual(normalize("   \t"), "")

    def test_an_address_that_cannot_be_used_is_refused(self) -> None:
        for raw in (
            "ftp://127.0.0.1:7890",
            "127.0.0.1",
            "127.0.0.1:0",
            "127.0.0.1:99999",
            "127.0.0.1:78a0",
            ":7890",
            "[::1]",
            "[::1",
            "[zzz]:7890",
            "[::1]x7890",
            "::1:7890",
            "http://",
            "http://127.0.0.1:7890/path",
            "http://127.0.0.1:7890?x=1",
            "127.0.0.1:7890/path",
            "http://127.0.0.1:7890 extra",
            "http://user@mail:pass@127.0.0.1:7890",
            "http://@127.0.0.1:7890",
            "http://127.0.0.1\\bad:7890",
            "http://127.0.0.1:7890\x00",
        ):
            with self.subTest(raw=raw), self.assertRaises(UserFacingError):
                normalize(raw)

    def test_a_refusal_says_what_to_fix(self) -> None:
        cases = {
            "ftp://127.0.0.1:7890": "仅支持 http、https、socks5 或 socks5h 代理",
            "127.0.0.1": "请填写代理端口，例如 127.0.0.1:7890",
            "127.0.0.1:0": "代理端口必须是 1 到 65535 之间的数字",
            "http://a b": "代理地址不能包含空格或换行",
        }
        for raw, message in cases.items():
            with self.subTest(raw=raw), self.assertRaises(UserFacingError) as caught:
                normalize(raw)
            self.assertEqual(str(caught.exception), message)


class MaskTest(unittest.TestCase):
    def test_the_user_name_and_password_are_dropped(self) -> None:
        self.assertEqual(mask("socks5://alice:secret@127.0.0.1:1080"), "socks5://127.0.0.1:1080")

    def test_an_address_without_credentials_is_unchanged(self) -> None:
        self.assertEqual(mask("http://127.0.0.1:7890"), "http://127.0.0.1:7890")

    def test_an_address_nobody_checked_is_masked_as_well(self) -> None:
        self.assertEqual(mask("alice:secret@127.0.0.1:7890"), "127.0.0.1:7890")
        self.assertEqual(mask("http://alice:secret@host:1/p@th"), "http://host:1/p@th")
        self.assertEqual(mask("127.0.0.1:7890"), "127.0.0.1:7890")


class HostPortTest(unittest.TestCase):
    def test_the_listening_place_is_read_from_the_address(self) -> None:
        cases = {
            "http://127.0.0.1:7890": ("127.0.0.1", 7890),
            "socks5://alice:secret@proxy.example.com:1081": ("proxy.example.com", 1081),
            "http://[::1]:7890": ("::1", 7890),
            "127.0.0.1:7890": ("127.0.0.1", 7890),
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(host_port(url), expected)

    def test_a_missing_port_takes_the_protocols_usual_one(self) -> None:
        self.assertEqual(host_port("http://proxy.example.com"), ("proxy.example.com", 80))
        self.assertEqual(host_port("https://proxy.example.com"), ("proxy.example.com", 443))
        self.assertEqual(host_port("socks5h://proxy.example.com"), ("proxy.example.com", 1080))

    def test_an_address_without_a_host_has_no_place(self) -> None:
        self.assertIsNone(host_port("http://"))
        self.assertIsNone(host_port("http://host:notaport"))
