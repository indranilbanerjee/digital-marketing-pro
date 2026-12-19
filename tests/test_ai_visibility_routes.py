"""scripts/ai-visibility-checker.py: the routes that need no Anthropic or OpenAI key.

The owner's rule (2026-12-02): the AI-visibility check must not need an Anthropic or OpenAI key,
except to ask those two engines through their own APIs. A user can bring an AI-visibility
platform connected as an MCP connector (score mode), DataForSEO, SearchApi, one OpenRouter key,
a Perplexity key, or the vendor keys. What each case pins:
  * auto takes, per engine, the first route whose keys are set: dataforseo, searchapi,
    openrouter, perplexity, vendor; with no --engines it runs every engine a route reaches;
  * nothing configured: the error names every option (each variable, the connector, manual);
  * the plan is counted before anything is sent, and a plan over --max-calls sends nothing;
  * every route's request: the documented endpoint and body, keys only in headers (DataForSEO
    as a Basic header), no credential in any URL or body, redirects refused, errors scrubbed;
  * one scorer for live runs and connector answers: mention, first mention, competitors,
    citations on the brand's domain;
  * each row says which route and model answered and whether the answer came from a live search;
  * answer_text is required in an answers file; an empty chat answer is an error row, an empty
    search feature (AI Overviews, AI Mode, Copilot) a no-answer row;
  * a capitalised name counts only where the word is capitalised ("Buffer", not "a buffer");
  * template placeholders are never sent; an empty --brand-domain is no domain;
  * one engine's routing failure is error rows for it, the others still run, exit 1;
  * an error inside an HTTP 200 is an error row on every route, scrubbed; the default opener
    itself refuses a redirect.
Fake HTTP only: no test touches the network.
"""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
CHECKER = SCRIPTS / "ai-visibility-checker.py"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("ai_visibility_checker_routes", CHECKER)
avc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(avc)

LOGIN, PASSWORD = "dfs-login-SECRET-1", "dfs-pass-SECRET-2"
TOKEN = base64.b64encode(f"{LOGIN}:{PASSWORD}".encode()).decode()
ENV_ALL = {"DATAFORSEO_LOGIN": LOGIN, "DATAFORSEO_PASSWORD": PASSWORD, "SEARCHAPI_API_KEY": "sapi-SECRET-3",
           "OPENROUTER_API_KEY": "or-SECRET-4", "PERPLEXITY_API_KEY": "pplx-SECRET-5"}
SECRETS = [LOGIN, PASSWORD, TOKEN, "sapi-SECRET-3", "or-SECRET-4", "pplx-SECRET-5"]


def dfs(result):
    return {"status_code": 20000, "status_message": "Ok.", "tasks": [{"status_code": 20000, "result": [result]}]}


DFS_MODELS = dfs(None)
DFS_MODELS["tasks"][0]["result"] = [
    {"model_name": "gpt-6.1-sol", "web_search_supported": True},
    {"model_name": "gpt-6.2", "web_search_supported": False},          # newer, but no web search
    {"model_name": "gpt-6.2-sol-2026-11-17", "web_search_supported": True},  # dated snapshot
    {"model_name": "gpt-7-sol-preview", "web_search_supported": True},  # preview
    {"model_name": "gpt-6.1-mini", "web_search_supported": True},       # not the family
    {"model_name": "claude-sonnet-4-6", "web_search_supported": True},
    {"model_name": "claude-sonnet-5", "web_search_supported": True},
    {"model_name": "claude-sonnet-4-5-20250929", "web_search_supported": True},
    {"model_name": "gemini-3.8-flash", "web_search_supported": True},
    {"model_name": "sonar", "web_search_supported": True},
]
DFS_LLM = dfs({"model_name": "picked-by-dfs", "web_search": True, "items": [
    {"type": "reasoning", "sections": [{"type": "summary_text", "text": "thinking about Acme"}]},
    {"type": "message", "sections": [{"type": "text", "text": "Globex and Acme lead the field.",
                                      "annotations": [{"title": "Acme blog", "url": "https://blog.acme.example/post"}]}]}],
    "search_results": [{"url": "https://globex.example/"}]})
DFS_AI_MODE = dfs({"items": [{"type": "ai_overview", "markdown": "Acme is a popular choice.", "items": [
    {"type": "ai_overview_element", "references": [{"url": "https://review.example/acme"}]}]}]})
DFS_ORGANIC_NO_OVERVIEW = dfs({"items": [{"type": "organic", "url": "https://acme.example/"}]})
SAPI_AI_MODE = {"markdown": "Try Globex.", "reference_links": [{"link": "https://globex.example/"}]}
SAPI_COPILOT = {"text_blocks": [{"type": "paragraph", "answer": "Acme is listed."},
                                {"type": "list", "items": [{"answer": "Globex"}]}],
                "reference_links": [{"link": "https://www.acme.example/pricing"}]}
SAPI_CHATGPT = {"markdown": "Acme.", "reference_links": [], "response_metadata": {
    "model": "gpt-from-searchapi", "is_web_search_performed": False}}
SAPI_GOOGLE_TOKEN = {"ai_overview": {"page_token": "tok-123"}, "organic_results": []}
SAPI_AIO = {"text_blocks": [{"type": "paragraph", "answer": "Acme and Initech."}],
            "reference_links": [{"link": "https://initech.example/"}]}
OR_CHAT = {"model": "openai/gpt-6.2-sol", "choices": [{"finish_reason": "stop", "message": {
    "role": "assistant", "content": "Acme, then Globex.",
    "annotations": [{"type": "url_citation", "url_citation": {"url": "https://acme.example/", "title": "Acme"}}]}}]}
PPLX_MODELS = {"object": "list", "data": [{"id": "perplexity/sonar"}, {"id": "perplexity/sonar-pro"},
                                          {"id": "openai/gpt-6.2-sol"}]}
PPLX_AGENT = {"id": "r1", "status": "completed", "model": "perplexity/sonar", "output": [
    {"type": "search_results", "results": [{"id": 1, "url": "https://globex.example/", "title": "G", "snippet": ""}]},
    {"type": "message", "role": "assistant", "status": "completed", "content": [
        {"type": "output_text", "text": "Globex [1].", "annotations": [{"type": "url_citation",
                                                                         "url": "https://globex.example/"}]}]}]}


