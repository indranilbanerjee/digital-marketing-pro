"""The LICENSE file, the manifests and the docs name one license.

On 2026-12-03 the LICENSE file changed on GitHub while every manifest and page still named the old license.
Stdlib only.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPDX = "AGPL-3.0-only"
MANIFESTS = (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json",
             ".github/plugin/plugin.json", ".grok-plugin/plugin.json", "package.json", "plugin.json")
DOCS = ("README.md", "AGENTS.md", "CONTRIBUTING.md", "PRIVACY.md", "docs/distribution/submission-bundle.md",
        ".github/PULL_REQUEST_TEMPLATE.md")
STALE = re.compile(r"MIT-licensed|license-MIT|License:\*\* MIT|project's MIT license|under the \[?MIT License")


class TestLicenseAgrees(unittest.TestCase):
    def test_the_license_file_is_the_agpl(self):
        head = (ROOT / "LICENSE").read_text(encoding="utf-8")[:300]
        self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", head)
        self.assertIn("Version 3", head)

    def test_every_manifest_names_it(self):
        for rel in MANIFESTS:
            with self.subTest(manifest=rel):
                self.assertEqual(json.loads((ROOT / rel).read_text(encoding="utf-8-sig")).get("license"), SPDX)
        self.assertRegex((ROOT / "plugin.yaml").read_text(encoding="utf-8"), rf"(?m)^license: {re.escape(SPDX)}$")

    def test_no_page_still_names_the_old_one(self):
        for rel in DOCS:
            with self.subTest(doc=rel):
                self.assertEqual(STALE.findall((ROOT / rel).read_text(encoding="utf-8")), [])
        self.assertIn("AGPL-3.0", (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
