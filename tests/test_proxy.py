"""The proxy setting, which proxy a process goes through, and how that reaches its environment."""

from __future__ import annotations

import json
from unittest import mock

from agylib import proxy
from agylib.errors import UserFacingError
from agylib.proxy import (
    DEFAULT_BYPASS,
    ProxySetting,
    Resolution,
    environment_proxy,
    inject,
    load,
    normalize_bypass,
    resolve,
    save,
    with_proxy,
)
from agylib.proxy_detect import Candidate
from tests.tmpdir import TempDirTestCase

CLASH = "http://127.0.0.1:7897"
CORP = "http://proxy.corp:3128"
LOCAL = Candidate(CLASH, "local")
SYSTEM = Candidate("http://127.0.0.1:7890", "system")
PROXY_KEYS = ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")


def nothing_found() -> list[Candidate]:
    return []


class BypassTest(TempDirTestCase):
    def test_entries_are_trimmed_and_listed_once_whatever_their_case(self) -> None:
        self.assertEqual(
            normalize_bypass([" .corp.com ", "", "10.0.0.0/8", ".CORP.com", "*.lan", "host:8080"]),
            (".corp.com", "10.0.0.0/8", "*.lan", "host:8080"),
        )

    def test_no_entries_is_a_list_of_nothing(self) -> None:
        self.assertEqual(normalize_bypass([]), ())
        self.assertEqual(normalize_bypass(["", "  "]), ())

    def test_an_entry_that_is_not_a_host_is_refused_by_name(self) -> None:
        for entry in ("bad host", "a,b", "x" * 254, "dröm.se", "http://x"):
            with self.subTest(entry=entry), self.assertRaises(UserFacingError) as caught:
                normalize_bypass(["ok.com", entry])
            self.assertIn(f"“{entry}”", str(caught.exception))

    def test_too_long_a_list_is_refused(self) -> None:
        with self.assertRaises(UserFacingError):
            normalize_bypass(f"h{index}.com" for index in range(65))
        self.assertEqual(len(normalize_bypass(f"h{index}.com" for index in range(64))), 64)


class SettingFileTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "proxy.json"

    def test_nothing_saved_means_the_proxy_is_left_alone(self) -> None:
        self.assertEqual(load(self.path), ProxySetting("off", "", DEFAULT_BYPASS))

    def test_a_saved_setting_comes_back_as_it_was(self) -> None:
        setting = ProxySetting("manual", CORP, (".corp.com", "10.0.0.0/8"))
        save(self.path, setting)
        self.assertEqual(load(self.path), setting)

    def test_an_empty_list_of_hosts_is_kept_as_chosen(self) -> None:
        save(self.path, ProxySetting("auto", "", ()))
        self.assertEqual(load(self.path).bypass, ())

    def test_what_is_missing_or_wrong_takes_its_default(self) -> None:
        cases: dict[str, object] = {
            "mode": "sideways",
            "url": "ftp://nope",
            "bypass": ["fine.com", "not a host"],
        }
        for key, value in cases.items():
            self.path.write_text(json.dumps({key: value}), encoding="utf-8")
            with self.subTest(key=key):
                self.assertEqual(load(self.path), ProxySetting())

    def test_a_file_that_is_not_an_object_is_ignored(self) -> None:
        for text in ("[]", "nonsense", ""):
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(text=text):
                self.assertEqual(load(self.path), ProxySetting())

    def test_a_url_in_the_file_is_read_in_its_canonical_form(self) -> None:
        self.path.write_text(json.dumps({"mode": "manual", "url": "127.0.0.1:7890"}))
        self.assertEqual(load(self.path).url, "http://127.0.0.1:7890")

    def test_a_setting_that_cannot_be_written_says_so_plainly(self) -> None:
        blocker = self.tmp / "file"
        blocker.write_text("", encoding="utf-8")
        with self.assertRaises(UserFacingError) as caught:
            save(blocker / "proxy.json", ProxySetting())
        self.assertIn("没能保存", str(caught.exception))


class EnvironmentProxyTest(TempDirTestCase):
    def test_the_proxy_https_traffic_would_use_is_the_one_named(self) -> None:
        self.assertEqual(environment_proxy({}), "")
        self.assertEqual(environment_proxy({"HTTP_PROXY": "a:1"}), "a:1")
        self.assertEqual(environment_proxy({"HTTP_PROXY": "a:1", "all_proxy": "b:2"}), "b:2")
        self.assertEqual(
            environment_proxy({"all_proxy": "b:2", "HTTPS_PROXY": "c:3", "HTTP_PROXY": "a:1"}),
            "c:3",
        )

    def test_a_blank_variable_names_nothing(self) -> None:
        self.assertEqual(environment_proxy({"HTTPS_PROXY": "  ", "https_proxy": ""}), "")