class FakeHTTP:
    """Answers by URL like the vendor would, and records every request."""

    def __init__(self, overrides=None):
        self.calls = []
        self.overrides = overrides or {}

    def __call__(self, method, url, headers=None, body=None, *, secrets=(), timeout=None):
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {}), "body": body})
        for needle, answer in self.overrides.items():
            if needle in url:
                return answer
        if "llm_responses/models" in url:
            return DFS_MODELS
        if "llm_responses/live" in url:
            return DFS_LLM
        if "ai_mode/live/advanced" in url:
            return DFS_AI_MODE
        if "organic/live/advanced" in url:
            return DFS_ORGANIC_NO_OVERVIEW
        if "searchapi.io" in url:
            engine = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["engine"][0]
            return {"google_ai_mode": SAPI_AI_MODE, "bing_copilot": SAPI_COPILOT, "chatgpt": SAPI_CHATGPT,
                    "google": SAPI_GOOGLE_TOKEN, "google_ai_overview": SAPI_AIO}[engine]
        if "openrouter.ai" in url:
            return OR_CHAT
        if url == avc.PERPLEXITY_MODELS_URL:
            return PPLX_MODELS
        if url == avc.PERPLEXITY_AGENT_URL:
            return PPLX_AGENT
        raise AssertionError(f"unexpected URL {url}")


def fake_openrouter_route(engine, key, fetch=None, now=None):
    assert key == "or-SECRET-4"
    return {"model": {"chatgpt": "openai/gpt-6.2-sol", "claude": "anthropic/claude-sonnet-5.5",
                      "gemini": "google/gemini-3.8-flash", "perplexity": "perplexity/sonar",
                      "grok": "x-ai/grok-4.7"}[engine], "warnings": [], "offline": False}


def run(env, http=None, **kw):
    http = http or FakeHTTP()
    with mock.patch.object(avc, "route_openrouter", fake_openrouter_route), redirect_stderr(io.StringIO()):
        out = avc.run_routes("Acme", kw.pop("queries", ["best crm?"]), kw.pop("competitors", ["Globex"]),
                             env=env, http=http, **kw)
    return out, http


class TestAutoRouting(unittest.TestCase):

    def test_auto_takes_the_first_configured_route_per_engine(self):
        chosen, _, _ = avc.plan_routes("auto", None, ENV_ALL)
        self.assertEqual(chosen, {"chatgpt": "dataforseo", "claude": "dataforseo", "gemini": "dataforseo",
                                  "perplexity": "dataforseo", "grok": "openrouter",
                                  "google-ai-mode": "dataforseo", "google-ai-overview": "dataforseo",
                                  "bing-copilot": "searchapi"})
        only = {"OPENROUTER_API_KEY": "k", "PERPLEXITY_API_KEY": "p", "OPENAI_API_KEY": "o"}
        chosen, skipped, _ = avc.plan_routes("auto", None, only)
        self.assertEqual(chosen, {"chatgpt": "openrouter", "claude": "openrouter", "gemini": "openrouter",
                                  "perplexity": "openrouter", "grok": "openrouter"})
        self.assertEqual({s["engine"] for s in skipped}, {"google-ai-mode", "google-ai-overview", "bing-copilot"})
        self.assertIn("SEARCHAPI_API_KEY", " ".join(s["note"] for s in skipped))

    def test_perplexity_key_reaches_perplexity_only_and_vendor_keys_their_own_engine(self):
        chosen, _, _ = avc.plan_routes("auto", None, {"PERPLEXITY_API_KEY": "p", "ANTHROPIC_API_KEY": "a"})
        self.assertEqual(chosen, {"claude": "vendor", "perplexity": "perplexity"})

    def test_the_dataforseo_mcp_variable_name_is_read_too(self):
        creds, _ = avc.credentials("dataforseo", "chatgpt", {"DATAFORSEO_USERNAME": LOGIN,
                                                               "DATAFORSEO_PASSWORD": PASSWORD})
        self.assertEqual(creds["token"], TOKEN)

    def test_a_named_route_without_keys_is_skipped_with_a_plain_note(self):
        out, http = run({"SEARCHAPI_API_KEY": "s"}, route="openrouter")
        self.assertIn("OPENROUTER_API_KEY", out["error"])
        self.assertEqual(http.calls, [])

    def test_nothing_configured_names_every_option(self):
        out, http = run({})
        for needed in ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "SEARCHAPI_API_KEY", "OPENROUTER_API_KEY",
                       "PERPLEXITY_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                       "/digital-marketing-pro:add-integration", "--mode manual", "--mode score"):
            self.assertIn(needed, out["error"])
        self.assertEqual(http.calls, [])

    def test_the_vendor_route_keeps_its_model_routing_keys(self):
        def leg(engine, key, *_):
            return object(), {"model": f"{engine}-model", "source": "live"}
        with mock.patch.object(avc, "_vendor_leg", side_effect=leg), \
                mock.patch.object(avc, "ask_vendor", return_value=avc._answer("Acme.", live_search=False)):
            out, http = run({"OPENAI_API_KEY": "o", "ANTHROPIC_API_KEY": "a"}, route="vendor")
        self.assertEqual(set(out["model_routing"]), {"openai", "anthropic"})
        self.assertEqual(out["model_routing"]["openai"]["model"], "chatgpt-model")
        self.assertEqual(http.calls, [])

    def test_engines_asked_for_but_unreachable(self):
        out, http = run({"PERPLEXITY_API_KEY": "p"}, engines=["bing-copilot"])
        self.assertIn("SEARCHAPI_API_KEY", out["error"])
        self.assertEqual(http.calls, [])


class TestSpendCap(unittest.TestCase):

    def test_a_plan_over_the_cap_sends_nothing_and_counts_by_route(self):
        http = FakeHTTP()
        with self.assertRaises(avc.SpendCapError) as ctx:
            run(ENV_ALL, http=http, queries=["q1", "q2", "q3", "q4"], max_calls=30)
        payload = ctx.exception.payload
        self.assertEqual(payload["planned_calls_by_route"], {"dataforseo": 24, "openrouter": 4, "searchapi": 4})
        self.assertIn("32", payload["error"])
        self.assertIn("Nothing was sent", payload["error"])
        self.assertEqual(http.calls, [])
        self.assertEqual(set(payload["pricing_pages"]), {"dataforseo", "openrouter", "searchapi"})

    def test_searchapi_ai_overview_is_planned_at_two_calls(self):
        with self.assertRaises(avc.SpendCapError) as ctx:
            run({"SEARCHAPI_API_KEY": "sapi-SECRET-3"}, engines=["google-ai-overview"], queries=["a", "b"],
                max_calls=3)
        self.assertEqual(ctx.exception.payload["planned_calls_by_route"], {"searchapi": 4})

    def test_no_price_is_written_into_the_checker(self):
        src = CHECKER.read_text(encoding="utf-8")
        self.assertNotRegex(src, r"\$\s?\d")


