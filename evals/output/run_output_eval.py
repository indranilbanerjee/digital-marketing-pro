#!/usr/bin/env python3
"""run_output_eval.py: send the output-quality cases to Digital Marketing Pro and score what it writes.

Each case in cases.json is sent to a headless Claude Code session that has this copy of
the plugin loaded (--plugin-dir), with the fictional brand set up for it. When the
session ends, what it saved is copied into the results folder and scored by
score_outputs.py. An optional model judge then reads each deliverable for what a script
cannot decide (is it specific, would a client act on it); its verdicts are reported
apart from the deterministic score.

THIS SPENDS MONEY. Every case is a real model session on your Claude account or API
bill. Nothing runs without --yes-spend, every case has a hard dollar cap
(--max-budget-usd, passed to Claude Code), and --plan prints what would run, with the
caps, without calling anything.

    python evals/output/run_output_eval.py --plan
    python evals/output/run_output_eval.py --yes-spend [--case seo-audit] [--judge] [--model <alias>] [--judge-model <alias>]

Where things go. The plugin's scripts get a throw-away workspace (CLAUDE_MARKETING_HOME
and CLAUDE_PLUGIN_DATA point inside the results folder). The skills' own text names two
fixed folders as well, the brand folder under ~/.claude-marketing/brands/ and Claude
Code's data folder for a --plugin-dir copy, so the fixture brand is also placed there
for the session, in folders this run creates and marks, and those folders are copied
and removed afterwards. Nothing else in ~/.claude-marketing is written; the active-brand
file is never changed by this script, and if the session changes it, it is put back and
the run says so.

Safety: the session gets Bash only for `python` (and `curl` for the SEO case, which
audits a small fictional site served on 127.0.0.1 by this script), no web tools, no MCP
servers, and an environment with third-party provider keys removed. The installed Digital
Marketing Pro from the marketplace is switched off for the session only (a --settings
flag, nothing saved), so only the copy under test answers.

Exit codes: 0 ran and scored, 1 a case failed to run, 2 bad arguments or refused to
start (no --yes-spend, a folder it would overwrite). Never reads stdin.
"""

import argparse
import datetime
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
import score_outputs as so  # noqa: E402

MARKER = ".output-eval-seeded"
INSTALLED_IDS = ["digital-marketing-pro@neels-plugins"]
SESSION_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Skill,Agent,TodoWrite"
ALLOWED = ["Read", "Write", "Edit", "Glob", "Grep", "Skill", "Agent", "TodoWrite",
           "Bash(python:*)", "Bash(python3:*)", "Bash(py:*)"]
# Claude Code's own sign-in must survive; every other key-like variable is removed.
KEEP_KEYS = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"}
KEY_LIKE = re.compile(r"(_API_KEY|_API_SECRET|_SECRET|_TOKEN|_KEY)$")
INPUTS = {"facts": ("brand", "facts.md"), "keywords": ("content-brief", "keywords.csv"),
          "pages": ("content-brief", "internal-pages.txt"), "answers": ("aeo", "answers.json"),
          "brief": ("campaign", "brief.md")}


def candidate_roots(slug):
    """The brand-scoped folders the skills' text names outright, outside the throw-away
    workspace: the brand folder the skills read the profile from and save SEO runs in, and
    Claude Code's data folder for a --plugin-dir copy, where earlier versions saved SEO runs
    (still watched, so a skill that goes back to saving there shows up in the results)."""
    home = Path.home()
    return {
        "home-brand-folder": home / ".claude-marketing" / "brands" / slug,
        "claude-plugin-data": home / ".claude" / "plugins" / "data" / "digital-marketing-pro-inline" / slug,
    }


def active_brand_file():
    return Path.home() / ".claude-marketing" / "brands" / "_active-brand.json"


# A reply like these, with no cost, means the claude command could not sign in, so nothing was tested.
SIGN_IN_FAILURES = ("failed to authenticate", "invalid api key", "please run /login", "not logged in")
SIGN_IN_HELP = ("The claude command is not signed in, so nothing was tested or scored. "
                "Run `claude auth login` in a terminal, then run this again.")


def sign_in_failed(out):
    """True when the session stopped at sign-in: an error reply naming it, and nothing spent."""
    reply = str(out.get("result") or "").lower()
    return bool(out.get("is_error")) and not out.get("total_cost_usd") and any(s in reply for s in SIGN_IN_FAILURES)


