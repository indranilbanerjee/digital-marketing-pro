"""SEO run files are saved in the brand folder, not in Claude Code's plugin-data folder.

The 2026-12-02 output eval's SEO audit was refused when it saved `00-input.md` under
`${CLAUDE_PLUGIN_DATA}/{brand}/seo/...`. Claude Code protects everything under `~/.claude/`, the
plugin-data folder included: a save there asks for permission in the default mode, goes to the
classifier in auto mode and is refused in a headless run. The variable is also never passed to
the commands Claude runs, so the scripts kept the brand's other files in `~/.claude-marketing`:
two folders for one brand. Skills now save under `~/.claude-marketing/brands/{brand}/seo/` and
read the old folder only to find runs an earlier version saved.
"""
from __future__ import annotations

import re
import unittest

from _helpers import PLUGIN_ROOT

OLD_RUN_FOLDER = re.compile(r"\$\{CLAUDE_PLUGIN_DATA\}/[{<]brand[}>]")
READ_ONLY = "earlier versions"


class TestSeoSavesFolder(unittest.TestCase):
    def test_no_skill_saves_under_the_plugin_data_folder(self):
        offenders = []
        for skill in sorted((PLUGIN_ROOT / "skills").rglob("*.md")):
            for n, line in enumerate(skill.read_text(encoding="utf-8").splitlines(), 1):
                if OLD_RUN_FOLDER.search(line) and READ_ONLY not in line.lower():
                    offenders.append(f"{skill.relative_to(PLUGIN_ROOT)}:{n}")
        self.assertEqual(offenders, [], "save SEO runs under ~/.claude-marketing/brands/{brand}/seo/")

    def test_a_quoted_shell_path_uses_home_not_tilde(self):
        # "~" does not expand inside double quotes, so a quoted argument would name a folder called "~"
        offenders = []
        for skill in sorted((PLUGIN_ROOT / "skills").rglob("SKILL.md")):
            for n, line in enumerate(skill.read_text(encoding="utf-8").splitlines(), 1):
                if '"~/.claude-marketing/' in line:
                    offenders.append(f"{skill.relative_to(PLUGIN_ROOT)}:{n}")
        self.assertEqual(offenders, [])

    def test_the_seo_audit_and_the_plan_that_reads_it_agree(self):
        audit = (PLUGIN_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
        plan = (PLUGIN_ROOT / "skills" / "seo-plan" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("~/.claude-marketing/brands/{brand}/seo/seo-audit/{YYYY-MM-DD}/", audit)
        self.assertIn("Look under `~/.claude-marketing/brands/{brand}/seo/`", plan)
        self.assertIn("${CLAUDE_PLUGIN_DATA}/{brand}/seo/` instead: look there too, read only", plan)


if __name__ == "__main__":
    unittest.main()
