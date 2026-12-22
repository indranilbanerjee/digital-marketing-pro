#!/usr/bin/env python3
"""
_connector_registry.py
======================
Single source of truth for the Digital Marketing Pro connector registry.

Both `connector-status.py` (user-facing CLI) and `connector_resolver.py`
(the action-resolution layer used by performance-monitor / crm-sync /
execution-tracker / seo-executor) import from here. Centralising the
registry means a connector added in one place is automatically discoverable
by every action that needs it.

Four responsibilities:
  1. CONNECTOR_REGISTRY — the full catalog grouped by category
  1a. VERIFIED_NPX_PACKAGES — the only npm packages DMP ever offers to run
  2. _load_mcp_json + is_connector_configured — probe whether a connector is reachable
  3. redact_secrets — credential-safe response filter

No network calls happen here. All probes are local (env vars + .mcp.json).
"""
from __future__ import annotations

import json
import os
import sys

for _stream in (sys.stdout, sys.stderr):  # UTF-8 output, even where a Windows pipe defaults to cp1252
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from pathlib import Path

# Plugin root = parent of scripts/
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
MCP_JSON = PLUGIN_ROOT / ".mcp.json"


# ─────────────────────────────────────────────────────────────────────────────
# VERIFIED_NPX_PACKAGES — the only npm packages DMP ever offers to run
# ─────────────────────────────────────────────────────────────────────────────
#
# `npx -y <pkg>` downloads and runs whatever is published under that name, with
# the API keys from its env block. A name nobody has published can be
# registered by anyone, who would then receive those keys. So a runnable
# command ships only for a package the vendor itself publishes, pinned to an
# exact version; every other service gets NO_VERIFIED_CONNECTOR_NOTE and no
# npx line or env block. Prefer the vendor's hosted HTTP server where one
# exists (.mcp.json.connectors-reference).
#
# Per entry: version (exact pin), npm_maintainer (the vendor's npm account),
# repository (the vendor's own repo), vendor, verified_on. To add one, check
# registry.npmjs.org and the vendor's docs, pin a release at least 14 days old,
# and run tests/test_npx_allowlist.py. The weekly dated-checks job re-checks
# every entry against the npm registry (scripts/npm_allowlist_check.py).
VERIFIED_NPX_PACKAGES = {
    "@pinecone-database/mcp": {
        "version": "0.3.0",
        "npm_maintainer": "pinecone-ops",
        "repository": "https://github.com/pinecone-io/pinecone-mcp",
        "vendor": "Pinecone",
        "verified_on": "2026-10-27",
    },
    "dataforseo-mcp-server": {
        "version": "3.1.3",
        "npm_maintainer": "dataforseo",
        "repository": "https://github.com/dataforseo/mcp-server-typescript",
        "vendor": "DataForSEO",
        "verified_on": "2026-10-27",
    },
    "deepl-mcp-server": {
        "version": "1.3.14",
        "npm_maintainer": "deepl-com",
        "repository": "https://github.com/DeepL/deepl-mcp-server",
        "vendor": "DeepL",
        "verified_on": "2026-10-27",
    },
}

NO_VERIFIED_CONNECTOR_NOTE = (
    "No vendor-verified connector: set it up from the vendor's own documentation, or "
    "wire a server you have vetted with /digital-marketing-pro:add-integration. DMP "
    "offers a runnable command only for packages the vendor itself publishes, pinned "
    "to an exact version.")


def verified_npx_args(package):
    """['-y', 'pkg@x.y.z'] for an allowlisted vendor package; None for anything else."""
    entry = VERIFIED_NPX_PACKAGES.get(package or "")
    return ["-y", f"{package}@{entry['version']}"] if entry else None



