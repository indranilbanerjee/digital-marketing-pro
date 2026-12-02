# Technical Architecture Reference

**Digital Marketing Pro** -- Claude Code Plugin

This document describes the internal architecture of the Digital Marketing Pro plugin for developers and contributors. It covers file structure, the WAT framework mapping, component anatomy, the hook system, script conventions, data persistence, adaptive scoring, the v3.0 methodology layer, and extension points.

> **v3.0 note:** v3.0 introduces a methodology orchestration layer on top of the v2.x foundation. Sections 1–11 cover the v2.x architecture that remains unchanged. Section 18 is dedicated to the v3.0 methodology layer (engagement workflow, Two-Views Model, Decision Matrix, Update-Back Rule, Living Project Instruction File, engagement-state script).

---

## 1. Plugin File Structure

```
digital-marketing-pro/
├── .claude-plugin/
│   └── plugin.json                    # Plugin manifest (2026 spec: homepage, repository as a STRING url, license, keywords — NO $schema key, and repository is a string not a {type,url} object, per the plugin spec)
├── .mcp.json                          # NOT shipped (gitignored) — zero auto-connecting MCPs
├── .mcp.json.example                  # opt-in entries for vendor-published npm packages only, pinned
├── hooks/
│   ├── hooks.json                     # one PreToolUse gate (live-write steps only), nothing else
│   ├── codex-hooks.json               # empty: Codex loads this instead (it cannot answer "ask" yet)
│   └── gate_live_writes.py            # the gate: host asks before prepare / approve / fire
├── commands/                          # 5 top-level commands
├── agents/                            # 24 specialist agents
│   ├── marketing-strategist.md
│   ├── content-creator.md
│   ├── seo-specialist.md
│   ├── analytics-analyst.md
│   ├── brand-guardian.md
│   ├── media-buyer.md
│   ├── growth-engineer.md
│   ├── influencer-manager.md
│   ├── competitive-intel.md
│   ├── pr-outreach.md
│   ├── email-specialist.md            # NEW in v1.4.0
│   ├── cro-specialist.md              # NEW in v1.4.0
│   ├── social-media-manager.md        # NEW in v1.4.0
│   ├── execution-coordinator.md       # NEW in v2.0.0
│   ├── performance-monitor-agent.md   # NEW in v2.0.0
│   ├── crm-manager.md                 # NEW in v2.0.0
│   ├── memory-manager.md              # NEW in v2.0.0
│   ├── agency-operations.md           # NEW in v2.0.0
│   ├── marketing-scientist.md         # NEW in v2.1.0
│   ├── market-intelligence.md         # NEW in v2.1.0
│   ├── intelligence-curator.md        # NEW in v2.1.0
│   ├── journey-orchestrator.md        # NEW in v2.1.0
│   ├── quality-assurance.md           # NEW in v2.2.0
│   └── localization-specialist.md     # NEW in v2.2.0
├── scripts/                           # 101 Python scripts + requirements
│   ├── setup.py                       # Brand management, initialization
│   ├── campaign-tracker.py            # Campaign persistence + violation tracking
│   ├── adaptive-scorer.py             # Context-aware scoring weights
│   ├── brand-voice-scorer.py          # Voice consistency analysis
│   ├── content-scorer.py              # Content quality scoring
│   ├── social-post-formatter.py       # Platform validation (9 platforms)
│   ├── competitor-scraper.py          # Public competitor data extraction
│   ├── ai-visibility-checker.py       # AI answer engine visibility (routes: DataForSEO, SearchApi, OpenRouter, Perplexity, vendor; score mode)
│   ├── crawler-log-report.py          # What AI crawlers fetched, from access logs, checked against vendor IP lists (v3.41.0)
│   ├── connector-status.py            # Connector discovery and status reporting
│   ├── email-preview.py               # Email rendering preview
│   ├── headline-analyzer.py           # Headline effectiveness scoring
│   ├── keyword_cluster.py             # SERP-overlap keyword clustering
│   ├── readability-analyzer.py        # Readability metrics
│   ├── schema-generator.py            # JSON-LD schema markup
│   ├── utm-generator.py               # UTM parameters + QR codes
│   ├── guidelines-manager.py          # Brand guidelines CRUD (v1.3.0)
│   ├── email-subject-tester.py        # Email subject line scoring (v1.5.0)
│   ├── spam-score-checker.py          # Email spam risk analysis (v1.5.0)
│   ├── send-time-optimizer.py         # Email send time recommendations (v1.5.0)
│   ├── sample-size-calculator.py      # A/B test sample size calculator (v1.5.0)
│   ├── significance-tester.py         # A/B test significance testing (v1.5.0)
│   ├── form-analyzer.py              # Form conversion optimization (v1.5.0)
│   ├── hashtag-analyzer.py           # Social hashtag analysis (v1.5.0)
│   ├── posting-time-analyzer.py      # Social posting time optimization (v1.5.0)
│   ├── calendar-validator.py         # Content calendar validation (v1.5.0)
│   ├── tech-seo-auditor.py          # Technical SEO URL auditing (v1.6.0)
│   ├── serp-snapshot.py             # Validates a SERP-feature export for rank-monitor --features (v3.35.3)
│   ├── local-seo-checker.py         # NAP consistency + GBP completeness (v1.6.0)
│   ├── roi-calculator.py            # Campaign ROI + attribution models (v1.8.0)
│   ├── budget-optimizer.py          # Budget reallocation + diminishing returns (v1.8.0)
│   ├── clv-calculator.py            # Customer lifetime value models (v1.8.0)
│   ├── content-repurposer.py        # Content repurposing matrix (v1.8.0)
│   ├── review-response-drafter.py   # Review response generation (v1.8.0)
│   ├── ad-budget-pacer.py           # Ad spend pacing analysis (v1.8.0)
│   ├── link-profile-analyzer.py     # Backlink profile health scoring (v1.8.0)
│   ├── revenue-forecaster.py        # Revenue forecasting models (v1.8.0)
│   ├── approval-manager.py          # Execution approval workflows (v2.0.0)
│   ├── execution-tracker.py         # Execution lifecycle tracking (v2.0.0)
│   ├── performance-monitor.py       # Real-time performance monitoring (v2.0.0)
│   ├── memory-manager.py            # Memory and RAG operations (v2.0.0)
│   ├── crm-sync.py                  # CRM bidirectional sync (v2.0.0)
│   ├── report-generator.py          # Report generation and delivery (v2.0.0)
│   ├── credential-manager.py        # Agency credential profiles (v2.0.0)
│   ├── team-manager.py              # Brand team roles and assignments (v2.0.0)
│   ├── seo-executor.py              # SEO implementation and deployment (v2.1.0)
│   ├── competitor-tracker.py        # Competitor monitoring and change detection (v2.1.0)
│   ├── geo-tracker.py               # GEO visibility tracking across AI engines (v2.1.0)
│   ├── pdf-generator.py             # PDF report generation (v2.1.0)
│   ├── revenue-simulator.py         # Monte Carlo revenue simulation (v2.1.0)
│   ├── churn-predictor.py           # Customer churn risk scoring (v2.1.0)
│   ├── macro-signal-tracker.py      # Market macro signal monitoring (v2.1.0)
│   ├── creative-fatigue-predictor.py # Creative fatigue prediction (v2.1.0)
│   ├── intelligence-graph.py        # Compound intelligence graph (v2.1.0)
│   ├── journey-engine.py            # Customer journey orchestration (v2.1.0)
│   ├── growth-loop-modeler.py       # Growth loop modeling and simulation (v2.1.0)
│   ├── campaign-health-monitor.py   # Self-healing campaign monitoring (v2.1.0)
│   ├── narrative-mapper.py          # Competitive narrative mapping (v2.1.0)
│   ├── audience-simulator.py        # Synthetic audience simulation (v2.1.0)
│   ├── hallucination-detector.py    # Hallucination pattern detection (v2.2.0)
│   ├── claim-verifier.py            # Marketing claim verification (v2.2.0)
│   ├── output-validator.py          # Content structure validation (v2.2.0)
│   ├── eval-runner.py               # Master eval suite orchestrator (v2.2.0)
│   ├── goldfish-review.py           # Zero-context review of a client deliverable: pack, check, prompt (v3.41.0)
│   ├── quality-tracker.py           # Eval score tracking and regression (v2.2.0)
│   ├── eval-config-manager.py       # Per-brand eval configuration (v2.2.0)
│   ├── prompt-ab-tester.py          # Prompt variation quality comparison (v2.2.0)
│   ├── language-router.py           # Translation service routing (v2.2.0)
│   └── requirements.txt               # Python dependencies
├── skills/                            # 158 skill directories
│   ├── context-engine/                # Shared intelligence layer
│   │   ├── SKILL.md
│   │   ├── industry-profiles.md       # 22 industries
│   │   ├── compliance-rules.md        # 16 jurisdictions + 10 industries
│   │   ├── platform-specs.md          # 20+ platforms
│   │   ├── scoring-rubrics.md         # 7 scoring frameworks
│   │   ├── intelligence-layer.md      # Learning system docs
│   │   ├── guidelines-framework.md    # Guidelines structure reference (v1.3.0)
│   │   ├── execution-workflows.md     # Execution lifecycle definitions (v2.0.0)
│   │   ├── approval-framework.md      # Approval chain and risk levels (v2.0.0)
│   │   ├── platform-publishing-specs.md # Publishing API specs per platform (v2.0.0)
│   │   ├── memory-architecture.md     # 5-layer memory/RAG architecture (v2.0.0)
│   │   ├── crm-integration-guide.md   # CRM sync patterns and field mapping (v2.0.0)
│   │   ├── agency-operations-guide.md # Multi-client agency workflows (v2.0.0)
│   │   └── team-roles-framework.md    # Team roles, permissions, and assignments (v2.0.0)
│   ├── brand-setup/SKILL.md           # Brand profile creation
│   ├── switch-brand/SKILL.md          # Brand switching
│   ├── [16 modules]/                  # Core marketing modules
│   │   ├── SKILL.md                   # Module definition
│   │   └── *.md                       # Reference knowledge files
│   ├── import-guidelines/SKILL.md     # Guideline import (v1.3.0)
│   ├── import-sop/SKILL.md           # SOP import (v1.3.0)
│   ├── import-template/SKILL.md      # Template import (v1.3.0)
│   └── [164 skills total]/             # atomic skills + methodology + quality/status + compliance skills
│       └── SKILL.md                   # Skill definition
├── docs/                              # Documentation
├── README.md
├── CHANGELOG.md
├── CONTRIBUTING.md
└── LICENSE
```