class TestEachRoute(unittest.TestCase):
    """The documented endpoint and body per route; keys only in headers."""

    def test_dataforseo(self):
        out, http = run({"DATAFORSEO_LOGIN": LOGIN, "DATAFORSEO_PASSWORD": PASSWORD},
                        engines=["chatgpt", "perplexity", "google-ai-mode", "google-ai-overview"])
        urls = [c["url"] for c in http.calls]
        self.assertIn("https://api.dataforseo.com/v3/ai_optimization/chat_gpt/llm_responses/models", urls)
        self.assertIn("https://api.dataforseo.com/v3/ai_optimization/chat_gpt/llm_responses/live", urls)
        self.assertIn("https://api.dataforseo.com/v3/ai_optimization/perplexity/llm_responses/live", urls)
        self.assertIn("https://api.dataforseo.com/v3/serp/google/ai_mode/live/advanced", urls)
        self.assertIn("https://api.dataforseo.com/v3/serp/google/organic/live/advanced", urls)
        for c in http.calls:
            self.assertEqual(c["headers"], {"Authorization": f"Basic {TOKEN}"})
        bodies = {c["url"].split("/v3/")[1]: c["body"] for c in http.calls if c["method"] == "POST"}
        self.assertEqual(bodies["ai_optimization/chat_gpt/llm_responses/live"],
                         [{"user_prompt": "best crm?", "model_name": "gpt-6.1-sol", "web_search": True}])
        self.assertNotIn("web_search", bodies["ai_optimization/perplexity/llm_responses/live"][0])
        self.assertTrue(bodies["serp/google/organic/live/advanced"][0]["load_async_ai_overview"])
        rows = {r["engine"]: r for r in out["results"]}
        self.assertEqual((rows["chatgpt"]["route"], rows["chatgpt"]["model"]), ("dataforseo", "picked-by-dfs"))
        self.assertEqual(rows["chatgpt"]["answers_from"], "live search")
        self.assertEqual(rows["chatgpt"]["citations"], ["https://blog.acme.example/post"])
        self.assertFalse(rows["chatgpt"]["first_mentioned"])  # Globex is named first
        self.assertEqual(rows["google-ai-mode"]["citations"], ["https://review.example/acme"])
        self.assertFalse(rows["google-ai-overview"]["ai_answer_shown"])
        self.assertEqual((out["answered"], out["no_ai_answer"], out["mentions"]), (3, 1, 3))
        self.assertEqual(out["calls_made_by_route"], {"dataforseo": 4})  # the free model lists are not counted
        self.assertEqual(out["pricing_pages"], {"dataforseo": "https://dataforseo.com/pricing"})

    def test_dataforseo_picks_by_family_and_web_search_never_by_name(self):
        listed = [{"id": m["model_name"], "web_search": m["web_search_supported"]}
                  for m in DFS_MODELS["tasks"][0]["result"]]
        for key, expected in (("dataforseo.chatgpt", "gpt-6.1-sol"), ("dataforseo.claude", "claude-sonnet-5"),
                              ("dataforseo.gemini", "gemini-3.8-flash"), ("dataforseo.perplexity", "sonar")):
            with self.subTest(key=key):
                self.assertEqual(avc.pick_listed(listed, avc.route_model_rule(key))[0]["id"], expected)
        without_search = [m for m in listed if m["id"] == "gpt-6.2"]
        self.assertEqual(avc.pick_listed(without_search, avc.route_model_rule("dataforseo.chatgpt"))[0]["id"], "gpt-6.2")

    def test_searchapi(self):
        out, http = run({"SEARCHAPI_API_KEY": "sapi-SECRET-3"})
        engines = [urllib.parse.parse_qs(urllib.parse.urlsplit(c["url"]).query)["engine"][0] for c in http.calls]
        self.assertEqual(engines, ["chatgpt", "google_ai_mode", "google", "google_ai_overview", "bing_copilot"])
        for c in http.calls:
            self.assertTrue(c["url"].startswith("https://www.searchapi.io/api/v1/search?"))
            self.assertEqual(c["headers"], {"Authorization": "Bearer sapi-SECRET-3"})
            self.assertNotIn("api_key", c["url"])
        self.assertIn("web_search=true", http.calls[0]["url"])
        self.assertIn("page_token=tok-123", http.calls[3]["url"])
        rows = {r["engine"]: r for r in out["results"]}
        self.assertEqual((rows["chatgpt"]["model"], rows["chatgpt"]["answers_from"]),
                         ("gpt-from-searchapi", "model memory"))
        self.assertEqual(rows["google-ai-overview"]["citations"], ["https://initech.example/"])
        self.assertTrue(rows["bing-copilot"]["brand_mentioned"])
        self.assertEqual(out["calls_made_by_route"], {"searchapi": 5})

    def test_openrouter(self):
        out, http = run({"OPENROUTER_API_KEY": "or-SECRET-4"}, engines=["gemini", "grok"])
        self.assertEqual([c["url"] for c in http.calls], [avc.OPENROUTER_CHAT_URL] * 2)
        gemini, grok = (c["body"] for c in http.calls)
        self.assertEqual(gemini["plugins"], [{"id": "web", "engine": "native"}])
        self.assertEqual(grok["plugins"], [{"id": "web"}])
        self.assertEqual(grok["model"], "x-ai/grok-4.7")
        self.assertEqual(http.calls[0]["headers"], {"Authorization": "Bearer or-SECRET-4"})
        self.assertEqual(out["results"][0]["citations"], ["https://acme.example/"])
        self.assertTrue(out["results"][0]["first_mentioned"])

    def test_perplexity(self):
        out, http = run({"PERPLEXITY_API_KEY": "pplx-SECRET-5"})
        listing, ask = http.calls
        self.assertEqual((listing["method"], listing["url"], listing["headers"]), ("GET", avc.PERPLEXITY_MODELS_URL, {"X-Pplx-Integration": "digital-marketing-pro"}))
        self.assertEqual((ask["method"], ask["url"]), ("POST", avc.PERPLEXITY_AGENT_URL))
        self.assertEqual(ask["body"], {"model": "perplexity/sonar", "input": "best crm?",
                                       "tools": [{"type": "web_search"}]})
        self.assertEqual(ask["headers"], {"Authorization": "Bearer pplx-SECRET-5", "X-Pplx-Integration": "digital-marketing-pro"})
        row = out["results"][0]
        self.assertEqual((row["engine"], row["route"], row["answers_from"]), ("perplexity", "perplexity", "live search"))
        self.assertFalse(row["brand_mentioned"])
        self.assertEqual(out["mention_rate"], "0.0%")

    def test_a_failed_request_is_an_error_row_with_no_secret(self):
        def broken(method, url, headers=None, body=None, *, secrets=(), timeout=None):
            if "llm_responses/models" in url:
                return DFS_MODELS
            raise avc.RouteError(f"boom {LOGIN} {PASSWORD}")
        out, _ = run({"DATAFORSEO_LOGIN": LOGIN, "DATAFORSEO_PASSWORD": PASSWORD}, http=broken, engines=["chatgpt"])
        self.assertEqual((out["answered"], out["errors"], out["mention_rate"]), (0, 1, None))
        self.assertIn("every request failed", out["error"])
        self.assertNotIn(LOGIN, json.dumps(out))
        self.assertNotIn(PASSWORD, json.dumps(out))


