#!/usr/bin/env python3
"""Check whether AI answer engines name a brand: manual checklist, live runs, or scoring answers
a connector gathered.

Modes
-----
  manual  a checklist of buyer questions to run by hand on each AI platform.
  api     ask the engines live, through whichever route the user has set up (below).
  score   score answers Claude gathered from a connected AI-visibility platform (an MCP
          connector): --answers FILE, a JSON list of {engine, query, answer_text, citations[],
          source}. answer_text is required on every item (it may be empty). Scored with exactly
          the same code as live runs.

An empty answer means "no AI answer was shown" only for the search features (Google AI Mode,
Google AI Overviews, Bing Copilot); from a chat engine it is an error row.

Name matching: a brand or competitor name given with a capital first letter ("Buffer") counts
only where the matched word also starts with a capital ("Buffer is", "BUFFER", not "add a buffer
of time"); a name given in lowercase ("monday.com") matches in any case. --match-case loose
matches every name in any case.

Routes (api mode)
-----------------
No Anthropic or OpenAI key is needed, except to ask ChatGPT or Claude through their own APIs.
Credentials come only from environment variables. With --route auto (the default), each
engine goes through the first route whose credentials are set, in this order:
  dataforseo  DATAFORSEO_LOGIN + DATAFORSEO_PASSWORD (DATAFORSEO_USERNAME is read too, the
              name the DataForSEO MCP server uses). ChatGPT, Claude, Gemini and Perplexity
              through LLM Responses (web search on where the model supports it); Google AI
              Mode; Google AI Overviews (organic results with load_async_ai_overview).
  searchapi   SEARCHAPI_API_KEY. Google AI Mode, Google AI Overviews (two steps: a Google
              search, then its page_token), Bing Copilot, ChatGPT with web search.
  openrouter  OPENROUTER_API_KEY. ChatGPT, Claude, Gemini, Perplexity and Grok, each with
              OpenRouter's web plugin on; citations from url_citation annotations.
  perplexity  PERPLEXITY_API_KEY. Perplexity only, through its Agent API with web search.
  vendor      OPENAI_API_KEY (ChatGPT) and ANTHROPIC_API_KEY (Claude), through their SDKs.
              These answer from model memory; --web-search asks Claude with its search on.
SerpApi is not a route here: its key can only travel in the URL. Use its MCP server instead.

Models are never named in this file. OpenAI, Anthropic and OpenRouter models come from
scripts/model_router.py (each provider's live list, by job, from scripts/model_hints.json).
DataForSEO's and Perplexity's lists carry no release dates, so their pick is the highest
version in a family the hint book's route_models section names.

Safety and spend
----------------
Every HTTP call here uses urllib with redirects refused, a timeout, and keys only in headers
(DataForSEO's login and password as a Basic header built with base64). A request whose URL
would contain a credential is refused before it is sent. Error text is scrubbed of every
credential value. A vendor's own error text (DataForSEO's status_message, SearchApi's error,
Perplexity's run status) is printed only after that scrub and cut to 120 characters
(VENDOR_TEXT_MAX); other vendor message bodies are not printed, only status words and codes.
--max-calls (default 30) caps the answer calls: the plan (queries x engines, per route, one
call per answer, two for SearchApi's AI Overviews) is counted before anything is sent, and a
plan over the cap stops with the count by route. The vendor Claude leg with --web-search can
make more than one request per answer: up to 5 (a first try with the newer search tool that
the model may refuse, then up to 3 resumes of a paused search turn), each with up to 3 billed
web searches, and the SDK retries a failed request (2 times by default; not changed here).
No price is written here: the report lists the calls made per route and each vendor's pricing
page.

Exit codes: 2 for a bad call (bad arguments, a bad --answers file, template placeholders left in
an api-mode query, a plan over --max-calls, a model asked for by name that is retired); 1 for a
runtime failure (no route set up, or any answer that failed, the rest still reported); 0 otherwise.
"""

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import model_router  # noqa: E402

ANTHROPIC_JOB = "ai-visibility.probe.anthropic"
OPENAI_JOB = "ai-visibility.probe.openai"
OPENROUTER_JOB = "ai-visibility.probe.openrouter.{engine}"
HINTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_hints.json")

# Curator: the registry alias each job falls back to offline
try:
    from resolve_model import resolve as _resolve_model, get_registry as _get_registry
except ImportError:  # pragma: no cover — curator should always be present
    _resolve_model = lambda alias_or_id, **_: alias_or_id  # type: ignore
    _get_registry = lambda: None  # type: ignore


# --- engines and routes ------------------------------------------------------------------------

ENGINES = ("chatgpt", "claude", "gemini", "perplexity", "grok", "google-ai-mode", "google-ai-overview",
           "bing-copilot")
ENGINE_LABELS = {"chatgpt": "ChatGPT", "claude": "Claude", "gemini": "Gemini", "perplexity": "Perplexity",
                 "grok": "Grok", "google-ai-mode": "Google AI Mode", "google-ai-overview": "Google AI Overviews",
                 "bing-copilot": "Bing Copilot"}
# Search features: an empty answer means the page showed no AI answer. From any other engine (a
# chat engine) an empty answer is a failure.
SEARCH_FEATURE_ENGINES = ("google-ai-mode", "google-ai-overview", "bing-copilot")
ANSWER_FIELDS = ("engine", "query", "answer_text", "citations", "source")
ROUTES = ("dataforseo", "searchapi", "openrouter", "perplexity", "vendor")  # the auto order
ROUTE_ENGINES = {
    "dataforseo": ("chatgpt", "claude", "gemini", "perplexity", "google-ai-mode", "google-ai-overview"),
    "searchapi": ("chatgpt", "google-ai-mode", "google-ai-overview", "bing-copilot"),
    "openrouter": ("chatgpt", "claude", "gemini", "perplexity", "grok"),
    "perplexity": ("perplexity",),
    "vendor": ("chatgpt", "claude"),
}
ROUTE_LABELS = {"dataforseo": "DataForSEO", "searchapi": "SearchApi", "openrouter": "OpenRouter",
                "perplexity": "the Perplexity API", "vendor": "the engine's own API"}
ROUTE_ENV = {"dataforseo": ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"), "searchapi": ("SEARCHAPI_API_KEY",),
             "openrouter": ("OPENROUTER_API_KEY",), "perplexity": ("PERPLEXITY_API_KEY",)}