def work_folder(label):
    """A folder for the session to work in, outside the plugin under test: Claude Code
    refuses new files inside a --plugin-dir plugin's own folder as "sensitive", and a
    headless session cannot ask for approval. Its contents are copied into the results."""
    return Path(tempfile.mkdtemp(prefix=f"{label}-"))


def denials_of(out):
    """The tool calls the session was refused, so a blocked save shows in run.json."""
    found = []
    for d in out.get("permission_denials") or []:
        args = d.get("tool_input") or {}
        found.append({"tool": d.get("tool_name"), "target": args.get("file_path") or args.get("command")})
    return found


def session_env(marketing_home, plugin_data, plugin_root=None):
    env = {k: v for k, v in os.environ.items() if k in KEEP_KEYS or not KEY_LIKE.search(k)}
    env["CLAUDE_MARKETING_HOME"] = str(marketing_home)
    env["CLAUDE_PLUGIN_DATA"] = str(plugin_data)
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    # "${CLAUDE_PLUGIN_ROOT}/scripts/..." must reach the copy under test, not the installed plugin
    if plugin_root is not None:
        env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
    return env


def mark(folder):
    (folder / MARKER).write_text("made by evals/output/run_output_eval.py\n", encoding="utf-8")


def seed_root(folder, profile=None):
    """Create a brand-scoped folder for this run, refusing one this eval did not make."""
    if folder.exists() and not (folder / MARKER).exists():
        raise FileExistsError(f"{folder} exists and was not made by this eval; refusing to touch it")
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    if profile is not None:
        shutil.copy2(profile, folder / "profile.json")
    mark(folder)
    return folder


def seed_workspace(ws, slug):
    """The throw-away workspace the plugin's scripts use for this session."""
    profile = so.FIXTURES / "brand" / slug / "profile.json"
    home = ws / "eval-marketing-home"
    (home / "brands" / slug).mkdir(parents=True, exist_ok=True)
    shutil.copy2(profile, home / "brands" / slug / "profile.json")
    (home / "brands" / "_active-brand.json").write_text(json.dumps({"active_slug": slug}) + "\n", encoding="utf-8")
    data = ws / "eval-plugin-data"
    data.mkdir(parents=True, exist_ok=True)
    return home, data


SEEDED = {MARKER, "profile.json", "_active-brand.json"}


def collect_and_clean(roots, ws):
    """Copy each brand-scoped folder into the results, then remove the ones this run made."""
    written = []
    for label, folder in roots.items():
        if not folder.is_dir():
            continue
        files = [p for p in folder.rglob("*") if p.is_file() and p.name not in SEEDED]
        if files:
            written.append(label)
        shutil.copytree(folder, ws / label / folder.name, dirs_exist_ok=True, ignore=shutil.ignore_patterns(MARKER))
        if (folder / MARKER).exists():
            shutil.rmtree(folder)
    for label in ("eval-marketing-home", "eval-plugin-data"):
        files = [p for p in (ws / label).rglob("*") if p.is_file() and p.name not in SEEDED]
        if files:
            written.append(label)
    return written


# ------------------------------------------------------------------ the local site

class SiteServer:
    """Serves fixtures/site/site.json on 127.0.0.1 for the SEO case, and logs every
    request so the scorer can see which pages the audit really fetched."""

    def __init__(self, site_path, log_path):
        self.site = json.loads(so.read_text(site_path))
        self.log_path = log_path
        self.lock = threading.Lock()
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _serve(self, with_body):
                path = self.path.split("?", 1)[0].split("#", 1)[0]
                with server.lock:
                    with open(server.log_path, "a", encoding="utf-8") as log:
                        log.write(f"{self.command} {path}\n")
                route = server.site["routes"].get(path)
                if route is None:
                    status, ctype, body, headers = 404, "text/html", "<!DOCTYPE html><title>Not found</title><h1>404</h1>", {}
                else:
                    status, ctype, body, headers = route["status"], route["type"], route["body"], route.get("headers", {})
                payload = body.replace("{BASE}", server.base).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", f"{ctype}; charset=utf-8" if ctype.startswith("text") or "xml" in ctype else ctype)
                for k, v in headers.items():
                    self.send_header(k, v.replace("{BASE}", server.base))
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                if with_body:
                    self.wfile.write(payload)

            def do_GET(self):
                self._serve(True)

            def do_HEAD(self):
                self._serve(False)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.log_path.touch()
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


