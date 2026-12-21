"""The logins agy-bar saved, read back as agy管家's own: whose they are and how they are stored."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping

from agylib.agy_bar_files import KEYCHAIN_SERVICE, Layout, Slot, read_slots
from agylib.agy_bar_logins import Logins, Reading, credential_of
from tests.agy_bar_fixture import MACOS_ONLY, unpack
from tests.migration import RefusingKeychain
from tests.support import FileKeychain
from tests.tmpdir import TempDirTestCase


def jwt(claims: Mapping[str, object]) -> str:
    def part(value: Mapping[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'none'})}.{part(claims)}.signature"


def login(**fields: object) -> str:
    base: dict[str, object] = {"auth_method": "consumer", "token": {"refresh_token": "r"}}
    return json.dumps({**base, **fields})


def email_of(reading: Reading) -> str:
    return reading.credential.email if reading.credential else ""


def credential(raw: str) -> tuple[str, dict[str, object]]:
    reading = credential_of(raw)
    assert reading.credential is not None, reading.problem
    return reading.credential.email, json.loads(reading.credential.payload)


class CredentialTest(TempDirTestCase):
    def test_the_email_agy_wrote_down_is_used_and_the_login_stays_as_it_is(self) -> None:
        raw = login(id_token_email="  a@x.com ")
        email, payload = credential(raw)
        self.assertEqual(email, "a@x.com")
        self.assertEqual(payload, json.loads(raw))

    def test_an_email_found_in_the_id_token_is_written_under_the_name_agy_reads(self) -> None:
        for where in ("inner", "outer"):
            with self.subTest(where):
                fields = (
                    {"token": {"refresh_token": "r", "id_token": jwt({"email": "b@x.com"})}}
                    if where == "inner"
                    else {"id_token": jwt({"email": "b@x.com"})}
                )
                email, payload = credential(login(**fields))
                self.assertEqual((email, payload["id_token_email"]), ("b@x.com", "b@x.com"))
                self.assertEqual(payload["auth_method"], "consumer")

    def test_a_plain_email_field_is_the_last_resort(self) -> None:
        email, payload = credential(login(email="c@x.com"))
        self.assertEqual((email, payload["id_token_email"]), ("c@x.com", "c@x.com"))

    def test_a_blank_email_is_replaced_by_the_one_the_id_token_names(self) -> None:
        raw = login(id_token_email="  ", id_token=jwt({"email": "d@x.com"}))
        self.assertEqual(credential(raw)[1]["id_token_email"], "d@x.com")

    def test_the_wire_format_of_the_keyring_is_read(self) -> None:
        wire = (
            "go-keyring-base64:"
            + base64.b64encode(login(id_token_email="e@x.com").encode()).decode()
        )
        self.assertEqual(credential(wire)[0], "e@x.com")

    def test_text_that_is_not_ascii_survives_unescaped(self) -> None:
        reading = credential_of(login(id_token_email="f@x.com", note="账号"))
        assert reading.credential is not None
        self.assertIn("账号", reading.credential.payload)

    def test_a_login_with_no_email_is_refused_in_plain_words(self) -> None:
        for raw in (
            login(),
            login(id_token=jwt({"sub": "1"})),
            login(id_token="x.y"),
            login(email="n/a"),
        ):
            with self.subTest(raw):
                reading = credential_of(raw)
                self.assertIsNone(reading.credential)
                self.assertIn("没有邮箱", reading.problem)

    def test_a_damaged_login_is_refused_in_plain_words(self) -> None:
        for raw in ("not a login", "{broken", "[1]", "go-keyring-base64:@@@", ""):
            with self.subTest(raw):
                reading = credential_of(raw)
                self.assertIsNone(reading.credential)
                self.assertIn("损坏", reading.problem)


@MACOS_ONLY
class LoginsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.layout = Layout(self.tmp)
        self.keychain = FileKeychain(self.tmp / "keychain.json")

    def logins(self, *, ask: bool) -> Logins:
        return Logins(self.layout, self.keychain, ask_keychain=ask)

    def unpack_vault(self) -> None:
        """agy-bar's vault with its keychain items in place."""
        for service, items in unpack("vault", self.tmp).items():
            for account, secret in items.items():
                self.keychain.write(service, account, secret)

    def read_all(self, logins: Logins) -> dict[str, Reading]:
        return {slot.alias: logins.read(slot) for slot in read_slots(self.layout).items}

    def keychain_slot(self, ident: str = "s1") -> Slot:
        return Slot(ident, "", "", 50, "keychain")

    def test_a_login_in_the_vault_file_is_read_without_asking_the_keychain(self) -> None:
        self.unpack_vault()
        found = self.read_all(Logins(self.layout, RefusingKeychain(), ask_keychain=True))
        self.assertEqual(email_of(found["alice"]), "alice@gmail.com")
        self.assertEqual(email_of(found["7"]), "erin@example.com")
        self.assertIn("没有邮箱", found["ghost"].problem)

    def test_a_preview_leaves_the_keychain_logins_for_later(self) -> None:
        self.unpack_vault()
        found = self.read_all(self.logins(ask=False))
        for alias in ("work", "dave"):
            self.assertTrue(found[alias].later, alias)
            self.assertIsNone(found[alias].credential)

    def test_the_keychain_logins_are_read_when_asked(self) -> None:
        self.unpack_vault()
        found = self.read_all(self.logins(ask=True))
        self.assertEqual(email_of(found["work"]), "bob@example.com")
        self.assertEqual(email_of(found["dave"]), "dave@example.com")
        self.assertFalse(found["work"].later)

    def test_a_login_the_keychain_tool_printed_in_hexadecimal_is_decoded(self) -> None:
        raw = login(id_token_email="g@x.com", note="账号\n")
        self.keychain.write(KEYCHAIN_SERVICE, "s1", raw.encode().hex())
        found = self.logins(ask=True).read(self.keychain_slot())
        assert found.credential is not None
        self.assertEqual(found.credential.email, "g@x.com")
        self.assertIn("账号", found.credential.payload)

    def test_hexadecimal_that_is_not_a_login_is_damaged_not_decoded(self) -> None:
        self.keychain.write(KEYCHAIN_SERVICE, "s1", "deadbeef")
        self.assertIn("损坏", self.logins(ask=True).read(self.keychain_slot()).problem)

    def test_a_login_that_is_missing_is_said_to_be_missing(self) -> None:
        in_keychain = self.logins(ask=True).read(self.keychain_slot())
        in_vault = self.logins(ask=True).read(Slot("s1", "", "", 50, "file"))
        self.assertIn("钥匙串里没有", in_keychain.problem)
        self.assertIn("没有找到", in_vault.problem)
        self.assertFalse(in_keychain.refused)

    def test_a_keychain_that_will_not_answer_is_a_refusal_not_a_missing_login(self) -> None:
        refused = Logins(self.layout, RefusingKeychain(), ask_keychain=True).read(
            self.keychain_slot()
        )
        self.assertTrue(refused.refused)
        self.assertIsNone(refused.credential)
        self.assertIn("钥匙串", refused.problem)

    def test_a_vault_file_that_is_no_json_holds_no_logins(self) -> None:
        self.layout.vault_file.parent.mkdir(parents=True)
        self.layout.vault_file.write_text("{oops", encoding="utf-8")
        found = self.logins(ask=False).read(Slot("s1", "", "", 50, "file"))
        self.assertIn("没有找到", found.problem)