DATAFORSEO_LOGIN_ALIAS = "DATAFORSEO_USERNAME"  # the name .mcp.json.example's DataForSEO server uses
VENDOR_ENV = {"chatgpt": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
CREDENTIAL_ENV = ("DATAFORSEO_LOGIN", DATAFORSEO_LOGIN_ALIAS, "DATAFORSEO_PASSWORD", "SEARCHAPI_API_KEY",
                  "OPENROUTER_API_KEY", "PERPLEXITY_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
# Where each route's prices are published. No price is written here: they change.
PRICING_PAGES = {
    "dataforseo": "https://dataforseo.com/pricing",
    "searchapi": "https://www.searchapi.io/pricing",
    "openrouter": "https://openrouter.ai/pricing",
    "perplexity": "https://docs.perplexity.ai/docs/getting-started/pricing",
    "vendor": {"chatgpt": "https://developers.openai.com/api/docs/pricing",
               "claude": "https://platform.claude.com/docs/en/about-claude/pricing"},
}
CONNECTOR_HINT = "/digital-marketing-pro:add-integration"

DEFAULT_MAX_CALLS = 30
HTTP_TIMEOUT_S = 120.0  # a live answer with web search can take a minute or more
LIST_TIMEOUT_S = 30.0
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
USER_AGENT = "digital-marketing-pro-ai-visibility-checker"

DATAFORSEO_BASE = "https://api.dataforseo.com/v3"
DATAFORSEO_LLM = {"chatgpt": "chat_gpt", "claude": "claude", "gemini": "gemini", "perplexity": "perplexity"}
DATAFORSEO_PROMPT_MAX = 500   # user_prompt limit on LLM Responses
DATAFORSEO_KEYWORD_MAX = 700  # keyword limit on the SERP API
SEARCHAPI_URL = "https://www.searchapi.io/api/v1/search"
SEARCHAPI_ENGINE = {"chatgpt": "chatgpt", "google-ai-mode": "google_ai_mode", "bing-copilot": "bing_copilot"}
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
PERPLEXITY_AGENT_URL = "https://api.perplexity.ai/v1/agent"
PERPLEXITY_MODELS_URL = "https://api.perplexity.ai/v1/models"
# Calls one answer can take: SearchApi's AI Overview may need a second call with the page_token.
CALLS_PER_ANSWER = {("searchapi", "google-ai-overview"): 2}
VENDOR_TEXT_MAX = 120  # a vendor's own error text is printed scrubbed and cut to this many characters
# A template placeholder left in a query ("[your industry]"): never sent, never paid for.
PLACEHOLDER = re.compile(r"\[[^\[\]]*[A-Za-z][^\[\]]*\]")


class RouteError(Exception):
    """One request failed. The message is already scrubbed of every credential value."""


class UsageError(Exception):
    """A bad call (exit 2): nothing was sent. payload is the JSON to print."""

    def __init__(self, payload: dict):
        super().__init__(payload["error"])
        self.payload = payload


class SpendCapError(UsageError):
    """The plan is over --max-calls: nothing was sent."""


# --- model routing (vendor and OpenRouter legs) ------------------------------------------------

def no_redirect_http_client(sdk, **kwargs):
    """An HTTP client for a vendor SDK that never follows a redirect. The openai and anthropic SDKs
    follow redirects by default, and httpx strips only Authorization when a redirect leaves the
    origin: Anthropic's x-api-key header would go to the new host. API endpoints don't redirect, so
    a 3xx comes back as an error instead."""
    factory = getattr(sdk, "DefaultHttpxClient", None)
    if factory is None:  # an SDK older than the pinned one: treated like a missing SDK
        raise ImportError(f"{sdk.__name__} is too old to turn redirects off; install the version in "
                          f"_common.PINNED_DEPENDENCIES")
    return factory(follow_redirects=False, **kwargs)


def _hints() -> dict:
    with open(HINTS_PATH, encoding="utf-8-sig") as f:
        return json.load(f)


def _route(job, provider, credential_name, override, api_key, anthropic_version=None, fetch=None, now=None):
    """The model for one leg, chosen from the provider's live list by
    scripts/model_router.py. Raises model_router.RouterError when no request
    should be sent (a rejected key, an empty list, a retired model asked for).
    Offline, the shipped registry stands in for the list's lifecycle data."""
    hints = _hints()
    alias = hints["jobs"][job].get("default_alias")
    return model_router.route(
        job, hints, provider=provider, credential_name=credential_name, api_key=api_key,
        default_model=_resolve_model(alias) if alias else None, requested=override,
        fetch=fetch, cache_path=_common.workspace_root() / "model-router-cache.json", now=now,
        anthropic_version=anthropic_version, registry=_get_registry())


def route_anthropic(override, api_key, anthropic_version, fetch=None, now=None):
    return _route(ANTHROPIC_JOB, "anthropic", "ANTHROPIC_API_KEY", override, api_key,
                  anthropic_version=anthropic_version, fetch=fetch, now=now)


def route_openai(override, api_key, fetch=None, now=None):
    return _route(OPENAI_JOB, "openai", "OPENAI_API_KEY", override, api_key, fetch=fetch, now=now)


def route_openrouter(engine, api_key, fetch=None, now=None):
    """The OpenRouter model for one engine, from OpenRouter's live list (no shipped default: offline,
    the router refuses and the engine is skipped)."""
    return _route(OPENROUTER_JOB.format(engine=engine), "openrouter", "OPENROUTER_API_KEY", None, api_key,
                  fetch=fetch, now=now)


def _report(provider, routing):
    for warning in routing.get("warnings") or ():
        print(f"WARNING ({provider}): {warning}", file=sys.stderr)
    if routing.get("offline"):
        print(f"NOTE ({provider}): {routing['reason']}; using the shipped default {routing['model']}",
              file=sys.stderr)


def _version_key(text) -> tuple:
    try:
        return tuple(int(p) for p in re.split(r"[-.]", text)) if text else ()
    except ValueError:
        return ()


def pick_listed(models, rule) -> tuple:
    """(model dict or None, counts) from a list with no release dates (DataForSEO, Perplexity).
    models: [{"id", "web_search"?}]. The highest version in the rule's family that is not a
    preview, dated snapshot, moving alias or variant; web-search-capable models first."""
    pattern = re.compile(rule["family"])
    matched = []
    for m in models:
        mid = m.get("id")
        hit = pattern.fullmatch(mid) if isinstance(mid, str) else None
        if hit and not model_router._not_promotable(mid):
            matched.append((m, _version_key(hit.group("version"))))
    with_search = [mv for mv in matched if mv[0].get("web_search") is True]
    pool = with_search or matched
    pool.sort(key=lambda mv: (mv[1], mv[0]["id"]), reverse=True)
    counts = {"listed": len(models), "in_family": len(matched), "with_web_search": len(with_search)}
    return (pool[0][0] if pool else None), counts


def route_model_rule(key: str) -> dict:
    rule = (_hints().get("route_models") or {}).get(key)
    if not isinstance(rule, dict) or not rule.get("family"):
        raise RouteError(f"the hint book has no route_models entry for {key}")
    return rule


# --- HTTP: urllib, redirects refused, keys in headers only --------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx is an error: urllib would copy ordinary headers, and the key in them, to the new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _scrub(text: str, secrets) -> str:
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        text = model_router._scrub(text, secret)
    return text


def _vendor_text(value, secrets) -> str:
    """A vendor's own error text: scrubbed first (a cut could leave part of a key), then cut."""
    return _scrub(str(value), secrets)[:VENDOR_TEXT_MAX]


def _error_fields(exc: urllib.error.HTTPError) -> str:
    """Status words only (type, code, status). Vendor messages can echo part of a rejected key."""
    try:
        body = json.loads(exc.read(65536).decode("utf-8-sig"))
    except Exception:
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    err = err if isinstance(err, dict) else {}
    words = [str(err[k]) for k in ("type", "code", "status") if err.get(k) and str(err[k]) != str(exc.code)]
    return " ".join(words)[:120]


def http_json(method, url, headers=None, body=None, *, secrets=(), timeout=HTTP_TIMEOUT_S, opener=None):
    """One JSON request. Credentials ride in unredirected headers; a URL that would carry one is
    refused before sending; redirects are refused; every error is scrubbed of the secrets."""
    secrets = [s for s in secrets if s]
    host = urllib.parse.urlsplit(url).hostname or "?"
    if any(s in url for s in secrets):
        raise RouteError(f"refused to call {host}: a credential would have gone in the URL")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for name, value in (headers or {}).items():
        req.add_unredirected_header(name, value)
    open_ = opener or urllib.request.build_opener(_NoRedirect).open
    try:
        with open_(req, timeout=timeout) as resp:
            final = getattr(resp, "geturl", lambda: url)()
            if urllib.parse.urlsplit(final).hostname != host:
                raise RouteError(f"the answer came from {urllib.parse.urlsplit(final).hostname}, not {host}")
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise RouteError(f"{host} answered with a redirect (HTTP {exc.code}); redirects are not followed, "
                             f"so no key goes to another host") from None
        what = "the key was refused" if exc.code in (401, 403) else "the request failed"
        raise RouteError(_scrub(f"{what} by {host} (HTTP {exc.code} {_error_fields(exc)})".replace(" )", ")"),
                                secrets)) from None
    except RouteError:
        raise
    except (TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        kind = "timed out" if isinstance(reason, TimeoutError) or "timed out" in str(reason) else "network error"
        raise RouteError(_scrub(f"{host}: {kind} ({reason})", secrets)) from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RouteError(f"{host} sent more than {MAX_RESPONSE_BYTES // (1024 * 1024)} MB")
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        raise RouteError(f"{host} did not answer with JSON") from None


def _env_value(env, name) -> str:
    return str(env.get(name) or "").strip()


def credentials(route, engine, env) -> tuple:
    """(credential dict or None, the environment variable names this route/engine needs)."""
    if route == "vendor":
        name = VENDOR_ENV.get(engine)
        value = _env_value(env, name) if name else ""
        return ({"key": value, "env": name} if value else None), ([name] if name else [])
    if route == "dataforseo":
        login = _env_value(env, "DATAFORSEO_LOGIN") or _env_value(env, DATAFORSEO_LOGIN_ALIAS)
        password = _env_value(env, "DATAFORSEO_PASSWORD")
        if not (login and password):
            return None, list(ROUTE_ENV["dataforseo"])
        token = base64.b64encode(f"{login}:{password}".encode("utf-8")).decode("ascii")
        return {"login": login, "password": password, "token": token}, list(ROUTE_ENV["dataforseo"])
    name = ROUTE_ENV[route][0]
    value = _env_value(env, name)
    return ({"key": value, "env": name} if value else None), [name]


def _secrets(creds) -> list:
    return [v for k, v in (creds or {}).items() if k != "env" and v]


def _auth_headers(route, creds) -> dict:
    if route == "dataforseo":
        return {"Authorization": f"Basic {creds['token']}"}
    return {"Authorization": f"Bearer {creds['key']}"}


# --- reading answers ---------------------------------------------------------------------------

def _urls(items, field="url") -> list:
    out = []
    for item in items or ():
        url = item.get(field) if isinstance(item, dict) else item
        if isinstance(url, str) and url.strip():
            out.append(url.strip())
    return out


def _reference_urls(node) -> list:
    """Every url under a 'references' list anywhere in a DataForSEO ai_overview item."""
    out = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "references" and isinstance(value, list):
                out += _urls(value)
            elif isinstance(value, (dict, list)):
                out += _reference_urls(value)
    elif isinstance(node, list):
        for value in node:
            out += _reference_urls(value)
    return out


def _block_text(blocks) -> str:
    """SearchApi text_blocks: each block's answer, and its list items, in order."""
    parts = []
    for block in blocks or ():
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            for key in ("answer", "snippet", "title"):
                if isinstance(block.get(key), str):
                    parts.append(block[key])
                    break
            for key in ("items", "list"):
                if isinstance(block.get(key), list):
                    parts.append(_block_text(block[key]))
    return "\n".join(p for p in parts if p)


def _answer(text, citations=(), *, live_search, model=None, shown=True) -> dict:
    return {"text": text or "", "citations": list(citations), "live_search": bool(live_search), "model": model,
            "shown": bool(shown)}


def _dataforseo_result(data, secrets=()) -> dict:
    if not isinstance(data, dict):
        raise RouteError("DataForSEO's answer was not an object")
    if data.get("status_code") != 20000:
        raise RouteError(f"DataForSEO status {_vendor_text(data.get('status_code'), secrets)}: "
                         f"{_vendor_text(data.get('status_message'), secrets)}")
    tasks = data.get("tasks") or []
    task = tasks[0] if tasks and isinstance(tasks[0], dict) else {}
    if task.get("status_code") != 20000:
        raise RouteError(f"DataForSEO task status {_vendor_text(task.get('status_code'), secrets)}: "
                         f"{_vendor_text(task.get('status_message'), secrets)}")
    results = task.get("result") or []
    if not results or not isinstance(results[0], dict):
        raise RouteError("DataForSEO returned no result")
    return results[0]


def dataforseo_models(http, creds, engine) -> list:
    url = f"{DATAFORSEO_BASE}/ai_optimization/{DATAFORSEO_LLM[engine]}/llm_responses/models"
    data = http("GET", url, _auth_headers("dataforseo", creds), secrets=_secrets(creds), timeout=LIST_TIMEOUT_S)
    if not isinstance(data, dict) or data.get("status_code") != 20000:
        raise RouteError(f"DataForSEO's model list failed (status {data.get('status_code') if isinstance(data, dict) else '?'})")
    tasks = data.get("tasks") or [{}]
    return [{"id": m.get("model_name"), "web_search": m.get("web_search_supported")}
            for m in (tasks[0].get("result") or []) if isinstance(m, dict)]


def ask_dataforseo(http, creds, engine, model, query, *, web_search=True, location="United States",
                   language="en") -> dict:
    headers, secrets = _auth_headers("dataforseo", creds), _secrets(creds)
    if engine in DATAFORSEO_LLM:
        if len(query) > DATAFORSEO_PROMPT_MAX:
            raise RouteError(f"DataForSEO takes prompts of up to {DATAFORSEO_PROMPT_MAX} characters")
        task = {"user_prompt": query, "model_name": model}
        if web_search and engine != "perplexity":  # Perplexity's Sonar models search by default
            task["web_search"] = True
        url = f"{DATAFORSEO_BASE}/ai_optimization/{DATAFORSEO_LLM[engine]}/llm_responses/live"
        result = _dataforseo_result(http("POST", url, headers, [task], secrets=secrets), secrets)
        texts, cited = [], []
        for item in result.get("items") or ():
            if isinstance(item, dict) and item.get("type") == "message":
                for section in item.get("sections") or ():
                    if isinstance(section, dict) and isinstance(section.get("text"), str):
                        texts.append(section["text"])
                        cited += _urls(section.get("annotations"))
        if not "".join(texts).strip():
            raise RouteError("the answer had no text")
        cited = cited or _urls(result.get("search_results"))
        searched = result.get("web_search")
        return _answer("\n".join(texts), cited, model=result.get("model_name") or model,
                       live_search=searched if isinstance(searched, bool) else engine == "perplexity")
    if len(query) > DATAFORSEO_KEYWORD_MAX:
        raise RouteError(f"DataForSEO takes keywords of up to {DATAFORSEO_KEYWORD_MAX} characters")
    task = {"keyword": query, "location_name": location, "language_code": language}
    if engine == "google-ai-overview":
        url = f"{DATAFORSEO_BASE}/serp/google/organic/live/advanced"
        task["load_async_ai_overview"] = True
    else:
        url = f"{DATAFORSEO_BASE}/serp/google/ai_mode/live/advanced"
    result = _dataforseo_result(http("POST", url, headers, [task], secrets=secrets), secrets)
    overviews = [i for i in result.get("items") or () if isinstance(i, dict) and i.get("type") == "ai_overview"]
    if not overviews:
        return _answer("", live_search=True, shown=False)
    texts = []
    for item in overviews:
        if isinstance(item.get("markdown"), str) and item["markdown"].strip():
            texts.append(item["markdown"])
        else:
            texts += [s.get("markdown") or s.get("text") or "" for s in item.get("items") or () if isinstance(s, dict)]
    return _answer("\n".join(t for t in texts if t), _reference_urls(overviews), live_search=True,
                   shown=bool("".join(texts).strip()))


def _searchapi_get(http, creds, params) -> dict:
    data = http("GET", SEARCHAPI_URL + "?" + urllib.parse.urlencode(params), _auth_headers("searchapi", creds),
                secrets=_secrets(creds))
    if not isinstance(data, dict):
        raise RouteError("SearchApi's answer was not an object")
    if data.get("error"):
        raise RouteError(f"SearchApi: {_vendor_text(data['error'], _secrets(creds))}")
    return data


def _searchapi_text(node) -> str:
    md = node.get("markdown") if isinstance(node, dict) else None
    return md if isinstance(md, str) and md.strip() else _block_text((node or {}).get("text_blocks"))


def ask_searchapi(http, creds, engine, query) -> dict:
    if engine == "google-ai-overview":
        data = _searchapi_get(http, creds, {"engine": "google", "q": query})
        overview = data.get("ai_overview")
        if not isinstance(overview, dict):
            return _answer("", live_search=True, shown=False)
        if not _searchapi_text(overview).strip() and overview.get("page_token"):
            # The token expires in under a minute, so it is used at once.
            more = _searchapi_get(http, creds, {"engine": "google_ai_overview", "page_token": overview["page_token"]})
            overview = more.get("ai_overview") if isinstance(more.get("ai_overview"), dict) else more
        text = _searchapi_text(overview)
        return _answer(text, _urls(overview.get("reference_links"), "link"), live_search=True, shown=bool(text.strip()))
    params = {"engine": SEARCHAPI_ENGINE[engine], "q": query}
    if engine == "chatgpt":
        params["web_search"] = "true"
    data = _searchapi_get(http, creds, params)
    text = _searchapi_text(data)
    if engine == "chatgpt":
        meta = data.get("response_metadata") or {}
        if not text.strip():
            raise RouteError("the answer had no text")
        return _answer(text, _urls(data.get("reference_links"), "link"), model=meta.get("model"),
                       live_search=bool(meta.get("is_web_search_performed")))
    return _answer(text, _urls(data.get("reference_links"), "link"), live_search=True, shown=bool(text.strip()))


ANSWER_TOKENS = 4096


def ask_openrouter(http, creds, model, query) -> dict:
    plugin = {"id": "web"}
    if model.startswith("google/"):
        plugin["engine"] = "native"  # Google Search grounding; OpenRouter uses Exa for Gemini otherwise
    body = {"model": model, "messages": [{"role": "user", "content": query}], "plugins": [plugin],
            "max_tokens": ANSWER_TOKENS}
    data = http("POST", OPENROUTER_CHAT_URL, _auth_headers("openrouter", creds), body, secrets=_secrets(creds))
    if not isinstance(data, dict) or data.get("error"):
        err = data.get("error") if isinstance(data, dict) else None
        code = err.get("code") if isinstance(err, dict) else None
        raise RouteError(f"OpenRouter returned an error{f' (code {code})' if code else ''}")
    choices = data.get("choices") or [{}]
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    if not isinstance(content, str) or not content.strip():
        raise RouteError(f"the reply had no answer text (finish_reason {choices[0].get('finish_reason')})")
    cited = [a.get("url_citation", {}).get("url") for a in message.get("annotations") or ()
             if isinstance(a, dict) and a.get("type") == "url_citation"]
    return _answer(content, [u for u in cited if isinstance(u, str)], live_search=True,
                   model=data.get("model") or model)


def perplexity_models(http) -> list:
    """Perplexity's Agent API model list (no authentication: the key is not sent)."""
    data = http("GET", PERPLEXITY_MODELS_URL, {"X-Pplx-Integration": "digital-marketing-pro"}, timeout=LIST_TIMEOUT_S)
    return [{"id": m.get("id")} for m in (data.get("data") if isinstance(data, dict) else None) or ()
            if isinstance(m, dict)]


def ask_perplexity(http, creds, model, query) -> dict:
    body = {"model": model, "input": query, "tools": [{"type": "web_search"}]}
    headers = {**_auth_headers("perplexity", creds), "X-Pplx-Integration": "digital-marketing-pro"}
    data = http("POST", PERPLEXITY_AGENT_URL, headers, body, secrets=_secrets(creds))
    if not isinstance(data, dict):
        raise RouteError("Perplexity's answer was not an object")
    if data.get("status") != "completed":
        raise RouteError(f"Perplexity's run ended with status {_vendor_text(data.get('status'), _secrets(creds))}")
    texts, cited, found, searched = [], [], [], False
    for item in data.get("output") or ():
        if not isinstance(item, dict):
            continue
        if item.get("type") == "message":
            for part in item.get("content") or ():
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    texts.append(part["text"])
                    cited += _urls(part.get("annotations"))
        elif item.get("type") == "search_results":
            searched = True
            found += _urls(item.get("results"))
    if not "".join(texts).strip():
        raise RouteError("the answer had no text")
    return _answer("\n".join(texts), cited or found, live_search=searched, model=data.get("model") or model)


# --- the vendor SDK legs (ChatGPT and Claude through their own APIs) ----------------------------

# Room for thinking before a ~500-word answer. On today's models thinking is on by default and
# counts toward the cap; before 3.44.0 a 500-token cap cut answers off or left only thinking.
# Claude's web search tool, newest first: the dynamic-filtering version, then the basic one for
# models that don't take it. Searches per answer are capped (each search is billed).
WEB_SEARCH_TOOLS = ("web_search_20260209", "web_search_20250305")
MAX_SEARCHES = 3
MAX_CONTINUATIONS = 3  # a long search turn can pause; resume it at most this many times


def _answer_text(blocks, stop_reason):
    """The answer in a Claude reply: its text blocks, joined. A reply can start with thinking,
    a search call and its results, none of which is the answer."""
    if stop_reason == "refusal":
        raise ValueError("Claude declined to answer (stop_reason refusal)")
    answer = "".join(getattr(b, "text", "") or "" for b in blocks if getattr(b, "type", None) == "text")
    if not answer.strip():
        raise ValueError(f"the reply had no answer text (stop_reason {stop_reason})")
    return answer


def _claude_citations(blocks) -> list:
    out = []
    for b in blocks:
        if getattr(b, "type", None) == "text":
            for c in getattr(b, "citations", None) or ():
                url = getattr(c, "url", None) if not isinstance(c, dict) else c.get("url")
                if isinstance(url, str):
                    out.append(url)
    return out


def ask_anthropic(client, model, query, web_search=False, with_citations=False):
    """One buyer question to Claude. With web_search, Claude may search the web first, the way a
    person using Claude with search on would see it; without, the answer comes from the model.
    with_citations returns (answer, cited URLs)."""
    messages = [{"role": "user", "content": query}]
    for tool_type in (WEB_SEARCH_TOOLS if web_search else (None,)):
        request = {"model": model, "max_tokens": ANSWER_TOKENS, "messages": messages}
        if tool_type:
            request["tools"] = [{"type": tool_type, "name": "web_search", "max_uses": MAX_SEARCHES}]
        try:
            response = client.messages.create(**request)
        except Exception as exc:
            # A 400 on the newer search tool: this model takes only the basic one.
            if tool_type and tool_type != WEB_SEARCH_TOOLS[-1] and getattr(exc, "status_code", None) == 400:
                continue
            raise
        blocks = list(response.content)
        for _ in range(MAX_CONTINUATIONS):
            if response.stop_reason != "pause_turn":
                break
            # The server resumes a paused search turn from the trailing assistant content.
            request["messages"] = messages + [{"role": "assistant", "content": blocks}]
            response = client.messages.create(**request)
            blocks += list(response.content)
        if response.stop_reason == "pause_turn":
            raise ValueError(f"the search turn was still paused after {MAX_CONTINUATIONS} resumes (stop_reason pause_turn)")
        text = _answer_text(blocks, response.stop_reason)
        return (text, _claude_citations(blocks)) if with_citations else text


def ask_openai(client, model, query):
    """One buyer question to ChatGPT. Reasoning models refuse max_tokens and spend part of
    max_completion_tokens on reasoning, so the cap leaves room for it."""
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": query}],
        max_completion_tokens=ANSWER_TOKENS,
    )
    choice = response.choices[0]
    answer = choice.message.content
    if not answer or not answer.strip():
        raise ValueError(f"the reply had no answer text (finish_reason {choice.finish_reason})")
    return answer


def _vendor_leg(engine, key, openai_model_override=None, anthropic_model_override=None):
    """(client, routing) for ChatGPT or Claude through the vendor SDK. ImportError when the SDK is
    missing; model_router.RouterError when no request should be sent."""
    if engine == "chatgpt":
        import openai
        client = openai.OpenAI(api_key=key, http_client=no_redirect_http_client(openai))
        routing = route_openai(openai_model_override, key)
        _report("openai", routing)
        return client, routing
    import anthropic
    client = anthropic.Anthropic(api_key=key, http_client=no_redirect_http_client(anthropic))
    # The list call carries the same anthropic-version as the generation call.
    version = (getattr(client, "default_headers", None) or {}).get("anthropic-version")
    routing = route_anthropic(anthropic_model_override, key, version)
    _report("anthropic", routing)
    return client, routing


def ask_vendor(engine, client, model, query, web_search) -> dict:
    if engine == "chatgpt":
        return _answer(ask_openai(client, model, query), live_search=False, model=model)
    text, cited = ask_anthropic(client, model, query, web_search=web_search, with_citations=True)
    return _answer(text, cited, live_search=web_search, model=model)


# --- scoring: one function for live runs and connector answers ---------------------------------

MATCH_CASE = ("auto", "loose")


def _name_at(text: str, name: str, match_case: str = "auto") -> int:
    """Where a name first appears as a whole word, or -1. A name given with a capital first letter
    ("Buffer") counts only where the matched word starts with a capital too ("Buffer", "BUFFER",
    never "a buffer of time"); a name given in lowercase ("monday.com") matches in any case.
    match_case "loose" matches every name in any case."""
    name = (name or "").strip()
    if not name:
        return -1
    capital = match_case != "loose" and name[0].isupper()
    for m in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.IGNORECASE):
        if not capital or m.group(0)[0].isupper():
            return m.start()
    return -1


def normalize_domain(value):
    """example.com from 'https://www.Example.com/path'; None if it is not a host name."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().lower()
    host = urllib.parse.urlsplit(text if "//" in text else "//" + text).hostname or ""
    host = host[4:] if host.startswith("www.") else host
    return host if re.fullmatch(r"(?:[\w-]+\.)+[\w-]{2,}", host) else None


def _cited_host(url: str):
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    # Google cites some sources through google.com/url?url=... or /goto?url=...
    if host.endswith("google.com") and parts.path in ("/url", "/goto"):
        target = (urllib.parse.parse_qs(parts.query).get("url") or [""])[0]
        host = (urllib.parse.urlsplit(target).hostname or host).lower()
    return host[4:] if host.startswith("www.") else host


def score_answer(brand, text, citations=(), competitors=(), brand_domain=None, match_case="auto") -> dict:
    """The same verdict for every answer, whichever route or connector it came from:
      brand_mentioned        the brand's name appears as a whole word (capital rule: _name_at);
      first_mentioned        named before every listed competitor that appears (None if not named);
      competitors_mentioned  the listed competitors that appear;
      brand_cited            a cited URL is on the brand's domain or a subdomain (None without
                             --brand-domain)."""
    text = text or ""
    at = _name_at(text, brand, match_case)
    found = [(c, _name_at(text, c, match_case)) for c in competitors or ()]
    found = [(c, i) for c, i in found if i >= 0]
    domain = normalize_domain(brand_domain) if brand_domain else None
    cited = list(dict.fromkeys(u for u in citations or () if isinstance(u, str) and u.strip()))
    on_brand = None
    if domain:
        on_brand = any(h == domain or h.endswith("." + domain) for h in map(_cited_host, cited))
    return {"brand_mentioned": at >= 0,
            "first_mentioned": (all(at < i for _, i in found) if at >= 0 else None),
            "competitors_mentioned": [c for c, _ in found],
            "citations": cited,
            "brand_cited": on_brand}


def _excerpt(text: str) -> str:
    return text[:300] + ("..." if len(text) > 300 else "")


def _rate(part: int, whole: int):
    return f"{round(part / whole * 100, 1)}%" if whole else None


def summarize(brand, rows, *, mode, brand_domain=None, match_case="auto") -> dict:
    """Mention, first-mention and citation rates over answered runs (failed requests and searches
    that showed no AI answer are counted, never rated), overall and per engine."""
    answered = [r for r in rows if not r.get("error") and r.get("ai_answer_shown", True)]
    errors = [r for r in rows if r.get("error")]
    not_shown = [r for r in rows if not r.get("error") and not r.get("ai_answer_shown", True)]
    mentioned = [r for r in answered if r.get("brand_mentioned")]
    by_engine = {}
    for engine in dict.fromkeys(r.get("engine") for r in rows):
        mine = [r for r in rows if r.get("engine") == engine]
        ok = [r for r in mine if not r.get("error") and r.get("ai_answer_shown", True)]
        hits = [r for r in ok if r.get("brand_mentioned")]
        entry = {"route": next((r.get("route") for r in mine if r.get("route")), None),
                 "model": next((r.get("model") for r in ok if r.get("model")), None),
                 "answers_from": sorted({r["answers_from"] for r in ok if r.get("answers_from")}),
                 "answered": len(ok), "errors": sum(1 for r in mine if r.get("error")),
                 "no_ai_answer": sum(1 for r in mine if not r.get("error") and not r.get("ai_answer_shown", True)),
                 "mentions": len(hits), "mention_rate": _rate(len(hits), len(ok)),
                 "first_mentioned": sum(1 for r in hits if r.get("first_mentioned"))}
        if brand_domain:
            cited = sum(1 for r in ok if r.get("brand_cited"))
            entry.update(cited=cited, citation_rate=_rate(cited, len(ok)))
        by_engine[engine] = entry
    summary = {
        "brand": brand,
        "mode": mode,
        "total_queries_run": len(rows),
        "answered": len(answered),
        "errors": len(errors),
        "no_ai_answer": len(not_shown),
        "mention_rate": _rate(len(mentioned), len(answered)),
        "mention_rate_formula": "runs whose answer names the brand / runs answered (failed requests excluded)",
        "first_mention_rate": _rate(sum(1 for r in mentioned if r.get("first_mentioned")), len(mentioned)),
        "first_mention_rate_formula": ("runs where the brand is named before every listed competitor / runs "
                                       "that name the brand (compared with --competitors only)"),
        "metric_definitions": "skills/context-engine/ai-visibility-metrics.md",
        "name_matching": ("loose: every name in any case" if match_case == "loose" else
                          "a name given with a capital first letter counts only where the word starts with a "
                          "capital; a name given in lowercase matches in any case (--match-case loose turns "
                          "this off)"),
        "mentions": len(mentioned),
        "by_engine": by_engine,
        "results": rows,
    }
    if brand_domain:
        cited = sum(1 for r in answered if r.get("brand_cited"))
        summary.update(brand_domain=normalize_domain(brand_domain), citations_of_brand_domain=cited,
                       citation_rate=_rate(cited, len(answered)),
                       citation_rate_formula=("runs whose cited sources include the brand's domain / "
                                              "runs answered"))
    if not_shown:
        summary["no_ai_answer_note"] = ("Searches where Google or Bing showed no AI answer are counted under "
                                        "no_ai_answer and left out of every rate.")
    if rows and not answered and errors:
        summary["error"] = (f"every request failed ({len(errors)} of {len(rows)}), so no mention rate can be "
                            f"reported. First error: {errors[0]['error']}")
    return summary


EMPTY_ANSWER = "the engine returned an empty answer"


def _row(query, engine, route, answer, brand, competitors, brand_domain, label=None, match_case="auto") -> dict:
    """One scored row. An empty answer is "no AI answer shown" only from a search feature
    (SEARCH_FEATURE_ENGINES); from a chat engine it is an error row, never a miss."""
    model = answer.get("model")
    platform = label or (f"{ENGINE_LABELS.get(engine, engine)} via {ROUTE_LABELS.get(route, route)}"
                         + (f" ({model})" if model else ""))
    if not (answer["text"] or "").strip() and engine not in SEARCH_FEATURE_ENGINES:
        return {"query": query, "engine": engine, "route": route, "model": model, "platform": platform,
                "error": EMPTY_ANSWER}
    verdict = score_answer(brand, answer["text"], answer["citations"], competitors, brand_domain, match_case)
    return {"query": query, "engine": engine, "route": route, "model": model,
            "platform": platform,
            "answers_from": "live search" if answer["live_search"] else "model memory",
            "web_search": answer["live_search"], "ai_answer_shown": answer["shown"],
            **verdict, "response_excerpt": _excerpt(answer["text"])}


# --- plan, spend cap and the live run ----------------------------------------------------------

def plan_routes(route, engines, env, web_search=False) -> tuple:
    """({engine: route}, skipped notes, the engines asked for). No network."""
    asked = list(engines) if engines else None
    candidates = ROUTES if route == "auto" else (route,)
    chosen, skipped = {}, []
    for engine in asked or ENGINES:
        usable = [r for r in candidates if engine in ROUTE_ENGINES[r] and credentials(r, engine, env)[0]]
        if web_search and engine == "chatgpt":
            usable = [r for r in usable if r != "vendor"]  # OpenAI's own API is asked without search here
        if usable:
            chosen[engine] = usable[0]
            continue
        reach = [r for r in candidates if engine in ROUTE_ENGINES[r]]
        if not reach:
            skipped.append({"engine": engine, "note": f"{ENGINE_LABELS[engine]} is not reachable through "
                                                      f"{ROUTE_LABELS[route]}."})
            continue
        need = "; ".join(f"{ROUTE_LABELS[r]}: {' + '.join(credentials(r, engine, env)[1])}" for r in reach)
        why = (" (with --web-search, ChatGPT is not asked through OpenAI's own API, which answers from memory "
               "here)" if web_search and engine == "chatgpt" and "vendor" in reach else "")
        skipped.append({"engine": engine, "note": f"{ENGINE_LABELS[engine]}: no route set up{why}. Set {need}."})
    return chosen, skipped, asked


def nothing_configured(route) -> dict:
    options = [
        f"Connect an AI-visibility platform as a connector ({CONNECTOR_HINT}), save its answers in the "
        "--answers shape and run --mode score --answers FILE.",
        "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD (ChatGPT, Claude, Gemini, Perplexity, Google AI Mode, "
        "Google AI Overviews).",
        "Set SEARCHAPI_API_KEY (Google AI Mode, Google AI Overviews, Bing Copilot, ChatGPT).",
        "Set OPENROUTER_API_KEY (ChatGPT, Claude, Gemini, Perplexity, Grok with one key).",
        "Set PERPLEXITY_API_KEY (Perplexity).",
        "Set OPENAI_API_KEY or ANTHROPIC_API_KEY (ChatGPT or Claude through their own APIs).",
        "Or run --mode manual for a checklist to run by hand.",
    ]
    where = "" if route == "auto" else f" for --route {route}"
    return {"error": f"No AI-visibility route is set up{where}. Any one of these works: " + " ".join(options),
            "options": options, "fallback": "Use --mode manual to generate a manual testing checklist instead."}


# The vendor Claude leg with --web-search: a first try with the newer search tool (refused by some
# models), then the basic tool and up to MAX_CONTINUATIONS resumes of a paused turn.
CLAUDE_SEARCH_REQUESTS_MAX = 2 + MAX_CONTINUATIONS
CLAUDE_SEARCH_NOTE = (f"With --web-search, each Claude answer through Anthropic's own API counts as one answer call "
                      f"but can take up to {CLAUDE_SEARCH_REQUESTS_MAX} requests, each with up to {MAX_SEARCHES} "
                      "billed web searches, and the SDK retries a failed request (2 times by default).")


def find_placeholders(queries) -> list:
    """The queries that still hold a template placeholder in square brackets ("[your industry]")."""
    return [q for q in (_query_text(x) for x in queries or ()) if isinstance(q, str) and PLACEHOLDER.search(q)]


def _check_cap(plan, n_queries, max_calls, web_search=False):
    by_route = {}
    for engine, route in plan.items():
        by_route[route] = by_route.get(route, 0) + n_queries * CALLS_PER_ANSWER.get((route, engine), 1)
    total = sum(by_route.values())
    if max_calls is not None and total > max_calls:
        searching_claude = web_search and plan.get("claude") == "vendor"
        raise SpendCapError({
            "error": (f"This run would make up to {total} answer calls ("
                      + ", ".join(f"{ROUTE_LABELS[r]} {n}" for r, n in by_route.items())
                      + f"), more than --max-calls {max_calls}. Nothing was sent. Raise --max-calls, or use "
                        "fewer queries or engines."
                      + (f" {CLAUDE_SEARCH_NOTE}" if searching_claude else "")),
            "planned_calls_by_route": by_route, "max_calls": max_calls, "stage": "spend cap",
            "counted": "one answer call per query and engine (two for SearchApi's Google AI Overviews)",
            "pricing_pages": {r: PRICING_PAGES[r] for r in by_route}})
    return by_route


class _Counter:
    """Counts the answer calls each route sends (model-list calls are free and not counted)."""

    def __init__(self, http):
        self.http, self.made = http, {}

    def for_route(self, route):
        def call(*args, **kwargs):
            self.made[route] = self.made.get(route, 0) + 1
            return self.http(*args, **kwargs)
        return call


def _query_text(q):
    return q["query"] if isinstance(q, dict) else q


def run_routes(brand, queries, competitors=None, *, route="auto", engines=None, web_search=False,
               brand_domain=None, max_calls=DEFAULT_MAX_CALLS, openai_model_override=None,
               anthropic_model_override=None, env=None, http=None, location="United States", language="en",
               match_case="auto"):
    """Ask every reachable engine every query, each through its route, and score the answers.
    Raises UsageError (a query still holds a template placeholder), SpendCapError (over
    --max-calls) or model_router.RouterError (a model asked for by name is retired): in each
    case nothing was sent. When model routing fails for one engine (a refused key, an empty list),
    that engine's queries become error rows and the other engines still run."""
    env = os.environ if env is None else env
    http = http or http_json
    competitors = competitors or []
    texts = [_query_text(q) for q in queries]
    left = find_placeholders(texts)
    if left:
        raise UsageError({
            "error": ("These queries still hold a template placeholder in square brackets, so nothing was sent: "
                      + "; ".join(left) + ". Pass --queries with real buyer questions (comma-separated), or "
                      "fill the template with --industry, --product-type, --use-case and --pain-point."),
            "queries_with_placeholders": left, "stage": "queries"})
    plan, skipped, asked = plan_routes(route, engines, env, web_search)
    if not plan:
        candidates = ROUTES if route == "auto" else (route,)
        if any(credentials(r, e, env)[0] for r in candidates for e in ROUTE_ENGINES[r]):
            return {"error": "None of the engines asked for can be reached with the keys that are set: "
                             + " ".join(s["note"] for s in skipped),
                    "not_measured": skipped,
                    "fallback": "Use --mode manual to generate a manual testing checklist instead."}
        out = nothing_configured(route)
        if asked:
            out["not_measured"] = skipped
        return out
    _check_cap(plan, len(texts), max_calls, web_search)

    # Models first: a refusal here means nothing has been spent on that engine.
    legs, routing, missing_sdks = {}, {}, []
    offline = str(os.environ.get(model_router.OFFLINE_ENV, "")).strip().lower() in ("1", "true", "yes")
    for engine, r in list(plan.items()):
        creds, _ = credentials(r, engine, env)
        named = (openai_model_override if engine == "chatgpt" else anthropic_model_override) if r == "vendor" else None
        listed_at = model_router._iso(datetime.now(timezone.utc))
        try:
            if r == "vendor":
                client, chosen = _vendor_leg(engine, creds["key"], openai_model_override, anthropic_model_override)
                legs[engine] = {"client": client, "model": chosen["model"]}
                routing["openai" if engine == "chatgpt" else "anthropic"] = chosen  # keys as before routes
            elif r == "openrouter":
                chosen = route_openrouter(engine, creds["key"])
                _report("openrouter", chosen)
                legs[engine] = {"model": chosen["model"]}
                routing[f"openrouter:{engine}"] = chosen
            elif r == "dataforseo" and engine in DATAFORSEO_LLM:
                rule = route_model_rule(f"dataforseo.{engine}")
                found, counts = pick_listed(dataforseo_models(http, creds, engine), rule)
                if not found:
                    raise RouteError(f"DataForSEO lists no model in the family {rule['family']}; re-read "
                                     f"{rule['source']} and update the hint book")
                legs[engine] = {"model": found["id"], "web": found.get("web_search") is True}
                # Read from the live list on every run, never cached: basis is always live.
                routing[f"dataforseo:{engine}"] = {"model": found["id"], "model_requested": None, "basis": "live",
                                                   "discovered_at": listed_at, "counts": counts,
                                                   "source": rule["source"]}
            elif r == "perplexity":
                rule = route_model_rule("perplexity.perplexity")
                found, counts = pick_listed(perplexity_models(http), rule)
                if not found:
                    raise RouteError(f"Perplexity lists no model in the family {rule['family']}; re-read "
                                     f"{rule['source']} and update the hint book")
                legs[engine] = {"model": found["id"]}
                routing[f"perplexity:{engine}"] = {"model": found["id"], "model_requested": None, "basis": "live",
                                                   "discovered_at": listed_at, "counts": counts,
                                                   "source": rule["source"]}
            else:
                legs[engine] = {"model": None}
        except ImportError:
            missing_sdks.append("openai" if engine == "chatgpt" else "anthropic")
            del plan[engine]
        except model_router.RouterError as exc:
            if named and str(exc.reason).startswith(named):
                raise  # a model asked for by name was refused: a bad argument (exit 2), nothing sent
            if r == "openrouter" and offline:
                # No registry fallback for OpenRouter jobs: offline, the engine is skipped (documented).
                skipped.append({"engine": engine,
                                "note": f"{ENGINE_LABELS[engine]} via {ROUTE_LABELS[r]}: {exc.reason}"})
                del plan[engine]
                continue
            legs[engine] = {"model": None, "failed": _scrub(f"model routing failed, so nothing was sent to "
                                                            f"{ENGINE_LABELS[engine]}: {exc.reason}", _secrets(creds))}
        except RouteError as exc:
            legs[engine] = {"model": None, "failed": _scrub(f"model routing failed, so nothing was sent to "
                                                            f"{ENGINE_LABELS[engine]}: {exc}", _secrets(creds))}

    sdk_note = None
    if missing_sdks:
        sdk_note = (f"{' and '.join(missing_sdks)} not installed, so that key was not used. "
                    f"Install the tested version with: {_common.install_command(missing_sdks)}")
    if not plan:
        out = {"error": sdk_note or "No engine could be asked: " + " ".join(s["note"] for s in skipped),
               "fallback": "Use --mode manual to generate a manual testing checklist instead."}
        if skipped:
            out["not_measured"] = skipped
        return out

    counter, rows = _Counter(http), []
    for q in texts:
        for engine, r in plan.items():
            leg, creds = legs[engine], credentials(r, engine, env)[0]
            call = counter.for_route(r)
            label = None
            if leg.get("failed"):  # model routing failed for this engine: nothing is sent for it
                rows.append({"query": q, "engine": engine, "route": r, "model": None,
                             "platform": f"{ENGINE_LABELS[engine]} via {ROUTE_LABELS[r]}", "error": leg["failed"]})
                continue
            try:
                if r == "vendor":
                    counter.made[r] = counter.made.get(r, 0) + 1
                    answer = ask_vendor(engine, leg["client"], leg["model"], q, web_search)
                    label = f"{'OpenAI' if engine == 'chatgpt' else 'Anthropic'} {leg['model']}"
                elif r == "dataforseo":
                    answer = ask_dataforseo(call, creds, engine, leg["model"], q, web_search=leg.get("web", True),
                                            location=location, language=language)
                elif r == "searchapi":
                    answer = ask_searchapi(call, creds, engine, q)
                elif r == "openrouter":
                    answer = ask_openrouter(call, creds, leg["model"], q)
                else:
                    answer = ask_perplexity(call, creds, leg["model"], q)
                rows.append(_row(q, engine, r, answer, brand, competitors, brand_domain, label, match_case))
            except Exception as exc:  # one failed request is one error row, never a crash
                text = _scrub(str(exc), _secrets(creds))
                rows.append({"query": q, "engine": engine, "route": r, "model": leg.get("model"),
                             "platform": label or f"{ENGINE_LABELS[engine]} via {ROUTE_LABELS[r]}", "error": text})

    out = summarize(brand, rows, mode="api", brand_domain=brand_domain, match_case=match_case)
    failed = sum(1 for row in rows if row.get("error"))
    if failed and "error" not in out:
        out["failed_rows_note"] = (f"{failed} of {len(rows)} rows failed (see each row's error); every rate counts "
                                   "only the answered rows. The script exits 1 so a caller sees the failure.")
    kinds = {r["answers_from"] for r in rows if not r.get("error") and r.get("ai_answer_shown", True)}
    out["route_requested"] = route
    out["answers_from"] = (kinds.pop() if len(kinds) == 1 else
                           "mixed: see answers_from in by_engine and in each row" if kinds else None)
    out["calls_made_by_route"] = counter.made
    out["pricing_pages"] = {r: PRICING_PAGES[r] if r != "vendor" else
                            {e: PRICING_PAGES["vendor"][e] for e in plan if plan[e] == "vendor"}
                            for r in dict.fromkeys(plan.values())}
    out["pricing_note"] = "No prices are built in. Check each route's pricing page for what these calls cost."
    if skipped:
        out["not_measured"] = skipped
    if sdk_note:
        out["warning"] = sdk_note
    if (out["answers_from"] or "").startswith("mixed"):
        out["note"] = ("Some engines answered from a live web search and some from model memory; compare rates "
                       "per engine (by_engine), not across them.")
    if routing:
        out["model_routing"] = routing
    return out