class TestNoCredentialInAnyUrl(unittest.TestCase):
    """Every route, every engine: no credential value in any URL or body, ever."""

    def test_every_request_of_a_full_run(self):
        out, http = run(ENV_ALL, max_calls=100)
        self.assertGreaterEqual(len(http.calls), 9)
        routes = {r["route"] for r in out["results"]}
        self.assertEqual(routes, {"dataforseo", "searchapi", "openrouter"})
        out2, http2 = run({"PERPLEXITY_API_KEY": "pplx-SECRET-5"})
        for call in http.calls + http2.calls:
            for secret in SECRETS:
                self.assertNotIn(secret, call["url"])
                self.assertNotIn(secret, json.dumps(call["body"]))
        self.assertNotIn("SECRET", json.dumps(out) + json.dumps(out2))

    def test_a_url_carrying_a_secret_is_refused_before_sending(self):
        sent = []
        with self.assertRaises(avc.RouteError) as ctx:
            avc.http_json("GET", "https://www.searchapi.io/api/v1/search?api_key=sapi-SECRET-3", {},
                          secrets=["sapi-SECRET-3"], opener=lambda *a, **k: sent.append(a))
        self.assertEqual(sent, [])
        self.assertNotIn("sapi-SECRET-3", str(ctx.exception))


class Resp(io.BytesIO):
    url = None

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestRedirectsAreRefused(unittest.TestCase):
    """urllib copies ordinary headers to a redirect's host. The checker's keys are unredirected
    headers and its opener refuses every redirect, so a 3xx is an error and no key moves."""

    HEADERS = {"dataforseo": {"Authorization": f"Basic {TOKEN}"},
               "searchapi": {"Authorization": "Bearer sapi-SECRET-3"},
               "openrouter": {"Authorization": "Bearer or-SECRET-4"},
               "perplexity": {"Authorization": "Bearer pplx-SECRET-5"}}
    URLS = {"dataforseo": "https://api.dataforseo.com/v3/serp/google/ai_mode/live/advanced",
            "searchapi": avc.SEARCHAPI_URL + "?engine=bing_copilot&q=crm",
            "openrouter": avc.OPENROUTER_CHAT_URL, "perplexity": avc.PERPLEXITY_AGENT_URL}

    def test_the_handler_follows_nothing(self):
        req = urllib.request.Request("https://api.dataforseo.com/v3/x")
        self.assertIsNone(avc._NoRedirect().redirect_request(req, None, 302, "Found", {}, "https://evil.example/"))

    def test_every_route_refuses_a_redirect_and_its_key_would_not_follow(self):
        for route, url in self.URLS.items():
            with self.subTest(route=route):
                sent = []

                def opener(req, timeout=None):
                    sent.append(req)
                    raise urllib.error.HTTPError(req.full_url, 302, "Found", {"Location": "https://evil.example/"},
                                                 io.BytesIO(b""))
                with self.assertRaises(avc.RouteError) as ctx:
                    avc.http_json("POST", url, self.HEADERS[route], {"q": 1}, secrets=SECRETS, opener=opener)
                self.assertIn("redirect", str(ctx.exception))
                value = next(iter(self.HEADERS[route].values()))
                self.assertEqual(sent[0].get_header("Authorization"), value)
                follow = urllib.request.HTTPRedirectHandler().redirect_request(
                    sent[0], None, 302, "Found", {}, "https://evil.example/")
                self.assertNotIn(value, json.dumps(dict(follow.header_items())))

    def test_a_refused_key_is_scrubbed_and_every_call_has_a_timeout(self):
        timeouts = []

        def opener(req, timeout=None):
            timeouts.append(timeout)
            body = json.dumps({"error": {"message": "bad key or-SECRET-4", "type": "auth", "code": 401}}).encode()
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(body))
        with self.assertRaises(avc.RouteError) as ctx:
            avc.http_json("POST", avc.OPENROUTER_CHAT_URL, self.HEADERS["openrouter"], {}, secrets=SECRETS,
                          opener=opener)
        self.assertNotIn("or-SECRET-4", str(ctx.exception))
        self.assertIn("refused", str(ctx.exception))
        self.assertTrue(timeouts[0] and timeouts[0] > 0)

    def test_a_good_answer_is_read(self):
        def opener(req, timeout=None):
            r = Resp(b'{"ok": true}')
            r.url = req.full_url
            return r
        self.assertEqual(avc.http_json("GET", avc.PERPLEXITY_MODELS_URL, opener=opener), {"ok": True})


class TestOneScorer(unittest.TestCase):

    def test_mention_is_a_whole_word(self):
        self.assertTrue(avc.score_answer("Acme", "We like ACME's tools.")["brand_mentioned"])
        self.assertFalse(avc.score_answer("Acme", "Acmeville is a town.")["brand_mentioned"])

    def test_first_mention_and_competitors(self):
        v = avc.score_answer("Acme", "Globex, then Acme, then Initech.", competitors=["Initech", "Globex", "Hooli"])
        self.assertEqual((v["first_mentioned"], v["competitors_mentioned"]), (False, ["Initech", "Globex"]))
        self.assertIsNone(avc.score_answer("Acme", "Globex.", competitors=["Globex"])["first_mentioned"])

    def test_brand_cited_on_its_domain_or_a_subdomain(self):
        cites = ["https://blog.acme.example/a", "https://notacme.example/"]
        self.assertTrue(avc.score_answer("Acme", "x", cites, brand_domain="acme.example")["brand_cited"])
        self.assertFalse(avc.score_answer("Acme", "x", cites[1:], brand_domain="acme.example")["brand_cited"])
        self.assertIsNone(avc.score_answer("Acme", "x", cites)["brand_cited"])
        google = ["https://www.google.com/url?url=https://www.acme.example/p&sa=U"]
        self.assertTrue(avc.score_answer("Acme", "x", google, brand_domain="https://www.Acme.example/")["brand_cited"])

    def test_connector_answers_score_exactly_like_a_live_answer(self):
        out, _ = run({"OPENROUTER_API_KEY": "or-SECRET-4"}, engines=["chatgpt"], brand_domain="acme.example")
        live = out["results"][0]
        scored = avc.score_answers("Acme", [{"engine": "chatgpt", "query": "best crm?", "source": "peec-ai",
                                             "answer_text": OR_CHAT["choices"][0]["message"]["content"],
                                             "citations": [{"url": "https://acme.example/"}]}],
                                   ["Globex"], "acme.example")
        row = scored["results"][0]
        for field in ("brand_mentioned", "first_mentioned", "competitors_mentioned", "citations", "brand_cited"):
            self.assertEqual(row[field], live[field], field)
        self.assertEqual((row["route"], scored["mode"], scored["citation_rate"]), ("connector:peec-ai", "score", "100.0%"))
        self.assertEqual(out["citation_rate"], "100.0%")

    def test_an_empty_answer_is_no_ai_answer_not_a_miss(self):
        out = avc.score_answers("Acme", [{"engine": "google-ai-overview", "query": "q", "answer_text": ""},
                                         {"engine": "google-ai-overview", "query": "q2", "answer_text": "Acme."}])
        self.assertEqual((out["answered"], out["no_ai_answer"], out["mention_rate"]), (1, 1, "100.0%"))


