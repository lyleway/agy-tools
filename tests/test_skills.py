"""The skills that make the session commands typeable: written, replaced and removed safely."""

from __future__ import annotations

import json

from agylib import skills
from agylib.inline_commands import parse
from agylib.skills import SKILLS, SkillsError
from tests.tmpdir import TempDirTestCase

USERS_OWN = "---\nname: swap\ndescription: my own swap\n---\nSwap things.\n"
SWAP = next(skill for skill in SKILLS if skill.name == "swap")
DOCTOR = next(skill for skill in SKILLS if skill.name == "doctor")


class SkillsTestCase(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.dir = self.tmp / "skills"

    def file(self, folder: str) -> str:
        return (self.dir / folder / "SKILL.md").read_text(encoding="utf-8")

    def put(self, folder: str, text: str) -> None:
        path = self.dir / folder / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def folders(self) -> list[str]:
        return sorted(path.name for path in self.dir.iterdir())


class SkillTextTest(SkillsTestCase):
    def test_each_skill_is_named_for_a_command_the_hook_answers(self) -> None:
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                self.assertIsNotNone(parse(f"/{skill.name}"))

    def test_the_folders_carry_our_name_so_no_skill_of_the_users_can_sit_on_them(self) -> None:
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                self.assertTrue(skill.folder.startswith("agy-auto"))

    def test_the_files_are_frontmatter_a_marker_and_what_the_model_reads_when_the_hook_did_not_run(
        self,
    ) -> None:
        skills.install(self.dir)
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                opening, name, description, closing, marker, *rest = self.file(
                    skill.folder
                ).splitlines()
                self.assertEqual((opening, name, closing), ("---", f"name: {skill.name}", "---"))
                self.assertEqual(
                    json.loads(description.removeprefix("description: ")), skill.description
                )
                self.assertEqual(marker, "<!-- agy-auto: managed skill -->")
                self.assertIn("钩子这次没有运行", "".join(rest))

    def test_descriptions_stay_short_because_agy_sends_all_of_them_with_every_request(self) -> None:
        self.assertLessEqual(sum(len(skill.description) for skill in SKILLS), 60)


class InstallTest(SkillsTestCase):
    def test_every_skill_is_written_once(self) -> None:
        self.assertTrue(skills.install(self.dir))
        self.assertEqual(self.folders(), sorted(s.folder for s in SKILLS))
        before = {s.folder: self.file(s.folder) for s in SKILLS}
        self.assertFalse(skills.install(self.dir))
        self.assertEqual({s.folder: self.file(s.folder) for s in SKILLS}, before)

    def test_a_skill_an_older_version_wrote_is_replaced(self) -> None:
        skills.install(self.dir)
        current = self.file(SWAP.folder)
        self.put(SWAP.folder, current.replace("钩子这次没有运行", "钩子没跑"))
        self.assertTrue(skills.install(self.dir))
        self.assertEqual(self.file(SWAP.folder), current)

    def test_a_skill_of_the_users_with_the_same_command_is_left_as_it_is_and_ours_sits_beside_it(
        self,
    ) -> None:
        self.put("swap", USERS_OWN)
        self.assertTrue(skills.install(self.dir))
        self.assertEqual(self.file("swap"), USERS_OWN)
        self.assertEqual(self.folders(), sorted([*(s.folder for s in SKILLS), "swap"]))
        self.assertIsNone(skills.problem(self.dir))

    def test_a_file_on_our_path_that_cannot_be_read_as_text_is_not_ours_to_replace(self) -> None:
        path = self.dir / SWAP.folder / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"\xff\xfe\x00binary")
        skills.install(self.dir)
        self.assertEqual(path.read_bytes(), b"\xff\xfe\x00binary")

    def test_an_empty_file_on_our_path_is_not_ours_to_replace_either(self) -> None:
        self.put(SWAP.folder, "")
        skills.install(self.dir)
        self.assertEqual(self.file(SWAP.folder), "")

    def test_a_skill_this_version_no_longer_has_is_removed_and_the_users_others_stay(self) -> None:
        skills.install(self.dir)
        self.put("retired", self.file(SWAP.folder).replace("name: swap", "name: retired"))
        self.put("mine", USERS_OWN.replace("name: swap", "name: mine"))
        self.assertTrue(skills.install(self.dir))
        self.assertFalse((self.dir / "retired").exists())
        self.assertTrue((self.dir / "mine" / "SKILL.md").exists())

    def test_a_folder_that_cannot_be_written_is_a_user_facing_failure_that_leaves_no_debris(
        self,
    ) -> None:
        self.dir.write_text("not a folder", encoding="utf-8")
        with self.assertRaises(SkillsError) as caught:
            skills.install(self.dir)
        self.assertNotIn(str(self.dir), str(caught.exception))
        self.assertIn(str(self.dir), caught.exception.detail)
        self.assertEqual(self.dir.read_text(encoding="utf-8"), "not a folder")


class UninstallTest(SkillsTestCase):
    def test_only_our_skills_go_and_the_folder_goes_with_them_when_nothing_else_is_in_it(
        self,
    ) -> None:
        skills.install(self.dir)
        self.assertTrue(skills.uninstall(self.dir))
        self.assertFalse(self.dir.exists())
        self.assertFalse(skills.uninstall(self.dir))

    def test_the_users_skills_and_files_beside_ours_stay(self) -> None:
        skills.install(self.dir)
        self.put("mine", USERS_OWN.replace("name: swap", "name: mine"))
        self.put("swap", USERS_OWN)
        (self.dir / SWAP.folder / "notes.txt").write_text("keep", encoding="utf-8")
        self.assertTrue(skills.uninstall(self.dir))
        self.assertEqual(self.folders(), sorted(["mine", "swap", SWAP.folder]))
        self.assertEqual(self.file("swap"), USERS_OWN)
        self.assertEqual((self.dir / SWAP.folder / "notes.txt").read_text(encoding="utf-8"), "keep")
        self.assertFalse((self.dir / SWAP.folder / "SKILL.md").exists())
        self.assertFalse((self.dir / DOCTOR.folder).exists())

    def test_a_file_that_is_not_ours_on_our_path_is_not_removed(self) -> None:
        self.put(SWAP.folder, USERS_OWN)
        self.assertFalse(skills.uninstall(self.dir))
        self.assertEqual(self.file(SWAP.folder), USERS_OWN)

    def test_without_a_folder_there_is_nothing_to_do(self) -> None:
        self.assertFalse(skills.uninstall(self.dir))


class ProblemTest(SkillsTestCase):
    def test_all_in_place_is_no_problem(self) -> None:
        skills.install(self.dir)
        self.assertIsNone(skills.problem(self.dir))

    def test_missing_or_outdated_skills_say_what_to_run(self) -> None:
        self.assertIn("--install-hook", skills.problem(self.dir) or "")
        skills.install(self.dir)
        self.put(DOCTOR.folder, self.file(DOCTOR.folder) + "\nextra\n")
        self.assertIn("--install-hook", skills.problem(self.dir) or "")

    def test_a_foreign_file_on_our_path_is_named_so_it_can_be_removed(self) -> None:
        skills.install(self.dir)
        self.put(SWAP.folder, USERS_OWN)
        message = skills.problem(self.dir) or ""
        self.assertIn(SWAP.folder, message)
        self.assertNotIn(DOCTOR.folder, message)