def run_api_mode(brand, queries, competitors=None, openai_model_override=None, anthropic_model_override=None,
                 web_search=False, match_case="auto"):
    """The vendor route alone (ChatGPT and Claude through their own APIs), as before routes were added. With
    web_search, only the Claude leg runs, with Claude's web search on; the ChatGPT leg has no search
    here and would mix two kinds of answer."""
    out = run_routes(brand, queries, competitors, route="vendor",
                     engines=["claude"] if web_search else ["chatgpt", "claude"], web_search=web_search,
                     max_calls=None, openai_model_override=openai_model_override,
                     anthropic_model_override=anthropic_model_override, match_case=match_case)
    if "results" not in out:
        return out
    out["answers_from"] = "Claude with web search" if web_search else "model memory, no web search"
    if web_search:
        out["note"] = ("Web search mode asks Claude with its web search on. ChatGPT with search is "
                       "not measured here, so its leg was skipped; check it by hand (--mode manual).")
    else:
        out["note"] = ("Answers come from what each model remembers, not from a live web search. "
                       "People using Claude or ChatGPT with search on can see different answers; "
                       "--web-search measures Claude with search.")
    return out


# --- score mode: answers a connector gathered ---------------------------------------------------

EXPECTED_ITEM = ("each item needs " + ", ".join(ANSWER_FIELDS) + ": engine and query as text, answer_text as text "
                 "(empty when the engine showed no answer), citations as a list of URLs, source as the "
                 "connector's name")