**Total: ~530 files** (skills, agents, commands, and scripts, plus documentation, repo-hygiene, and issue-template files).

The 16 modules are: content-engine, campaign-orchestrator, paid-advertising, analytics-insights, aeo-geo, audience-intelligence, cro, digital-pr, funnel-architect, growth-engineering, influencer-creator, reputation-management, emerging-channels, technical-seo, local-seo, and marketing-automation.

The 164 skills accumulated across releases, covering strategy, content, SEO/AEO/GEO, paid media, analytics, CRO, execution, competitor monitoring, revenue simulation, GEO monitoring, creative intelligence, synthetic audiences, journey orchestration, evaluation/QA, multilingual support, and the v3.0 engagement methodology.

The 24 agents are: marketing-strategist, content-creator, seo-specialist, analytics-analyst, brand-guardian, media-buyer, growth-engineer, influencer-manager, competitive-intel, pr-outreach, email-specialist, cro-specialist, social-media-manager, execution-coordinator, performance-monitor-agent, crm-manager, memory-manager, agency-operations, marketing-scientist, market-intelligence, intelligence-curator, journey-orchestrator, quality-assurance, and localization-specialist. (The former `competitor-intelligence` agent merged into `competitive-intel` with a `mode: snapshot|monitoring` input.)

---

## 2. WAT Framework Mapping

The plugin follows the WAT architecture (Workflows, Agents, Tools), which separates probabilistic AI reasoning from deterministic code execution.

### Workflows (SKILL.md files + hooks.json)

SKILL.md files serve as workflow definitions. Each one specifies:

- **When to activate** -- trigger patterns and natural language phrases that route to this skill
- **What inputs are needed** -- required context, brand profile fields, user-provided parameters
- **What process to follow** -- numbered steps from brand context loading through output generation
- **What to output** -- structured deliverable format
- **Which agents to invoke** -- specialist agents required for this workflow

`hooks.json` *can* define a session lifecycle (SessionStart, PreToolUse, SessionEnd) that wraps workflows with brand context injection and compliance checking, but ships only the live-write gate (`gate_live_writes.py`, since 3.42.0) — see Section 7. The reference configuration lives in `hooks/hooks-reference.example.json`.

Together, SKILL.md files (and any hooks the user opts back in) form the "instructions" layer that the AI agent reads and follows.

### Agents (agents/*.md)

Twenty-four specialist agents with distinct expertise areas and behavior rules. Each agent:

1. Loads brand context before producing any output (Rule 1 in every agent)
2. Follows domain-specific guidelines (8-11 behavior rules including guideline enforcement)
3. Produces structured output in a defined format
4. Calls Python scripts for deterministic scoring and analysis
5. Queries MCP servers for live data when available
6. Loads brand guidelines and enforces restrictions
7. Persists campaign data and insights via campaign-tracker.py
8. Recommends handoffs to other agents when work crosses domains

Multiple agents can collaborate on a single task. For example, the `/digital-marketing-pro:campaign-plan` command invokes both marketing-strategist and media-buyer agents.

### Tools (scripts/*.py)

Eighty-six Python scripts handle deterministic execution: scoring, formatting, data persistence, and analysis. Every script:

- Accepts CLI arguments via argparse
- Produces JSON output to stdout
- Degrades gracefully when optional dependencies are missing (exit 0 + fallback JSON)
- Accepts `--brand SLUG` for brand-aware operations

**Why this separation matters:** When AI handles every step directly, accuracy compounds downward. Five steps at 90% accuracy each yields only 59% end-to-end success. By offloading scoring, formatting, and persistence to deterministic scripts, the AI agent focuses on orchestration and decision-making where it excels.

---

## 3. Module Skill Anatomy

Every module SKILL.md follows this structure:

```markdown
---
name: module-name
description: "One sentence describing when to invoke this module."
argument-hint: "[primary-input --option1 --option2]"
effort: medium
---

# Module Name

## When to Use This Skill
[Trigger patterns -- natural language phrases that route to this module]

## Brand Context (Auto-Applied)
[9-step brand context loading sequence -- identical across all 16 modules:
 1. Check session context for brand summary
 2. Load full profile from ~/.claude-marketing/brands/{slug}/profile.json
 3. Apply brand voice (formality, energy, humor, authority)
 4. Check compliance via context-engine/compliance-rules.md
 5. Reference industry benchmarks via context-engine/industry-profiles.md
 6. Use platform specs via context-engine/platform-specs.md
 7. Check campaign history via campaign-tracker.py
 8. Fallback message if no brand exists
 9. Check and enforce brand guidelines if guidelines/_manifest.json exists]

## Required Context
[What information the module needs from the user or brand profile]

## Capabilities
[Bulleted list of what the module can produce]

## Reference Knowledge Files
[List of .md files in this module's directory that inform its output]
```

The Brand Context block is standardized across all 16 modules to ensure consistent brand-aware behavior. Step 9 (guideline enforcement) was added in v1.3.0. If you modify this block, update it in all module SKILL.md files.

---

## 4. Command Skill Anatomy

Every command SKILL.md follows this structure:

```markdown
---
name: command-name
description: "One sentence describing when to invoke this command."
argument-hint: "[primary-input --option1 --option2]"
disable-model-invocation: false  # Execution skills (publish, send, launch, import, export) pair this with a mandatory "## Execution gate" typed-yes block
---

# /digital-marketing-pro:command-name

## Purpose
[What this command produces and when to use it]

## Input Required
[Parameters the user must provide or will be prompted for]

## Process
1. **Load brand context**: Read ~/.claude-marketing/brands/_active-brand.json
   for the active slug, then load profile.json. Apply voice, compliance,
   industry context. If no brand exists, prompt for brand-setup or proceed
   with defaults.
2-N. [Command-specific steps]

## Output
[Structured deliverable format]

## Agents Used
[Which specialist agents this command invokes, with their roles]
```

Step 1 is always explicit brand context loading with the full file path. This was standardized in v1.2 to replace earlier vague "load brand profile" instructions that caused inconsistent behavior.

---

## 5. Agent Definitions

Each agent file in `agents/` follows this structure (updated in v1.4.0):

```markdown
---
name: agent-name
description: "Invoke when the user needs [specialty area]."
---

# Agent Name

[Persona description: experience level, sectors covered, thinking style]

## Core Capabilities
[4-5 bullet points describing frameworks, techniques, and domain knowledge]

## Behavior Rules
1. Always load brand context first. [Specific instructions for checking
   ~/.claude-marketing/brands/ and applying brand profile data]
2-N. [Domain-specific behavioral guidelines]
N. Check brand guidelines for content. [Load guidelines/_manifest.json,
   apply restrictions, voice rules, and channel styles]

## Output Format
[How this agent structures its deliverables]

## Tools & Scripts                         # NEW in v1.4.0
[Which Python scripts to call, with exact CLI commands, arguments, and when to use them.
 All paths use scripts/script-name.py]

## MCP Integrations                        # NEW in v1.4.0
[Which MCP servers to query for live data. All marked as optional.]

## Brand Data & Campaign Memory            # NEW in v1.4.0
[Which persistent files to load from ~/.claude-marketing/brands/{slug}/:
 Always load: profile.json, guidelines/_manifest.json
 Load when relevant: campaigns/, competitors.json, insights.json, audiences.json]

## Reference Files                         # NEW in v1.4.0
[Which context-engine reference files to consult for this domain:
 scoring-rubrics.md, platform-specs.md, industry-profiles.md, etc.]

## Cross-Agent Collaboration               # NEW in v1.4.0
[Specific handoff recommendations: which agents to coordinate with, what data to pass,
 and when to request collaboration]
```

### Agent Roster