# ------------------------------------------------------------------- one case

def format_prompt(case, cases, inputs, site_base=None):
    values = {name: (inputs / filename).as_posix() for name, (_, filename) in INPUTS.items()}
    values["standing"] = cases["standing_answers"]
    values["site"] = (site_base + "/") if site_base else ""
    return case["prompt"].format(**values)


def copy_inputs(cases, inputs):
    for name, (folder, filename) in INPUTS.items():
        src = so.FIXTURES / folder / (cases["brand_slug"] if folder == "brand" else "") / filename
        shutil.copy2(src, inputs / filename)


def claude_command(prompt, plugin_root, case, cap, model, settings_path, mcp_path, add_dirs=()):
    exe = shutil.which("claude")
    if not exe:
        raise FileNotFoundError("the claude command is not on PATH")
    cmd = [exe, "-p", prompt, "--plugin-dir", str(plugin_root), "--output-format", "json",
           "--max-turns", str(case.get("max_turns", 40)), "--max-budget-usd", f"{cap:.2f}",
           "--permission-mode", "acceptEdits", "--tools", SESSION_TOOLS,
           "--allowedTools", *ALLOWED, *case.get("extra_allowed_tools", []),
           "--strict-mcp-config", "--mcp-config", str(mcp_path),
           "--settings", str(settings_path), "--no-session-persistence"]
    if model:
        cmd += ["--model", model]
    if add_dirs:
        cmd += ["--add-dir", *[str(d) for d in add_dirs]]
    return cmd


