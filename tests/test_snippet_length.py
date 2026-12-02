"""A proposed title tag and meta description are measured, not estimated.

The output-quality eval's content brief wrote "Title tag (<=60 chars)" and then proposed a
62-character title: a model cannot count characters reliably by eye. `tech-seo-auditor.py
--title/--description` measures proposals against the same ranges the auditor applies to a
live page, so a brief's proposal and the later audit of the published page agree.
"""
from __future__ import annotations

import unittest

from _helpers import import_script, run_json

tsa = import_script("tech-seo-auditor.py", module_name="tsa_snippet_length")

RE_CHECK_TITLE = "GST Invoice Format for Freelancers (with Sample) | Brindlewood"  # 62 characters
SHORTER = "GST Invoice Format for Freelancers (with Sample)"  # 48
META = ("What a GST invoice for freelancers must include, the right SAC code and tax split, "
        "plus an annotated sample. Plain-English guide for new GST registrants.")


class TestProposalLengths(unittest.TestCase):
    def test_the_title_the_brief_proposed_is_too_long(self):
        self.assertEqual(len(RE_CHECK_TITLE), 62)
        data, code = run_json("tech-seo-auditor.py", "--title", RE_CHECK_TITLE)
        self.assertEqual(code, 1)
        self.assertEqual(data["snippet"][0]["status"], "too_long")
        self.assertEqual(data["snippet"][0]["length"], 62)
        self.assertFalse(data["all_good"])

    def test_proposals_in_range_pass(self):
        data, code = run_json("tech-seo-auditor.py", "--title", SHORTER, "--description", META)
        self.assertEqual(code, 0, data)
        self.assertEqual([r["status"] for r in data["snippet"]], ["good", "good"])

    def test_several_proposals_at_once(self):
        data, code = run_json("tech-seo-auditor.py", "--title", SHORTER, "--title", "Too short")
        self.assertEqual(code, 1)
        self.assertEqual([r["status"] for r in data["snippet"]], ["good", "too_short"])

    def test_proposals_and_urls_together_are_refused(self):
        data, code = run_json("tech-seo-auditor.py", "--title", SHORTER, "--url", "https://example.com/")
        self.assertEqual(code, 2)
        self.assertIn("without --url", data["error"])


class TestTheBriefSkillMeasures(unittest.TestCase):
    def test_content_brief_runs_the_measurement(self):
        from pathlib import Path
        skill = (Path(__file__).resolve().parents[1] / "skills" / "content-brief" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('scripts/tech-seo-auditor.py" --title', skill)
        self.assertIn("exits 0", skill)


class TestSameRulesAsTheAudit(unittest.TestCase):
    def audited(self, title, description):
        html = f"<html><head><title>{title}</title><meta name=\"description\" content=\"{description}\"></head></html>"
        data = {"body": html.encode("utf-8"), "headers": {"content-type": "text/html"}}
        result, _ = tsa.check_meta(data, "https://example.com/", [])
        return result["title_status"], result["description_status"]

    def test_a_live_page_and_a_proposal_get_the_same_verdict(self):
        for title, description in ((RE_CHECK_TITLE, META), (SHORTER, META), ("Short", "Too short too.")):
            proposal = tsa.measure_snippet([title], [description])["snippet"]
            self.assertEqual(self.audited(title, description), (proposal[0]["status"], proposal[1]["status"]), title)


if __name__ == "__main__":
    unittest.main()
