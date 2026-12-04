"""The product's version is declared in several files; they must never drift apart."""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from scripts import check_versions


def _run(argv: list[str]) -> tuple[int, str]:
    stderr = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
        return check_versions.main(argv), stderr.getvalue()


class DeclaredVersionsTest(unittest.TestCase):
    def test_every_file_declares_the_same_version(self) -> None:
        versions = check_versions.declared_versions()
        self.assertEqual(len(set(versions.values())), 1, versions)

    def test_a_tag_that_matches_the_version_passes(self) -> None:
        version = next(iter(check_versions.declared_versions().values()))
        self.assertEqual(_run([f"v{version}"]), (0, ""))

    def test_a_tag_for_another_version_fails(self) -> None:
        code, message = _run(["v0.0.0"])
        self.assertEqual(code, 1)
        self.assertIn("v0.0.0", message)

    def test_files_that_disagree_fail_even_without_a_tag(self) -> None:
        drifted = {"a.json": "1.0.0", "b.toml": "2.0.0"}
        with mock.patch.object(check_versions, "declared_versions", return_value=drifted):
            code, message = _run([])
        self.assertEqual(code, 1)
        self.assertIn("disagree", message)


if __name__ == "__main__":
    unittest.main()