CONNECTOR_REGISTRY = {
    "chat": {
        "description": "Team messaging and notifications",
        "connectors": {
            "slack": {
                "transport": "http",
                "url": "https://mcp.slack.com/mcp",
                "description": "Slack — send reports, alerts, team notifications",
                "env_vars": [],
                "skills_unlocked": [
                    "send-notification", "send-report", "campaign-status"
                ],
            },
            "intercom": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Intercom — customer messaging, churn detection",
                "env_vars": ["INTERCOM_ACCESS_TOKEN"],
                "skills_unlocked": ["send-notification"],
            },
        },
    },
    "design": {
        "description": "Visual design and creative assets",
        "connectors": {
            "canva": {
                "transport": "http",
                "url": "https://mcp.canva.com/mcp",
                "description": "Canva — design creation, brand kit, templates",
                "env_vars": [],
                "skills_unlocked": ["ad-creative", "social-strategy"],
            },
            "figma": {
                "transport": "http",
                "url": "https://mcp.figma.com/mcp",
                "description": "Figma — design files, prototypes, components",
                "env_vars": [],
                "skills_unlocked": ["ad-creative", "landing-page-audit"],
            },
        },
    },
    "crm": {
        "description": "Customer relationship management",
        "connectors": {
            "hubspot": {
                "transport": "http",
                # GA remote server (13 Apr 2026); OAuth 2.1 + PKCE. Checked 2026-10-04:
                # developers.hubspot.com/changelog/remote-hubspot-mcp-server-is-now-generally-available
                "url": "https://mcp.hubspot.com",
                "access": "read-write",
                "setup_note": ("OAuth 2.1 with PKCE is required; have your connector app's client ID, "
                               "client secret and redirect URL ready. CRM writes run only behind the "
                               "calling skill's approval gate."),
                "description": "HubSpot — contacts, deals, email, pipeline",
                "env_vars": [],
                "skills_unlocked": [
                    "crm-sync", "lead-import", "pipeline-update",
                    "segment-audience", "client-report",
                ],
            },
            "salesforce": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Salesforce — CRM pipeline, leads, accounts",
                "env_vars": ["SALESFORCE_INSTANCE_URL", "SALESFORCE_ACCESS_TOKEN"],
                "skills_unlocked": [
                    "crm-sync", "lead-import", "pipeline-update", "segment-audience",
                ],
            },
            "pipedrive": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Pipedrive — deal pipeline, contacts, activities",
                "env_vars": ["PIPEDRIVE_API_TOKEN"],
                "skills_unlocked": [
                    "crm-sync", "lead-import", "pipeline-update",
                ],
            },
            "zoho-crm": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Zoho CRM — leads, contacts, deals, campaigns",
                "env_vars": ["ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN"],
                "skills_unlocked": [
                    "crm-sync", "lead-import", "pipeline-update",
                ],
            },
        },
    },
    "seo": {
        "description": "Search engine optimization and analysis",
        "connectors": {
            "ahrefs": {
                "transport": "http",
                "url": "https://api.ahrefs.com/mcp/mcp",
                "description": "Ahrefs — backlinks, keywords, content gaps",
                "env_vars": [],
                "skills_unlocked": [
                    "seo-audit", "keyword-research", "competitor-analysis",
                    "tech-seo-audit", "content-decay-scan",
                ],
            },
            "similarweb": {
                "transport": "http",
                "url": "https://mcp.similarweb.com",
                "endpoint_status": "unverified — confirm this MCP endpoint exists before relying on it",
                "description": "Similarweb — traffic analysis, competitor benchmarks",
                "env_vars": [],
                "skills_unlocked": ["competitor-analysis", "share-of-voice"],
            },
            "cloro": {
                "transport": "http",
                "url": "https://mcp.cloro.dev/mcp",
                "setup_note": ("API key as an 'Authorization: Bearer' header, or OAuth: run /mcp, "
                               "select cloro and sign in (Claude Code may not prompt on its own). "
                               "In Cowork: Customize > Connectors, add cloro and set Authentication "
                               "to 'Sign in when needed'. "
                               "Use only scrape_chatgpt, scrape_google_ai_mode, scrape_bing_aimode, "
                               "scrape_gemini, scrape_meta_ai, scrape_google, scrape_bing and list_countries; DMP does not use "
                               "the other tools the server lists. Each scrape call costs 5 to 7 credits."),
                "description": "cloro: ChatGPT, Google AI Mode, Bing AI Mode, Gemini and Meta AI answers with cited sources; Google and Bing results with the AI Overview",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "rank-monitor"],
            },
            # ── AI-visibility platforms and AI-answer data APIs (checked 2026-12-02) ──
            # Each URL is the vendor's own, read on its docs page. Keys go in a header or
            # through OAuth, never in the URL. Answers gathered through these are scored
            # with ai-visibility-checker.py --mode score --answers FILE.
            "profound": {
                "transport": "http",
                "url": "https://mcp.tryprofound.com/mcp",
                "access": "read-write",
                "status": "Enterprise plan only",
                "setup_note": ("Sign in to your Profound account when the client first connects. Enterprise plan "
                               "only. The server can also create, change and delete prompts and documents; DMP "
                               "only reads visibility, citation and sentiment reports."),
                "source": "https://docs.tryprofound.com/mcp/overview",
                "description": "Profound: AI visibility, citations, sentiment and prompt volume across answer engines",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "share-of-voice"],
            },
            "peec-ai": {
                "transport": "http",
                "url": "https://api.peec.ai/mcp",
                "setup_note": ("OAuth by default: sign in to Peec AI when the client first connects. For clients "
                               "without OAuth, create a Personal Access Token under API Keys in app.peec.ai and "
                               "send it as an 'Authorization: Bearer' header."),
                "source": "https://docs.peec.ai/mcp/setup",
                "description": "Peec AI: visibility, share of voice, position, citations and prompts across AI engines",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "share-of-voice"],
            },
            "otterly-ai": {
                "transport": "http",
                "url": "https://data.otterly.ai/mcp",
                "setup_note": ("OAuth only: sign in to OtterlyAI when the client first connects. Its REST API "
                               "keys (oai_live_...) do not work on the MCP server."),
                "source": "https://docs.otterly.ai/mcp-server",
                "description": "Otterly.AI: brand mentions and citations in AI answers, with GEO audits",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "share-of-voice"],
            },
            "scrunch-ai": {
                "transport": "http",
                "url": "https://app.scrunchai.com/api/mcp",
                "setup_note": "OAuth: sign in to Scrunch when the client first connects. No API key is needed.",
                "source": "https://developers.scrunch.com/mcp/setup",
                "description": "Scrunch AI: AI visibility, citations, responses and agent traffic",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "share-of-voice"],
            },
            "searchapi": {
                "transport": "http",
                "url": "https://www.searchapi.io/mcp",
                "setup_note": ("OAuth (sign in to SearchApi on first connect), or a token from your SearchApi "
                               "integration page in the 'X-MCP-Token' header. Never put the token in the URL; "
                               "SearchApi keeps the Authorization header for OAuth. Each search is billed by "
                               "SearchApi. For scripts, ai-visibility-checker.py reads SEARCHAPI_API_KEY."),
                "source": "https://www.searchapi.io/integrations/mcp",
                "description": "SearchApi: Google AI Mode, Google AI Overviews, Bing Copilot and ChatGPT answers with sources",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "rank-monitor"],
            },
            "serpapi": {
                "transport": "http",
                "url": "https://mcp.serpapi.com/mcp",
                "setup_note": ("API key as an 'Authorization: Bearer' header. SerpApi also documents a URL with the "
                               "key in its path; do not use it, a URL lands in logs and screenshots. SerpApi's "
                               "own API takes the key only in the URL, so DMP's scripts do not call it: use it "
                               "through this server. Each search is billed by SerpApi."),
                "source": "https://serpapi.com/integrations/mcp",
                "description": "SerpApi: Google AI Mode, Google AI Overviews and Bing Copilot results through its MCP server",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "rank-monitor"],
            },
            "dataforseo": {
                "transport": "http",
                "url": "https://mcp.dataforseo.com/v3/mcp",
                "setup_note": ("OAuth on first connect, or your API login and password as an 'Authorization: "
                               "Basic' header (base64 of login:password). .mcp.json.example also has the "
                               "vendor's npx server, pinned. Calls are billed by DataForSEO. For scripts, "
                               "ai-visibility-checker.py reads DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD."),
                "source": "https://dataforseo.com/model-context-protocol",
                "description": "DataForSEO (hosted MCP): SERP, Google AI Mode and AI Overviews, LLM responses and mentions, keywords, backlinks",
                "env_vars": [],
                "skills_unlocked": ["aeo-audit", "geo-monitor", "rank-monitor", "keyword-research"],
            },
            "semrush": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "SEMrush — keyword research, site audit, backlinks",
                "env_vars": ["SEMRUSH_API_KEY"],
                "skills_unlocked": ["seo-audit", "keyword-research", "competitor-analysis"],
            },
            "moz": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Moz — domain authority, rank tracking, SERP",
                "env_vars": ["MOZ_ACCESS_ID", "MOZ_SECRET_KEY"],
                "skills_unlocked": ["seo-audit", "keyword-research"],
            },
        },
    },
    "email-marketing": {
        "description": "Email campaigns and automation",
        "connectors": {
            "klaviyo": {
                "transport": "http",
                "url": "https://mcp.klaviyo.com/mcp",
                "endpoint_status": "unverified — confirm this MCP endpoint exists before relying on it",
                "description": "Klaviyo — email/SMS campaigns, flows, segmentation",
                "env_vars": [],
                "skills_unlocked": [
                    "send-email-campaign", "email-sequence", "segment-audience",
                ],
            },
            "mailchimp": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Mailchimp — email campaigns, lists, automation",
                "env_vars": ["MAILCHIMP_API_KEY"],
                "skills_unlocked": ["send-email-campaign", "email-sequence"],
            },
            "sendgrid": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "SendGrid — transactional + marketing email",
                "env_vars": ["SENDGRID_API_KEY"],
                "skills_unlocked": ["send-email-campaign"],
            },
            "brevo": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Brevo — email/SMS/WhatsApp, automation, CRM",
                "env_vars": ["BREVO_API_KEY"],
                "skills_unlocked": ["send-email-campaign", "send-sms"],
            },
            "customer-io": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Customer.io — behavioral email/SMS, segments",
                "env_vars": ["CUSTOMERIO_API_KEY"],
                "skills_unlocked": ["send-email-campaign", "email-sequence"],
            },
        },
    },
    "advertising": {
        "description": "Paid ad platforms",
        "connectors": {
            "google-ads": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Google Ads — campaigns, keywords, bid optimization",
                "env_vars": [
                    "GOOGLE_ADS_CUSTOMER_ID", "GOOGLE_APPLICATION_CREDENTIALS",
                ],
                "skills_unlocked": [
                    "launch-ad-campaign", "performance-check",
                    "budget-tracker", "media-plan",
                ],
            },
            "meta-marketing": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Meta — Facebook/Instagram ads, audiences",
                "env_vars": ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"],
                "skills_unlocked": [
                    "launch-ad-campaign", "performance-check",
                    "budget-tracker", "media-plan",
                ],
            },
            "linkedin-marketing": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "LinkedIn Ads — B2B targeting, company pages",
                "env_vars": ["LINKEDIN_ACCESS_TOKEN", "LINKEDIN_AD_ACCOUNT_ID"],
                "skills_unlocked": [
                    "launch-ad-campaign", "performance-check", "media-plan",
                ],
            },
            "tiktok-ads": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "TikTok Ads — campaigns, creative insights",
                "env_vars": ["TIKTOK_ACCESS_TOKEN", "TIKTOK_ADVERTISER_ID"],
                "skills_unlocked": [
                    "launch-ad-campaign", "performance-check", "media-plan",
                ],
            },
            # ── Official ad-platform MCP servers (checked 2026-10-04) ──────────
            # `access` is load-bearing: connector_resolver never picks a
            # "read-only" connector for a write action. Writes through a
            # "read-write" one run only behind launch-ad-campaign's typed
            # approval gate, and new ad objects are created PAUSED.
            "meta-ads": {
                "transport": "http",
                "url": "https://mcp.facebook.com/ads",
                "access": "read-write",
                "status": "open beta (announced 29 Apr 2026)",
                "setup_note": ("Business-authenticated Meta login on first connect; write tools need an "
                               "ad-account role that can manage ads. Writes only behind the typed "
                               "approval gate; create new campaigns/ad sets/ads with status PAUSED."),
                "source": "https://www.facebook.com/business/news/meta-ads-ai-connectors",
                "description": "Meta Ads AI Connectors — official hosted MCP: reporting, campaign/ad set/ad create+edit, catalogs, signals",
                "env_vars": [],
                "skills_unlocked": [
                    "launch-ad-campaign", "performance-check", "budget-tracker", "media-plan",
                ],
            },
            "google-ads-mcp": {
                "transport": "http",
                "url": "https://<your-self-hosted-host>/mcp",
                "access": "read-only",
                "setup_note": ("Google's open-source server: runs locally over stdio by default "
                               "(pipx run --spec google-ads-mcp==<version> google-ads-mcp — Claude Code only), "
                               "or self-hosted over Streamable HTTP behind its OAuth proxy. Needs OAuth "
                               "(adwords scope) and a Google Cloud project with Google Ads API access "
                               "(GOOGLE_PROJECT_ID); no developer token, since Google sunset them on "
                               "9 Sep 2026. Strictly READ-ONLY: "
                               "search (GAQL), list_accessible_customers, get_resource_metadata."),
                "source": "https://github.com/googleads/google-ads-mcp",
                "description": "Google Ads MCP (official, open source, READ-ONLY) — GAQL reporting and account metadata",
                "env_vars": [],
                "skills_unlocked": [
                    "performance-check", "budget-tracker", "media-plan", "campaign-audit",
                ],
            },
            "amazon-ads-mcp": {
                "transport": "http",
                "url": "<endpoint-from-your-Amazon-Ads-API-partner-onboarding>",
                "access": "read-write",
                "status": "open beta since 2 Feb 2026 — Amazon Ads partners with active API credentials",
                "setup_note": ("Requires active Amazon Ads API credentials; Amazon's announcement publishes "
                               "no endpoint URL — take it from your API onboarding. Writes only behind the "
                               "typed approval gate, new campaigns PAUSED; DMP never runs delete operations."),
                "source": "https://advertising.amazon.com/library/news/amazon-ads-mcp-server-open-beta",
                "description": "Amazon Ads MCP Server — campaigns, reporting, account settings (partners, open beta)",
                "env_vars": [],
                "skills_unlocked": [
                    "launch-ad-campaign", "performance-check", "budget-tracker", "media-plan",
                ],
            },
        },
    },
    "analytics": {
        "description": "Website and product analytics",
        "connectors": {
            "amplitude": {
                "transport": "http",
                "url": "https://mcp.amplitude.com/mcp",
                "endpoint_status": "unverified — confirm this MCP endpoint exists before relying on it",
                "description": "Amplitude — behavioral analytics, experiments",
                "env_vars": [],
                "skills_unlocked": [
                    "performance-check", "cohort-analysis", "funnel-audit",
                ],
            },
            "a7s-analytics": {
                "transport": "http",
                "url": "https://a7s.ai/mcp",
                "setup_note": ("OAuth 2.1 with PKCE on first connect: add to .mcp.json (or run "
                               "'claude mcp add --transport http a7s-analytics https://a7s.ai/mcp'), "
                               "then run /mcp in Claude Code, select a7s-analytics and sign in. "
                               "In Cowork: Customize > Connectors, add a7s-analytics and set Authentication "
                               "to 'Sign in when needed'. Or create a workspace API key under "
                               "Settings > API Keys and pass it as an 'Authorization: Bearer a7s_...' header. "
                               "Baseline read-only stats:read scope covers traffic, AI crawlers and referrals, "
                               "funnels, payment-attributed revenue, GSC SEO signals and Cloudflare edge logs. "
                               "API keys start read-only with stats:read (site:write and intelligence:spend "
                               "are off by default and enabled on demand); on the OAuth consent screen, "
                               "intelligence:spend starts off while site:write can start preselected when the "
                               "workspace role permits it and the client requests it, so uncheck write access "
                               "on the consent screen or use a read-only stats:read API key for strictly "
                               "read-only access. DMP's analytics and audit workflows only call stats:read tools."),
                "source": "https://a7s.ai/docs/mcp",
                "description": "A7s Analytics (A7s.ai) — web analytics, AI crawler and referral traffic, funnels, attributed revenue, GSC SEO and Cloudflare edge logs",
                "env_vars": [],
                "skills_unlocked": [
                    "performance-check", "funnel-audit", "attribution-report",
                    "seo-audit", "agent-readiness-audit",
                ],
            },
            "google-analytics": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Google Analytics 4 — traffic, conversions, audiences",
                "env_vars": ["GA_PROPERTY_ID", "GOOGLE_APPLICATION_CREDENTIALS"],
                "skills_unlocked": [
                    "performance-check", "seo-audit",
                    "funnel-audit", "attribution-report",
                ],
            },
            "google-search-console": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Google Search Console — rankings, queries, CTR",
                "env_vars": ["GSC_SITE_URL", "GOOGLE_APPLICATION_CREDENTIALS"],
                "skills_unlocked": [
                    "seo-audit", "keyword-research", "content-decay-scan",
                ],
            },
        },
    },
    "social-media": {
        "description": "Social media publishing and management",
        "connectors": {
            "meta-graph": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Meta Graph API — Facebook/Instagram organic posting",
                "env_vars": ["META_PAGE_ACCESS_TOKEN", "META_PAGE_ID"],
                "skills_unlocked": ["schedule-social", "social-strategy"],
            },
            "linkedin-publishing": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "LinkedIn — company page posts, analytics",
                "env_vars": ["LINKEDIN_ACCESS_TOKEN", "LINKEDIN_COMPANY_ID"],
                "skills_unlocked": ["schedule-social", "social-strategy"],
            },
            "twitter-x": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Twitter/X — tweet scheduling, analytics",
                "env_vars": ["TWITTER_API_KEY", "TWITTER_API_SECRET",
                             "TWITTER_ACCESS_TOKEN", "TWITTER_ACCESS_SECRET"],
                "skills_unlocked": ["schedule-social", "social-strategy"],
            },
            "buffer": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Buffer — cross-platform scheduling, analytics",
                "env_vars": ["BUFFER_ACCESS_TOKEN"],
                "skills_unlocked": ["schedule-social", "social-strategy"],
            },
            "hootsuite": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Hootsuite — multi-platform scheduling",
                "env_vars": ["HOOTSUITE_ACCESS_TOKEN"],
                "skills_unlocked": ["schedule-social", "social-strategy"],
            },
        },
    },
    "calendar": {
        "description": "Calendar and scheduling",
        "connectors": {
            "google-calendar": {
                "transport": "http",
                "url": "https://calendarmcp.googleapis.com/mcp/v1",
                "description": "Google Calendar — schedule events, deadlines, launches",
                "env_vars": [],
                "skills_unlocked": ["campaign-plan", "launch-plan"],
            },
        },
    },
    "email": {
        "description": "Transactional email (send-from-account)",
        "connectors": {
            "gmail": {
                "transport": "http",
                "url": "https://gmailmcp.googleapis.com/mcp/v1",
                "description": "Gmail — send approval reminders, distribute reports",
                "env_vars": [],
                "skills_unlocked": ["send-notification", "send-report"],
            },
        },
    },
    "pr": {
        "description": "Public relations distribution",
        "connectors": {
            "cision": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Cision — press release distribution, journalist database",
                "env_vars": ["CISION_API_KEY"],
                "skills_unlocked": ["pr-pitch", "digital-pr"],
            },
            "muckrack": {
                "transport": "npx",
                "package": None,
                "package_status": "no-verified-package",
                "note": NO_VERIFIED_CONNECTOR_NOTE,
                "description": "Muck Rack — journalist database, pitch tracking",
                "env_vars": ["MUCKRACK_API_KEY"],
                "skills_unlocked": ["pr-pitch", "digital-pr"],
            },
        },
    },
}


