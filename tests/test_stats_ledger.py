"""The file the usage statistics keep between two looks."""

from __future__ import annotations

import json
from dataclasses import replace

from agylib.stats_ledger import LEDGER_VERSION, Entry, Ledger, load_ledger, save_ledger
from agylib.stats_records import ModelName
from agylib.stats_scan import AccountRows
from tests.tmpdir import TempDirTestCase

ROW = (3, 1532, 2, 10, 20, 30, 5, 2, 7000, 40, 400)
BLOCK = AccountRows("a@x.com", (ROW,))
ENTRY = Entry("cli", "1:2:0:0", "attr-1", (BLOCK,), 0, readable=True)


class LedgerFileTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.file = self.tmp / "state" / "usage.json"

    def stored(self) -> dict[str, object]:
        loaded: dict[str, object] = json.loads(self.file.read_text(encoding="utf-8"))
        return loaded

    def test_what_is_saved_is_loaded_back(self) -> None:
        ledger = Ledger(
            {
                "/a/1.db": ENTRY,
                "/b/2.db": replace(
                    ENTRY, source="desktop", accounts=(AccountRows("", (ROW,)),), readable=False
                ),
            },
            {1532: ModelName("Gemini 4 Neon", "gemini-4-neon"), 7: ModelName("Seven", "")},
        )
        save_ledger(self.file, ledger)
        self.assertEqual(load_ledger(self.file), ledger)

    def test_no_file_or_one_that_is_not_a_ledger_is_an_empty_ledger(self) -> None:
        self.assertEqual(load_ledger(self.file), Ledger())
        self.file.parent.mkdir(parents=True)
        for text in ("", "not json", "[]", "7", '{"version": 1}'):
            with self.subTest(text):
                self.file.write_text(text, encoding="utf-8")
                self.assertEqual(load_ledger(self.file), Ledger())

    def test_a_ledger_of_another_version_is_not_used(self) -> None:
        save_ledger(self.file, Ledger({"/a.db": ENTRY}))
        data = self.stored()
        for version in (LEDGER_VERSION - 1, LEDGER_VERSION + 1, 0, str(LEDGER_VERSION), None):
            with self.subTest(version=version):
                self.file.write_text(json.dumps({**data, "version": version}), encoding="utf-8")
                self.assertEqual(load_ledger(self.file), Ledger())

    def test_an_entry_that_does_not_read_cleanly_is_left_out_so_it_is_read_again(self) -> None:
        save_ledger(self.file, Ledger({"/ok.db": ENTRY}))
        data = self.stored()
        good = data["databases"]
        assert isinstance(good, dict)
        template = good["/ok.db"]
        assert isinstance(template, dict)
        blocks = template["accounts"]
        assert isinstance(blocks, list)
        block = blocks[0]
        assert isinstance(block, dict)
        broken = {
            "negative": {**template, "accounts": [{**block, "rows": [[1, -4, 3]]}]},
            "short row": {**template, "accounts": [{**block, "rows": [[1, 2, 3]]}]},
            "row of an older width": {**template, "accounts": [{**block, "rows": [[1, 2, 3]]}]},
            "long row": {
                **template,
                "accounts": [{**block, "rows": [[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]]}],
            },
            "text count": {
                **template,
                "accounts": [{**block, "rows": [[1, "2", 3, 4, 5, 6, 7, 8, 9, 10, 11]]}],
            },
            "flag count": {
                **template,
                "accounts": [{**block, "rows": [[1, True, 3, 4, 5, 6, 7, 8, 9, 10, 11]]}],
            },
            "float count": {
                **template,
                "accounts": [{**block, "rows": [[1, 4.5, 3, 4, 5, 6, 7, 8, 9, 10, 11]]}],
            },
            "no accounts": {k: v for k, v in template.items() if k != "accounts"},
            "accounts not a list": {**template, "accounts": "x"},
            "block without account": {**template, "accounts": [{"rows": block["rows"]}]},
            "block with non-text account": {**template, "accounts": [{**block, "account": 3}]},
            "block with bad rows": {**template, "accounts": [{**block, "rows": "x"}]},
            "duplicate account": {**template, "accounts": [block, block]},
            "no stamp": {k: v for k, v in template.items() if k != "stamp"},
            "no accounts stamp": {k: v for k, v in template.items() if k != "accounts_stamp"},
            "bad accounts stamp": {**template, "accounts_stamp": 5},
            "bad source": {**template, "source": 3},
            "bad damaged": {**template, "damaged": -1},
            "bad readable": {**template, "readable": "yes"},
            "not an object": [1, 2],
        }
        for name, item in broken.items():
            with self.subTest(name):
                self.file.write_text(
                    json.dumps({**data, "databases": {"/ok.db": template, "/bad.db": item}}),
                    encoding="utf-8",
                )
                self.assertEqual(set(load_ledger(self.file).entries), {"/ok.db"})

    def test_an_account_block_may_hold_no_rows_and_keep_its_account(self) -> None:
        save_ledger(
            self.file,
            Ledger({"/a.db": replace(ENTRY, accounts=(AccountRows("a@x.com", ()),))}),
        )
        self.assertEqual(
            load_ledger(self.file).entries["/a.db"].accounts, (AccountRows("a@x.com", ()),)
        )

    def test_a_model_name_that_does_not_read_cleanly_is_left_out(self) -> None:
        save_ledger(self.file, Ledger())
        data = self.stored()
        data["models"] = {
            "1532": ["Gemini 4 Neon", "gemini-4-neon"],
            "x": ["Bad", ""],
            "5": ["One"],
            "6": ["A", 7],
            "7": "text",
        }
        self.file.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(
            load_ledger(self.file).models, {1532: ModelName("Gemini 4 Neon", "gemini-4-neon")}
        )

    def test_saving_replaces_the_whole_file_and_makes_the_folder(self) -> None:
        save_ledger(self.file, Ledger({"/a.db": ENTRY}))
        save_ledger(self.file, Ledger({"/b.db": ENTRY}))
        self.assertEqual(set(load_ledger(self.file).entries), {"/b.db"})
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["usage.json"])