| Agent | Activates On | Primary Frameworks | Key Scripts |
|-------|-------------|-------------------|-------------|
| marketing-strategist | Strategy, planning, positioning, GTM | SOSTAC, RACE, AARRR | utm-generator, campaign-tracker, roi-calculator, budget-optimizer, revenue-forecaster |
| content-creator | Writing, copywriting, content production | PAS, AIDA, storytelling | brand-voice-scorer, content-scorer, social-post-formatter, headline-analyzer, email-preview, content-repurposer, review-response-drafter |
| seo-specialist | SEO, AEO, GEO, keywords, technical SEO, local SEO | E-E-A-T, topic clusters, Core Web Vitals | keyword_cluster, schema-generator, ai-visibility-checker, competitor-scraper, tech-seo-auditor, local-seo-checker, link-profile-analyzer |
| analytics-analyst | Metrics, KPIs, reports, anomalies | Attribution, MMM, incrementality | utm-generator, adaptive-scorer, campaign-tracker, roi-calculator, clv-calculator, budget-optimizer, revenue-forecaster, ad-budget-pacer |
| brand-guardian | Compliance, voice consistency, quality | Brand scorecards, voice scales | brand-voice-scorer, content-scorer, readability-analyzer, adaptive-scorer |
| media-buyer | Ad platforms, budget, bidding, targeting | ROAS, CPM/CPC modeling | utm-generator, content-scorer, headline-analyzer, ad-budget-pacer, budget-optimizer |
| growth-engineer | PLG, referrals, viral loops, retention | AARRR, ICE scoring, cohort analysis | content-scorer, utm-generator |
| influencer-manager | Creator partnerships, UGC, briefs | Tier frameworks, FTC compliance | social-post-formatter, content-scorer, brand-voice-scorer |
| competitive-intel | Competitor analysis, market positioning, ongoing monitoring (mode: snapshot \| monitoring) | Perceptual maps, SWOT, gap analysis, change detection | competitor-scraper, keyword_cluster, competitor-tracker, narrative-mapper, audience-simulator |
| pr-outreach | Media relations, press releases, pitches | Newsjacking, PESO model | content-scorer, readability-analyzer, headline-analyzer |
| email-specialist | Email marketing, deliverability, automation | Lifecycle, RFM, A/B testing | email-preview, content-scorer, readability-analyzer, brand-voice-scorer, headline-analyzer, adaptive-scorer, email-subject-tester, spam-score-checker, send-time-optimizer |
| cro-specialist | CRO, landing pages, A/B testing, pricing | Hypothesis testing, Bayesian analysis | content-scorer, headline-analyzer, readability-analyzer, adaptive-scorer, sample-size-calculator, significance-tester, form-analyzer |
| social-media-manager | Social media, community, content calendars | Platform-native strategy, algorithm signals | social-post-formatter, content-scorer, headline-analyzer, brand-voice-scorer, hashtag-analyzer, posting-time-analyzer, calendar-validator |
| execution-coordinator | Publishing, sending, launching campaigns | Approval workflows, risk assessment | approval-manager, execution-tracker, report-generator |
| performance-monitor-agent | Real-time metrics, anomaly detection, budget pacing | Threshold alerting, trend analysis | performance-monitor, ad-budget-pacer, campaign-tracker |
| crm-manager | CRM sync, lead management, pipeline updates | Field mapping, deduplication, lifecycle stages | crm-sync, campaign-tracker |
| memory-manager | Knowledge storage, RAG retrieval, session sync | Vector search, temporal graphs, cross-session learning | memory-manager |
| agency-operations | Multi-client portfolios, SOPs, credentials, team management | Portfolio KPIs, credential isolation, role-based access | credential-manager, team-manager, report-generator |
| marketing-scientist | Revenue simulation, churn prediction, statistical modeling | Monte Carlo, Bayesian inference, predictive analytics | revenue-simulator, churn-predictor, growth-loop-modeler |
| market-intelligence | Macro signals, market trends, competitive landscape shifts | Trend detection, signal aggregation, market mapping | macro-signal-tracker, competitor-tracker, intelligence-graph |
| intelligence-curator | Compound intelligence synthesis, cross-domain pattern detection | Intelligence graph, cross-agent synthesis, insight ranking | intelligence-graph, narrative-mapper, campaign-health-monitor |
| journey-orchestrator | Customer journey design, lifecycle stage transitions, experience optimization | Journey mapping, touchpoint orchestration, lifecycle automation | journey-engine, campaign-health-monitor, churn-predictor |
| quality-assurance | Content evaluation, hallucination detection, quality regression tracking | Multi-dimensional scoring, claim verification, regression analysis | hallucination-detector, claim-verifier, output-validator, eval-runner, quality-tracker, eval-config-manager, prompt-ab-tester |
| localization-specialist | Translation routing, transcreation, cultural adaptation, multilingual SEO | Language detection, translation quality scoring, cultural dimensions | language-router |

Every agent's Rule 1 mandates loading brand context before producing output. Every agent has a guideline enforcement rule. Every agent references campaign-tracker.py and guidelines-manager.py. These are the three most important architectural invariants in the agent system.

---

## 6. Context Engine

The shared intelligence layer lives at `skills/context-engine/` and provides reference data consumed by all modules, commands, and agents.

| File | Content | Approximate Size |
|------|---------|-----------------|
| industry-profiles.md | 22 industries with KPIs, benchmarks, compliance requirements, and recommended channels | ~1500 lines |
| compliance-rules.md | 16 geographic privacy laws (GDPR, CCPA, etc.), 10 industry regulations, FTC disclosure rules, 5 platform advertising policies, WCAG accessibility | ~800 lines |
| platform-specs.md | 8 social platforms with character limits and format specs, email specifications, 5 ad platform requirements, 11 schema markup types | ~1200 lines |
| scoring-rubrics.md | 7 scoring frameworks: content quality, ad effectiveness, email performance, landing page conversion, social engagement, PR impact, and brand voice consistency | ~400 lines |
| intelligence-layer.md | Adaptive learning system architecture -- how insights accumulate and inform future scoring | ~200 lines |
| guidelines-framework.md | Brand guidelines structure -- how to organize, store, and apply voice guides, restrictions, channel styles, and templates (v1.3.0) | ~300 lines |
| execution-workflows.md | Execution lifecycle definitions -- draft, review, approve, execute, monitor, learn stages with state machine rules (v2.0.0) | ~400 lines |
| approval-framework.md | Approval chain definitions -- risk levels (low/medium/high/critical), approval requirements per action type, budget thresholds (v2.0.0) | ~300 lines |
| platform-publishing-specs.md | Publishing API specifications per platform -- required fields, format constraints, rate limits, and error handling for WordPress, social, email, and ad platforms (v2.0.0) | ~500 lines |
| memory-architecture.md | 5-layer memory/RAG architecture -- session context, brand RAG (Pinecone/Qdrant), knowledge graph (Graphiti), agent memory (Supermemory), knowledge base (Notion/Drive) (v2.0.0) | ~400 lines |
| crm-integration-guide.md | CRM sync patterns -- field mapping for Salesforce/HubSpot/Zoho/Pipedrive, deduplication rules, bidirectional sync logic, lifecycle stage mapping (v2.0.0) | ~350 lines |
| agency-operations-guide.md | Multi-client agency workflows -- credential profiles, portfolio dashboards, SOP library management, client reporting templates (v2.0.0) | ~300 lines |
| team-roles-framework.md | Team roles, permissions, and assignments -- role definitions, capacity tracking, task routing, brand-level access control (v2.0.0) | ~250 lines |

**Critical note:** All modules reference these files. A change to compliance-rules.md affects compliance checking across the entire plugin. A change to platform-specs.md affects every content-producing module. Test broadly after modifying context-engine files.

---

## 7. Hook System

> **Shipped state (v3.42.0+):** `hooks/hooks.json` registers **one** hook, a PreToolUse gate whose `if` filters run it only for shell commands that name `approval-manager.py` or `connector_executor.py`; it answers "ask" for the prepare, approve, create-standing and fire steps so the host prompts even when an allow rule matches. Each entry sets `"onFailure": "block"`, so on Claude Code 2.1.295+ a gate that cannot run stops the step. Codex is pointed at the empty `hooks/codex-hooks.json` instead (it cannot answer "ask" yet; see SECURITY.md for every host). No lifecycle hook (v3.1.0+ removed them all). Claude Code plugin hooks have no per-directory or per-project scoping, so an always-on hook would fire on *every* operation in *every* project, not just DMP work. The three lifecycle hooks below document the **reference** behavior preserved in `hooks/hooks-reference.example.json`; those responsibilities now live at other layers (per-agent brand-compliance instructions, manual `python "${CLAUDE_PLUGIN_ROOT}/scripts/setup.py"` invocation, and per-agent MCP-write approval flows). Copy an entry from the reference file into the `hooks` object to opt back in.

When enabled, these three reference lifecycle hooks wrap a Claude Code session with brand context injection, compliance checking, and insight persistence.

### SessionStart (type: command)

- **Fires:** When a Claude Code session begins
- **Runs:** `python setup.py --check-deps --summary`
- **Behavior:** Checks Python dependencies, reads the active brand profile, and outputs a 15-line brand context summary. This summary is injected directly into Claude's context window so the AI has brand name, industry, voice settings, channels, goals, compliance requirements, and competitor names available immediately.
- **Fallback:** If Python is unavailable, falls back to `echo Digital Marketing Pro loaded` so the session still starts.