def _load_mcp_json():
    """Load the active .mcp.json and return configured server names → entries."""
    if not MCP_JSON.exists():
        return {}
    try:
        data = json.loads(MCP_JSON.read_text(encoding="utf-8-sig"))
        return data.get("mcpServers", {})
    except (json.JSONDecodeError, KeyError, OSError):
        return {}


def is_connector_configured(name, info=None, active_servers=None):
    """Probe whether a single connector is configured RIGHT NOW.

    HTTP connector: counts as configured if its name appears in .mcp.json
                    under mcpServers. (OAuth happens at first use; we can't
                    probe OAuth state without a network call.)

    npx connector:  counts as configured if every env var in its env_vars
                    list is set on the current process. (.mcp.json membership
                    is necessary too, but the env vars are the real gate.)

    Returns (configured: bool, evidence: dict-or-None).
    """
    if info is None:
        info = find_connector(name)
        if info is None:
            return False, None
    if active_servers is None:
        active_servers = _load_mcp_json()

    in_mcp_json = name in active_servers
    transport = info.get("transport")

    if transport == "http":
        return in_mcp_json, {"in_mcp_json": in_mcp_json, "transport": "http"}

    if transport == "npx":
        env_vars = info.get("env_vars", []) or []
        env_status = {v: bool(os.environ.get(v)) for v in env_vars}
        all_set = all(env_status.values()) if env_vars else False
        return (in_mcp_json and all_set), {
            "in_mcp_json": in_mcp_json,
            "transport": "npx",
            "env_vars_set": env_status,
        }

    return False, {"reason": f"unknown transport: {transport}"}