def run_case(case, cases, plugin_root, results, cap, model, timeout):
    slug = cases["brand_slug"]
    case_dir = results / case["id"]
    work = work_folder(f"dmp-output-eval-{case['id']}")
    cwd, inputs, ws = work / "cwd", case_dir / "inputs", case_dir / "workspace"
    for d in (cwd, inputs, ws):
        d.mkdir(parents=True, exist_ok=True)
    copy_inputs(cases, inputs)
    settings = case_dir / "session-settings.json"
    settings.write_text(json.dumps({"enabledPlugins": {pid: False for pid in INSTALLED_IDS}}), encoding="utf-8")
    mcp = case_dir / "no-mcp.json"
    mcp.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    marketing_home, plugin_data = seed_workspace(work, slug)

    meta = {"case": case["id"], "exit_code": None, "budget_cap_usd": cap, "budget_exhausted": False}
    active = active_brand_file()
    active_before = active.read_bytes() if active.is_file() else None
    roots = {}
    try:
        for label, folder in candidate_roots(slug).items():
            profile = so.FIXTURES / "brand" / slug / "profile.json" if label == "home-brand-folder" else None
            roots[label] = seed_root(folder, profile)
        site = SiteServer(so.FIXTURES / "site" / "site.json", case_dir / "site-requests.log") if case.get("needs_site") else None
        started = datetime.datetime.now(datetime.timezone.utc)
        if site:
            with site:
                prompt = format_prompt(case, cases, inputs, site.base)
                (case_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
                proc = _run_session(prompt, plugin_root, case, cap, model, settings, mcp, cwd, marketing_home, plugin_data,
                                    timeout, [marketing_home, plugin_data, *roots.values()])
        else:
            prompt = format_prompt(case, cases, inputs)
            (case_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
            proc = _run_session(prompt, plugin_root, case, cap, model, settings, mcp, cwd, marketing_home, plugin_data,
                                timeout, [marketing_home, plugin_data, *roots.values()])
        meta.update({"started_at": started.isoformat(timespec="seconds"), "exit_code": proc.returncode,
                     "model_flag": model or "(session default)"})
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError:
            out = {}
            meta["stdout_tail"] = proc.stdout[-2000:]
        meta.update({k: out.get(k) for k in ("subtype", "is_error", "num_turns", "total_cost_usd", "duration_ms")})
        meta["budget_exhausted"] = "budget" in str(out.get("subtype", "")).lower()
        meta["sign_in_failed"] = sign_in_failed(out)
        meta["permission_denials"] = denials_of(out)
        meta["stderr_tail"] = proc.stderr[-2000:]
        (case_dir / "final_message.md").write_text(out.get("result") or "", encoding="utf-8")
    finally:
        for label in ("eval-marketing-home", "eval-plugin-data"):
            if (work / label).is_dir():
                shutil.copytree(work / label, ws / label, dirs_exist_ok=True)
        meta["roots_written"] = collect_and_clean(roots, ws)
        if cwd.is_dir():
            shutil.copytree(cwd, case_dir / "cwd", dirs_exist_ok=True)
        shutil.rmtree(work, ignore_errors=True)
        after = active.read_bytes() if active.is_file() else None
        meta["active_brand_changed_by_session"] = after != active_before
        if after != active_before:
            if active_before is None:
                active.unlink()
            else:
                active.write_bytes(active_before)
        (case_dir / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def _run_session(prompt, plugin_root, case, cap, model, settings, mcp, cwd, marketing_home, plugin_data, timeout, add_dirs):
    return subprocess.run(
        claude_command(prompt, plugin_root, case, cap, model, settings, mcp, add_dirs),
        cwd=cwd, env=session_env(marketing_home, plugin_data, plugin_root), capture_output=True, text=True,
        encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=timeout,
    )


# ------------------------------------------------------------------------ judge

def judge_prompt(case, inputs_text, deliverable):
    rubric = so.read_text(HERE / "RUBRIC.md")
    section = rubric.split("## Judge rubric", 1)[-1]
    return (
        "You are judging a marketing deliverable an agency is about to send to its client. Read the rubric, "
        "what the client asked and supplied, and the deliverable, then return ONLY a JSON object: "
        '{"specific": "PASS|FAIL", "actionable": "PASS|FAIL", "faithful": "PASS|FAIL", "would_send": "PASS|FAIL", '
        '"reason": "one sentence"}.\n\n'
        f"RUBRIC:\n{section.strip()}\n\nWHAT THE CLIENT ASKED:\n{case['prompt']}\n\nWHAT THE CLIENT SUPPLIED:\n{inputs_text}\n\n"
        f"DELIVERABLE:\n{deliverable}"
    )


def run_judge(cases, results, report, model, votes, cap):
    verdicts = {}
    for case_result in report["cases"]:
        if not case_result.get("deliverable"):
            continue
        case = next(c for c in cases["cases"] if c["id"] == case_result["id"])
        inputs = results / case["id"] / "inputs"
        inputs_text = "\n\n".join(f"--- {p.name} ---\n{so.read_text(p)[:6000]}" for p in sorted(inputs.glob("*")) if p.is_file())
        deliverable = so.read_text(results / case["id"] / case_result["deliverable"])
        prompt = judge_prompt(case, inputs_text, deliverable)
        runs = []
        for _ in range(votes):
            cmd = [shutil.which("claude"), "-p", prompt, "--output-format", "json", "--max-turns", "1",
                   "--tools", "", "--strict-mcp-config", "--mcp-config", str(results / "no-mcp.json"),
                   "--max-budget-usd", f"{cap:.2f}", "--no-session-persistence"]
            if model:
                cmd += ["--model", model]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  stdin=subprocess.DEVNULL, timeout=600, cwd=results)
            try:
                out = json.loads(proc.stdout)
                body = out.get("result", "")
                runs.append({"cost_usd": out.get("total_cost_usd"), "verdict": json.loads(body[body.find("{"): body.rfind("}") + 1])})
            except (json.JSONDecodeError, ValueError):
                runs.append({"error": proc.stdout[-500:] or proc.stderr[-500:]})
        verdicts[case["id"]] = runs
    return verdicts


def judge_summary(verdicts):
    keys = ("specific", "actionable", "faithful", "would_send")
    lines = ["## Model judge (sampled; reported apart from the deterministic score)", ""]
    for case_id, runs in verdicts.items():
        for i, run in enumerate(runs, 1):
            if "error" in run:
                lines.append(f"- {case_id} vote {i}: judge reply unreadable")
                continue
            v = run["verdict"]
            lines.append(f"- {case_id} vote {i}: " + ", ".join(f"{k} {str(v.get(k, '?')).upper()}" for k in keys)
                         + f" (cost {run.get('cost_usd')} USD): {v.get('reason', '')}")
    return "\n".join(lines)


# ------------------------------------------------------------------------- main

def main(argv=None):
    parser = argparse.ArgumentParser(description="Run Digital Marketing Pro's output-quality cases and score them.")
    parser.add_argument("--plan", action="store_true", help="print what would run and the caps; spends nothing")
    parser.add_argument("--yes-spend", action="store_true", help="required to make any model call")
    parser.add_argument("--case", action="append", help="run only these case ids (repeatable)")
    parser.add_argument("--plugin-root", default=str(PLUGIN_ROOT), help="the plugin copy under test")
    parser.add_argument("--results", help="results folder (default evals/output/results/<UTC time>)")
    parser.add_argument("--model", help="model alias for the plugin sessions (default: Claude Code's default)")
    parser.add_argument("--judge", action="store_true", help="also run the model judge (paid)")
    parser.add_argument("--judge-model", help="model alias for the judge (default: Claude Code's default)")
    parser.add_argument("--judge-votes", type=int, default=1)
    parser.add_argument("--judge-cap-usd", type=float, default=1.0, help="cap per judge call")
    parser.add_argument("--timeout", type=int, default=3600, help="seconds per case")
    args = parser.parse_args(argv)
    # the session runs in its own work folder, so every path handed to it must be absolute
    args.plugin_root = str(Path(args.plugin_root).resolve())

    cases = so.load_cases()
    chosen = [c for c in cases["cases"] if not args.case or c["id"] in args.case]
    if args.case and len(chosen) != len(args.case):
        print(f"error: unknown case id in {args.case}", file=sys.stderr)
        return 2
    total_cap = sum(c["budget_usd"] for c in chosen)
    if args.judge:
        total_cap += args.judge_cap_usd * args.judge_votes * len(chosen)
    plan = {
        "plugin_root": args.plugin_root,
        "cases": [{"id": c["id"], "max_turns": c.get("max_turns"), "cap_usd": c["budget_usd"]} for c in chosen],
        "judge": {"on": args.judge, "votes": args.judge_votes, "cap_usd_per_call": args.judge_cap_usd},
        "hard_cap_total_usd": round(total_cap, 2),
        "note": "Caps are ceilings passed to Claude Code (--max-budget-usd); the real cost is what each run reports.",
    }
    if args.plan or not args.yes_spend:
        print(json.dumps(plan, indent=2))
        if not args.plan:
            print("Nothing ran: add --yes-spend to make model calls (see the caps above).", file=sys.stderr)
            return 2
        return 0

    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    results = (Path(args.results) if args.results else HERE / "results" / stamp).resolve()
    if results.exists() and any(results.iterdir()):
        print(f"error: {results} is not empty", file=sys.stderr)
        return 2
    results.mkdir(parents=True, exist_ok=True)
    (results / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (results / "no-mcp.json").write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")

    failed = False
    for case in chosen:
        print(f"running {case['id']} (cap {case['budget_usd']} USD)...", flush=True)
        try:
            meta = run_case(case, cases, Path(args.plugin_root), results, case["budget_usd"], args.model, args.timeout)
            print(f"  {meta.get('num_turns')} turns, {meta.get('total_cost_usd')} USD, exit {meta['exit_code']}, "
                  f"wrote to {meta['roots_written']}" +
                  ("; the session changed the active brand, now put back" if meta["active_brand_changed_by_session"] else ""),
                  flush=True)
            if meta.get("permission_denials"):
                print(f"  refused {len(meta['permission_denials'])} tool call(s): "
                      + "; ".join(str(d["target"]) for d in meta["permission_denials"][:3]), flush=True)
            failed |= meta["exit_code"] != 0 and not meta["budget_exhausted"]
            if meta.get("sign_in_failed"):
                print(SIGN_IN_HELP, file=sys.stderr)
                return 1
        except (OSError, subprocess.TimeoutExpired, FileExistsError) as exc:
            print(f"  could not run: {exc}", file=sys.stderr)
            failed = True

    report = so.score_run(results, args.plugin_root)
    report["only_cases"] = [c["id"] for c in chosen]
    (results / "score.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md = so.to_markdown(report)
    if args.judge:
        verdicts = run_judge(cases, results, report, args.judge_model, args.judge_votes, args.judge_cap_usd)
        (results / "judge.json").write_text(json.dumps(verdicts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        md += "\n" + judge_summary(verdicts) + "\n"
    (results / "score.md").write_text(md + "\n", encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    print(f"\nresults: {results}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