### PreToolUse (type: prompt, matcher: Write|Edit)

- **Fires:** Before Claude writes or edits any file
- **Matcher:** Only triggers on Write and Edit tool calls
- **Behavior:** First checks whether the target file is marketing content. If the file is not in a marketing plugin directory and is not a marketing deliverable (ad copy, email, social post, blog, landing page, press release), responds `SKIP` immediately. If it is marketing content and a brand profile exists, checks: (1) brand voice alignment, (2) industry compliance, (3) FTC disclosure requirements for influencer/sponsored content.
- **Design principle:** Non-marketing file operations are never delayed or interfered with. The hook is designed to be invisible for non-marketing work.

### PreToolUse (type: prompt, matcher: mcp_.*)

- **Fires:** Before Claude calls any MCP server tool
- **Matcher:** Triggers on all MCP tool calls (any tool starting with `mcp_`)
- **Behavior:** This is the execution safety gate added in v2.1.0. It intercepts every MCP tool call and determines whether the operation is a READ or WRITE. READ operations (fetching data, querying metrics) pass through immediately. WRITE operations (publishing content, sending emails, creating ad campaigns, syncing CRM records) are held for approval. The hook checks: (1) Has the user explicitly approved this specific action? (2) Has content passed brand compliance review? (3) Does the target platform match the user's stated intent? (4) For ads: Is budget within the brand's stated range? (5) For email/SMS: Are list size and consent verified? (6) For CRM writes: Will this overwrite existing records?
- **Design principle:** No external write operation executes without explicit human approval in the current conversation. READ operations are never delayed.

### SessionEnd (type: prompt)

- **Fires:** When the session ends
- **Behavior:** If marketing work was done during the session, summarizes 1-3 key insights or decisions, then persists them via `campaign-tracker.py --action save-insight`. If no meaningful marketing work occurred, skips silently.
- **Persistence:** Each insight is saved as a `session_learning` entry in the brand's insights.json rolling buffer.

---

## 8. Script Architecture

All 101 scripts in `scripts/` follow consistent conventions.

### Conventions

- **CLI interface:** argparse for all arguments. No positional-only args.
- **Output:** JSON to stdout. Parseable by the AI agent or piped to other tools.
- **Graceful fallback:** When optional dependencies (nltk, textstat, requests, etc.) are missing, scripts output `{"fallback": true, ...}` with a human-readable message and exit with code 0. They never crash with exit code 1 due to missing optional deps.
- **Brand-aware:** `--brand SLUG` loads the brand profile from `~/.claude-marketing/brands/{slug}/`.
- **Paths:** All file paths use `pathlib.Path.home() / ".claude-marketing"`. Nothing is hardcoded to a specific user directory.

### Dependency Tiers

| Tier | Dependencies | Scripts |
|------|-------------|---------|
| Zero deps (always work) | Python stdlib only | setup.py, campaign-tracker.py, utm-generator.py (basic mode), schema-generator.py, guidelines-manager.py, email-subject-tester.py, spam-score-checker.py, send-time-optimizer.py, sample-size-calculator.py, significance-tester.py, form-analyzer.py, hashtag-analyzer.py, posting-time-analyzer.py, calendar-validator.py, tech-seo-auditor.py, serp-snapshot.py, local-seo-checker.py, roi-calculator.py, budget-optimizer.py, clv-calculator.py, content-repurposer.py, review-response-drafter.py, ad-budget-pacer.py, link-profile-analyzer.py, revenue-forecaster.py, approval-manager.py, execution-tracker.py, performance-monitor.py, memory-manager.py, crm-sync.py, report-generator.py, credential-manager.py, team-manager.py, seo-executor.py, competitor-tracker.py, geo-tracker.py, pdf-generator.py, revenue-simulator.py, churn-predictor.py, macro-signal-tracker.py, creative-fatigue-predictor.py, intelligence-graph.py, journey-engine.py, growth-loop-modeler.py, campaign-health-monitor.py, narrative-mapper.py, audience-simulator.py, hallucination-detector.py, claim-verifier.py, output-validator.py, eval-runner.py, quality-tracker.py, eval-config-manager.py, prompt-ab-tester.py, language-router.py, connector-status.py |
| Lite | nltk, textstat | brand-voice-scorer.py, content-scorer.py, readability-analyzer.py, headline-analyzer.py |
| Full | + requests, beautifulsoup4, qrcode, Pillow | competitor-scraper.py, utm-generator.py (QR mode), email-preview.py |
| Optional | + openai, anthropic | ai-visibility-checker.py (API mode, vendor route only; its DataForSEO, SearchApi, OpenRouter and Perplexity routes and score mode need only the stdlib) |

The zero-deps tier ensures that core brand management and campaign tracking always work, even on a fresh Python install with no pip packages. The lite tier covers the most commonly used scoring scripts. Full and optional tiers add capabilities that require external services or heavier libraries.

### Schema Versioning

Brand profiles follow schema version `1.0.0` (defined in `setup.py` as `SCHEMA_VERSION`). The setup script includes schema migration logic for upgrading profiles created by earlier plugin versions.

---

## 9. MCP Configuration

No `.mcp.json` ships (it is gitignored) — nothing auto-connects. The tables below are the connector catalog by service. Vendor-hosted HTTP servers live in `.mcp.json.connectors-reference`; `.mcp.json.example` holds runnable entries only for packages the vendor itself publishes on npm, pinned to an exact version (`scripts/_connector_registry.py` VERIFIED_NPX_PACKAGES, enforced by `tests/test_npx_allowlist.py`).


### Server List

**Analytics & Measurement**

| Server | Setup | Purpose |
|--------|---------|---------|
| google-analytics | no verified connector: set up from the vendor's docs | GA4 traffic, conversions, audience data |
| google-search-console | no verified connector: set up from the vendor's docs | Rankings, queries, CTR for SEO |
| mixpanel | no verified connector: set up from the vendor's docs | Product analytics, event tracking, funnels (v2.0.0) |
| amplitude | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Behavioral analytics, cohort analysis, experiments (v2.0.0) |
| bigquery | no verified connector: set up from the vendor's docs | Data warehouse queries, marketing data exports (v2.0.0) |

**Advertising Platforms**

| Server | Setup | Purpose |
|--------|---------|---------|
| google-ads | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Campaign performance, keyword data, bids |
| meta-marketing | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Facebook/Instagram ads, audience insights |
| linkedin-marketing | no verified connector: set up from the vendor's docs | Ad performance, company page analytics |
| tiktok-ads | no verified connector: set up from the vendor's docs | TikTok campaign performance, creative insights |

**CRM & Customer Data**

| Server | Setup | Purpose |
|--------|---------|---------|
| hubspot | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | CRM contacts, deals, email performance |
| salesforce | no verified connector: set up from the vendor's docs | CRM pipeline, opportunity data, leads |
| zoho-crm | no verified connector: set up from the vendor's docs | Zoho CRM contacts, deals, campaigns (v2.0.0) |
| pipedrive | no verified connector: set up from the vendor's docs | Pipedrive pipeline, activities, contacts (v2.0.0) |

**Email & Marketing Automation**

| Server | Setup | Purpose |
|--------|---------|---------|
| mailchimp | no verified connector: set up from the vendor's docs | Email campaign analytics, list management |
| activecampaign | no verified connector: set up from the vendor's docs | Email automation, lead scoring, workflows |
| sendgrid | no verified connector: set up from the vendor's docs | Transactional and marketing email delivery (v2.0.0) |
| klaviyo | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | eCommerce email/SMS, flows, segmentation (v2.0.0) |
| customer-io | no verified connector: set up from the vendor's docs | Behavioral messaging, campaign orchestration (v2.0.0) |
| brevo | no verified connector: set up from the vendor's docs | Email, SMS, WhatsApp marketing campaigns (v2.0.0) |
| mailgun | no verified connector: set up from the vendor's docs | Email delivery, validation, analytics (v2.0.0) |

