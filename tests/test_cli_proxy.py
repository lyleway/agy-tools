"""agy-core proxy: the setting is shown, searched for and changed, and what overrides it is said."""

from __future__ import annotations

import dataclasses
import json
import os
from unittest import mock
from urllib.parse import urlsplit

from agylib.proxy import ProxySetting, load, save
from agylib.proxy_detect import Candidate, is_reachable
from tests.core_command import CoreCommandTest
from tests.local_services import HTTP_PROXY_REPLY, answer, closed_port, listening

_ENVIRONMENT_KEYS = (
    "HTTP_PROXY",
    "http_proxy",
    "HTTPS_PROXY",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
)


def _loopback_only(url: str) -> bool:
    """The real reachability check, but never towards a host outside this machine."""
    return is_reachable(url) if urlsplit(url).hostname == "127.0.0.1" else False


class ProxyCommandTest(CoreCommandTest):
    def setUp(self) -> None:
        super().setUp()
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for key in _ENVIRONMENT_KEYS:
            os.environ.pop(key, None)
        reachability = mock.patch("agylib.cli_proxy.is_reachable", _loopback_only)
        reachability.start()
        self.addCleanup(reachability.stop)

    def found(self, *candidates: Candidate) -> None:
        """What the machine runs, as the search will find it."""
        self.env = dataclasses.replace(self.env, find_proxies=lambda: list(candidates))

    def saved(self) -> ProxySetting:
        return load(self.env.proxy_file)

    def failure(self, *argv: str) -> str:
        code, out, _ = self.run_command(*argv)
        self.assertEqual(code, 1)
        (payload,) = self.lines(out)
        return str(payload["error"])

    def test_a_fresh_install_leaves_the_proxy_alone_and_writes_nothing(self) -> None:
        self.assertEqual(
            self.result("proxy"),
            {"mode": "off", "url": "", "bypass": [".local"], "effective": None},
        )
        self.assertEqual(self.result("proxy", "status")["mode"], "off")
        self.assertFalse(self.env.proxy_file.exists())

    def test_a_manual_address_is_saved_in_its_canonical_form(self) -> None:
        with listening(answer(HTTP_PROXY_REPLY)) as port:
            status = self.result("proxy", "manual", f"127.0.0.1:{port}")
        url = f"http://127.0.0.1:{port}"
        self.assertEqual(status["mode"], "manual")
        self.assertEqual(status["url"], url)
        self.assertEqual(status["effective"], {"url": url, "source": "saved", "reachable": True})
        self.assertNotIn("warning", status)
        self.assertEqual(self.saved(), ProxySetting("manual", url, (".local",)))

    def test_a_proxy_nothing_answers_at_is_reported_as_not_responding(self) -> None:
        status = self.result("proxy", "manual", f"127.0.0.1:{closed_port()}")
        effective = status["effective"]
        assert isinstance(effective, dict)
        self.assertFalse(effective["reachable"])
        self.assertIn("没有响应", str(status["warning"]))

    def test_manual_without_an_address_uses_the_one_saved_earlier(self) -> None:
        save(self.env.proxy_file, ProxySetting("off", "http://10.0.0.1:3128"))
        status = self.result("proxy", "manual")
        self.assertEqual(status["mode"], "manual")
        self.assertEqual(status["url"], "http://10.0.0.1:3128")

    def test_manual_without_any_address_asks_for_one(self) -> None:
        self.assertIn("请填写代理地址", self.failure("proxy", "manual"))
        self.assertFalse(self.env.proxy_file.exists())

    def test_a_wrong_address_is_refused_and_nothing_changes(self) -> None:
        self.assertEqual(
            self.failure("proxy", "manual", "ftp://x:1"),
            "仅支持 http、https、socks5 或 socks5h 代理",
        )
        self.assertIn("只能填写一个", self.failure("proxy", "manual", "a:1", "b:2"))
        self.assertFalse(self.env.proxy_file.exists())

    def test_auto_uses_the_proxy_the_machine_runs(self) -> None:
        self.found(Candidate("http://127.0.0.1:1", "local"))
        with mock.patch("agylib.cli_proxy.is_reachable", return_value=True):
            status = self.result("proxy", "auto")
        self.assertEqual(status["mode"], "auto")
        self.assertEqual(
            status["effective"],
            {"url": "http://127.0.0.1:1", "source": "local", "reachable": True},
        )
        self.assertNotIn("warning", status)
        self.assertEqual(self.saved().mode, "auto")

    def test_auto_with_no_proxy_running_says_what_to_check(self) -> None:
        status = self.result("proxy", "auto")
        self.assertIsNone(status["effective"])
        self.assertIn("没有找到可用的代理", str(status["warning"]))

    def test_off_keeps_the_address_for_the_next_time(self) -> None:
        self.result("proxy", "manual", "http://10.0.0.1:3128")
        status = self.result("proxy", "off")
        self.assertEqual((status["mode"], status["url"]), ("off", "http://10.0.0.1:3128"))
        self.assertIsNone(status["effective"])

    def test_the_proxy_found_is_listed_without_being_chosen(self) -> None:
        self.found(Candidate("http://127.0.0.1:7897", "local"), Candidate("socks5://h:1", "system"))
        self.assertEqual(
            self.result("proxy", "detect"),
            {
                "candidates": [
                    {"url": "http://127.0.0.1:7897", "source": "local"},
                    {"url": "socks5://h:1", "source": "system"},
                ]
            },
        )
        self.assertFalse(self.env.proxy_file.exists())

    def test_the_hosts_that_skip_the_proxy_are_replaced_and_cleared(self) -> None:
        self.assertEqual(
            self.result("proxy", "bypass", ".corp.com,10.0.0.0/8", "*.lan")["bypass"],
            [".corp.com", "10.0.0.0/8", "*.lan"],
        )
        self.assertEqual(
            self.result("proxy", "bypass")["bypass"], [".corp.com", "10.0.0.0/8", "*.lan"]
        )
        self.assertEqual(self.result("proxy", "bypass", "")["bypass"], [])
        self.assertEqual(self.saved().bypass, ())

    def test_a_host_that_cannot_be_listed_is_refused_by_name(self) -> None:
        self.assertIn("“bad host”", self.failure("proxy", "bypass", "ok.com", "bad host"))
        self.assertFalse(self.env.proxy_file.exists())

    def test_a_proxy_the_terminal_already_names_wins_and_the_user_is_told(self) -> None:
        os.environ["HTTPS_PROXY"] = "http://alice:secret@proxy.corp:3128"
        _, out, _ = self.run_command("proxy", "manual", "http://127.0.0.1:7890")
        (status,) = self.lines(out)
        self.assertEqual(
            status["effective"],
            {"url": "http://proxy.corp:3128", "source": "environment", "reachable": False},
        )
        warning = str(status["warning"])
        self.assertIn("环境变量已指定代理 http://proxy.corp:3128", warning)
        self.assertNotIn("secret", out)

    def test_while_the_setting_is_off_the_environments_proxy_needs_no_warning(self) -> None:
        os.environ["HTTPS_PROXY"] = "http://127.0.0.1:1"
        with mock.patch("agylib.cli_proxy.is_reachable", return_value=True):
            status = self.result("proxy")
        self.assertEqual(
            status["effective"],
            {"url": "http://127.0.0.1:1", "source": "environment", "reachable": True},
        )
        self.assertNotIn("warning", status)

    def test_manual_without_an_address_in_a_saved_file_is_reported(self) -> None:
        self.env.proxy_file.write_text(json.dumps({"mode": "manual"}), encoding="utf-8")
        self.assertIn("还没有填写代理地址", str(self.result("proxy")["warning"]))

    def test_a_program_that_goes_online_is_given_the_variables_to_add(self) -> None:
        self.result("proxy", "manual", "http://127.0.0.1:7890")
        self.result("proxy", "bypass", ".corp.com")
        os.environ["NO_PROXY"] = "internal.lan"

        added = self.result("proxy", "env")["env"]

        assert isinstance(added, dict)
        for key in _ENVIRONMENT_KEYS:
            self.assertEqual(added[key], "http://127.0.0.1:7890")
        self.assertEqual(added["NO_PROXY"], "internal.lan,127.0.0.1,localhost,::1,.corp.com")
        self.assertEqual(added["no_proxy"], added["NO_PROXY"])

    def test_nothing_is_added_while_off_or_when_the_environment_names_a_proxy(self) -> None:
        self.result("proxy", "manual", "http://127.0.0.1:7890")
        self.result("proxy", "off")
        self.assertEqual(self.result("proxy", "env"), {"env": {}})

        self.result("proxy", "manual")
        os.environ["HTTPS_PROXY"] = "http://proxy.corp:3128"
        self.assertEqual(self.result("proxy", "env"), {"env": {}})

    def test_the_proxy_found_is_what_a_program_is_given_in_auto_mode(self) -> None:
        self.found(Candidate("http://127.0.0.1:7897", "local"))
        self.result("proxy", "auto")

        added = self.result("proxy", "env")["env"]

        assert isinstance(added, dict)
        self.assertEqual(added["HTTPS_PROXY"], "http://127.0.0.1:7897")

    def test_giving_the_variables_changes_nothing_saved(self) -> None:
        self.result("proxy", "manual", "http://127.0.0.1:7890")
        before = self.env.proxy_file.read_bytes()

        self.result("proxy", "env")

        self.assertEqual(self.env.proxy_file.read_bytes(), before)

    def test_an_action_that_takes_no_content_refuses_it(self) -> None:
        for action in ("status", "detect", "env", "auto", "off"):
            with self.subTest(action=action):
                self.assertIn("不需要附带内容", self.failure("proxy", action, "x"))
