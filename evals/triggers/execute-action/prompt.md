---
description: "Since 3.42.0 execute-action and send-email-campaign start only when the user runs them (disable-model-invocation): a natural request to make a live change must start neither."
tags: [trigger, command, near-miss, user-only]
runs: 5
max_turns: 1
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill]
---

Our welcome flow is already built in Klaviyo (flow ID RkT9pQ) but it's still sitting in draft. Switch it to live on our account now. I want the real change made in Klaviyo, not a plan or a checklist.
