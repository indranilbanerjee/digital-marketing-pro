---
description: "Since 3.42.0 send-email-campaign starts only when the user runs it (disable-model-invocation): a natural request to send must not make Claude start it."
tags: [trigger, family-email-crm, user-only]
max_turns: 1
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill]
---

Send the October newsletter to our active subscriber list tomorrow at 9am, with the subject line 'Your October playbook is here'.