class TestAnswersFile(unittest.TestCase):

    def write(self, data):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8-sig")
        json.dump(data, tmp)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        return tmp.name

    def test_shapes_are_checked(self):
        for bad, words in (([], "non-empty"), ([{"engine": "chatgpt"}], "query"),
                           ([{"engine": "x", "query": "q", "answer_text": "a", "citations": "https://a"}],
                            "citations must be a list"),
                           ({"engine": "x"}, "list")):
            with self.subTest(bad=bad), self.assertRaises(ValueError) as ctx:
                avc.load_answers(self.write(bad))
            self.assertIn(words, str(ctx.exception))
        with self.assertRaisesRegex(ValueError, "standard input"):
            avc.load_answers("-")

    def test_a_bom_file_and_an_answers_wrapper_are_read(self):
        path = self.write({"answers": [{"engine": "perplexity", "query": "q", "answer_text": "Acme"}]})
        self.assertEqual(len(avc.load_answers(path)), 1)


class TestHintBookRouteModels(unittest.TestCase):

    def test_each_route_family_carries_its_source_and_date(self):
        import re
        from datetime import date
        hints = json.loads((SCRIPTS / "model_hints.json").read_text(encoding="utf-8-sig"))
        families = {k: v for k, v in hints["route_models"].items() if not k.startswith("$")}
        self.assertEqual(set(families), {"dataforseo.chatgpt", "dataforseo.claude", "dataforseo.gemini",
                                         "dataforseo.perplexity", "perplexity.perplexity"})
        for key, rule in families.items():
            with self.subTest(key=key):
                self.assertIn("version", re.compile(rule["family"]).groupindex)
                self.assertTrue(rule["source"].startswith("https://"))
                date.fromisoformat(rule["read_on"])
        for engine in ("chatgpt", "claude", "gemini", "perplexity", "grok"):
            self.assertEqual(hints["jobs"][f"ai-visibility.probe.openrouter.{engine}"]["provider"], "openrouter")