def load_answers(path):
    """The --answers file: a JSON list of {engine, query, answer_text, citations[], source}. Raises
    ValueError naming the first problem. answer_text is required on every item (a misnamed field
    must never read as "no AI answer"); only an item that reports a failed request with a
    non-empty error string may leave it out."""
    if path in ("-", "") or path is None:
        raise ValueError("--answers needs a file path (standard input is not read)")
    try:
        data = _common.read_json(path)
    except OSError as exc:
        raise ValueError(f"--answers: cannot read {path}: {exc}") from None
    if isinstance(data, dict) and isinstance(data.get("answers"), list):
        data = data["answers"]
    if not isinstance(data, list) or not data:
        raise ValueError("--answers must hold a non-empty JSON list of answers")
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"--answers item {i} must be an object")
        for field in ("engine", "query"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"--answers item {i}: {field} must be non-empty text")
        failed = isinstance(item.get("error"), str) and item["error"].strip()
        if not failed and not isinstance(item.get("answer_text"), str):
            what = "is missing" if "answer_text" not in item else "must be text"
            raise ValueError(f"--answers item {i}: answer_text {what}; {EXPECTED_ITEM}. "
                             f"Fields found: {', '.join(sorted(map(str, item))) or 'none'}")
        cites = item.get("citations", [])
        if not isinstance(cites, list) or not all(isinstance(c, (str, dict)) for c in cites):
            raise ValueError(f"--answers item {i}: citations must be a list of URLs")
        if not isinstance(item.get("source", ""), str):
            raise ValueError(f"--answers item {i}: source must be text (the connector's name)")
    return data


