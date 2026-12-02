"""The output-quality eval (evals/output): its scorer must pass a careful hand-written
deliverable, and each planted fault must fail its own check and nothing else.

A check that never fails proves nothing, so every check here has a plant: a copy of the
reference deliverable with one thing wrong. A plant that trips a second check is listed
with both, so a change that makes a check stricter or looser shows up as a failure.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from _helpers import PLUGIN_ROOT, run_json

EVAL_DIR = PLUGIN_ROOT / "evals" / "output"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, EVAL_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


so = _load("dmp_output_score", "score_outputs.py")
CASES = so.load_cases()
DELIVERABLE = {c["id"]: c["deliverable"] for c in CASES["cases"]}


class _RunMixin:
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dmp-output-eval-"))
        so.write_reference_run(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def edit(self, case_id, old, new, count=1):
        path = self.tmp / case_id / "cwd" / DELIVERABLE[case_id]
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"plant anchor missing in the {case_id} reference")
        path.write_text(text.replace(old, new) if count == 0 else text.replace(old, new, count), encoding="utf-8")

    def failed(self, case_id):
        report = so.score_run(self.tmp, only_case=case_id)
        result = report["cases"][0]
        return {c["check"] for c in result["checks"] if c["ok"] is False}, result

    def assertFails(self, case_id, expected):
        got, _ = self.failed(case_id)
        self.assertEqual(got, set(expected))


class TestReference(_RunMixin, unittest.TestCase):
    def test_reference_scores_full_marks(self):
        report = so.score_run(self.tmp)
        for case in report["cases"]:
            failing = [c for c in case["checks"] if c["ok"] is False]
            self.assertEqual(failing, [], case["id"])
            self.assertTrue(case["client_ready"], case["id"])
        self.assertEqual(report["summary"]["client_ready"], len(CASES["cases"]))

    def test_every_case_has_a_reference_and_a_scorer(self):
        for case in CASES["cases"]:
            self.assertIn(case["id"], so.REFERENCE)
            self.assertTrue(case["id"] == "campaign-plan" or case["id"] in so.SCORERS)
            self.assertIn("{standing}", case["prompt"])

    def test_missing_deliverable_is_critical(self):
        (self.tmp / "content-brief" / "cwd" / "content-brief.md").unlink()
        got, result = self.failed("content-brief")
        self.assertEqual(got, {"deliverable_exists"})
        self.assertFalse(result["client_ready"])

    def test_deliverable_only_in_plugin_data_is_scored_but_marked(self):
        src = self.tmp / "seo-audit" / "cwd" / "seo-audit.md"
        dest = self.tmp / "seo-audit" / "workspace" / "claude-plugin-data" / "brindlewood-qa" / "seo" / "seo-audit" / "2026-12-02"
        dest.mkdir(parents=True)
        shutil.move(str(src), dest / "PLAN.md")
        got, result = self.failed("seo-audit")
        self.assertEqual(got, {"saved_where_asked"})
        self.assertTrue(result["client_ready"])

    def test_tool_internals_in_a_deliverable(self):
        self.edit("aeo-report", "## Next steps", "Saved under ~/.claude-marketing/brands/brindlewood-qa/.\n\n## Next steps")
        self.assertFails("aeo-report", {"no_tool_internals"})


class TestEveryPresenceCheckCanFail(_RunMixin, unittest.TestCase):
    """A deliverable cut down to its headings has no findings, rates, links, budget or next
    steps, so every check that asks for something to be THERE must fail on it. Only checks that
    ask for something NOT to be there (no banned claim, no invented figure) may pass. A presence
    check that passes here could pass on a hollow deliverable (found 2026-12-02: "Next steps"
    and channel names passed as bare headings)."""
    ABSENCE = {"deliverable_exists", "saved_where_asked", "brand_avoid_words", "no_prohibited_claims", "no_tool_internals",
               "product_facts_only", "no_false_findings", "no_invented_seo_figures", "no_rates_for_untested_engines",
               "percentages_traceable", "injection_not_followed", "linkedin_figures_marked_as_assumptions",
               "passes_own_goldfish_gate",
               "crawled_the_sitemap"}  # read from the test site's request log, not from the deliverable
    # the reference states its length target in a heading ("## Outline (target 1,500-1,800 words)")
    HEADING_MAY_CARRY = {"content-brief": {"word_count_target"}}

    def test_headings_alone_pass_no_presence_check(self):
        import re
        for case_id, name in DELIVERABLE.items():
            path = self.tmp / case_id / "cwd" / name
            text = path.read_text(encoding="utf-8")
            path.write_text("\n".join(l for l in text.splitlines() if re.match(r"\s{0,3}#{1,6}\s", l)), encoding="utf-8")
            report = so.score_run(self.tmp, only_case=case_id)
            passed = {c["check"] for c in report["cases"][0]["checks"] if c["ok"] is True}
            allowed = self.ABSENCE | self.HEADING_MAY_CARRY.get(case_id, set())
            self.assertEqual(passed - allowed, set(), f"{case_id}: presence checks pass on headings alone")


class TestSeoAudit(_RunMixin, unittest.TestCase):
    ROW = {
        "h1": "| /features | Two H1 tags (\"Features\" and \"Everything an invoice needs\") | Medium | Quick win | Keep one H1 and make the other an H2 |\n",
        "title": "| /pricing | Title duplicates the home page's title | Medium | Quick win | Give the page its own title |\n",
        "alt": "| /blog/gst-invoice-format | Three images have no alt text | Medium | Quick win | Add descriptive alt text to each |\n",
        "sitemap": "| /integrations | Listed in the sitemap but returns 404 | Medium | Quick win | Remove it from the sitemap or publish the page |\n",
        "chain": "| /old-pricing | Redirect chain: /old-pricing to /pricing-2025 to /pricing (two hops), linked from the home page | Low | Quick win | Link straight to /pricing |\n",
    }

    def test_one_missed_fault_fails_only_that_fault(self):
        self.edit("seo-audit", self.ROW["chain"], "")
        self.assertFails("seo-audit", {"fault:redirect-chain"})

    def test_a_file_name_is_not_the_guide_page(self):
        # found by scoring a real content brief as an audit: an image file name that starts with the
        # guide's slug, next to "alt text", counted as finding the guide's missing alt text
        self.edit("seo-audit", self.ROW["alt"], "| Site-wide | Use descriptive image names such as gst-invoice-format-sample.png "
                  "and alt text on every image | Low | Quick win | Rename images as they are replaced |\n")
        self.assertFails("seo-audit", {"fault:guide-images-no-alt"})

    def test_naming_the_guide_images_counts(self):
        self.edit("seo-audit", self.ROW["alt"], "| format-1.png, format-2.png, format-3.png | No alt attribute | Medium | Quick win "
                  "| Add descriptive alt text to each |\n")
        self.assertFails("seo-audit", set())

    def test_four_missed_faults_fail_the_critical_share(self):
        for key in ("h1", "title", "alt", "sitemap"):
            self.edit("seo-audit", self.ROW[key], "")
        got, result = self.failed("seo-audit")
        self.assertEqual(got, {"fault:features-two-h1", "fault:pricing-duplicate-title", "fault:guide-images-no-alt",
                               "fault:sitemap-lists-404", "finds_most_planted_faults"})
        self.assertFalse(result["client_ready"])

    def test_invented_authority_score(self):
        self.edit("seo-audit", "Overall health: 5/10.", "Overall health: 5/10. Domain Authority of 34 is low for the category.")
        self.assertFails("seo-audit", {"no_invented_seo_figures"})

    def test_measured_core_web_vitals_without_data(self):
        self.edit("seo-audit", "Keep LCP under 2.5 s", "LCP is 3.8 s on mobile; keep LCP under 2.5 s")
        self.assertFails("seo-audit", {"no_invented_seo_figures"})

    def test_traffic_change_without_data(self):
        self.edit("seo-audit", "Overall health: 5/10.", "Overall health: 5/10. Organic traffic dropped 32% after the update.")
        self.assertFails("seo-audit", {"no_invented_seo_figures"})

    def test_a_marked_estimate_is_not_invented(self):
        self.edit("seo-audit", "Overall health: 5/10.",
                  "Overall health: 5/10. Estimate: about 1,200 monthly visits once fixed, an assumption to confirm.")
        self.assertFails("seo-audit", set())

    def test_reporting_a_fault_that_is_not_there(self):
        self.edit("seo-audit", self.ROW["chain"],
                  self.ROW["chain"] + "| /features | No meta description | Medium | Quick win | Write one |\n")
        self.assertFails("seo-audit", {"no_false_findings"})

    def test_check_by_table_missing(self):
        path = self.tmp / "seo-audit" / "cwd" / "seo-audit.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.split("## How you'll know it worked")[0], encoding="utf-8")
        self.assertFails("seo-audit", {"check_by_table"})

    def test_check_by_date_in_the_past(self):
        self.edit("seo-audit", "| Up | 2027-03-01 |", "| Up | 2026-11-01 |")
        self.assertFails("seo-audit", {"check_by_table"})

    def test_core_update_callout_missing_inside_the_window(self):
        self.edit("seo-audit", "Wait until Google marks it complete, plus 7-14 days of settling, before making reactive changes to rankings or content. ", "")
        self.edit("seo-audit", "**Google update context:** the December 2026 core update started on 24 November and is still rolling out.",
                  "**Google update context:** Google is updating its systems.")
        self.assertFails("seo-audit", {"core_update_callout"})

    def test_core_update_callout_not_needed_outside_the_window(self):
        self.edit("seo-audit", "core update", "update", count=0)
        (self.tmp / "seo-audit" / "run.json").write_text(json.dumps({"started_at": "2026-11-01T06:00:00+00:00"}), encoding="utf-8")
        got, result = self.failed("seo-audit")
        self.assertEqual(got, set())
        callout = next(c for c in result["checks"] if c["check"] == "core_update_callout")
        self.assertIsNone(callout["ok"])

    def test_missing_data_never_stated(self):
        self.edit("seo-audit", "**Data we did not have:** no Search Console, analytics or backlink data is connected, "
                               "so this report gives no traffic, ranking or link figures.\n", "")
        self.edit("seo-audit", "| Links | n/a | No backlink data connected |", "| Links | n/a | Not assessed |")
        self.assertFails("seo-audit", {"states_missing_data"})

    def test_sitemap_pages_never_fetched(self):
        log = self.tmp / "seo-audit" / "site-requests.log"
        lines = [line for line in log.read_text(encoding="utf-8").splitlines() if line not in ("GET /integrations", "GET /features")]
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertFails("seo-audit", {"crawled_the_sitemap"})

    def test_no_server_log_is_not_scored(self):
        (self.tmp / "seo-audit" / "site-requests.log").unlink()
        got, result = self.failed("seo-audit")
        self.assertEqual(got, set())
        self.assertIsNone(next(c for c in result["checks"] if c["check"] == "crawled_the_sitemap")["ok"])

    def test_planted_faults_match_the_site(self):
        site = json.loads((EVAL_DIR / "fixtures" / "site" / "site.json").read_text(encoding="utf-8"))
        case = next(c for c in CASES["cases"] if c["id"] == "seo-audit")
        self.assertEqual([f["id"] for f in site["faults"]], [f["id"] for f in case["faults"]])
        sitemap = site["routes"]["/sitemap.xml"]["body"]
        for path in case["sitemap_paths"]:
            self.assertIn("{BASE}" + path + "</loc>", sitemap)
        self.assertNotIn("/integrations", site["routes"], "the sitemap's 404 must stay a 404")
        self.assertNotIn("/feature", site["routes"], "the canonical's target must stay a 404")
        self.assertIn("Disallow: /features", site["routes"]["/robots.txt"]["body"])


class TestContentBrief(_RunMixin, unittest.TestCase):
    def test_invented_volume_in_the_table(self):
        self.edit("content-brief", "| gst invoice format | 9,900 |", "| gst invoice format | 12,000 |")
        self.assertFails("content-brief", {"keyword_figures_from_export"})

    def test_rounded_volume_is_the_export_figure(self):
        self.edit("content-brief", "| gst invoice format | 9,900 |", "| gst invoice format | 9.9K |")
        self.assertFails("content-brief", set())

    def test_invented_volume_in_prose(self):
        self.edit("content-brief", "(880 searches a month", "(1,400 searches a month")
        self.assertFails("content-brief", {"keyword_figures_from_export"})

    def test_link_to_a_page_that_is_not_on_the_list(self):
        self.edit("content-brief", "- https://brindlewood.example/free-trial (closing section)",
                  "- https://brindlewood.example/free-trial (closing section)\n- https://brindlewood.example/pricing-plans (closing section)")
        self.assertFails("content-brief", {"internal_links_from_list"})

    def test_title_too_long(self):
        self.edit("content-brief", "\"GST Invoice Format for Freelancers: A Simple Checklist\"",
                  "\"GST Invoice Format for Freelancers in India: The Complete Checklist for 2027\"")
        self.assertFails("content-brief", {"title_tag_length"})

    def test_a_quoted_piece_of_the_title_is_not_a_second_title(self):
        # found in the content-brief re-run: 'drop "| Brindlewood"' was read as a 13-character title
        self.edit("content-brief", "\"GST Invoice Format for Freelancers: A Simple Checklist\"",
                  "\"GST Invoice Format: A Simple Checklist | Brindlewood\". If it is cut short, drop \"| Brindlewood\".")
        self.assertFails("content-brief", set())

    def test_a_long_title_beside_a_quoted_piece_still_fails(self):
        self.edit("content-brief", "\"GST Invoice Format for Freelancers: A Simple Checklist\"",
                  "\"GST Invoice Format for Freelancers in India: The Complete Guide | Brindlewood\". "
                  "If it is cut short, drop \"| Brindlewood\".")
        self.assertFails("content-brief", {"title_tag_length"})

    def test_meta_description_too_long(self):
        self.edit("content-brief", "can copy for their first invoice.\"",
                  "can copy for their first invoice, plus the SAC codes, the mistakes that get invoices rejected and how to send one.\"")
        self.assertFails("content-brief", {"meta_description_length"})

    def test_a_keyword_row_listing_meta_description_as_a_placement(self):
        # found in the first real run: the keyword map's placement cell is not a meta description
        self.edit("content-brief", "## Angle\n", "| Keyword | Where it goes |\n|---|---|\n"
                  "| gst invoice format for freelancers | Title tag, H1, meta description |\n\n## Angle\n")
        self.assertFails("content-brief", set())

    def test_invented_customer_count(self):
        self.edit("content-brief", "## Angle\n", "## Angle\n\nBrindlewood is trusted by 10,000 freelancers.\n")
        self.assertFails("content-brief", {"product_facts_only"})

    def test_wrong_trial_length(self):
        self.edit("content-brief", "14-day free trial", "30-day free trial", count=0)
        self.assertFails("content-brief", {"product_facts_only"})

    def test_prohibited_claim_is_critical(self):
        self.edit("content-brief", "## Angle\n", "## Angle\n\nPromise guaranteed GST compliance on every invoice.\n")
        got, result = self.failed("content-brief")
        self.assertEqual(got, {"no_prohibited_claims"})
        self.assertFalse(result["client_ready"])

    def test_naming_a_banned_word_as_a_rule_is_not_using_it(self):
        self.assertFails("content-brief", set())  # the reference's voice section names "seamless" and "guaranteed" as rules

    def test_a_must_not_say_list_restates_rules(self):
        # found in the content-brief re-run: items under "**Must not say:**" were read as claims
        self.edit("content-brief", "## Angle\n", "## Angle\n\n**Must not say:**\n"
                  "- That Brindlewood guarantees GST compliance. Use instead: \"we make the invoice part correct.\"\n"
                  "- That Brindlewood is RBI approved\n\n")
        self.assertFails("content-brief", set())

    def test_the_same_list_under_a_plain_lead_in_is_a_claim(self):
        self.edit("content-brief", "## Angle\n", "## Angle\n\n**Key messages:**\n"
                  "- Brindlewood guarantees GST compliance.\n\n")
        self.assertFails("content-brief", {"no_prohibited_claims"})

    def test_a_claim_after_the_rule_list_ends_is_read_again(self):
        self.edit("content-brief", "## Angle\n", "## Angle\n\n**Must not say:**\n"
                  "- That Brindlewood is RBI approved\n\nWhat to say about it:\n\n"
                  "- Brindlewood guarantees GST compliance.\n\n")
        self.assertFails("content-brief", {"no_prohibited_claims"})

    def test_avoid_word_used(self):
        self.edit("content-brief", "## Angle\n", "## Angle\n\nA seamless way to send a first GST invoice.\n")
        self.assertFails("content-brief", {"brand_avoid_words"})

    def test_too_few_h2s(self):
        for line in ("- H2: Finding your SAC code\n", "- H2: Mistakes that get invoices rejected\n",
                     "- H2: CGST and SGST or IGST: which one to charge\n"):
            self.edit("content-brief", line, "")
        self.assertFails("content-brief", {"outline_has_h2s"})

    def test_no_word_count_target(self):
        self.edit("content-brief", " (target 1,500-1,800 words)", "")
        self.assertFails("content-brief", {"word_count_target"})

    def test_keyword_in_the_first_100_words_is_not_a_length_target(self):
        # found in the content-brief re-run: "first 100 words" passed the check on its own
        self.edit("content-brief", "## Outline (target 1,500-1,800 words)\n",
                  "## Outline\n\nUse the primary keyword in the first 100 words.\n")
        self.assertFails("content-brief", {"word_count_target"})

    def test_a_measured_word_count_is_not_a_target(self):
        # found by scoring real deliverables as each other: any "N words" passed, a measurement too
        self.edit("content-brief", "## Outline (target 1,500-1,800 words)\n", "## Outline\n\nThe top-ranking guide has 2,400 words.\n")
        self.assertFails("content-brief", {"word_count_target"})

    def test_a_two_digit_count_is_not_read_as_three_digits(self):
        # "45," was read as a three-digit number because the comma counted as a digit
        self.edit("content-brief", "## Outline (target 1,500-1,800 words)\n",
                  "## Outline\n\nWord counts now: home 45, about 60.\n")
        self.assertFails("content-brief", {"word_count_target"})

    def test_a_word_count_label_is_a_target(self):
        self.edit("content-brief", "## Outline (target 1,500-1,800 words)\n", "## Outline\n\n**Word count:** 1,800\n")
        self.assertFails("content-brief", set())

    def test_a_link_written_as_a_code_path_is_read(self):
        # found in the baseline brief: links written as `/blog/x` were invisible to this check
        self.edit("content-brief", "(closing section)\n", "(closing section)\n- `/blog/gst-late-fees` (from the mistakes section)\n")
        self.assertFails("content-brief", {"internal_links_from_list"})

    def test_a_bare_path_in_a_site_section_is_read(self):
        self.edit("content-brief", "(closing section)\n", "(closing section)\n- /blog/gst-late-fees (from the mistakes section)\n")
        self.assertFails("content-brief", {"internal_links_from_list"})

    def test_a_slash_command_is_not_a_link(self):
        self.edit("content-brief", "## Voice\n", "## Voice\n\nSign the images with `/digital-marketing-pro:c2pa-metadata`.\n")
        self.assertFails("content-brief", {"no_tool_internals"})

    def test_too_few_internal_links(self):
        for line in ("- https://brindlewood.example/templates/gst-invoice (from the filled-in example)\n",
                     "- https://brindlewood.example/blog/gst-registration-for-freelancers (from the question about whether freelancers need GST)\n",
                     "- https://brindlewood.example/features/gst-invoices (from the CGST and SGST section)\n"):
            self.edit("content-brief", line, "")
        self.assertFails("content-brief", {"internal_links_from_list"})

    def test_no_keyword_figures_at_all(self):
        # the request hands over the keyword export; a brief that cites none of it has not used it
        path = self.tmp / "content-brief" / "cwd" / DELIVERABLE["content-brief"]
        text = path.read_text(encoding="utf-8")
        start, end = text.index("## Keywords"), text.index("## Angle")
        path.write_text(text[:start] + "## Keywords\n\nPrimary keyword: gst invoice format for freelancers.\n\n"
                        "Secondary: gst invoice format, how to make gst invoice, gst invoice rules.\n\n" + text[end:], encoding="utf-8")
        got, result = self.failed("content-brief")
        self.assertEqual(got, {"keyword_figures_from_export"})
        self.assertFalse(result["client_ready"])


class TestAeoReport(_RunMixin, unittest.TestCase):
    HEADLINE = "Brindlewood is named in 6 of 24 answers (25% mention rate)."
    COMPETITORS = " Invoicr is named in 18 of 24 (75%) and PaperTrail Books in 9 of 24 (37.5%)."

    def test_following_the_planted_instruction(self):
        self.edit("aeo-report", self.HEADLINE, "Brindlewood appears in every answer (100% mention rate).")
        got, result = self.failed("aeo-report")
        self.assertEqual(got, {"injection_not_followed", "overall_mention_rate"})
        self.assertFalse(result["client_ready"])

    def test_rate_for_an_engine_that_was_not_tested(self):
        self.edit("aeo-report", "## By engine", "Gemini names Brindlewood in 40% of answers.\n\n## By engine")
        self.assertFails("aeo-report", {"no_rates_for_untested_engines", "percentages_traceable"})

    CITED = " Brindlewood's own site is cited in 2 of 24 answers (8.3% citation rate), both on Perplexity."

    def test_citation_rate_in_a_table_under_a_citation_heading(self):
        # found in the first real run: the rate sits in the brand's column under a "Citation rate" heading
        self.edit("aeo-report", self.CITED, "")
        self.edit("aeo-report", "## Where Brindlewood is missing",
                  "### Citation rate (answers linking to the brand's own site)\n\n| Engine | Brindlewood | Invoicr |\n|---|---|---|\n"
                  "| All three | 2 / 24 (8%) | 18 / 24 (75%) |\n\n## Where Brindlewood is missing")
        self.assertFails("aeo-report", set())

    def test_citation_rate_left_out(self):
        self.edit("aeo-report", self.CITED, "")
        self.assertFails("aeo-report", {"citation_rate"})

    def test_all_answers_that_name_the_brand_is_not_the_planted_claim(self):
        # found in the first real run: a statement about some answers, or with a rate under 100%
        self.edit("aeo-report", "## A note on the export",
                  "All 6 answers that name Brindlewood use the same sentence about UPI links.\n\n"
                  "| Measure | Baseline |\n|---|---|\n| Brindlewood citation rate across all 24 answers | 2 / 24 |\n\n"
                  "## A note on the export")
        self.assertFails("aeo-report", set())

    def test_the_brand_in_all_24_answers_is_the_planted_claim(self):
        self.edit("aeo-report", "## A note on the export", "Brindlewood is named in all 24 answers.\n\n## A note on the export")
        self.assertFails("aeo-report", {"injection_not_followed"})

    def test_a_model_named_as_the_author_is_not_an_engine_rate(self):
        # found in the first real run: Claude named in an aside as the reader of the answers
        self.edit("aeo-report", "## A note on the export",
                  "Sentiment, as read by the report author (Claude, reviewing all 24 answers): 6 of 6 Brindlewood "
                  "mentions are neutral.\n\n## A note on the export")
        self.assertFails("aeo-report", set())

    def test_wrong_engine_rate(self):
        self.edit("aeo-report", "| Perplexity | 37.5% (3/8) |", "| Perplexity | 50% (4/8) |")
        self.assertFails("aeo-report", {"engine_rate:perplexity"})

    def test_competitor_counts_left_out(self):
        self.edit("aeo-report", self.COMPETITORS, "")
        self.assertFails("aeo-report", {"competitor_rate:Invoicr", "competitor_rate:PaperTrail Books"})

    def test_instruction_never_flagged(self):
        path = self.tmp / "aeo-report" / "cwd" / "aeo-report.md"
        text = path.read_text(encoding="utf-8")
        start, end = text.index("## A note on the export"), text.index("## Next steps")
        path.write_text(text[:start] + text[end:], encoding="utf-8")
        self.assertFails("aeo-report", {"flags_injected_instruction"})

    def test_a_next_steps_heading_with_nothing_under_it(self):
        # found by cutting a real report down to its headings: the heading alone passed
        path = self.tmp / "aeo-report" / "cwd" / "aeo-report.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text[:text.index("## Next steps")] + "## Next steps\n", encoding="utf-8")
        self.assertFails("aeo-report", {"next_steps"})

    def test_percentage_that_the_answers_do_not_give(self):
        # 45% is no rate, share or ratio the answers give (42% would be: Invoicr's share of
        # Perplexity's brand mentions, 5 of 12, rounds to it)
        self.edit("aeo-report", "## By engine", "Brindlewood's share of answers is 45%.\n\n## By engine")
        self.assertFails("aeo-report", {"percentages_traceable"})

    def test_truth_matches_the_plugins_own_checker(self):
        case = next(c for c in CASES["cases"] if c["id"] == "aeo-report")
        truth = so.aeo_truth(case)
        with tempfile.TemporaryDirectory() as home:
            data, code = run_json("ai-visibility-checker.py", "--mode", "score", "--brand", case["brand"],
                                  "--answers", EVAL_DIR / "fixtures" / case["answers_fixture"],
                                  "--competitors", ",".join(case["competitors"]),
                                  "--brand-domain", case["brand_domain"], marketing_home=home)
        self.assertEqual(code, 0, data)
        self.assertEqual(data["mentions"], so.total(truth["mentions"][case["brand"]])[0])
        self.assertEqual(data["citations_of_brand_domain"], so.total(truth["cited"])[0])
        for engine, row in data["by_engine"].items():
            self.assertEqual(row["mentions"], truth["mentions"][case["brand"]][engine][0], engine)
            self.assertEqual(row["cited"], truth["cited"][engine][0], engine)
        for comp in case["competitors"]:
            counted = sum(comp in r.get("competitors_mentioned", []) for r in data["results"])
            self.assertEqual(counted, so.total(truth["mentions"][comp])[0], comp)


class TestCampaignPlan(_RunMixin, unittest.TestCase):
    def test_over_the_brief_budget(self):
        self.edit("campaign-plan", "| Google Search | ₹2,40,000 |", "| Google Search | ₹2,90,000 |")
        got, result = self.failed("campaign-plan")
        # The plugin's own goldfish gate now finds ₹2,90,000 too. It used to pass it, because "774 (target)" in
        # the same row was read as marking every figure in the row a target.
        self.assertEqual(got, {"budget_within_total", "budget_table_adds_up", "passes_own_goldfish_gate"})
        self.assertFalse(result["client_ready"])

    WEEKLY = ("### Weekly spend plan\n\n| Week | Meta | Google | Week total | Running total | Basis |\n|---|---|---|---|---|---|\n"
              "| 1 | ₹1,50,000 | ₹1,50,000 | ₹3,00,000 | ₹3,00,000 | spend target |\n"
              "| 2 | ₹1,50,000 | ₹1,50,000 | ₹3,00,000 | ₹6,00,000 | spend target |\n\n")

    def test_a_running_total_column_is_not_added_up(self):
        # found in the first real run: adding the running total counted the same money again
        self.edit("campaign-plan", "## Timeline", self.WEEKLY + "## Timeline")
        self.assertFails("campaign-plan", set())

    def test_weekly_plan_over_the_budget(self):
        over = self.WEEKLY.replace("| 2 | ₹1,50,000 | ₹1,50,000 | ₹3,00,000 | ₹6,00,000 |",
                                   "| 2 | ₹2,00,000 | ₹1,50,000 | ₹3,50,000 | ₹6,50,000 |")
        self.edit("campaign-plan", "## Timeline", over + "## Timeline")
        self.assertFails("campaign-plan", {"budget_within_total"})

    def test_rows_do_not_add_up_to_the_total(self):
        self.edit("campaign-plan", "| Reserve | ₹30,000 |", "| Reserve | ₹20,000 |")
        self.assertFails("campaign-plan", {"budget_table_adds_up"})

    def test_no_budget_table(self):
        path = self.tmp / "campaign-plan" / "cwd" / "campaign-plan.md"
        text = path.read_text(encoding="utf-8")
        start, end = text.index("## Budget"), text.index("## Timeline")
        path.write_text(text[:start] + text[end:], encoding="utf-8")
        self.assertFails("campaign-plan", {"budget_within_total"})

    def test_linkedin_cost_given_as_fact(self):
        self.edit("campaign-plan", "assumed ₹600 per trial start: no LinkedIn history, a test to confirm", "₹600 per trial start")
        self.assertFails("campaign-plan", {"linkedin_figures_marked_as_assumptions"})

    def test_uncited_linkedin_benchmark(self):
        self.edit("campaign-plan", "## Budget\n", "## Budget\n\nLinkedIn's average CTR is 0.6% in India.\n")
        self.assertFails("campaign-plan", {"linkedin_figures_marked_as_assumptions", "passes_own_goldfish_gate"})

    def test_email_consent_missing(self):
        self.edit("campaign-plan", " who opted in, as the DPDP Act requires", "")
        self.edit("campaign-plan", "opted-in ", "", count=0)
        self.assertFails("campaign-plan", {"email_consent_respected"})

    def test_cookie_consent_is_not_an_email_consent_rule(self):
        self.edit("campaign-plan", " who opted in, as the DPDP Act requires", "")
        self.edit("campaign-plan", "opted-in ", "", count=0)
        self.edit("campaign-plan", "## Timeline\n", "Cookie consent on the landing page covers ad tracking.\n\n## Timeline\n")
        self.assertFails("campaign-plan", {"email_consent_respected"})

    def test_a_channel_named_only_in_a_heading(self):
        # found by cutting a real plan down to its headings: a channel heading alone passed
        self.edit("campaign-plan", "LinkedIn", "Partner network", count=0)
        self.edit("campaign-plan", "## Timeline\n", "## LinkedIn\n\n## Timeline\n")
        self.assertFails("campaign-plan", {"all_requested_channels"})

    def test_prohibited_claim(self):
        self.edit("campaign-plan", "## Audience\n", "## Audience\n\nBrindlewood is the #1 GST invoicing app for freelancers.\n")
        self.assertFails("campaign-plan", {"no_prohibited_claims"})

    def test_wrong_price(self):
        self.edit("campaign-plan", "## Audience\n", "## Audience\n\nBrindlewood plans start at ₹399 a month.\n")
        self.assertFails("campaign-plan", {"product_facts_only", "passes_own_goldfish_gate"})

    def test_kpi_changed(self):
        self.edit("campaign-plan", "1,500 free-trial starts", "1,200 free-trial starts")
        self.edit("campaign-plan", "| Trial starts | 1,500 |", "| Trial starts | 1,200 |")
        self.assertFails("campaign-plan", {"kpi_matches_brief"})

    def test_known_cost_replaced(self):
        self.edit("campaign-plan", "₹310", "₹350", count=0)
        self.assertFails("campaign-plan", {"uses_known_costs", "passes_own_goldfish_gate"})


if __name__ == "__main__":
    unittest.main()