**Social Media Publishing (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| twitter | no verified connector: set up from the vendor's docs | Tweet posting, thread management, media upload |
| instagram | no verified connector: set up from the vendor's docs | Post scheduling, story publishing, Reels |
| linkedin-publishing | no verified connector: set up from the vendor's docs | Company page posts, article publishing |
| tiktok-content | no verified connector: set up from the vendor's docs | Video publishing, caption management |
| youtube | no verified connector: set up from the vendor's docs | Video uploads, metadata management, playlists |
| pinterest | no verified connector: set up from the vendor's docs | Pin creation, board management, rich pins |

**Commerce**

| Server | Setup | Purpose |
|--------|---------|---------|
| stripe | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Revenue data, conversion tracking, LTV |
| shopify | no verified connector: set up from the vendor's docs | eCommerce orders, products, customers, sales |

**SEO & Competitive Intelligence**

| Server | Setup | Purpose |
|--------|---------|---------|
| semrush | no verified connector: set up from the vendor's docs | Keyword research, competitor analysis |
| ahrefs | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Backlink profiles, content gap analysis |

**Productivity & Reporting**

| Server | Setup | Purpose |
|--------|---------|---------|
| google-sheets | no verified connector: set up from the vendor's docs | Report exports, content calendars |
| slack | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Marketing reports, campaign alerts |

**CMS & Website (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| wordpress | no verified connector: set up from the vendor's docs | Content publishing, post management, SEO |
| webflow | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Webflow CMS publishing, collection management |

**Memory & RAG (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| pinecone | no verified connector: set up from the vendor's docs | Vector storage for brand knowledge RAG |
| qdrant | no verified connector: set up from the vendor's docs | Vector search for semantic knowledge retrieval |
| supermemory | no verified connector: set up from the vendor's docs | Cross-session agent memory and learning |
| graphiti | no verified connector: set up from the vendor's docs | Temporal knowledge graph for campaign relationships |

**Knowledge Management (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| notion | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Team documentation, knowledge base, wikis |
| google-drive | no verified connector: set up from the vendor's docs | Document storage, brand asset access |

**Communication (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| twilio | no verified connector: set up from the vendor's docs | SMS and WhatsApp message delivery |
| intercom | no verified connector: set up from the vendor's docs | Customer messaging, support inbox, articles |

**Project Management & Testing (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| linear | no verified connector: set up from the vendor's docs | Task management, sprint tracking, issue boards |
| optimizely | no verified connector: set up from the vendor's docs | A/B testing, feature flags, experimentation |

**Database (v2.0.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| supabase | no verified connector: set up from the vendor's docs | PostgreSQL database, real-time data, auth |

**CRM (v2.1.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| odoo | no verified connector: set up from the vendor's docs | Odoo CRM contacts, deals, invoicing, inventory |
| freshsales | no verified connector: set up from the vendor's docs | Freshsales CRM leads, deals, accounts, activities |
| monday-crm | no verified connector: set up from the vendor's docs | Monday CRM boards, deals, contacts, automations |
| dynamics-365 | no verified connector: set up from the vendor's docs | Microsoft Dynamics 365 CRM leads, opportunities, accounts |
| copper | no verified connector: set up from the vendor's docs | Copper CRM contacts, deals, activities (Google Workspace native) |
| close | no verified connector: set up from the vendor's docs | Close CRM leads, activities, call tracking, sequences |
| keap | no verified connector: set up from the vendor's docs | Keap (Infusionsoft) contacts, deals, automation, invoicing |

**Project Management (v2.1.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| jira | no verified connector: set up from the vendor's docs | Jira issues, sprints, boards, project tracking |
| asana | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Asana tasks, projects, portfolios, timelines |
| clickup | no verified connector: set up from the vendor's docs | ClickUp tasks, spaces, goals, time tracking |

**Design Tools (v2.1.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| canva | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Canva design creation, templates, brand kit access |
| figma | vendor-hosted HTTP (see `.mcp.json.connectors-reference`) | Figma design files, components, comments, exports |

**SEO & Monitoring (v2.1.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| moz | no verified connector: set up from the vendor's docs | Moz domain authority, keyword research, link analysis |
| google-pagespeed | no verified connector: set up from the vendor's docs | PageSpeed Insights, Core Web Vitals, performance scores |

**Marketing Automation (v2.1.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| marketo | no verified connector: set up from the vendor's docs | Marketo leads, campaigns, smart lists, email programs |
| pardot | no verified connector: set up from the vendor's docs | Pardot prospects, campaigns, engagement scoring, forms |

**Translation Services (v2.2.0)**

| Server | Setup | Purpose |
|--------|---------|---------|
| deepl | no verified connector: set up from the vendor's docs | European and CJK translation, formality control, glossaries |
| sarvam-ai | no verified connector: set up from the vendor's docs | 22 Indic language translation, transliteration, language detection |
| google-cloud-translation | no verified connector: set up from the vendor's docs | 100+ language translation, batch processing, adaptive translation |
| lara-translate | no verified connector: set up from the vendor's docs | Marketing-context translation, translation memories, brand consistency |

### Configuration Pattern

```json
{
  "mcpServers": {
    "server-name": {
      "command": "npx",
      "args": ["-y", "<vendor-package>@<exact-version>"],
      "env": {
        "API_KEY": "${ENV_VAR_NAME}"
      },
      "description": "What this server provides"
    }
  }
}
```

Every runnable entry references its credentials via `${ENV_VAR}` placeholders, and a server only activates once you copy it into your own `.mcp.json`. A service marked "no verified connector" gets no command and no environment block: a package name the vendor does not publish could be registered by anyone, who would then receive the keys. No credentials are stored in plugin code. The plugin works fully without any MCP servers enabled -- they add live data capabilities but are not required.

---

## 10. Data Persistence Model

All persistent data lives in `~/.claude-marketing/`, never in the plugin directory (since plugins may be cached or reinstalled).

```
~/.claude-marketing/
├── settings.json                      # Global plugin settings
├── brands/
│   ├── _active-brand.json             # {"active_slug": "brand-slug"}
│   └── {slug}/
│       ├── profile.json               # Brand profile (schema 1.0.0)
│       ├── audiences.json             # Audience segments
│       ├── competitors.json           # Competitor data
│       ├── insights.json              # 200-entry rolling buffer
│       ├── campaigns/
│       │   ├── _index.json            # Campaign index
│       │   └── {id}-{date}.json       # Individual campaigns
│       ├── performance/
│       │   └── {id}-{timestamp}.json  # Performance snapshots
│       ├── guidelines/                # Brand guidelines (v1.3.0)
│       │   ├── _manifest.json         # Rule counts, categories, metadata
│       │   ├── voice-and-tone.md      # Writing style rules
│       │   ├── messaging.md           # Approved positioning, proof points
│       │   ├── restrictions.md        # Banned words, restricted claims
│       │   ├── channel-styles.md      # Per-platform tone overrides
│       │   └── visual-identity.md     # Visual brand rules
│       ├── templates/                 # Custom deliverable templates (v1.3.0)
│       ├── content-library/           # Reusable content
│       ├── voice-samples/             # Brand voice examples
│       ├── approvals/                 # Execution approval records (v2.0.0)
│       ├── executions/                # Execution history and audit trail (v2.0.0)
│       └── team/                      # Team member assignments and roles (v2.0.0)
├── credentials/                       # Agency credential profiles (v2.0.0)
│   └── {slug}.json                    # Per-brand platform credential mapping
├── sops/                              # Agency-level SOPs (v1.3.0)
├── templates/                         # Global templates
└── industry-data/                     # Cached benchmarks
```

### Key Design Decisions

- **`_active-brand.json`** is the single source of truth for which brand is currently active. Every command reads this file first.
- **`insights.json`** is a 200-entry rolling buffer. When it exceeds 200 entries, the oldest entries are dropped. This prevents unbounded growth while preserving recent learning.
- **Campaign files** use `{id}-{date}.json` naming for chronological sorting and easy cleanup.
- **Brand isolation:** Each brand slug gets its own directory. No data leaks between brands. The `switch-brand` command updates `_active-brand.json` to change context.

### Brand Profile Schema (profile.json)

The profile contains: company name, industry, business model, brand voice settings (formality, energy, humor, authority on 0.0-1.0 scales), target markets, channels, goals, compliance requirements, and competitor names. Voice settings are stored as floats (0.0-1.0) internally; the setup script's `normalize_profile()` function converts the user-facing 1-10 integer scale to this internal representation.

---

## 11. Adaptive Scoring System

`adaptive-scorer.py` wraps `content-scorer.py` with brand-aware weight computation. Instead of using fixed scoring weights, it adjusts weights based on three factors from the brand profile.

### Weight Computation Flow

1. **Load base weights** for the content type (blog, email, ad, landing_page, social)
2. **Apply industry modifier** from `INDUSTRY_WEIGHT_MODS` -- 10 industry profiles with per-dimension weights (e.g., healthcare boosts readability and spam_filler detection)
3. **Apply business model modifier** from `MODEL_WEIGHT_MODS` -- 8 business models with per-dimension weights (e.g., B2C eCommerce boosts CTA weight)
4. **Blend:** 60% industry weights + 40% business model weights
5. **Apply goal modifier** from `GOAL_WEIGHT_MODS` -- 7 goal types that add incremental boosts (e.g., lead_generation adds +0.10 to CTA and +0.05 to SEO)
6. **Regulated industry boost:** If the brand's industry is in the regulated set (healthcare, finance, legal), compliance weight gets an additional +0.10
7. **Normalize** all weights to sum to 1.0
8. **Output** final adaptive weights as JSON

### Scoring Dimensions

The system scores content across these dimensions, with weights adjusted by the flow above:

- **seo** -- keyword usage, meta optimization, search intent alignment
- **readability** -- Flesch-Kincaid, sentence complexity, vocabulary level
- **cta** -- call-to-action presence, clarity, and persuasiveness
- **structure** -- headings, formatting, logical flow, scanability
- **spam_filler** -- filler phrases, spam trigger words, content quality
- **length** -- appropriate content length for the format and platform

---

## 12. Extension Points

### Adding a New Module

1. Create `skills/{module-name}/SKILL.md` with the standard module structure (see Section 3)
2. Include the standardized Brand Context (Auto-Applied) block -- copy it from an existing module
3. Add reference knowledge files as `skills/{module-name}/*.md`
4. Update plugin documentation if the module introduces new capabilities

### Adding a New Command

1. Create `skills/{command-name}/SKILL.md` with the standard command structure (see Section 4)
2. Step 1 of the Process must be explicit brand context loading with the full `_active-brand.json` path
3. List which agents the command uses in the Agents Used section

### Adding a New Agent

1. Create `agents/{agent-name}.md` with the standard agent structure (see Section 5)
2. Rule 1 of Behavior Rules must load brand context from `~/.claude-marketing/brands/`
3. Define the Collaboration section to specify handoff points with other agents

### Adding a New Script

1. Create `scripts/{script-name}.py` following the conventions in Section 8
2. Use argparse for all arguments, output JSON to stdout
3. Implement graceful fallback for any non-stdlib dependencies
4. Accept `--brand SLUG` if the script needs brand context
5. Add dependencies to the appropriate tier in `requirements.txt`

### Adding a New MCP Server

1. Add an entry to `.mcp.json` following the pattern in Section 9
2. Use `${ENV_VAR}` placeholders for all credentials
3. Add a `description` field explaining what data the server provides
4. Document the required environment variables in the setup guide

### Extending the Context Engine

- **New industry profile:** Add to `skills/context-engine/industry-profiles.md` following the existing format (KPIs, benchmarks, compliance notes, recommended channels)
- **New compliance rules:** Add to `skills/context-engine/compliance-rules.md` under the appropriate section (geographic, industry, platform, or accessibility)
- **New platform specs:** Add to `skills/context-engine/platform-specs.md` with character limits, format requirements, and best practices
- **New scoring rubric:** Add to `skills/context-engine/scoring-rubrics.md` following the existing rubric structure

**Important:** Changes to context-engine files affect all modules and commands that reference them. Test across multiple modules after making changes.

---

## 13. Execution Layer (v2.0.0)

The execution layer bridges the gap between planning and action. Every execution follows a strict lifecycle:

```
Draft → Review → Approve → Execute → Monitor → Learn
```

### Approval Workflow

All execution actions require explicit human approval before any external write operation occurs. Risk levels determine the approval chain:

| Risk Level | Examples | Approval |
|-----------|---------|----------|
| Low | Slack notification, Sheets export, knowledge storage | Confirm and execute |
| Medium | Blog publish, social schedule, email campaign, CRM contact | Review and approve |
| High | Ad campaign, budget >$100/day, bulk email, SMS | Explicit budget/data confirmation |
| Critical | Ad >$1000/day, email >10k recipients, regulated industry | Double confirmation |

### Execution Safety Gate (reference PreToolUse Hook — disabled by default)

The `mcp_.*` PreToolUse matcher is part of the reference hook set (shipped disabled; see Section 7). The same write-approval guarantee is enforced at the agent layer and by the mandatory typed-yes "## Execution gate" blocks on the 18 execution skills even with hooks off. When enabled, the matcher intercepts all MCP tool calls and checks:
1. Is this a WRITE operation? (READ operations pass through immediately)
2. Has the user explicitly approved this specific action?
3. Has content passed brand compliance review?
4. Does the target platform match the user's stated intent?
5. For ads: Is budget within brand's stated range?
6. For email/SMS: Are list size and consent verified?
7. For CRM writes: Will this overwrite existing records?

### Memory Architecture

Five layers of persistent brand knowledge:

| Layer | Technology | Purpose | Always Available |
|-------|-----------|---------|-----------------|
| Session Context | Claude Code auto-memory | Within-session learning | Yes |
| Brand RAG | Pinecone / Qdrant | Semantic search over brand archives | Requires setup |
| Knowledge Graph | Graphiti | Temporal campaign relationships | Requires setup |
| Agent Memory | Supermemory | Cross-session shared agent learning | Requires setup |
| Knowledge Base | Notion / Google Drive | Team documentation and assets | Requires setup |

---

## 14. Intelligence Layer (v2.1.0)

v2.1.0 introduces a multi-layered intelligence system that moves beyond reactive analysis into predictive and compound intelligence.

### Compound Intelligence

The intelligence-curator agent works with `intelligence-graph.py` to synthesize insights across all domains. Rather than isolated reports from individual agents, compound intelligence detects cross-domain patterns: a drop in organic traffic correlated with a competitor's content push, connected to a seasonal trend detected in macro signals. The intelligence graph maintains weighted relationships between campaigns, channels, audiences, and outcomes over time.

### Predictive Intelligence

The marketing-scientist agent coordinates `revenue-simulator.py` and `churn-predictor.py` for forward-looking analysis. Revenue simulation uses Monte Carlo methods to model the probabilistic impact of budget changes, channel shifts, and seasonal effects. Churn prediction scores customer segments based on engagement decay, purchase recency, and behavioral signals, enabling proactive retention campaigns before revenue loss materializes.

### Market Intelligence

The market-intelligence agent uses `macro-signal-tracker.py` to monitor external market signals: competitor moves, industry trends, regulatory changes, and macroeconomic indicators. These signals feed into campaign planning and budget allocation decisions, ensuring strategy adapts to market conditions rather than operating in a vacuum.

### Creative Intelligence

`creative-fatigue-predictor.py` monitors active ad creatives for fatigue signals: declining CTR, rising frequency, audience saturation curves. It predicts when a creative will exhaust its effectiveness and triggers refresh recommendations before performance degrades. Content decay scanning (`/digital-marketing-pro:content-decay-scan`) applies similar logic to organic content, prioritizing refreshes by estimated revenue impact.

### Self-Healing Operations

`campaign-health-monitor.py` continuously evaluates active campaign health across all connected platforms. When it detects anomalies (budget pacing issues, deliverability drops, sudden CPA spikes), it generates corrective action recommendations and can trigger alerts via the notification system. This moves campaign management from periodic manual review to continuous automated monitoring.

---

## 15. Novel Capabilities (v2.1.0)

v2.1.0 introduces capabilities that go beyond traditional marketing automation:

- **Revenue simulation with Monte Carlo** -- Model the probabilistic revenue impact of budget changes, channel reallocation, and seasonal effects using Monte Carlo simulation rather than deterministic forecasting
- **Churn prediction** -- Score customer segments for churn risk based on behavioral signals, enabling proactive retention campaigns
- **GEO monitoring across AI engines** -- Track brand visibility across ChatGPT, Perplexity, Gemini, and Google AI Overviews with entity consistency auditing across Wikidata and Knowledge Panels
- **Competitor monitoring with change detection** -- Ongoing competitive scanning with automated alerts for pricing changes, new content, positioning shifts, and share-of-voice movement
- **Self-healing campaigns** -- Continuous campaign health monitoring with automated anomaly detection and corrective action recommendations
- **Creative fatigue prediction** -- Predict when ad creatives will exhaust their effectiveness and trigger refresh cycles before performance degrades
- **Content decay scanning** -- Identify decaying organic content and prioritize refreshes by estimated revenue impact
- **Compound intelligence** -- Cross-domain pattern detection that synthesizes insights from SEO, paid, CRM, and market signals into unified strategic recommendations
- **Synthetic audience testing** -- Simulate focus groups, message tests, and price sensitivity analysis from CRM data and audience profiles
- **Journey orchestration** -- Design and manage customer journeys with lifecycle stage transitions and touchpoint sequencing
- **Growth loop modeling** -- Model viral loops, referral mechanics, and compound growth systems with simulation
- **Dark funnel intelligence** -- Track brand visibility and influence in unattributable channels (AI answers, podcasts, communities, word-of-mouth)
- **Competitive narrative warfare** -- Monitor and counter competitor narratives across AI engines, review platforms, and social channels

---

## 16. Evaluation Layer

The eval layer ensures content quality through automated multi-dimensional scoring before publication.

### Components
- **eval-runner.py** — Master orchestrator that runs the full eval suite via subprocess
- **hallucination-detector.py** — Pattern-based detection of fabricated statistics, fake URLs, unsubstantiated claims
- **claim-verifier.py** — Cross-checks claims against user-provided evidence files
- **output-validator.py** — Validates content structure against 8 built-in schemas
- **quality-tracker.py** — Persists eval scores, tracks trends, detects regression
- **eval-config-manager.py** — Manages per-brand quality thresholds and weights
- **prompt-ab-tester.py** — Tracks and compares quality across content variations
- **goldfish-review.py** — A zero-context review of a client deliverable (`/digital-marketing-pro:check --goldfish`): one packet file holding only the deliverable, the brief and the brand profile; a deterministic check for unstated money figures (a figure worked out from stated ones, such as a share, a split that adds up or a running total, counts as stated) and uncited benchmark rates (exit 3); and a reviewer prompt for the quality-assurance agent that names only the packet, with a labelled weaker form for hosts without subagents

### Eval Flow
1. Content created by content-creator agent
2. Content-producer agents run a built-in hallucination check before returning drafts (the reference Write|Edit hook, disabled by default, can scan on save if re-enabled — see Section 7)
3. eval-runner.py runs full or quick eval (6 or 3 dimensions)
4. Composite score computed with configurable weights → letter grade (A+ through F)
5. quality-tracker.py logs result for trend tracking
6. execution-coordinator checks score against auto-reject threshold before approval
7. quality-assurance agent synthesizes results and recommends fixes

### Quality Assurance Agent
Orchestrates the full eval pipeline, maintains quality baselines, detects regression, and provides actionable fix recommendations.

---

## 17. Multilingual Layer

The multilingual layer enables content creation, translation, and cultural adaptation across 35+ languages.

### Translation MCP Servers
- **DeepL** — 30+ languages, European/CJK strength, formality control, glossaries
- **Sarvam AI** — 22 Indic languages (Hindi, Tamil, Telugu, Bengali, etc.), transliteration
- **Google Cloud Translation** — 100+ languages, broadest coverage, batch translation
- **Lara Translate** — Translation memories, context-aware marketing translation

### Routing
language-router.py automatically selects the optimal translation service:
- The router names a capability kind per language family (translation.indic, translation.european, translation.cjk, …) with selection criteria — never a product from a shipped table
- A concrete service resolves at run time: brand `translation_preferences` first, then translation MCP servers found live in `.mcp.json` (judged against the criteria)
- Nothing connected → `basis: unresolved` plus a resolution ladder (harness's own multilingual capability with mandatory scoring → user's already-connected tools → ask and record)

### Localization Specialist Agent
Manages translation routing, transcreation for emotional content, cultural adaptation, multilingual SEO, and translation quality assurance.

### Transcreation
For emotional content (CTAs, slogans, headlines), the framework supports cultural recreation rather than literal translation — using brief templates, cultural dimension mapping, and quality rubrics.

---

## Architectural Invariants

These are rules that must not be broken when extending the plugin:

1. **Brand context first.** Every module, command, and agent must load brand context before producing marketing output. This is the single most important design rule.
2. **Scripts never crash on missing deps.** Optional dependency imports must be wrapped in try/except with fallback JSON output and exit code 0.
3. **No credentials in code.** All API keys and tokens go through environment variables or `~/.claude-marketing/` config files.
4. **Persistent data in ~/.claude-marketing/ only.** The plugin directory may be cached, relocated, or reinstalled. User data must survive that.
5. **JSON output from scripts.** All script output must be machine-parseable JSON so the AI agent can consume it programmatically.
6. **SKILL.md frontmatter required.** Every skill directory must have a SKILL.md with `name` and `description` in YAML frontmatter for Claude Code's skill discovery.
7. **PreToolUse must not block non-marketing work.** If the compliance hook is ever re-enabled (it ships disabled — see Section 7), it must respond `SKIP` for any file that is not marketing content.
8. **Execution requires approval.** Every action that writes to an external platform must be explicitly approved by the user in the current conversation. No automated execution without human confirmation.
9. **Credential isolation.** Agency credential profiles must never leak data between brands. Each brand's credentials are stored separately and switched explicitly.

---

## Skill Platform Features

Added in v2.5.1, these frontmatter fields enhance the skill experience in Claude Code and Cowork.

### argument-hint

Provides autocomplete placeholder text in the Skills UI. Added to every skill that takes arguments.

```yaml
argument-hint: "[URL]"                           # seo-audit
argument-hint: "[product/service --budget=N]"    # campaign-plan
argument-hint: "[brand-name --full]"             # brand-setup
argument-hint: "[competitor1, competitor2, ...]"  # competitor-analysis
```

Guidelines for new skills:
- Use `[brackets]` for required inputs, `--flag` for options
- Keep under 60 characters
- Show the most common usage pattern

### effort

How hard Claude thinks while the skill runs (3.44.0; every skill sets it, `tests/test_skill_effort.py` checks). On the Claude 5 models the default differs by model, so each skill names its own depth instead of taking the session's:

```yaml
effort: low      # 24 of the 164: lookups, status, settings, saving and recalling (status, help, switch-brand)
effort: medium   # 91 of the 164: drafting, planning and the approval-gated live writes
effort: high     # 46 of the 164: audits, analyses and strategy plans (seo-audit, attribution-report, media-plan)
effort: max      # 3 of the 164: engagement-workflow, four-core-documents, growth-plan
```

It names the job's depth, not a model, so the rule against hardcoding model ids still holds.

Agents set no `effort` on purpose (3.45.0), with one exception. Claude Code runs an agent that has no `effort` of its own at the level the calling skill set for that turn, while an agent's own `effort` would override it (Claude Code docs, sub-agents page, read 2026-12-02). So an analyst dispatched by the 12-Part engagement thinks at `max`, and the same analyst dispatched by a quick check stays light. The exception is `memory-manager` at `low`: it stores, indexes and looks up, whoever calls it. `tests/test_skill_effort.py` checks both.

### disable-model-invocation + Execution gates

All 18 execution skills that write to external platforms ship `disable-model-invocation: false` (so Claude can route to them in conversation) paired with a mandatory typed-yes **"## Execution gate"** block: the skill must present a full Execution Summary (recipients / spend / changes / compliance), the user must explicitly type `yes` (any other input cancels), failed executions are never auto-retried, and the approval is recorded via `approval-manager.py` before anything touches a live system.

```yaml
disable-model-invocation: false
```

**Execution skills (18):** publish-blog, send-email-campaign, launch-ad-campaign, schedule-social, send-report, send-sms, send-notification, data-export, data-import, crm-sync, lead-import, pipeline-update, segment-audience, seo-implement, launch-plan, live-dashboard, credential-switch, redirect-manager

This is a defense-in-depth measure alongside the MCP write approval hook (Section 7). The hook catches MCP writes at the tool level; the Execution gate catches them at the skill level.

### evals/evals.json

Structured test cases for quality benchmarking. Added to 3 key skills: campaign-plan, seo-audit, content-engine.

```
skills/
├── campaign-plan/
│   ├── SKILL.md
│   └── evals/
│       └── evals.json    # 3 test cases
├── seo-audit/
│   ├── SKILL.md
│   └── evals/
│       └── evals.json    # 2 test cases
└── content-engine/
    ├── SKILL.md
    └── evals/
        └── evals.json    # 3 test cases
```

Each eval contains:
- `prompt` — realistic user input
- `expected_output` — description of what the skill should produce
- `assertions[]` — verifiable checks (type: `quantitative` for measurable criteria, `qualitative` for judgment-based criteria)

When adding evals to new skills, follow this pattern and include 2-3 test cases covering different scenarios.

---

## 18. v3.0 — The Engagement Methodology Layer

v3.0 introduces a methodology orchestration layer on top of the v2.x foundation. This section covers the new components introduced in v3.0.

### 18.1 New Files Added in v3.0

```
digital-marketing-pro/
├── commands/
│   └── engagement.md                                # NEW: /digital-marketing-pro:engagement command
├── scripts/
│   └── engagement-state.py                          # NEW: persistence + Decision Matrix engine
├── skills/
│   ├── engagement-workflow/SKILL.md                 # NEW: 12-Part orchestrator
│   ├── four-core-documents/SKILL.md                 # NEW: produces Part 3 (61 steps)
│   ├── client-validation-document/SKILL.md          # NEW: produces Part 5
│   ├── growth-plan/SKILL.md                         # NEW: produces Part 8 flagship
│   ├── yearly-planner/SKILL.md                      # NEW: produces Part 8 companion
│   ├── continuous-improvement-loop/SKILL.md         # NEW: produces Part 12
│   └── context-engine/                              # 23 NEW reference docs:
│       ├── engagement-flow-methodology.md           # Master 12-Part spec
│       ├── four-core-documents-spec.md              # 61-step specification
│       ├── two-views-model.md                       # v1 + v2 architecture
│       ├── decision-matrix-rerun.md                 # When to re-run what
│       ├── update-back-rule.md                      # Versioning protocol
│       ├── stone-vs-opinion.md                      # Confidence tagging
│       ├── living-instruction-file-spec.md          # LIF schema
│       ├── five-digital-markets.md                  # Channel taxonomy
│       ├── channel-families.md                      # 7 families x 17 channels
│       ├── in-market-out-market.md                  # 3-5% vs 95-97% audience split
│       ├── decision-framework.md                    # Multi-dimensional decision-making
│       ├── unit-economics-framework.md              # CAC / LTV / payback
│       ├── actionable-persona-format.md             # 6-question format
│       ├── b2b-decision-making-unit.md              # User / Influencer / DM / Gatekeeper
│       ├── three-scenario-forecasting.md            # Conservative / Moderate / Aggressive
│       ├── 30-60-90-framework.md                    # Foundation / Validation / Optimisation
│       ├── reporting-cadence.md                     # daily / weekly / monthly / quarterly / annual
│       ├── fixed-vs-variable-budget.md              # Fixed monthly + Variable reserve
│       ├── competitor-3-question-output.md          # Required output for competitor analysis
│       ├── india-market-context.md                  # Regional context module
│       ├── growth-plan-template.md                  # 11-section deliverable structure
│       ├── yearly-planner-template.md               # 12-month operational structure
│       └── monthly-report-template.md               # 9-section monthly structure
└── docs/
    └── engagement-methodology.md                    # NEW: user-facing methodology guide
```

### 18.2 Component Architecture

The methodology layer flows from the `/digital-marketing-pro:engagement` command (entry point) through the `engagement-workflow` skill (orchestrator), which delegates to part-specific skills. All persistence flows through `scripts/engagement-state.py` to the engagement directory tree.

Components:

- **Entry point:** `commands/engagement.md` — defines the `/digital-marketing-pro:engagement` subcommands
- **Orchestrator:** `skills/engagement-workflow/SKILL.md` — reads engagement state, reads Living Project Instruction File, delegates to part-specific producers
- **Part producers (new in v3.0):** `four-core-documents` (Part 3), `client-validation-document` (Part 5), `growth-plan` (Part 8), `yearly-planner` (Part 8), `continuous-improvement-loop` (Part 12)
- **Part producers (existing v2.x):** Parts 2, 4, 7, 9, 10, 11 use existing skills (market-intelligence, competitor-analysis, audience-intelligence, campaign-orchestrator, content-engine, channel-specific paid-advertising/aeo-geo skills, etc.)
- **Persistence engine:** `scripts/engagement-state.py` — atomic JSON writes; 14 subcommands; the only authorised writer of `_engagement.json`
- **Storage:** `~/.claude-marketing/brands/{brand}/engagements/{id}/` — canonical directory tree

### 18.3 _engagement.json — State Schema

```json
{
  "schema_version": "1.0.0",
  "brand": "acme-corp",
  "engagement_id": "2026-q2",
  "created_at": "2026-05-03T10:00:00Z",
  "last_updated_at": "2026-05-03T10:00:00Z",
  "current_part": "1",
  "parts": {
    "1": {
      "name": "Client Inputs",
      "type": "intake",
      "status": "in_progress",
      "started_at": "2026-05-03T10:00:00Z",
      "completed_at": null,
      "subdocs": [],
      "notes": ""
    },
    "3": {
      "name": "Four Core Documents",
      "type": "strategy",
      "status": "not_started",
      "started_at": null,
      "completed_at": null,
      "subdocs": ["3.1", "3.2", "3.3", "3.4"],
      "notes": ""
    }
  },
  "rerun_decisions": [
    {
      "timestamp": "2026-05-15T14:00:00Z",
      "triggers": ["competitors_changed", "positioning_changed"],
      "triggered_reruns": ["3.1", "3.2", "3.3", "3.4", "4.1", "4.2"],
      "user_decision": "approved",
      "executed_reruns": ["3.1", "3.2", "3.3", "3.4", "4.1", "4.2"],
      "skipped_reruns": [],
      "notes": ""
    }
  ],
  "version_history": {
    "3.1": [
      {"version": "v1.0", "updated_at": "...", "reason": "Initial unbiased research", "previous_version": null},
      {"version": "v2.0", "updated_at": "...", "reason": "Part 6 re-run after client validation", "previous_version": "v1.0"},
      {"version": "v2.1", "updated_at": "...", "reason": "Segment X CAC corrected (Update-Back)", "previous_version": "v2.0"}
    ]
  },
  "lif_change_log": [
    {"timestamp": "...", "section": "Recent Corrections", "summary": "Segment X CAC corrected"}
  ]
}
```

### 18.4 Part Status Lifecycle

```
not_started -> in_progress -> (completed | awaiting_input | blocked | deferred)
                  ^                |
                  └────────────────┘  (re-open via mark-part-started --force)
```

Valid statuses: `not_started`, `in_progress`, `awaiting_input`, `blocked`, `completed`, `deferred`.

### 18.5 Decision Matrix Rules

The Decision Matrix in `engagement-state.py` implements these rules (per `skills/context-engine/decision-matrix-rerun.md`):

| Trigger | Triggered re-runs |
|---------|-------------------|
| `competitors_changed` | 3.1, 3.2, 3.3, 3.4, 4.1, 4.2 |
| `target_market_changed` | 4.3, 4.4 |
| `audiences_changed` | 3.2, 3.3, 3.4 |
| `positioning_changed` | 3.3 |
| `budget_or_scope_changed` | 3.4 |
| `pricing_or_offering_changed` | 3.1 |
| `unit_economics_changed` | 3.1 |
| `minor_corrections_only` | (none — no v2 re-runs) |

The triggered re-run set is the union of all matched triggers' re-run lists.

### 18.6 Storage Conventions

- **Atomic writes:** `engagement-state.py` writes to `<filename>.tmp` and renames atomically. Prevents partial writes corrupting JSON.
- **Versioning:** v1.0 -> v1.1 (minor v1 correction) -> v2.0 (Part 6 re-run) -> v2.1 (Update-Back correction). Old versions are preserved as separate files; nothing is overwritten.
- **JSON I/O contract:** every `engagement-state.py` command returns JSON to stdout. Errors go to stderr with exit code 1. Skills consume the JSON output programmatically.
- **CLAUDE_PLUGIN_DATA respected:** when set, the workspace is `$CLAUDE_PLUGIN_DATA/digital-marketing-pro/`; otherwise falls back to `~/.claude-marketing/`.

### 18.7 Skill Frontmatter Conventions for v3.0

The 6 new methodology skills declare two frontmatter fields, under `metadata`:

```yaml
metadata:
  engagement-part: "3"          # Which part this skill produces (1-12, or "orchestrator")
  view-preference: v2-primary   # v1-only / v1-primary / v2-only / v2-primary / both
```

Both sit under `metadata` (since 3.45.0): Claude Code ignores unknown top-level keys, but claude.ai's skill upload and the Skills API refuse them.

`view-preference` controls which version of source documents the skill loads:

- `v2-primary` — load v2 docs; fall back to v1 only if specific doc has no v2
- `v1-primary` — load v1 docs always
- `both` — load both v1 and v2 versions; the skill content compares them
- `v1-only` — load only v1 (used by ideation skills + Part 5 client validation)
- `v2-only` — load only v2 (used by execution-only skills)

Existing v2.x skills do not require these fields. They are additive for skills that participate in the engagement workflow.

### 18.8 Living Project Instruction File Update Triggers

The LIF is auto-updated when:

1. A source document version is bumped (any v1.X -> v2.0 -> v2.X)
2. An Update-Back action completes
3. An engagement part is marked completed or started
4. A compliance violation is detected (via the reference PreToolUse hook if the user re-enables it, or per-agent compliance checks)
5. The optional daily background pull updates health indicators

Skills should never hand-edit the LIF body. Always go through `engagement-state.py lif-log-change` for change-log entries; the LIF body sections are auto-maintained by the engagement-state script.

### 18.9 Backward Compatibility

v3.0 is purely additive. Specifically:

- All v2.x skills, agents, scripts, hooks, commands continue to work unchanged
- The brand profile system at `~/.claude-marketing/brands/{slug}/profile.json` is untouched
- Existing `setup.py`, `campaign-tracker.py`, `adaptive-scorer.py`, etc. continue to function
- Engagements are stored under `engagements/` subdirectory of the brand directory — sits alongside existing `campaigns/`, `performance/`, `insights.json`, `guidelines/`, etc.
- Single-skill invocations (e.g., `/digital-marketing-pro:content-engine`) work without an engagement context, just as in v2.7

A user can adopt the methodology selectively: brand A may use the full engagement workflow; brand B may continue with one-off commands. Both work in the same plugin installation.

### 18.10 Where to Read More

- **User-facing guide:** [docs/engagement-methodology.md](engagement-methodology.md)
- **Methodology specification:** [skills/context-engine/engagement-flow-methodology.md](../skills/context-engine/engagement-flow-methodology.md)
- **Four Core Documents 61-step spec:** [skills/context-engine/four-core-documents-spec.md](../skills/context-engine/four-core-documents-spec.md)
- **Decision Matrix specification:** [skills/context-engine/decision-matrix-rerun.md](../skills/context-engine/decision-matrix-rerun.md)
- **Update-Back Rule:** [skills/context-engine/update-back-rule.md](../skills/context-engine/update-back-rule.md)
- **Two-Views Model:** [skills/context-engine/two-views-model.md](../skills/context-engine/two-views-model.md)
- **LIF schema:** [skills/context-engine/living-instruction-file-spec.md](../skills/context-engine/living-instruction-file-spec.md)
- **Engagement state script source:** `scripts/engagement-state.py`
- **Engagement command:** `commands/engagement.md`

### 18.11 Adding New Methodology Components

Pattern for adding a new context-engine reference doc:

1. Save to `skills/context-engine/<name>.md` with relevant cross-references
2. Reference it from at least one consuming skill via `[link](../context-engine/<name>.md)`
3. Add it to the user-facing guide at `docs/engagement-methodology.md` Section 13
4. Update CHANGELOG with the addition

Pattern for adding a new methodology skill:

1. Create `skills/<skill-name>/SKILL.md` with frontmatter including `engagement-part`, `view-preference`, `triggers`, `user-invocable`
2. Reference the relevant context-engine docs in the SKILL.md body
3. If the skill produces persistent output, write it to the canonical location under `engagements/{id}/part-XX-.../`
4. If the skill changes engagement state, invoke `engagement-state.py` (do not hand-write `_engagement.json`)
5. If the skill changes source documents, trigger a version bump and an LIF change log entry
6. Add the skill to `commands/engagement.md` if it should be exposed as a `/digital-marketing-pro:engagement <subcommand>` shortcut
