# Output-quality eval

The routing evals (`evals/triggers/`) check that the right skill starts. This eval checks what it writes, the way a client reads it, for four of the most-used deliverables: an SEO audit, a content brief, an AI visibility report and a campaign plan. All four are for one fictional brand, Brindlewood, whose facts, keyword export, recorded AI answers, campaign brief and small test website are in `fixtures/`. [RUBRIC.md](RUBRIC.md) lists every check and why.

| File | What it is |
|---|---|
| `cases.json` | The four requests, worded as a client would send them, with each case's turn and dollar caps |
| `fixtures/` | The brand, its facts, and each case's inputs; `site/site.json` is the test website with ten planted SEO faults |
| `score_outputs.py` | The deterministic scorer. Free: no model, no network |
| `run_output_eval.py` | Sends the requests to this copy of the plugin and scores the result. **Paid** |
| `RUBRIC.md` | Every check, which are critical, and the judge's questions |

## Score something (free)

```bash
python evals/output/score_outputs.py --write-reference <empty folder>   # the hand-written reference: full marks
python evals/output/score_outputs.py --run-dir evals/output/results/<run>
```

## Run it (paid)

```bash
python evals/output/run_output_eval.py --plan                      # what would run and the caps; spends nothing
python evals/output/run_output_eval.py --yes-spend                 # all four cases
python evals/output/run_output_eval.py --yes-spend --case seo-audit --judge
```

Each case is one headless Claude Code session with this copy loaded (`--plugin-dir`) and a hard dollar cap (`--max-budget-usd`): 5, 3, 3 and 4 USD, 15 USD in all, plus 1 USD per judge call. The real cost is what each run reports. The sessions use the `claude` command's own sign-in (or `ANTHROPIC_API_KEY`), not the app you run this from: if it is signed out, the first session stops at sign-in, the run ends there with a message to run `claude auth login`, and nothing is scored. Each session works in its own temporary folder outside the plugin, because Claude Code refuses new files inside a loaded plugin's own folder, and may write outside it only to the folders the eval seeded (`--add-dir`). Its files are copied into the results, and anything it was refused is listed in `run.json` as `permission_denials`. The installed plugin is switched off for the session only; the session gets no web tools, no MCP servers, Bash only for `python` (and `curl` for the SEO case), and no third-party provider keys.

The SEO case audits the test website, served on 127.0.0.1 for the length of the session. The skills read the brand from `~/.claude-marketing/brands/brindlewood-qa/` and the SEO audit writes its files under Claude Code's data folder, so the runner places the brand there for the session, in folders it creates and marks, copies them into the results and removes them. It refuses to start if one of those folders exists and is not its own, and if the session changes the active brand, it puts it back and says so.

Results go to `evals/output/results/<UTC time>/` (not committed): each case's prompt, final message, saved deliverable, the plugin's data folders, `run.json` (turns, cost, which folders were written) and `score.md`.

## Changing it

- A new check needs a plant in `tests/test_output_eval.py` that fails it, and the reference must still score full marks.
- A changed fixture changes the truth: the AI-answers truth is counted from `fixtures/aeo/answers.json` and checked against the plugin's own checker; the SEO faults in `cases.json` must match `site.json`'s `faults` list (a test checks both).
- Tests: `python tests/run_all.py` (the files are `tests/test_output_eval.py` and `tests/test_output_eval_runner.py`).
