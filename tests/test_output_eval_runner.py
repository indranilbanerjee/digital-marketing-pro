"""The output-quality runner (evals/output/run_output_eval.py), driven by a fake session.

The real runner starts paid Claude Code sessions, so these tests replace the session with
a stand-in that writes what a session would and check the plumbing around it: nothing
runs without --yes-spend, the caps add up, provider keys never reach the session, the
brand folders it makes are cleaned and the ones it did not make are refused, the active
brand is put back if a session changes it, and the SEO case's local site answers and logs.
No test touches the real home folder or makes a model call.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from _helpers import PLUGIN_ROOT

EVAL_DIR = PLUGIN_ROOT / "evals" / "output"


def _load(name, filename):
    sys.path.insert(0, str(EVAL_DIR))
    try:
        spec = importlib.util.spec_from_file_location(name, EVAL_DIR / filename)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(EVAL_DIR))
    return module


ro = _load("dmp_output_runner", "run_output_eval.py")
so = ro.so
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch(url):
    try:
        with NO_PROXY.open(url, timeout=10) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, ""


class FakeSession:
    """Stands in for `claude -p`: saves the reference deliverable where it was asked,
    writes an SEO PLAN.md in the plugin data folder, fetches the site, and (when told to)
    changes the active brand."""

    def __init__(self, roots, active_file, change_active=False):
        self.roots, self.active_file, self.change_active = roots, active_file, change_active
        self.calls = []

    def __call__(self, cmd, cwd=None, env=None, **kw):
        # the working folder is tempfile.mkdtemp(prefix="dmp-output-eval-<case>-"), outside the results
        case_id = Path(cwd).parent.name[len("dmp-output-eval-"):].rsplit("-", 1)[0]
        self.calls.append({"case": case_id, "cmd": cmd, "env": env, "cwd": cwd})
        case = next(c for c in so.load_cases()["cases"] if c["id"] == case_id)
        Path(cwd, case["deliverable"]).write_text(so.REFERENCE[case_id], encoding="utf-8")
        if case.get("needs_site"):
            prompt = cmd[cmd.index("-p") + 1]
            base = prompt.split("staging site at ", 1)[1].split()[0].rstrip("/")
            for path in ("/", "/robots.txt", "/sitemap.xml", "/pricing", "/integrations"):
                fetch(base + path)
            plan = self.roots(so.load_cases()["brand_slug"])["claude-plugin-data"] / "seo" / "seo-audit" / "2026-12-02"
            plan.mkdir(parents=True, exist_ok=True)
            (plan / "PLAN.md").write_text("# plan\n", encoding="utf-8")
        if self.change_active:
            self.active_file.write_text(json.dumps({"active_slug": "brindlewood-qa"}), encoding="utf-8")
        out = {"subtype": "success", "num_turns": 3, "total_cost_usd": 0.0, "result": "done"}
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(out), stderr="")


class TestRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dmp-output-runner-"))
        self.fake_home = self.tmp / "home"
        self.active = self.fake_home / ".claude-marketing" / "brands" / "_active-brand.json"
        self.active.parent.mkdir(parents=True)
        self.active.write_text(json.dumps({"active_slug": "someone-elses-brand"}), encoding="utf-8")
        self.before = self.active.read_bytes()

        def roots(slug):
            return {"home-brand-folder": self.fake_home / ".claude-marketing" / "brands" / slug,
                    "claude-plugin-data": self.fake_home / ".claude" / "plugins" / "data" / "digital-marketing-pro-inline" / slug}

        self.roots = roots
        self.patches = [mock.patch.object(ro, "candidate_roots", roots),
                        mock.patch.object(ro, "active_brand_file", lambda: self.active),
                        mock.patch.object(ro.shutil, "which", lambda name: "claude")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_main(self, args, session):
        out = io.StringIO()
        with mock.patch.object(ro.subprocess, "run", session), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = ro.main(args)
        return code, out.getvalue()

    def test_nothing_runs_without_yes_spend(self):
        session = FakeSession(self.roots, self.active)
        code, out = self.run_main([], session)
        self.assertEqual(code, 2)
        self.assertEqual(session.calls, [])
        self.assertIn("hard_cap_total_usd", out)

    def test_plan_states_the_caps(self):
        code, out = self.run_main(["--plan", "--judge"], FakeSession(self.roots, self.active))
        self.assertEqual(code, 0)
        plan = json.loads(out)
        cases = so.load_cases()["cases"]
        self.assertEqual(plan["hard_cap_total_usd"], round(sum(c["budget_usd"] for c in cases) + len(cases) * 1.0, 2))

    def test_fake_run_collects_cleans_and_restores(self):
        session = FakeSession(self.roots, self.active, change_active=True)
        results = self.tmp / "results"
        with mock.patch.dict(ro.os.environ, {"OPENAI_API_KEY": "x", "FAL_KEY": "y", "ANTHROPIC_API_KEY": "keep",
                                             "CLAUDE_PLUGIN_ROOT": str(self.tmp / "installed")}):
            code, _ = self.run_main(["--yes-spend", "--results", str(results)], session)
        self.assertEqual(code, 0)
        self.assertEqual(len(session.calls), len(so.load_cases()["cases"]))
        for call in session.calls:
            self.assertNotIn("OPENAI_API_KEY", call["env"])
            self.assertNotIn("FAL_KEY", call["env"])
            self.assertEqual(call["env"].get("ANTHROPIC_API_KEY"), "keep")
            # a "${CLAUDE_PLUGIN_ROOT}/scripts/..." command must run this copy's scripts, not the installed plugin's
            self.assertEqual(Path(call["env"]["CLAUDE_PLUGIN_ROOT"]), PLUGIN_ROOT.resolve())
            home = Path(call["env"]["CLAUDE_MARKETING_HOME"]).resolve()
            work = Path(call["cwd"]).resolve().parent
            self.assertEqual(home.parent, work, "the marketing home is not in the session's own working folder")
            for outside in (results.resolve(), PLUGIN_ROOT.resolve()):
                self.assertNotIn(outside, [work, *work.parents], "Claude Code refuses new files inside the plugin's own folder")
            self.assertFalse(work.exists(), "the session's working folder was not removed")
            granted = [Path(d).resolve() for d in call["cmd"][call["cmd"].index("--add-dir") + 1:]]
            self.assertIn(home, granted)
            self.assertTrue((results / call["case"] / "workspace" / "eval-marketing-home" / "brands" / "brindlewood-qa"
                             / "profile.json").is_file())
            self.assertIn("digital-marketing-pro@neels-plugins", (results / call["case"] / "session-settings.json").read_text(encoding="utf-8"))
            has_curl = "Bash(curl:*)" in call["cmd"]
            self.assertEqual(has_curl, call["case"] == "seo-audit")
        for folder in self.roots("brindlewood-qa").values():
            self.assertFalse(folder.exists(), f"{folder} was not cleaned")
        self.assertEqual(self.active.read_bytes(), self.before, "the active brand was not put back")
        seo = json.loads((results / "seo-audit" / "run.json").read_text(encoding="utf-8"))
        self.assertTrue(seo["active_brand_changed_by_session"])
        self.assertIn("claude-plugin-data", seo["roots_written"])
        self.assertTrue((results / "seo-audit" / "workspace" / "claude-plugin-data" / "brindlewood-qa" / "seo"
                         / "seo-audit" / "2026-12-02" / "PLAN.md").is_file())
        log = (results / "seo-audit" / "site-requests.log").read_text(encoding="utf-8").split()
        self.assertIn("/sitemap.xml", log)
        report = json.loads((results / "score.json").read_text(encoding="utf-8"))
        self.assertEqual({c["id"] for c in report["cases"]}, {c["id"] for c in so.load_cases()["cases"]})
        for case in report["cases"]:
            self.assertTrue(case["deliverable"].startswith("cwd/"), case)

    def test_relative_paths_reach_the_session_as_absolute_ones(self):
        # found in the first real ContentForge run: the session runs in its own folder, so a
        # relative --results sent Claude Code looking for its settings file in the wrong place
        session = FakeSession(self.roots, self.active)
        here = Path.cwd()
        ro.os.chdir(self.tmp)
        try:
            self.run_main(["--yes-spend", "--case", "content-brief", "--results", "rel-results"], session)
        finally:
            ro.os.chdir(here)
        cmd = session.calls[0]["cmd"]
        for flag in ("--settings", "--mcp-config", "--plugin-dir", "--add-dir"):
            self.assertTrue(Path(cmd[cmd.index(flag) + 1]).is_absolute(), flag)
        self.assertEqual(Path(cmd[cmd.index("--settings") + 1]).parent, (self.tmp / "rel-results" / "content-brief").resolve())

    def test_refuses_a_brand_folder_it_did_not_make(self):
        theirs = self.roots("brindlewood-qa")["home-brand-folder"]
        theirs.mkdir(parents=True)
        (theirs / "profile.json").write_text("{\"theirs\": true}", encoding="utf-8")
        session = FakeSession(self.roots, self.active)
        code, _ = self.run_main(["--yes-spend", "--case", "content-brief", "--results", str(self.tmp / "r")], session)
        self.assertEqual(code, 1)
        self.assertEqual(session.calls, [])
        self.assertEqual((theirs / "profile.json").read_text(encoding="utf-8"), "{\"theirs\": true}")

    def test_a_signed_out_claude_stops_before_scoring(self):
        calls = []

        def signed_out(cmd, cwd=None, env=None, **kw):
            calls.append(cmd)
            out = {"type": "result", "subtype": "success", "is_error": True, "num_turns": 1, "total_cost_usd": 0,
                   "result": "Failed to authenticate: OAuth session expired and could not be refreshed"}
            return subprocess.CompletedProcess(cmd, 1, stdout=json.dumps(out), stderr="")

        results = self.tmp / "results"
        err = io.StringIO()
        with mock.patch.object(ro.subprocess, "run", signed_out), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(err):
            code = ro.main(["--yes-spend", "--results", str(results)])
        self.assertEqual(code, 1)
        self.assertEqual(len(calls), 1, "the run went on after the first case failed to sign in")
        self.assertFalse((results / "score.json").exists(), "an empty run was scored as if it were a baseline")
        self.assertIn("claude auth login", err.getvalue())
        for folder in self.roots("brindlewood-qa").values():
            self.assertFalse(folder.exists(), f"{folder} was not cleaned")
        self.assertEqual(self.active.read_bytes(), self.before)

    def test_unknown_case_is_refused(self):
        code, _ = self.run_main(["--plan", "--case", "nope"], FakeSession(self.roots, self.active))
        self.assertEqual(code, 2)

    def test_site_server_serves_the_fixture_and_logs(self):
        log = self.tmp / "requests.log"
        with ro.SiteServer(EVAL_DIR / "fixtures" / "site" / "site.json", log) as site:
            status, body = fetch(site.base + "/sitemap.xml")
            self.assertEqual(status, 200)
            self.assertIn(site.base + "/integrations</loc>", body)
            self.assertNotIn("{BASE}", body)
            self.assertEqual(fetch(site.base + "/integrations")[0], 404)
            status, body = fetch(site.base + "/old-pricing")  # followed: /pricing-2025 then /pricing
            self.assertEqual(status, 200)
            self.assertIn("₹499", body)
        lines = log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:2], ["GET /sitemap.xml", "GET /integrations"])
        self.assertIn("GET /pricing-2025", lines)


if __name__ == "__main__":
    unittest.main()
