---
description: "Natural phrasing for hreflang-check (the skill is never named) must route to it. Fixed 2026-12-02: the prompt named three pages of HTML but carried none, so Claude spent its one turn looking for files."
tags: [trigger, family-seo]
max_turns: 1
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill]
---

Here is the <head> HTML of our en-US, en-GB and de-DE homepages. Validate the alternate-language link tags and the x-default, and give me corrected snippets for anything wrong.

en-US (https://ledgerlane.io/):
<link rel="alternate" hreflang="en-US" href="https://ledgerlane.io/" />
<link rel="alternate" hreflang="en-GB" href="https://ledgerlane.io/uk/" />
<link rel="alternate" hreflang="de-DE" href="https://ledgerlane.io/de/" />
<link rel="alternate" hreflang="x-default" href="https://ledgerlane.io/" />

en-GB (https://ledgerlane.io/uk/):
<link rel="alternate" hreflang="en-GB" href="https://ledgerlane.io/uk/" />
<link rel="alternate" hreflang="en-US" href="https://ledgerlane.io/" />

de-DE (https://ledgerlane.io/de/):
<link rel="alternate" hreflang="de_DE" href="/de/" />
<link rel="alternate" hreflang="en-US" href="https://ledgerlane.io/" />