def score_answers(brand, answers, competitors=None, brand_domain=None, match_case="auto") -> dict:
    """Score answers gathered from a connector with the same code live runs use. An empty
    answer_text is a search that showed no AI answer for a search feature (SEARCH_FEATURE_ENGINES)
    and an error row for a chat engine; an item with an error is a failed request."""
    rows = []
    for i, item in enumerate(answers):
        engine, query, source = item["engine"].strip().lower(), item["query"].strip(), (item.get("source") or "").strip()
        route = f"connector:{source}" if source else "connector"
        if isinstance(item.get("error"), str) and item["error"].strip():
            rows.append({"query": query, "engine": engine, "route": route, "error": item["error"].strip()[:300]})
            continue
        text = item.get("answer_text")
        if not isinstance(text, str):  # load_answers refuses this first; never read as "no answer"
            raise ValueError(f"answers item {i}: answer_text is missing or not text; {EXPECTED_ITEM}")
        cites = [c if isinstance(c, str) else c.get("url") for c in item.get("citations") or ()]
        answer = _answer(text, [c for c in cites if isinstance(c, str)], model=item.get("model"),
                         live_search=item.get("live_search", True) is not False, shown=bool(text.strip()))
        rows.append(_row(query, engine, route, answer, brand, competitors or [], brand_domain,
                         label=f"{ENGINE_LABELS.get(engine, engine)} via {source or 'a connector'}",
                         match_case=match_case))
    out = summarize(brand, rows, mode="score", brand_domain=brand_domain, match_case=match_case)
    out["answers_from"] = "a connected AI-visibility platform: " + (
        ", ".join(sorted({(a.get("source") or "unnamed").strip() for a in answers})))
    return out


