"""Skills and agents must not pick an image or video generator by product name.

The rule this enforces (suite-wide policy, see test_vendor_neutrality.py for the
translation cluster): models are chosen by the job they do and resolved at run
time (`scripts/resolve_model.py`, kinds such as `latest-image-google`), never
named in the instruction text. Named generators also date fast, and a skill that
tells the model "the brief must specify the model: <product>" puts the product
name into a client deliverable. The output-quality eval caught exactly that: the
content brief told the writer to use a named image model and to run a plugin
command (evals/output, case content-brief, check no_tool_internals).

Deliberately allowed (these describe the market or record a fact; they pick
nothing):
  - emerging-channels/ai-marketing-tools.md, a landscape catalog of AI tools
  - c2pa-metadata/SKILL.md, example values for the manifest's generator field,
    which records the name of whatever model made the asset
  - influencer-brief/SKILL.md, the tools creators use, listed so the brief can
    write its AI-use clause
"""
from __future__ import annotations

import re
import unittest

from _helpers import PLUGIN_ROOT

SKILLS = PLUGIN_ROOT / "skills"
AGENTS = PLUGIN_ROOT / "agents"

GENERATOR_RE = re.compile(
    r"(?i)\b(nano banana|gemini omni|midjourney|firefly|gpt[- ]?image|imagen|dall[-·. ]?e|ideogram|"
    r"veo ?\d|sora|kling|runway gen|seedance|recraft|stable diffusion)\b")

EXEMPT = {
    "skills/emerging-channels/ai-marketing-tools.md": "a landscape catalog of AI tools",
    "skills/c2pa-metadata/SKILL.md": "example values for the generator field of a C2PA manifest",
    "skills/influencer-brief/SKILL.md": "the tools creators use, for the brief's AI-use clause",
}

SLASH_COMMAND_RE = re.compile(r"/digital-marketing-pro:[a-z0-9-]+")


def instruction_files():
    for base in (SKILLS, AGENTS):
        for f in sorted(base.rglob("*.md")):
            yield f.relative_to(PLUGIN_ROOT).as_posix(), f.read_text(encoding="utf-8", errors="replace")


def section(text, heading):
    """The lines under a markdown heading, up to the next heading of the same or higher level."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == heading)
    level = len(heading) - len(heading.lstrip("#"))
    end = next((j for j in range(start + 1, len(lines))
                if re.match(r"#{1,%d} " % level, lines[j])), len(lines))
    return "\n".join(lines[start + 1:end])


class TestGeneratorNeutrality(unittest.TestCase):
    def test_no_generator_picked_by_name_on_the_instruction_surface(self):
        hits = []
        for rel, text in instruction_files():
            if rel in EXEMPT:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if GENERATOR_RE.search(line):
                    hits.append(f"{rel}:{i}: {line.strip()[:100]}")
        self.assertEqual(hits, [], "Image or video generators named on the instruction surface (name the "
                                   "capability; resolve the model with resolve_model.py):\n  " + "\n  ".join(hits))

    def test_each_exemption_is_still_needed(self):
        for rel, why in EXEMPT.items():
            path = PLUGIN_ROOT / rel
            self.assertTrue(path.is_file(), f"{rel} is gone; drop its exemption")
            self.assertTrue(GENERATOR_RE.search(path.read_text(encoding="utf-8")),
                            f"{rel} ({why}) names no generator any more; drop its exemption")

    def test_the_content_brief_asks_for_no_plugin_internals(self):
        # what the brief must contain goes to writers and designers who don't use this plugin
        text = (SKILLS / "content-brief" / "SKILL.md").read_text(encoding="utf-8")
        output = section(text, "## Output")
        self.assertIsNone(SLASH_COMMAND_RE.search(output), "the brief's own spec names a plugin command")
        self.assertIsNone(GENERATOR_RE.search(output), "the brief's own spec names an image or video model")
        self.assertIn("no model or vendor names, no plugin commands", output)

    # ── plant checks ────────────────────────────────────────────────

    def test_scanner_fires_on_planted_model_picks(self):
        for planted in ("- **Model**: `Nano Banana Pro` for stills with on-image text",
                        "Use Gemini Omni for connected packages", "alternatives (Midjourney, Firefly, GPT Image 2.6)",
                        "Veo 3.1 for reels", "a DALL-E mood board"):
            self.assertTrue(GENERATOR_RE.search(planted), planted)
        self.assertTrue(SLASH_COMMAND_RE.search("run `/digital-marketing-pro:c2pa-metadata` after"))

    def test_scanner_ignores_capability_language(self):
        clean = ("A high-fidelity image model with strong on-image text rendering; resolve "
                 "latest-image-google with resolve_model.py. Sign every AI visual with C2PA.")
        self.assertIsNone(GENERATOR_RE.search(clean))

    def test_section_reader_stops_at_the_next_heading(self):
        text = "# T\n## Output\nkeep\n### Sub\nkeep too\n## Agents Used\ndrop\n"
        self.assertEqual(section(text, "## Output"), "keep\n### Sub\nkeep too")


if __name__ == "__main__":
    unittest.main()
