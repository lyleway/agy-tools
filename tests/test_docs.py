"""The documents and the help texts tell what Agy 管家 does and name no other tool."""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from agylib import cli_core

ROOT = Path(__file__).resolve().parent.parent
# File names such as `agy_bar_files.py` do not count, only the name written out.
OTHER_TOOL = re.compile(r"agy[- ]bar", re.IGNORECASE)


def tracked_documents() -> list[Path]:
    """Every Markdown file of the repository but the ones that are another tool's test data."""
    listing = subprocess.run(
        ["git", "ls-files", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [ROOT / name for name in listing.splitlines() if not name.startswith("tests/fixtures/")]


class DocumentsTest(unittest.TestCase):
    def help_text(self, *argv: str) -> str:
        with (
            contextlib.redirect_stdout(io.StringIO()) as out,
            self.assertRaises(SystemExit) as ended,
        ):
            cli_core.main([*argv, "--help"])
        self.assertEqual(ended.exception.code, 0)
        return out.getvalue()

    @unittest.skipUnless(shutil.which("git") and (ROOT / ".git").exists(), "not a git checkout")
    def test_no_document_names_another_tool(self) -> None:
        named = [
            str(path.relative_to(ROOT))
            for path in tracked_documents()
            if OTHER_TOOL.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(named, [])

    def test_no_help_text_of_agy_core_names_another_tool(self) -> None:
        for argv in ((), ("migrate",), ("stats",), ("proxy",)):
            with self.subTest(argv=argv):
                self.assertIsNone(OTHER_TOOL.search(self.help_text(*argv)))