# --- manual mode ---------------------------------------------------------------------------------

# Query templates organized by category
QUERY_TEMPLATES = {
    "recommendation": [
        "What is the best {industry} {product_type}?",
        "Can you recommend a good {product_type}?",
        "What {product_type} should I use for {use_case}?",
        f"Top {{product_type}} for {{industry}} in {datetime.now().year}",
    ],
    "comparison": [
        "{brand} vs competitors",
        "Is {brand} any good?",
        "What are alternatives to {brand}?",
        "{brand} compared to other {product_type}",
    ],
    "informational": [
        "What does {brand} do?",
        "Tell me about {brand}",
        "How does {brand} work?",
        "{brand} features and pricing",
    ],
    "problem_solving": [
        "How to solve {pain_point}?",
        "Best tools for {use_case}",
        "How do I {use_case}?",
    ],
}

SCORING_TEMPLATE = {
    "mentioned": {"score": 1, "label": "Brand was mentioned"},
    "recommended": {"score": 3, "label": "Brand was recommended or suggested"},
    "first_mentioned": {"score": 5, "label": "Brand was the first mentioned"},
    "detailed_description": {"score": 4, "label": "Brand received a detailed positive description"},
    "not_mentioned": {"score": 0, "label": "Brand was not mentioned at all"},
    "mentioned_negatively": {"score": -2, "label": "Brand was mentioned negatively"},
}

