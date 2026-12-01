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
  * each row says which route and model answered and whether the answer came from a live search.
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
        self.assertEqual((listing["method"], listing["url"], listing["headers"]), ("GET", avc.PERPLEXITY_MODELS_URL, {}))
        self.assertEqual((ask["method"], ask["url"]), ("POST", avc.PERPLEXITY_AGENT_URL))
        self.assertEqual(ask["body"], {"model": "perplexity/sonar", "input": "best crm?",
                                       "tools": [{"type": "web_search"}]})
        self.assertEqual(ask["headers"], {"Authorization": "Bearer pplx-SECRET-5"})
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
                           ([{"engine": "x", "query": "q", "citations": "https://a"}], "citations"),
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


if __name__ == "__main__":
    unittest.main()