def find_connector(name):
    """Return the connector info dict for a given name, or None."""
    for cat in CONNECTOR_REGISTRY.values():
        if name in cat["connectors"]:
            return cat["connectors"][name]
    return None


def is_read_only(name):
    """True when the registry marks a connector `access: read-only`.

    The resolver uses this to keep read-only servers (e.g. Google's
    google-ads-mcp, which "cannot modify bids, pause campaigns, or create new
    assets") out of every write action's candidate list — choosing one would
    hand the user a manifest the server can never execute."""
    info = find_connector(name)
    return bool(info) and info.get("access") == "read-only"


def find_connector_category(name):
    """Return the category key for a given connector name, or None."""
    for cat_key, cat in CONNECTOR_REGISTRY.items():
        if name in cat["connectors"]:
            return cat_key
    return None


def list_all_connector_names():
    """Flat list of every connector name across all categories."""
    names = []
    for cat in CONNECTOR_REGISTRY.values():
        names.extend(cat["connectors"].keys())
    return names


_SECRET_NEEDLES = (
    "token", "secret", "password", "api_key", "apikey",
    "auth", "credential", "private_key", "client_secret",
    "access_token", "refresh_token",
)


def redact_secrets(obj):
    """Walk a dict/list and redact anything that looks like a credential value.
    Idempotent — safe to call multiple times on the same object."""
    if isinstance(obj, dict):
        redacted = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(needle in kl for needle in _SECRET_NEEDLES):
                redacted[k] = "[REDACTED]" if v else None
            else:
                redacted[k] = redact_secrets(v)
        return redacted
    if isinstance(obj, list):
        return [redact_secrets(x) for x in obj]
    return obj


if __name__ == "__main__":
    # Self-test when invoked directly
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "self-test":
        all_names = list_all_connector_names()
        print(f"Registry has {len(all_names)} connectors across "
              f"{len(CONNECTOR_REGISTRY)} categories.")
        print(f"Connectors: {', '.join(sorted(all_names))}")
        # Probe Slack as a sanity check
        configured, evidence = is_connector_configured("slack")
        print(f"\nSlack probe: configured={configured}, evidence={evidence}")
        sys.exit(0)
    # Same shape as _common.script_command (this module does not import _common): forward
    # slashes for Git Bash, the script path quoted, the interpreter quoted only with a space.
    exe = (sys.executable or "python").replace("\\", "/")
    exe = f'"{exe}"' if " " in exe else exe
    note = "  # in PowerShell, put & before it" if exe.startswith('"') else ""
    usage = f'Usage: {exe} "{Path(__file__).resolve().as_posix()}" self-test{note}'
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(usage)
        sys.exit(0)
    if len(sys.argv) > 1:
        print(f"unknown argument: {sys.argv[1]}", file=sys.stderr)
    print(usage, file=sys.stderr)
    sys.exit(2)  # nothing to do: before 3.40.0 any argument printed usage and exited 0