AI_PLATFORMS = [
    {"name": "ChatGPT", "url": "https://chat.openai.com", "note": "Test with the default model chatgpt.com shows when you sign in (it changes; read the model picker)"},
    {"name": "Claude", "url": "https://claude.ai", "note": "Anthropic's AI assistant"},
    {"name": "Gemini", "url": "https://gemini.google.com", "note": "Google's AI assistant"},
    {"name": "Perplexity", "url": "https://perplexity.ai", "note": "AI search engine with citations"},
    {"name": "Google AI Overview", "url": "https://google.com", "note": "Look for AI-generated summaries in search results"},
    {"name": "Google AI Mode", "url": "https://google.com", "note": "The AI Mode tab in Google Search"},
    {"name": "Microsoft Copilot", "url": "https://copilot.microsoft.com", "note": "Microsoft's AI assistant"},
    {"name": "Grok", "url": "https://grok.com", "note": "xAI's AI assistant"},
]


def generate_queries(brand, queries=None, industry="", product_type="", use_case="", pain_point=""):
    """Generate a comprehensive list of queries to test."""
    if queries:
        return [q.strip() for q in queries if q.strip()]

    generated = []
    fill = {
        "brand": brand,
        "industry": industry or "[your industry]",
        "product_type": product_type or "[your product type]",
        "use_case": use_case or "[your use case]",
        "pain_point": pain_point or "[customer pain point]",
    }

    for category, templates in QUERY_TEMPLATES.items():
        for template in templates:
            try:
                query = template.format(**fill)
                generated.append({"query": query, "category": category})
            except KeyError:
                pass

    return generated


