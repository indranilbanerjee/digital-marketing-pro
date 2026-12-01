# Roadmap: Anthropic's Managed Agents (sessions, memory, outcomes, multi-agent)

**Status:** Planning document, not implemented. DMP keeps engagement state in local JSON files.
**Anthropic feature status (read 2026-12-01; review by 2027-03-01):** Managed Agents is still in **beta**. The SDK sets the beta headers itself: `managed-agents-2026-04-01` (agents, environments, sessions, events, outcomes, multi-agent, vaults, credentials, deployments) and `agent-memory-2026-07-22` (memory stores). Source: Anthropic's Claude API reference as bundled with Claude Code 2.1.330 (`shared/managed-agents-overview.md` and the pages it links). This doc first described the April-May 2026 betas; this refresh lists what has been added since.

## What Managed Agents offers now

Anthropic runs the agent loop; each session gets a container where the agent's tools run (Anthropic's cloud, or your own with a self-hosted sandbox). You create an agent once (`POST /v1/agents`: model, system prompt, tools, MCP servers, skills), then start sessions from it.

- **Sessions and events.** A session is one run of an agent; you send events to it and read its event stream, or get a webhook when its state changes.
- **Memory stores** (beta header `agent-memory-2026-07-22`). Memory that lasts across sessions, attached to a session as a resource, with versions and redaction. This is the piece DMP's brand profiles and engagement state map to.
- **Outcomes.** You define the outcome and a rubric; a separate grader sends the work back until it meets the rubric.
- **Multi-agent.** An agent can call subagents, run session threads, consult an advisor model mid-turn, and run dynamic workflows (many agents in phases) as a background run.
- **Vaults and credentials.** MCP OAuth tokens, bearer tokens and API keys are stored by Anthropic and attached to a session; an `environment_variable` credential is put in at egress, so the sandbox holds a placeholder, not the key.
- **Scheduled deployments.** An agent runs on a cron schedule, with pause and auto-pause.
- **Session budgets.** A hard dollar cap per session; the session pauses when it is reached.
- **Skills from a GitHub repository.** Skills can be loaded from a repo's `.claude/skills` at session start instead of being uploaded.

## What DMP would change to adopt this

These phases are DMP's plan, not a schedule; no release number is attached.

### Phase A: opt-in path, no breaking changes

- A brand-profile setting turns the Managed Agents path on.
- When it is on, `engagement-state.py` writes both to the local JSON files (as today) and to a memory store, so the local path keeps working.
- The dispatch steps in `skills/engagement-workflow/SKILL.md` (Parts 2, 4, 9, 10, 11) use Managed Agents subagents when the setting is on, and today's Task-tool dispatch when it is off.
- Connector keys move to vault credentials for those runs, so no key sits in the sandbox.

### Phase B: Managed Agents by default, local files as the fallback

- The setting defaults to on; local-file-only stays available.
- `engagement-state.py` becomes a thin wrapper over memory stores.
- Users who built tooling on the local JSON files get a migration path.

### Phase C: long-running engagements as managed sessions

- A multi-week engagement (12 Parts over weeks of client iteration) runs as one managed agent with its memory store as the source of truth.
- Recurring work (monthly reports, monitoring) runs as scheduled deployments with a session budget.
- Deliverables pass an outcome rubric before a human sees them. The live-write gate still needs the user's typed yes: a scheduled run cannot give approval (`docs/ALWAYS-ON-RECIPES.md`).

## What we will not do while it is in beta

- Deprecate the local-file path. Beta APIs change, and users who reach Claude through other clouds may not get Managed Agents on the same timeline.
- Require a beta header. DMP must work without Managed Agents.
- Assume prices. This refresh did not check Managed Agents pricing; check it before recommending the path for agencies running 50 to 200 brands.

## Open questions

- **Pricing** of sessions, memory stores and deployments beyond model tokens (not checked 2026-12-01).
- **Clouds.** Which clouds offer Managed Agents (Anthropic's own API; Claude on Google Cloud operated by Anthropic; Bedrock; Vertex AI; Foundry) was not checked in this refresh.
- **Migration.** A user with 50 or more brands under `~/.claude-marketing/brands/` needs a one-shot migration to memory stores; it would ship with Phase A or B.
- **Build or rent.** Whether a hosted DMP is built on Managed Agents or on its own loop is the owner's decision, not this doc's.

## Tracking

- Beta headers: `managed-agents-2026-04-01`, `agent-memory-2026-07-22`.
- Docs: platform.claude.com, Managed Agents section.
- DMP files when work begins: `skills/engagement-workflow/SKILL.md` (dispatch), `scripts/engagement-state.py` (persistence), the brand-profile schema (the setting).

## When to revisit this doc

- When Managed Agents or memory stores leave beta.
- When pricing is checked.
- When a DMP user asks for the managed path.
- By 2027-03-01 in any case (the review date above, which `tests/test_review_dates.py` enforces).

---

**This is a planning document.** No DMP code uses Managed Agents; engagement state persists to local JSON files.