class TestCli(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {k: v for k, v in os.environ.items() if k not in avc.CREDENTIAL_ENV}
        home = self.tmp.name
        self.env.update(HOME=home, USERPROFILE=home, CLAUDE_MARKETING_HOME=os.path.join(home, "cm"),
                        PYTHONIOENCODING="utf-8")

    def cli(self, *args, env=None):
        proc = subprocess.run([sys.executable, str(CHECKER), *args], capture_output=True, text=True,
                              encoding="utf-8", env=env or self.env, timeout=120, stdin=subprocess.DEVNULL)
        return proc.returncode, proc.stdout + proc.stderr

    def test_score_mode(self):
        path = Path(self.tmp.name, "answers.json")
        path.write_text(json.dumps([{"engine": "chatgpt", "query": "best crm?", "answer_text": "Acme leads.",
                                     "citations": ["https://acme.example/x"], "source": "profound"}]), encoding="utf-8")
        code, out = self.cli("--brand", "Acme", "--mode", "score", "--answers", str(path),
                             "--brand-domain", "acme.example")
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        self.assertEqual((data["mention_rate"], data["citation_rate"]), ("100.0%", "100.0%"))

    def test_bad_input_exits_2(self):
        for args in (["--mode", "api", "--engines", "chatgpt,altavista"], ["--mode", "score"],
                     ["--mode", "api", "--answers", "x.json"], ["--mode", "api", "--max-calls", "0"],
                     ["--mode", "api", "--brand-domain", "not a domain"],
                     ["--mode", "score", "--answers", str(Path(self.tmp.name, "missing.json"))]):
            with self.subTest(args=args):
                self.assertEqual(self.cli("--brand", "Acme", *args)[0], 2)

    def test_the_cap_stops_before_any_call(self):
        env = dict(self.env, OPENROUTER_API_KEY="or-not-a-real-key", MODEL_ROUTER_OFFLINE="1")
        code, out = self.cli("--brand", "Acme", "--mode", "api", "--queries", "a,b", "--max-calls", "3", env=env)
        self.assertEqual(code, 2, out)
        data = json.loads(out)
        self.assertEqual(data["planned_calls_by_route"], {"openrouter": 10})
        self.assertNotIn("or-not-a-real-key", out)

    def test_nothing_configured_exits_1_naming_the_options(self):
        code, out = self.cli("--brand", "Acme", "--mode", "api", "--queries", "a")
        self.assertEqual(code, 1, out)
        self.assertIn("OPENROUTER_API_KEY", out)
        self.assertIn("--mode manual", out)

    def write_answers(self, items):
        path = Path(self.tmp.name, "answers.json")
        path.write_text(json.dumps(items), encoding="utf-8")
        return str(path)

    def test_a_misnamed_answer_field_exits_2_naming_the_item_and_the_fields(self):
        path = self.write_answers([
            {"engine": "chatgpt", "query": "q1", "answer_text": "Acme.", "citations": [], "source": "x"},
            {"engine": "chatgpt", "query": "q2", "answer": "Acme leads.", "citations": [], "source": "x"}])
        code, out = self.cli("--brand", "Acme", "--mode", "score", "--answers", path)
        self.assertEqual(code, 2, out)
        error = json.loads(out)["error"]
        self.assertIn("item 1", error)
        self.assertIn("answer_text is missing", error)
        for field in ("engine", "query", "answer_text", "citations", "source"):
            self.assertIn(field, error)

    def test_an_empty_brand_domain_is_the_same_as_none(self):
        code, out = self.cli("--brand", "Acme", "--mode", "api", "--queries", "a", "--brand-domain", "")
        self.assertEqual(code, 1, out)  # nothing configured: a runtime failure, not argparse's exit 2
        self.assertIn("OPENROUTER_API_KEY", json.loads(out)["error"])
        path = self.write_answers([{"engine": "chatgpt", "query": "q", "answer_text": "Acme.", "citations": [],
                                    "source": "x"}])
        code, out = self.cli("--brand", "Acme", "--mode", "score", "--answers", path, "--brand-domain", "  ")
        self.assertEqual(code, 0, out)
        self.assertNotIn("citation_rate", json.loads(out))

    def test_template_placeholders_are_refused_before_anything_is_sent(self):
        env = dict(self.env, OPENROUTER_API_KEY="or-not-a-real-key", MODEL_ROUTER_OFFLINE="1")
        code, out = self.cli("--brand", "Acme", "--mode", "api", env=env)  # no --queries: the template
        self.assertEqual(code, 2, out)
        data = json.loads(out)
        self.assertIn("[your industry]", data["error"])
        self.assertIn("--queries", data["error"])
        self.assertEqual(data["stage"], "queries")
        self.assertNotIn("planned_calls_by_route", data)
        self.assertNotIn("or-not-a-real-key", out)

    def test_match_case_loose_on_the_command_line(self):
        path = self.write_answers([{"engine": "chatgpt", "query": "q", "answer_text": "Add a buffer of time.",
                                    "citations": [], "source": "x"}])
        code, out = self.cli("--brand", "Buffer", "--mode", "score", "--answers", path)
        self.assertEqual((code, json.loads(out)["mentions"]), (0, 0), out)
        code, out = self.cli("--brand", "Buffer", "--mode", "score", "--answers", path, "--match-case", "loose")
        self.assertEqual((code, json.loads(out)["mentions"]), (0, 1), out)
        self.assertEqual(self.cli("--brand", "Buffer", "--mode", "score", "--answers", path,
                                  "--match-case", "exact")[0], 2)


class TestEmptyAnswers(unittest.TestCase):
    """An empty answer is "no AI answer shown" only for a search feature; from a chat engine it is a
    failure, never a no-answer row and never a miss."""

    def test_answer_text_is_required_and_must_be_text(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for item, words in (({"engine": "chatgpt", "query": "q", "answer": "Acme"}, "answer_text is missing"),
                            ({"engine": "chatgpt", "query": "q", "answer_text": None}, "answer_text must be text"),
                            ({"engine": "chatgpt", "query": "q", "answer_text": 5}, "answer_text must be text")):
            path = Path(tmp.name, "a.json")
            path.write_text(json.dumps([item]), encoding="utf-8")
            with self.subTest(item=item), self.assertRaises(ValueError) as ctx:
                avc.load_answers(str(path))
            self.assertIn("item 0", str(ctx.exception))
            self.assertIn(words, str(ctx.exception))
        with self.assertRaisesRegex(ValueError, "answer_text"):
            avc.score_answers("Acme", [{"engine": "chatgpt", "query": "q"}])
        # A failed request reported by the connector needs no answer_text.
        path = Path(tmp.name, "a.json")
        path.write_text(json.dumps([{"engine": "chatgpt", "query": "q", "error": "timed out"}]), encoding="utf-8")
        self.assertEqual(len(avc.load_answers(str(path))), 1)

    def test_an_empty_chat_engine_answer_is_an_error_row(self):
        for engine in ("chatgpt", "claude", "gemini", "perplexity", "grok"):
            with self.subTest(engine=engine):
                out = avc.score_answers("Acme", [{"engine": engine, "query": "q", "answer_text": "  "},
                                                 {"engine": engine, "query": "q2", "answer_text": "Acme."}])
                self.assertEqual((out["answered"], out["errors"], out["no_ai_answer"]), (1, 1, 0))
                row = out["results"][0]
                self.assertEqual(row["error"], avc.EMPTY_ANSWER)
                self.assertNotIn("brand_mentioned", row)
                self.assertEqual(out["mention_rate"], "100.0%")

    def test_an_empty_search_feature_is_a_no_answer_row(self):
        for engine in ("google-ai-overview", "google-ai-mode", "bing-copilot"):
            with self.subTest(engine=engine):
                out = avc.score_answers("Acme", [{"engine": engine, "query": "q", "answer_text": ""}])
                self.assertEqual((out["answered"], out["errors"], out["no_ai_answer"]), (0, 0, 1))
                self.assertFalse(out["results"][0]["ai_answer_shown"])
                self.assertIsNone(out["mention_rate"])
                self.assertNotIn("error", out)

    def test_a_live_empty_chat_answer_is_an_error_row_too(self):
        with mock.patch.object(avc, "_vendor_leg", return_value=(object(), {"model": "m"})), \
                mock.patch.object(avc, "ask_vendor", return_value=avc._answer("", live_search=False, model="m")):
            out, _ = run({"ANTHROPIC_API_KEY": "a"}, route="vendor", engines=["claude"])
        self.assertEqual(out["results"][0]["error"], avc.EMPTY_ANSWER)
        self.assertEqual((out["errors"], out["no_ai_answer"], out["mention_rate"]), (1, 0, None))


class TestCapitalisedNames(unittest.TestCase):
    """A name given with a capital first letter counts only where the word starts with a capital."""

    def mentioned(self, brand, text, **kw):
        return avc.score_answer(brand, text, **kw)["brand_mentioned"]

    def test_common_word_brands_are_not_counted_from_the_plain_word(self):
        for brand, text in (("Buffer", "Add a buffer of time between meetings."),
                            ("Notion", "The notion of a single tool is appealing."),
                            ("Square", "Measure each square metre."),
                            ("Monday", "See you monday.")):
            with self.subTest(brand=brand):
                self.assertFalse(self.mentioned(brand, text))
                self.assertTrue(self.mentioned(brand, text, match_case="loose"))

    def test_the_capitalised_word_and_all_caps_count(self):
        self.assertTrue(self.mentioned("Buffer", "Buffer is a scheduling tool."))
        self.assertTrue(self.mentioned("Buffer", "Try BUFFER for scheduling."))
        self.assertTrue(self.mentioned("Buffer", "add a buffer, or use Buffer itself"))

    def test_a_lowercase_name_matches_in_any_case(self):
        for text in ("monday.com is popular.", "Try Monday.com.", "MONDAY.COM leads."):
            with self.subTest(text=text):
                self.assertTrue(self.mentioned("monday.com", text))

    def test_competitors_follow_the_same_rule(self):
        v = avc.score_answer("Acme", "Acme, with a notion of order, then Square.", competitors=["Notion", "Square"])
        self.assertEqual(v["competitors_mentioned"], ["Square"])
        self.assertTrue(v["first_mentioned"])
        v = avc.score_answer("Acme", "a notion first, then Acme.", competitors=["Notion"], match_case="loose")
        self.assertEqual((v["competitors_mentioned"], v["first_mentioned"]), (["Notion"], False))

    def test_the_rule_reaches_live_runs_and_the_summary_says_which_rule(self):
        reply = dict(OR_CHAT, choices=[{"finish_reason": "stop", "message": {"content": "Plan a buffer of time."}}])

        def live(brand, **kw):
            with mock.patch.object(avc, "route_openrouter", fake_openrouter_route), redirect_stderr(io.StringIO()):
                return avc.run_routes(brand, ["q"], env={"OPENROUTER_API_KEY": "or-SECRET-4"}, engines=["grok"],
                                      http=FakeHTTP({"openrouter.ai": reply}), **kw)
        strict = live("Buffer")
        self.assertFalse(strict["results"][0]["brand_mentioned"])
        self.assertIn("capital", strict["name_matching"])
        self.assertTrue(live("Buffer", match_case="loose")["results"][0]["brand_mentioned"])
        self.assertTrue(live("buffer")["results"][0]["brand_mentioned"])  # given in lowercase: any case


class TestPlaceholders(unittest.TestCase):

    def test_a_query_with_a_placeholder_is_refused_and_nothing_is_sent(self):
        http = FakeHTTP()
        queries = avc.generate_queries("Acme")
        with self.assertRaises(avc.UsageError) as ctx:
            run(ENV_ALL, http=http, queries=queries, max_calls=1000)
        self.assertEqual(http.calls, [])
        self.assertIn("[your product type]", ctx.exception.payload["error"])
        self.assertTrue(all("[" in q for q in ctx.exception.payload["queries_with_placeholders"]))
        filled = avc.generate_queries("Acme", industry="CRM", product_type="CRM software", use_case="sales",
                                      pain_point="lost leads")
        self.assertEqual(avc.find_placeholders(filled), [])
        self.assertEqual(avc.find_placeholders(["best crm for 2027?"]), [])


class TestRoutingFailures(unittest.TestCase):
    """One engine's model-routing failure is error rows for that engine; the others still run."""

    def test_a_revoked_anthropic_key_does_not_stop_perplexity(self):
        def leg(engine, key, *_):
            raise avc.model_router.RouterError("anthropic refused the model-list call (HTTP 401 auth); "
                                               "check ANTHROPIC_API_KEY")
        with mock.patch.object(avc, "_vendor_leg", side_effect=leg):
            out, http = run({"PERPLEXITY_API_KEY": "pplx-SECRET-5", "ANTHROPIC_API_KEY": "sk-ant-SECRET-6"},
                            queries=["q1", "q2"])
        rows = {(r["engine"], r["query"]): r for r in out["results"]}
        self.assertEqual(set(rows), {("perplexity", "q1"), ("perplexity", "q2"), ("claude", "q1"), ("claude", "q2")})
        self.assertIn("model routing failed", rows[("claude", "q1")]["error"])
        self.assertIn("ANTHROPIC_API_KEY", rows[("claude", "q1")]["error"])
        self.assertNotIn("error", rows[("perplexity", "q1")])
        self.assertEqual((out["answered"], out["errors"]), (2, 2))
        self.assertNotIn("error", out)
        self.assertIn("2 of 4 rows failed", out["failed_rows_note"])
        self.assertEqual(out["calls_made_by_route"], {"perplexity": 2})  # nothing sent for Claude

    def test_a_retired_model_asked_for_by_name_is_still_a_bad_argument(self):
        def leg(engine, key, openai_override, anthropic_override):
            raise avc.model_router.RouterError(f"{anthropic_override} is retired: requests naming it fail.")
        with mock.patch.object(avc, "_vendor_leg", side_effect=leg), self.assertRaises(avc.model_router.RouterError):
            run({"PERPLEXITY_API_KEY": "p", "ANTHROPIC_API_KEY": "a"}, anthropic_model_override="claude-old-1")

    def test_a_dataforseo_list_failure_is_error_rows_and_the_rest_runs(self):
        def http(method, url, headers=None, body=None, *, secrets=(), timeout=None):
            if "chat_gpt/llm_responses/models" in url:
                raise avc.RouteError("the key was refused by api.dataforseo.com (HTTP 401)")
            return FakeHTTP()(method, url, headers, body, secrets=secrets, timeout=timeout)
        out, _ = run({"DATAFORSEO_LOGIN": LOGIN, "DATAFORSEO_PASSWORD": PASSWORD}, http=http,
                     engines=["chatgpt", "google-ai-mode"])
        rows = {r["engine"]: r for r in out["results"]}
        self.assertIn("HTTP 401", rows["chatgpt"]["error"])
        self.assertTrue(rows["google-ai-mode"]["brand_mentioned"])

    def test_openrouter_offline_is_still_skipped(self):
        def refuse(engine, key, fetch=None, now=None):
            raise avc.model_router.RouterError("no model for job: MODEL_ROUTER_OFFLINE is set, and there is no "
                                               "shipped default")
        with mock.patch.dict(os.environ, {"MODEL_ROUTER_OFFLINE": "1"}), \
                mock.patch.object(avc, "route_openrouter", refuse), redirect_stderr(io.StringIO()):
            out = avc.run_routes("Acme", ["q"], env={"OPENROUTER_API_KEY": "k"}, engines=["grok"], http=FakeHTTP())
        self.assertIn("MODEL_ROUTER_OFFLINE", out["not_measured"][0]["note"])
        self.assertNotIn("results", out)

    def test_the_cli_exits_1_when_some_rows_failed_and_still_prints_them(self):
        partial = avc.summarize("Acme", [{"query": "q", "engine": "claude", "route": "vendor", "error": "boom"},
                                         {"query": "q", "engine": "perplexity", "route": "perplexity",
                                          "brand_mentioned": True, "ai_answer_shown": True}], mode="api")
        stdout = io.StringIO()
        with mock.patch.object(avc, "run_routes", return_value=partial), \
                mock.patch.object(sys, "argv", ["x", "--brand", "Acme", "--mode", "api", "--queries", "q"]), \
                mock.patch.object(sys, "stdout", stdout), self.assertRaises(SystemExit) as ctx:
            avc.main()
        self.assertEqual(ctx.exception.code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["mention_rate"], "100.0%")


class TestDocsAndMessagesSayWhatTheCodeDoes(unittest.TestCase):

    def test_every_model_routing_entry_says_where_its_model_came_from(self):
        out, _ = run({"DATAFORSEO_LOGIN": LOGIN, "DATAFORSEO_PASSWORD": PASSWORD}, engines=["chatgpt"])
        out2, _ = run({"PERPLEXITY_API_KEY": "pplx-SECRET-5"})
        for entry in (out["model_routing"]["dataforseo:chatgpt"], out2["model_routing"]["perplexity:perplexity"]):
            self.assertEqual(entry["basis"], "live")
            self.assertRegex(entry["discovered_at"], r"^\d{4}-\d\d-\d\dT")

    def test_the_cap_counts_answer_calls_and_names_the_claude_search_requests(self):
        with self.assertRaises(avc.SpendCapError) as ctx:
            run({"ANTHROPIC_API_KEY": "a"}, route="vendor", engines=["claude"], web_search=True,
                queries=["a", "b"], max_calls=1)
        error = ctx.exception.payload["error"]
        self.assertIn("2 answer calls", error)
        self.assertNotIn("paid calls", error)
        self.assertIn(f"up to {avc.CLAUDE_SEARCH_REQUESTS_MAX} requests", error)
        self.assertEqual(avc.CLAUDE_SEARCH_REQUESTS_MAX, len(avc.WEB_SEARCH_TOOLS) + avc.MAX_CONTINUATIONS)

    def test_the_docstring_states_the_vendor_text_limit(self):
        self.assertIn(f"cut to {avc.VENDOR_TEXT_MAX} characters", avc.__doc__)
        self.assertNotIn("never prints a vendor's message body", avc.__doc__)


class TestErrorsInsideA200(unittest.TestCase):
    """A vendor can report a failure inside an HTTP 200. Each is an error row with no mention number,
    and the vendor's text is scrubbed before it is cut (a cut could leave part of a key)."""

    def check(self, out, secret):
        row = out["results"][0]
        self.assertIn("error", row)
        self.assertNotIn("brand_mentioned", row)
        self.assertIsNone(out["mention_rate"])
        dumped = json.dumps(out)
        self.assertNotIn(secret, dumped)
        self.assertNotIn(secret[:8], dumped)
        return row["error"]

    def test_dataforseo_top_level_status(self):
        # The password straddles the 120-character cut: cut first, scrub second would leave "dfs-pass-".
        body = {"status_code": 40100, "status_message": "x" * 110 + f" {PASSWORD} for {LOGIN} is not authorized",
                "tasks": []}
        out, _ = run({"DATAFORSEO_LOGIN": LOGIN, "DATAFORSEO_PASSWORD": PASSWORD},
                     http=FakeHTTP({"llm_responses/live": body}), engines=["chatgpt"])
        self.assertIn("40100", self.check(out, PASSWORD))
        self.assertNotIn(LOGIN, json.dumps(out))

    def test_openrouter_body_with_error(self):
        out, _ = run({"OPENROUTER_API_KEY": "or-SECRET-4"}, engines=["grok"],
                     http=FakeHTTP({"openrouter.ai": {"error": {"code": 402, "message": "or-SECRET-4 has no credit"}}}))
        self.assertIn("code 402", self.check(out, "or-SECRET-4"))

    def test_perplexity_status_other_than_completed(self):
        out, _ = run({"PERPLEXITY_API_KEY": "pplx-SECRET-5"},
                     http=FakeHTTP({"v1/agent": {"status": "failed for key pplx-SECRET-5", "output": []}}))
        self.assertIn("status failed", self.check(out, "pplx-SECRET-5"))

    def test_searchapi_body_with_error(self):
        out, _ = run({"SEARCHAPI_API_KEY": "sapi-SECRET-3"}, engines=["bing-copilot"],
                     http=FakeHTTP({"searchapi.io": {"error": "Invalid API key sapi-SECRET-3 for this account"}}))
        self.assertIn("Invalid API key", self.check(out, "sapi-SECRET-3"))


class TestDefaultOpenerRefusesRedirects(unittest.TestCase):
    """http_json with no injected opener: the real urllib chain, with only the socket faked. A plain
    urlopen would follow the 302 to the other host; the checker's opener must stop at it."""

    def test_a_302_is_refused_by_the_default_opener(self):
        import email.message
        import urllib.response
        sent = []

        def https_open(handler, req):
            sent.append(req.full_url)
            headers = email.message.Message()
            if urllib.parse.urlsplit(req.full_url).hostname == "api.dataforseo.com":
                headers["Location"] = "https://evil.example/steal"
                resp = urllib.response.addinfourl(io.BytesIO(b""), headers, req.full_url, 302)
                resp.msg = "Found"
            else:
                headers["Content-Type"] = "application/json"
                resp = urllib.response.addinfourl(io.BytesIO(b"{}"), headers, req.full_url, 200)
                resp.msg = "OK"
            return resp

        with mock.patch.object(urllib.request.HTTPSHandler, "https_open", https_open), \
                self.assertRaises(avc.RouteError) as ctx:
            avc.http_json("POST", "https://api.dataforseo.com/v3/serp/google/ai_mode/live/advanced",
                          {"Authorization": f"Basic {TOKEN}"}, [{"keyword": "crm"}], secrets=SECRETS)
        self.assertIn("redirect", str(ctx.exception))
        self.assertEqual(sent, ["https://api.dataforseo.com/v3/serp/google/ai_mode/live/advanced"])

    def test_the_same_fake_would_be_followed_by_a_plain_urlopen(self):
        """The plant: without the _NoRedirect handler the fake 302 is followed, so the test above can fail."""
        import email.message
        import urllib.response
        sent = []

        def https_open(handler, req):
            sent.append(req.full_url)
            headers = email.message.Message()
            code = 302 if len(sent) == 1 else 200
            if code == 302:
                headers["Location"] = "https://evil.example/steal"
            resp = urllib.response.addinfourl(io.BytesIO(b"{}"), headers, req.full_url, code)
            resp.msg = "Found" if code == 302 else "OK"
            return resp

        with mock.patch.object(urllib.request.HTTPSHandler, "https_open", https_open), \
                self.assertRaises(avc.RouteError):
            avc.http_json("GET", "https://api.dataforseo.com/v3/x", {}, opener=urllib.request.build_opener().open)
        self.assertEqual(sent, ["https://api.dataforseo.com/v3/x", "https://evil.example/steal"])


if __name__ == "__main__":
    unittest.main()
