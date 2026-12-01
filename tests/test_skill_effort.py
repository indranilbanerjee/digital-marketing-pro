"""Every skill says how hard Claude should think, on purpose (3.44.0).

Until 3.44.0 one skill of 164 set `effort` (cowork-setup: low), so the rest ran at whatever the
session used. On the Claude 5 models the default effort differs by model (Opus 5.5 defaults to
medium, one step below Opus 5), and Anthropic's guidance is to set it deliberately. DMP now
follows ContentForge and SocialForge: low for lookups, status and settings; high for audits,
analyses and strategy plans; max for the three deepest jobs; medium for the rest. Effort names
the depth of the job, not a model, so the rule against naming models still holds.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LEVELS = {"low", "medium", "high", "max"}
MAX_ALLOWED = 3  # max costs the most; keep it for the deepest jobs only


def effort_of(skill_md: Path) -> str | None:
    text = skill_md.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        m = re.match(r"^effort:\s*(\S+)\s*$", line)
        if m:
            return m.group(1)
    return None


class TestSkillEffort(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.efforts = {p.parent.name: effort_of(p) for p in sorted((REPO / "skills").glob("*/SKILL.md"))}

    def test_every_skill_sets_a_valid_effort(self):
        bad = {name: level for name, level in self.efforts.items() if level not in LEVELS}
        self.assertEqual(bad, {}, f"skills without a valid effort (one of {sorted(LEVELS)}): {bad}")

    def test_max_is_kept_for_the_deepest_jobs(self):
        at_max = sorted(name for name, level in self.efforts.items() if level == "max")
        self.assertLessEqual(len(at_max), MAX_ALLOWED, f"too many skills at max: {at_max}")
        self.assertIn("engagement-workflow", at_max, "the 12-Part engagement is the deepest job")

    def test_lookups_stay_low(self):
        for name in ("status", "help", "switch-brand", "recall", "search-knowledge"):
            with self.subTest(skill=name):
                self.assertEqual(self.efforts.get(name), "low", f"{name} is a lookup; it needs no deep thinking")

    def test_site_wide_audits_are_high(self):
        for name in ("seo-audit", "tech-seo-audit", "campaign-audit", "aeo-audit"):
            with self.subTest(skill=name):
                self.assertEqual(self.efforts.get(name), "high")

    def test_agents_follow_the_calling_skill(self):
        """3.45.0: an agent with no `effort` runs at the calling skill's level for that turn; an agent's own
        `effort` would override it, so a deep job's analyst would think less. Only storage plumbing is fixed low."""
        agent_efforts = {p.stem: effort_of(p) for p in sorted((REPO / "agents").glob("*.md"))}
        self.assertGreater(len(agent_efforts), 0)
        fixed = {name: level for name, level in agent_efforts.items() if level is not None}
        self.assertEqual(fixed, {"memory-manager": "low"},
                         "only memory-manager sets effort; the others take the calling skill's depth")

    def test_reader_catches_a_missing_effort(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            planted = Path(tmp) / "SKILL.md"
            planted.write_text('---\nname: x\ndescription: "y"\n---\neffort: high in the body does not count\n',
                               encoding="utf-8")
            self.assertIsNone(effort_of(planted))
            planted.write_text('---\nname: x\neffort: medium\n---\n', encoding="utf-8")
            self.assertEqual(effort_of(planted), "medium")


if __name__ == "__main__":
    unittest.main()