class ResolveTest(TempDirTestCase):
    def test_off_goes_without_a_proxy_of_its_own(self) -> None:
        self.assertEqual(resolve(ProxySetting("off", CORP), {}, nothing_found), Resolution())

    def test_manual_uses_the_saved_address(self) -> None:
        self.assertEqual(
            resolve(ProxySetting("manual", CORP), {}, nothing_found), Resolution(CORP, "saved")
        )

    def test_manual_without_an_address_has_no_proxy(self) -> None:
        self.assertEqual(resolve(ProxySetting("manual"), {}, nothing_found), Resolution())

    def test_auto_takes_the_first_proxy_found(self) -> None:
        self.assertEqual(
            resolve(ProxySetting("auto"), {}, lambda: [SYSTEM, LOCAL]),
            Resolution(SYSTEM.url, "system"),
        )
        self.assertEqual(
            resolve(ProxySetting("auto"), {}, lambda: [LOCAL]), Resolution(CLASH, "local")
        )

    def test_auto_with_nothing_found_has_no_proxy(self) -> None:
        self.assertEqual(resolve(ProxySetting("auto"), {}, nothing_found), Resolution())

    def test_the_environment_wins_in_every_mode(self) -> None:
        environ = {"HTTPS_PROXY": CORP}
        for setting in (ProxySetting("off"), ProxySetting("manual", CLASH), ProxySetting("auto")):
            with self.subTest(mode=setting.mode):
                self.assertEqual(
                    resolve(setting, environ, lambda: [LOCAL]), Resolution(CORP, "environment")
                )

    def test_nothing_is_searched_for_when_the_answer_is_already_known(self) -> None:
        search = mock.Mock(return_value=[LOCAL])
        resolve(ProxySetting("manual", CORP), {}, search)
        resolve(ProxySetting("off"), {}, search)
        resolve(ProxySetting("auto"), {"https_proxy": CORP}, search)
        search.assert_not_called()


class InjectTest(TempDirTestCase):
    def test_every_proxy_variable_names_the_proxy(self) -> None:
        env = inject({"PATH": "/bin"}, Resolution(CLASH, "local"), DEFAULT_BYPASS)
        self.assertEqual({key: env[key] for key in PROXY_KEYS}, dict.fromkeys(PROXY_KEYS, CLASH))
        self.assertEqual(env["PATH"], "/bin")

    def test_the_machine_itself_and_the_listed_hosts_skip_the_proxy(self) -> None:
        env = inject({}, Resolution(CLASH, "local"), (".local", "10.0.0.0/8"))
        for key in ("NO_PROXY", "no_proxy"):
            self.assertEqual(env[key], "127.0.0.1,localhost,::1,.local,10.0.0.0/8")

    def test_what_the_environment_already_skips_is_kept_in_front(self) -> None:
        env = inject(
            {"NO_PROXY": "*.corp, LOCALHOST", "no_proxy": "extra.net"},
            Resolution(CLASH, "saved"),
            ("Extra.NET", ".local"),
        )
        self.assertEqual(env["NO_PROXY"], "*.corp,LOCALHOST,extra.net,127.0.0.1,::1,.local")
        self.assertEqual(env["no_proxy"], env["NO_PROXY"])

    def test_the_loopback_stays_excluded_even_when_the_user_lists_nothing(self) -> None:
        self.assertEqual(
            inject({}, Resolution(CLASH, "local"), ())["NO_PROXY"], "127.0.0.1,localhost,::1"
        )

    def test_a_proxy_the_environment_named_is_not_touched(self) -> None:
        environ = {"HTTPS_PROXY": CORP, "NO_PROXY": "a.com"}
        self.assertEqual(inject(environ, Resolution(CORP, "environment"), (".local",)), environ)

    def test_no_proxy_changes_nothing(self) -> None:
        environ = {"PATH": "/bin"}
        self.assertEqual(inject(environ, Resolution(), (".local",)), environ)

    def test_the_original_is_never_changed(self) -> None:
        environ = {"PATH": "/bin"}
        inject(environ, Resolution(CLASH, "local"), (".local",))
        self.assertEqual(environ, {"PATH": "/bin"})


class WithProxyTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.tmp / "proxy.json"

    def test_without_a_setting_the_environment_is_handed_on_as_it_is(self) -> None:
        environ = {"PATH": "/bin", "HTTPS_PROXY": CORP}
        result = with_proxy(environ, path=self.path)
        self.assertEqual(result, environ)
        self.assertIsNot(result, environ)

    def test_a_manual_proxy_reaches_the_environment(self) -> None:
        save(self.path, ProxySetting("manual", CORP, (".local",)))
        env = with_proxy({"PATH": "/bin"}, path=self.path)
        self.assertEqual(env["HTTPS_PROXY"], CORP)
        self.assertEqual(env["NO_PROXY"], "127.0.0.1,localhost,::1,.local")

    def test_an_auto_proxy_is_looked_for_each_time(self) -> None:
        save(self.path, ProxySetting("auto"))
        search = mock.Mock(side_effect=[[LOCAL], []])
        self.assertEqual(with_proxy({}, path=self.path, detect=search)["ALL_PROXY"], CLASH)
        self.assertNotIn("ALL_PROXY", with_proxy({}, path=self.path, detect=search))
        self.assertEqual(search.call_count, 2)

    def test_the_proxy_a_process_was_started_with_is_kept(self) -> None:
        save(self.path, ProxySetting("manual", CLASH))
        environ = {"https_proxy": CORP}
        self.assertEqual(with_proxy(environ, path=self.path), environ)

    def test_the_users_setting_is_read_when_no_file_is_named(self) -> None:
        save(self.path, ProxySetting("manual", CORP))
        with mock.patch.object(proxy, "PROXY_FILE", self.path):
            self.assertEqual(with_proxy({})["HTTPS_PROXY"], CORP)