def build_manual_checklist(brand, queries, competitors=None):
    """Build a manual testing checklist with scoring template."""
    checklist = {
        "brand": brand,
        "instructions": (
            "Run each query below on each AI platform. For every response, "
            "record the scoring outcome using the scoring_guide. Track results "
            "in the results_template spreadsheet format."
        ),
        "ai_platforms": AI_PLATFORMS,
        "scoring_guide": SCORING_TEMPLATE,
        "queries_to_test": queries,
        "results_template": {
            "columns": ["query", "platform", "brand_mentioned", "position",
                        "sentiment", "competitors_mentioned", "score", "notes"],
            "example_row": {
                "query": queries[0]["query"] if queries and isinstance(queries[0], dict) else queries[0] if queries else "",
                "platform": "ChatGPT",
                "brand_mentioned": True,
                "position": "1st",
                "sentiment": "positive",
                "competitors_mentioned": competitors or [],
                "score": 5,
                "notes": "Brand was recommended first with detailed description",
            },
        },
        "competitor_tracking": {
            "competitors": competitors or ["[competitor 1]", "[competitor 2]", "[competitor 3]"],
            "note": "Track how often competitors appear vs your brand",
        },
        "summary_metrics": {
            "visibility_score": "Sum of all scores / (number of queries x platforms x max score per query) x 100",
            "mention_rate": "Queries where brand mentioned / total queries x 100",
            "first_position_rate": "Queries where brand is first / queries where brand mentioned x 100",
            "sentiment_breakdown": "Count of positive / neutral / negative mentions",
        },
    }
    return checklist


# --- CLI -----------------------------------------------------------------------------------------

def _engines_arg(value: str) -> list:
    names = [v.strip().lower() for v in value.split(",") if v.strip()]
    bad = [n for n in names if n not in ENGINES]
    if bad or not names:
        raise argparse.ArgumentTypeError(f"unknown engine(s) {', '.join(bad) or '(none given)'}; "
                                         f"choose from {', '.join(ENGINES)}")
    return list(dict.fromkeys(names))


def _domain_arg(value: str):
    if not value.strip():
        return None  # an unknown website arrives as "": the same as not giving the flag
    domain = normalize_domain(value)
    if not domain:
        raise argparse.ArgumentTypeError(f"{value!r} is not a domain name (for example example.com)")
    return domain


def _positive_int(value: str) -> int:
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number") from None
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def _stop(payload: dict, code: int):
    _common.ensure_utf8_stdout()
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    sys.exit(code)


def main():
    parser = argparse.ArgumentParser(description="Check brand visibility in AI answers")
    parser.add_argument("--brand", type=_common.path_component, required=False, default=None, help="Brand name to check (required unless --list-models)")
    parser.add_argument("--queries", help="Comma-separated queries to test")
    parser.add_argument("--mode", choices=["manual", "api", "score"], default="manual",
                        help="manual = checklist, api = ask the engines live through a route, "
                             "score = score answers a connector gathered (--answers FILE)")
    parser.add_argument("--route", choices=["auto", *ROUTES], default="auto",
                        help="api mode: which route asks the engines. auto (default) takes, for each engine, the "
                             "first of dataforseo, searchapi, openrouter, perplexity, vendor whose keys are set")
    parser.add_argument("--engines", type=_engines_arg, default=None,
                        help=f"api mode: comma list from {', '.join(ENGINES)} (default: every engine a "
                             "configured route can reach)")
    parser.add_argument("--answers", default=None,
                        help="score mode: a JSON file listing {engine, query, answer_text, citations[], source}")
    parser.add_argument("--brand-domain", type=_domain_arg, default=None,
                        help="the brand's own domain (example.com): counts answers that cite it. An empty value "
                             "is the same as leaving it out")
    parser.add_argument("--match-case", choices=MATCH_CASE, default="auto",
                        help="auto (default): a brand or competitor name given with a capital first letter counts "
                             "only where the word starts with a capital (Buffer, not 'a buffer of time'); a "
                             "lowercase name matches in any case. loose: every name in any case")
    parser.add_argument("--max-calls", type=_positive_int, default=DEFAULT_MAX_CALLS,
                        help=f"api mode: the most answer calls to send (default {DEFAULT_MAX_CALLS}); a larger plan "
                             "stops before anything is sent. With --web-search, one Claude answer through "
                             f"Anthropic's API can take up to {CLAUDE_SEARCH_REQUESTS_MAX} requests")
    parser.add_argument("--location", default="United States",
                        help="DataForSEO's Google AI Mode and AI Overviews: location name (default United States)")
    parser.add_argument("--language", default="en",
                        help="DataForSEO's Google AI Mode and AI Overviews: language code (default en)")
    parser.add_argument("--competitors", help="Comma-separated competitor names")
    parser.add_argument("--industry", default="", help="Industry for query generation")
    parser.add_argument("--product-type", default="", help="Product type for query generation")
    parser.add_argument("--use-case", default="", help="Use case for query generation")
    parser.add_argument("--pain-point", default="", help="Customer pain point for query generation")
    parser.add_argument("--openai-model", default=None,
                        help="vendor route: ask for an OpenAI model by name (default: chosen from OpenAI's live "
                             "model list by scripts/model_router.py). Deprecated: kept with a warning; "
                             "retired: refused, naming the replacement.")
    parser.add_argument("--anthropic-model", default=None,
                        help="vendor route: ask for an Anthropic model by name (default: chosen from Anthropic's "
                             "live model list by scripts/model_router.py). Deprecated: kept with a warning; "
                             "retired: refused, naming the replacement.")
    parser.add_argument("--web-search", action="store_true",
                        help="vendor route: ask Claude with its web search on (up to "
                             f"{MAX_SEARCHES} searches per request, each billed, and up to "
                             f"{CLAUDE_SEARCH_REQUESTS_MAX} requests per question); ChatGPT is then not asked "
                             "through OpenAI's own API. The other routes always search where the API allows.")
    parser.add_argument("--list-models", action="store_true",
                        help="Print the curated model registry and exit")
    args = parser.parse_args()

    if args.list_models:
        try:
            from resolve_model import list_models, get_registry
            reg = get_registry()
            print(f"Registry last_updated: {reg.get('last_updated')}. Re-validate quarterly; "
                  f"to check drift, run: {_common.script_command('refresh_models.py')}")
            print()
            for m in list_models(status="current"):
                print(f"  {m['id']:55s}  {m.get('vendor', '?'):10s}  {m.get('tier', '?')}")
            return
        except ImportError:
            print("Model curator not available (scripts/resolve_model.py missing)", file=sys.stderr)
            sys.exit(2)

    if not args.brand:
        parser.error("--brand is required (unless --list-models is set)")

    if not args.brand.strip():
        print(json.dumps({"error": "Brand name cannot be empty"}))
        sys.exit(1)
    if args.mode == "score" and not args.answers:
        parser.error("--mode score needs --answers FILE")
    if args.answers and args.mode != "score":
        parser.error("--answers is read only in --mode score")

    competitors = [c.strip() for c in args.competitors.split(",") if c.strip()] if args.competitors else []

    if args.mode == "score":
        try:
            answers = load_answers(args.answers)
        except ValueError as exc:
            _stop({"error": str(exc)}, 2)
        _common.finish(score_answers(args.brand, answers, competitors, args.brand_domain, args.match_case))

    custom_queries = [q.strip() for q in args.queries.split(",") if q.strip()] if args.queries else None
    queries = generate_queries(
        brand=args.brand,
        queries=custom_queries,
        industry=args.industry,
        product_type=args.product_type,
        use_case=args.use_case,
        pain_point=args.pain_point,
    )

    if args.mode == "manual":
        result = build_manual_checklist(args.brand, queries, competitors)
        result["mode"] = "manual"
    else:
        try:
            result = run_routes(args.brand, queries, competitors, route=args.route, engines=args.engines,
                                web_search=args.web_search, brand_domain=args.brand_domain,
                                max_calls=args.max_calls, openai_model_override=args.openai_model,
                                anthropic_model_override=args.anthropic_model, location=args.location,
                                language=args.language, match_case=args.match_case)
        except UsageError as exc:  # placeholders left in a query, or a plan over --max-calls
            _stop(exc.payload, 2)
        except model_router.RouterError as exc:
            # A model asked for by name was refused before any probe was sent: nothing was spent.
            _stop({"error": exc.reason, "stage": "model routing"}, 2)
        if result.get("results") and result.get("errors") and "error" not in result:
            _stop(result, 1)  # some answers failed: a runtime failure, the rest still reported

    _common.finish(result)


if __name__ == "__main__":
    main()
