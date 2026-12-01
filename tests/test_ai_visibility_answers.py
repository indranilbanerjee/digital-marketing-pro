"""scripts/ai-visibility-checker.py: reading answers from today's models.

On the Claude 5 models thinking is on by default, so a reply can begin with a
thinking block that has no text, and thinking counts toward max_tokens. Before
3.44.0 the Claude leg read response.content[0].text with a 500-token cap, and
the ChatGPT leg sent max_tokens, which reasoning models refuse. Each case below
is a fake reply in the documented shape; no test touches the network.

What each case pins:
  * the answer is the text blocks joined, whatever comes first (thinking,
    a search call, its results);
  * a refusal or a reply with no text is an error row, never an empty answer;
  * both legs leave room for thinking: no 500-token cap, and ChatGPT gets
    max_completion_tokens, not max_tokens;
  * web search is opt-in, Claude only, and capped; a paused search turn is
    resumed, and a model that takes only the basic search tool gets it;
  * in web-search mode the ChatGPT leg is skipped, so one rate never mixes
    answers from memory with answers from search.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("ai_visibility_checker", SCRIPTS / "ai-visibility-checker.py")
avc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(avc)


def text(t):
    return NS(type="text", text=t)


def thinking():
    return NS(type="thinking", thinking="", signature="sig")


def reply(blocks, stop="end_turn"):
    return NS(content=blocks, stop_reason=stop)


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class BadRequest(Exception):
    status_code = 400


class TestClaudeAnswers(unittest.TestCase):

    def test_a_reply_that_starts_with_thinking_is_read(self):
        msgs = FakeMessages([reply([thinking(), text("Try Acme and Globex.")])])
        answer = avc.ask_anthropic(NS(messages=msgs), "m", "best crm?")
        self.assertEqual(answer, "Try Acme and Globex.")

    def test_room_for_thinking_and_no_tools_by_default(self):
        msgs = FakeMessages([reply([text("ok")])])
        avc.ask_anthropic(NS(messages=msgs), "m", "q")
        call = msgs.calls[0]
        self.assertGreaterEqual(call["max_tokens"], 2048)
        self.assertNotIn("tools", call)

    def test_a_refusal_is_an_error_not_an_empty_answer(self):
        msgs = FakeMessages([reply([], stop="refusal")])
        with self.assertRaisesRegex(ValueError, "declined"):
            avc.ask_anthropic(NS(messages=msgs), "m", "q")

    def test_thinking_only_is_an_error_naming_the_stop_reason(self):
        msgs = FakeMessages([reply([thinking()], stop="max_tokens")])
        with self.assertRaisesRegex(ValueError, "max_tokens"):
            avc.ask_anthropic(NS(messages=msgs), "m", "q")

    def test_web_search_is_capped_and_its_blocks_are_skipped(self):
        search_call = NS(type="server_tool_use", name="web_search", input={"query": "crm"})
        search_result = NS(type="web_search_tool_result", content=[])
        msgs = FakeMessages([reply([thinking(), search_call, search_result, text("Acme, "), text("per G2.")])])
        answer = avc.ask_anthropic(NS(messages=msgs), "m", "q", web_search=True)
        self.assertEqual(answer, "Acme, per G2.")
        tool = msgs.calls[0]["tools"][0]
        self.assertEqual(tool["name"], "web_search")
        self.assertEqual(tool["type"], avc.WEB_SEARCH_TOOLS[0])
        self.assertLessEqual(tool["max_uses"], 5)

    def test_a_paused_search_turn_is_resumed_and_both_parts_are_read(self):
        first = reply([NS(type="server_tool_use", name="web_search", input={})], stop="pause_turn")
        msgs = FakeMessages([first, reply([text("Acme leads.")])])
        answer = avc.ask_anthropic(NS(messages=msgs), "m", "q", web_search=True)
        self.assertEqual(answer, "Acme leads.")
        resumed = msgs.calls[1]["messages"]
        self.assertEqual([m["role"] for m in resumed], ["user", "assistant"])

    def test_pauses_are_bounded(self):
        paused = [reply([NS(type="server_tool_use", name="web_search", input={})], stop="pause_turn")
                  for _ in range(avc.MAX_CONTINUATIONS + 1)]
        msgs = FakeMessages(paused)
        with self.assertRaisesRegex(ValueError, "pause_turn"):
            avc.ask_anthropic(NS(messages=msgs), "m", "q", web_search=True)
        self.assertEqual(len(msgs.calls), avc.MAX_CONTINUATIONS + 1)

    def test_a_model_without_the_new_search_tool_gets_the_basic_one(self):
        msgs = FakeMessages([BadRequest("tool type not supported"), reply([text("Acme.")])])
        self.assertEqual(avc.ask_anthropic(NS(messages=msgs), "m", "q", web_search=True), "Acme.")
        self.assertEqual([c["tools"][0]["type"] for c in msgs.calls], list(avc.WEB_SEARCH_TOOLS))

    def test_other_errors_are_not_retried(self):
        msgs = FakeMessages([RuntimeError("timeout")])
        with self.assertRaises(RuntimeError):
            avc.ask_anthropic(NS(messages=msgs), "m", "q", web_search=True)
        self.assertEqual(len(msgs.calls), 1)


class TestChatGPTAnswers(unittest.TestCase):

    def _client(self, content, finish="stop"):
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            return NS(choices=[NS(message=NS(content=content), finish_reason=finish)])
        return NS(chat=NS(completions=NS(create=create))), calls

    def test_reasoning_models_get_max_completion_tokens(self):
        client, calls = self._client("Acme.")
        self.assertEqual(avc.ask_openai(client, "m", "q"), "Acme.")
        self.assertNotIn("max_tokens", calls[0])
        self.assertGreaterEqual(calls[0]["max_completion_tokens"], 2048)

    def test_an_empty_answer_is_an_error_naming_the_finish_reason(self):
        client, _ = self._client(None, finish="length")
        with self.assertRaisesRegex(ValueError, "length"):
            avc.ask_openai(client, "m", "q")


class TestWebSearchMode(unittest.TestCase):

    def test_web_search_mode_skips_chatgpt_and_labels_every_row(self):
        msgs = FakeMessages([reply([text("Acme is good.")])])
        fake_anthropic = NS(Anthropic=lambda **_: NS(messages=msgs, default_headers={}))
        fake_openai = NS(OpenAI=mock.Mock(side_effect=AssertionError("ChatGPT leg must not run")))
        env = {"ANTHROPIC_API_KEY": "x", "OPENAI_API_KEY": "y"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.dict(sys.modules, {"anthropic": fake_anthropic, "openai": fake_openai}), \
                mock.patch.object(avc, "no_redirect_http_client", lambda *a, **k: None), \
                mock.patch.object(avc, "route_anthropic", lambda *a, **k: {"model": "m", "source": "test"}), \
                mock.patch.object(avc, "_report", lambda *a, **k: None):
            out = avc.run_api_mode("Acme", ["best crm?"], web_search=True)
        self.assertEqual(out["answers_from"], "Claude with web search")
        self.assertIn("ChatGPT", out["note"])
        self.assertEqual([r["web_search"] for r in out["results"]], [True])
        self.assertEqual(out["mentions"], 1)

    def test_default_mode_says_answers_come_from_memory(self):
        msgs = FakeMessages([reply([thinking(), text("Globex.")])])
        fake_anthropic = NS(Anthropic=lambda **_: NS(messages=msgs, default_headers={}))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x"}, clear=False), \
                mock.patch.dict(os.environ, {"OPENAI_API_KEY": ""}), \
                mock.patch.dict(sys.modules, {"anthropic": fake_anthropic}), \
                mock.patch.object(avc, "no_redirect_http_client", lambda *a, **k: None), \
                mock.patch.object(avc, "route_anthropic", lambda *a, **k: {"model": "m", "source": "test"}), \
                mock.patch.object(avc, "_report", lambda *a, **k: None):
            out = avc.run_api_mode("Acme", ["best crm?"])
        self.assertEqual(out["answers_from"], "model memory, no web search")
        self.assertEqual(out["results"][0]["web_search"], False)
        self.assertEqual(out["mentions"], 0)
        self.assertEqual(out["errors"], 0)


if __name__ == "__main__":
    unittest.main()
