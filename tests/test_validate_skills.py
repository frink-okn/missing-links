"""The skill validator: the real /research skill passes, broken skills fail."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from _util import ROOT

import validate_skills as vs

SKILL = ROOT / ".claude" / "skills" / "research" / "SKILL.md"


class RealSkill(unittest.TestCase):
    def test_research_skill_is_valid_and_its_examples_run(self):
        self.assertEqual(vs.check_skill(SKILL.parent, run=True), [])

    def test_mentions_the_issue_example(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("US state identifiers across the federation", text)
        self.assertIn("$ARGUMENTS", text)
        self.assertIn("https://apps.okn.us/kgf", text)


class BrokenSkills(unittest.TestCase):
    def check(self, text: str, folder: str = "research", run: bool = False) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / folder
            d.mkdir()
            (d / "SKILL.md").write_text(text, encoding="utf-8")
            return vs.check_skill(d, run=run, root=ROOT)

    def good(self) -> str:
        return SKILL.read_text(encoding="utf-8")

    def assertFails(self, text, needle, **kw):
        errs = self.check(text, **kw)
        self.assertTrue(any(needle in e for e in errs), f"expected '{needle}' in {errs}")

    def test_copy_passes(self):
        self.assertEqual(self.check(self.good()), [])

    def test_no_front_matter(self):
        self.assertFails("# no front matter\nAGENTS.md", "must start with YAML front matter")

    def test_name_must_match_folder(self):
        self.assertFails(self.good(), "must equal the folder name", folder="other")

    def test_bad_name(self):
        self.assertFails(self.good().replace("name: research", "name: Research_Skill"), "lower-case")

    def test_missing_description(self):
        text = "\n".join(l for l in self.good().splitlines() if not l.startswith("description:"))
        self.assertFails(text, "description is required")

    def test_long_description(self):
        text = self.good().replace("description: ", "description: " + "x" * 1100 + " ", 1)
        self.assertFails(text, "the limit is 1,024")

    def test_must_reference_agents_md(self):
        self.assertFails(self.good().replace("AGENTS.md", "the rules"), "must tell the agent to follow AGENTS.md")

    def test_missing_path(self):
        self.assertFails(self.good() + "\nSee `scripts/nothing_here.py`.\n", "does not exist in the repository")

    def test_missing_script(self):
        self.assertFails(self.good() + "\n```bash\npython3 scripts/gone.py run\n```\n", "runs scripts/gone.py")

    def test_unknown_subcommand(self):
        self.assertFails(self.good() + "\n```bash\npython3 scripts/connection_map.py frobnicate\n```\n",
                         "has no subcommand 'frobnicate'")

    def test_failing_example_is_caught(self):
        text = self.good() + "\n```bash\npython3 scripts/connection_map.py pair geoconnex notagraph --scheme state_FIPS\n```\n"
        self.assertFails(text, "example command failed", run=True)

    def test_secret_is_caught(self):
        self.assertFails(self.good() + "\ntoken ghp_" + "a" * 36 + "\n", "looks like a secret")


class Main(unittest.TestCase):
    def test_no_skills_folder_fails(self):
        import io
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            self.assertEqual(vs.main(["--skills", str(Path(tmp) / "none")]), 1)


if __name__ == "__main__":
    unittest.main()
